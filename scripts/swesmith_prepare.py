"""Build a VERITAS task file from SWE-smith (second dataset), screened against SWE-Lego.

Selection (deterministic): repositories whose name never occurs in SWE-Lego-Synthetic-Data
(data/swesmith/swelego_synthetic_ids.json, see swesmith_inventory.py); Python instances whose
FAIL_TO_PASS ids are pytest node ids; non-empty problem statement; the bug touches 1-3 source files;
at most PER_REPO instances per repository, in salted-hash order.

Per instance, inside the repository's image (one container per repository, no network):
  start state  = branch origin/<instance_id>  (SWE-smith: "Bug Patch" + "Remove F2P Tests")
  gold_patch   = git diff <branch>~1 <branch>~2   (reverts the bug; source files only)
  test_patch   = git diff <branch> <branch>~1     (restores the removed FAIL_TO_PASS tests)
  setup        = git checkout -q -f <commit> && git clean -fdq
Writes data/swesmith/tasks.jsonl (rows readable by veritas.tasks.task_from_row) and
data/swesmith/selection.json (what was chosen and why).

Run: python scripts/swesmith_prepare.py --repos click jinja ... [--per-repo 10] [--select-only]
"""

import argparse
import hashlib
import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path

import pyarrow.parquet as pq

DATA = Path("data/swesmith")
SALT = "veritas-swesmith-v1"
TEST_PATH = re.compile(r"(^|/)(tests?|testing)(/|$)|(^|/)test_[^/]*\.py$|_test\.py$|conftest\.py$")
DIFF_FILE = re.compile(r"^diff --git a/(\S+) b/(\S+)$", re.M)


def rank(key: str) -> str:
    return hashlib.sha256(f"{SALT}|{key}".encode()).hexdigest()


def load_rows():
    pf = pq.ParquetFile(DATA / "instances.parquet")
    for batch in pf.iter_batches(batch_size=4000):
        yield from batch.to_pylist()


def select(repos: list[str], per_repo: int) -> dict[str, list[dict]]:
    lego = {i.split(".")[0] for i in json.loads((DATA / "swelego_synthetic_ids.json").read_text())}
    chosen: dict[str, list[dict]] = defaultdict(list)
    reasons = defaultdict(int)
    for row in load_rows():
        name = row["instance_id"].split(".")[0]
        if not any(name.endswith("__" + r) for r in repos):
            continue
        if name in lego:
            reasons["repo_in_swelego"] += 1
            continue
        if not (row.get("problem_statement") or "").strip():
            reasons["no_problem_statement"] += 1
            continue
        f2p = list(row.get("FAIL_TO_PASS") or [])
        if not f2p or not all(".py" in t for t in f2p):
            reasons["not_pytest_ids"] += 1
            continue
        files = [b for _, b in DIFF_FILE.findall(row["patch"])]
        src = [f for f in files if not TEST_PATH.search(f)]
        if not 1 <= len(src) <= 3 or len(src) != len(files):
            reasons["patch_shape"] += 1
            continue
        chosen[name].append(row)
    out = {}
    for name, rows in chosen.items():
        rows.sort(key=lambda r: rank(r["instance_id"]))
        out[name] = rows[:per_repo]
    return out, dict(reasons)


def git_in(image: str, script: str) -> str:
    cmd = ["docker", "run", "--rm", "--network", "none", "-i", image, "bash", "-s"]
    res = subprocess.run(cmd, input=script, capture_output=True, text=True, timeout=1800)
    if res.returncode != 0:
        raise RuntimeError(f"{image}: rc={res.returncode}: {res.stderr[-500:]}")
    return res.stdout


def materialise(image: str, rows: list[dict]) -> list[dict]:
    sep = "@@VERITAS-SEP@@"
    parts = ["set -e", "cd /testbed", "git config --global --add safe.directory /testbed"]
    for r in rows:
        ref = f"origin/{r['instance_id']}"
        parts += [f"echo '{sep} {r['instance_id']} commit'", f"git rev-parse {ref}",
                  f"echo '{sep} {r['instance_id']} subjects'", f"git log --format=%s -3 {ref}",
                  f"echo '{sep} {r['instance_id']} gold'", f"git diff {ref}~1 {ref}~2",
                  f"echo '{sep} {r['instance_id']} tests'", f"git diff {ref} {ref}~1"]
    out = git_in(image, "\n".join(parts) + "\n")
    blocks: dict[tuple[str, str], str] = {}
    for chunk in out.split(sep + " ")[1:]:
        header, _, body = chunk.partition("\n")
        iid, kind = header.rsplit(" ", 1)
        blocks[(iid, kind)] = body
    tasks = []
    for r in rows:
        iid = r["instance_id"]
        subjects = blocks[(iid, "subjects")].strip().splitlines()
        if subjects[:2] != ["Remove F2P Tests", "Bug Patch"]:
            print(f"skip {iid}: unexpected branch layout {subjects}")
            continue
        commit = blocks[(iid, "commit")].strip()
        gold, tests = blocks[(iid, "gold")], blocks[(iid, "tests")]
        gold_files = [b for _, b in DIFF_FILE.findall(gold)]
        if not gold_files or any(TEST_PATH.search(f) for f in gold_files):
            print(f"skip {iid}: gold touches tests or is empty")
            continue
        tasks.append({
            "instance_id": iid, "repo": iid.split(".")[0].replace("__", "/"),
            "base_commit": commit, "problem_statement": r["problem_statement"],
            "patch": gold, "test_patch": tests,
            "FAIL_TO_PASS": list(r["FAIL_TO_PASS"]), "PASS_TO_PASS": list(r["PASS_TO_PASS"]),
            "image_name": image, "created_at": "",
            "setup": f"git checkout -q -f {commit} && git clean -fdq",
            "source": "swe_smith",
        })
    return tasks


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repos", nargs="+", required=True, help="repo names, e.g. click jinja")
    ap.add_argument("--per-repo", type=int, default=10)
    ap.add_argument("--select-only", action="store_true")
    args = ap.parse_args()
    chosen, reasons = select(args.repos, args.per_repo)
    images = {name: rows[0]["image_name"] for name, rows in chosen.items()}
    summary = {"salt": SALT, "per_repo": args.per_repo, "excluded": reasons,
               "repos": {n: {"image": images[n], "instances": [r["instance_id"] for r in rows]}
                         for n, rows in chosen.items()}}
    (DATA / "selection.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps({n: len(v["instances"]) for n, v in summary["repos"].items()}, indent=2))
    print("excluded:", reasons)
    if args.select_only:
        print("images:", " ".join(sorted(set(images.values()))))
        return 0
    tasks = []
    for name, rows in sorted(chosen.items()):
        got = materialise(images[name], rows)
        print(f"{name}: {len(got)}/{len(rows)} materialised")
        tasks += got
    with open(DATA / "tasks.jsonl", "w", newline="\n") as fh:
        for t in tasks:
            fh.write(json.dumps(t) + "\n")
    print(f"{len(tasks)} tasks -> {DATA / 'tasks.jsonl'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
