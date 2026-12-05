"""Resumable Docker Hub image fetch for a flaky link (TLS 'bad record MAC' kills `docker pull`,
which restarts a broken layer from zero). Each layer is downloaded with HTTP Range resume and
verified against its sha256 digest; the image is then streamed into `docker load`.

Usage: python3 fetch_image.py REPO:TAG [REPO:TAG ...]      (anonymous pulls of public images)
Blobs are cached in ~/imgcache/blobs so layers shared between images are fetched once.
"""
import hashlib
import json
import os
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request
from pathlib import Path

REGISTRY = "https://registry-1.docker.io"
CACHE = Path.home() / "imgcache" / "blobs"
ACCEPT = ", ".join([
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
    "application/vnd.oci.image.manifest.v1+json",
])
CHUNK = 1 << 20


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def log(msg: str) -> None:
    print(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {msg}", flush=True)


def token(repo: str) -> str:
    url = ("https://auth.docker.io/token?service=registry.docker.io"
           f"&scope=repository:{repo}:pull")
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.load(r)["token"]


def get(url: str, headers: dict, timeout: int = 120):
    """GET without following redirects; returns (response, final_url_if_redirect)."""
    req = urllib.request.Request(url, headers=headers)
    try:
        return OPENER.open(req, timeout=timeout), None
    except urllib.error.HTTPError as e:
        if e.code in (301, 302, 303, 307, 308):
            return None, e.headers["Location"]
        raise


def manifest(repo: str, tag: str, tok: str) -> dict:
    headers = {"Authorization": f"Bearer {tok}", "Accept": ACCEPT}
    r, _ = get(f"{REGISTRY}/v2/{repo}/manifests/{tag}", headers)
    m = json.load(r)
    if "manifests" in m:  # index / list: pick linux/amd64
        pick = next(x for x in m["manifests"]
                    if x.get("platform", {}).get("architecture") == "amd64"
                    and x.get("platform", {}).get("os") == "linux")
        r, _ = get(f"{REGISTRY}/v2/{repo}/manifests/{pick['digest']}", headers)
        m = json.load(r)
    return m


def blob(repo: str, digest: str, size: int, tok_fn) -> Path:
    """Download one blob with Range resume until its sha256 matches."""
    CACHE.mkdir(parents=True, exist_ok=True)
    hexd = digest.split(":", 1)[1]
    final, part = CACHE / hexd, CACHE / f"{hexd}.part"
    if final.exists():
        return final
    attempt = 0
    while True:
        attempt += 1
        have = part.stat().st_size if part.exists() else 0
        if have >= size:
            got = hashlib.sha256(part.read_bytes() if size < (1 << 27) else b"").hexdigest() \
                if size < (1 << 27) else _sha_file(part)
            if got == hexd:
                part.rename(final)
                return final
            log(f"  digest mismatch for {hexd[:12]}; restarting blob")
            part.unlink()
            have = 0
        try:
            headers = {"Authorization": f"Bearer {tok_fn()}"}
            r, loc = get(f"{REGISTRY}/v2/{repo}/blobs/{digest}", headers)
            if loc is not None:  # CDN URL: no registry auth header, Range resume
                req = urllib.request.Request(loc, headers={"Range": f"bytes={have}-"})
                r = urllib.request.urlopen(req, timeout=120)
            elif have:
                req = urllib.request.Request(f"{REGISTRY}/v2/{repo}/blobs/{digest}",
                                             headers={**headers, "Range": f"bytes={have}-"})
                r = urllib.request.urlopen(req, timeout=120)
            if have and getattr(r, "status", 200) != 206:
                have = 0  # server ignored Range: start over
                part.unlink(missing_ok=True)
            with open(part, "ab") as f:
                while True:
                    buf = r.read(CHUNK)
                    if not buf:
                        break
                    f.write(buf)
        except Exception as exc:  # noqa: BLE001 - flaky link: resume from what we have
            now = part.stat().st_size if part.exists() else 0
            log(f"  {hexd[:12]} attempt {attempt}: {type(exc).__name__}: {str(exc)[:80]} "
                f"({now >> 20}/{size >> 20} MiB)")
            time.sleep(min(60, 2 * attempt))
            if attempt > 400:
                raise
            continue


def _sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(CHUNK * 8)
            if not b:
                return h.hexdigest()
            h.update(b)


MANIFESTS = Path.home() / "imgcache" / "manifests"


def _mpath(ref: str) -> Path:
    return MANIFESTS / (ref.replace("/", "__").replace(":", "@") + ".json")


def fetch(ref: str, load: bool = True) -> None:
    """Download (resumably) and, unless ``load`` is False, docker-load one image."""
    name, tag = ref.rsplit(":", 1)
    repo = name if "/" in name else f"library/{name}"
    state = {"tok": token(repo), "t": time.time()}

    def tok_fn():
        if time.time() - state["t"] > 200:  # tokens last 300 s
            state["tok"], state["t"] = token(repo), time.time()
        return state["tok"]

    m = manifest(repo, tag, tok_fn())
    cfg = m["config"]
    layers = m["layers"]
    total = sum(x["size"] for x in layers)
    log(f"{ref}: {len(layers)} layers, {total >> 20} MiB")
    cfg_path = blob(repo, cfg["digest"], cfg["size"], tok_fn)
    paths = [blob(repo, x["digest"], x["size"], tok_fn) for x in layers]
    MANIFESTS.mkdir(parents=True, exist_ok=True)
    _mpath(ref).write_text(json.dumps({"config": str(cfg_path), "layers": [str(p) for p in paths]}))
    if load:
        load_image(ref)


def load_image(ref: str) -> None:
    """docker-load an image whose blobs were fetched earlier (no network)."""
    if subprocess.run(["docker", "image", "inspect", ref], capture_output=True).returncode == 0:
        log(f"{ref}: already present"); return
    m = json.loads(_mpath(ref).read_text())
    cfg_path, paths = Path(m["config"]), [Path(p) for p in m["layers"]]
    # docker-archive: manifest.json + config + (compressed) layer tars; `docker load` decompresses.
    entry = [{"Config": cfg_path.name + ".json", "RepoTags": [ref],
              "Layers": [p.name + ".tar" for p in paths]}]
    proc = subprocess.Popen(["docker", "load"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT)
    with tarfile.open(fileobj=proc.stdin, mode="w|") as tar:
        data = json.dumps(entry).encode()
        info = tarfile.TarInfo("manifest.json"); info.size = len(data)
        import io
        tar.addfile(info, io.BytesIO(data))
        tar.add(cfg_path, arcname=cfg_path.name + ".json")
        for p in paths:
            tar.add(p, arcname=p.name + ".tar")
    proc.stdin.close()
    out = proc.stdout.read().decode(errors="replace").strip()
    if proc.wait() != 0:
        raise RuntimeError(f"docker load failed: {out[-300:]}")
    log(f"{ref}: loaded ({out[-80:]})")


if __name__ == "__main__":
    mode = "full"
    refs = sys.argv[1:]
    if refs and refs[0] in ("--no-load", "--load-only"):
        mode, refs = refs[0], refs[1:]
    failed = 0
    for ref in refs:
        try:
            if mode == "--load-only":
                if _mpath(ref).exists():
                    load_image(ref)
                else:
                    log(f"skip {ref}: not fetched")
            else:
                fetch(ref, load=(mode == "full"))
        except Exception as exc:  # noqa: BLE001
            failed += 1
            log(f"FAIL {ref}: {type(exc).__name__}: {exc}")
    # --load-only never fails the caller: an image that cannot be loaded leaves its task an
    # infrastructure error in gold retry (still excluded, still reported).
    sys.exit(1 if failed and mode != "--load-only" else 0)
