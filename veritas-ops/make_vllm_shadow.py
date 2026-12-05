"""Build the model directory vLLM reads (a "shadow" of a downloaded Hugging Face snapshot).

Every file is a symlink to the sha256-verified download except ``config.json``, which is
rewritten:
* ``max_position_embeddings`` stored as a float (SWE-Lego ships ``163840.0``) becomes an int,
  which vLLM 0.32 requires;
* with ``--rope-from CONFIG``, ``rope_scaling`` and ``max_position_embeddings`` are copied from
  another model's config (actor 3 = Qwen3-8B gets actor 1's YaRN scaling, so actors 1 and 3 differ
  only in the SWE fine-tuning weights).

Written on 2026-12-05 to document how the v4 shadows (made by hand on 2026-11-28) were built;
``--check`` compares the result with an existing shadow's config. Usage::

    python make_vllm_shadow.py ~/models/SWE-Lego-Qwen3-8B ~/models/SWE-Lego-Qwen3-8B-vllm
    python make_vllm_shadow.py ~/models/Qwen3-8B ~/models/Qwen3-8B-vllm \\
        --rope-from ~/models/SWE-Lego-Qwen3-8B/config.json
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path


def shadow_config(src: dict, rope_from: dict | None = None) -> dict:
    cfg = dict(src)
    if rope_from is not None:
        cfg["rope_scaling"] = rope_from.get("rope_scaling")
        cfg["max_position_embeddings"] = rope_from["max_position_embeddings"]
    if isinstance(cfg.get("max_position_embeddings"), float):
        cfg["max_position_embeddings"] = int(cfg["max_position_embeddings"])
    return cfg


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source")
    ap.add_argument("target")
    ap.add_argument("--rope-from", help="config.json whose rope scaling to copy")
    ap.add_argument("--check", action="store_true",
                    help="only compare with TARGET/config.json; write nothing")
    args = ap.parse_args()
    src, dst = Path(args.source).expanduser(), Path(args.target).expanduser()
    rope = json.loads(Path(args.rope_from).expanduser().read_text()) if args.rope_from else None
    cfg = shadow_config(json.loads((src / "config.json").read_text()), rope)
    if args.check:
        same = json.loads((dst / "config.json").read_text()) == cfg
        print("identical" if same else "DIFFERENT")
        return 0 if same else 1
    dst.mkdir(parents=True, exist_ok=True)
    for f in sorted(src.iterdir()):
        if f.is_file() and f.name != "config.json" and not (dst / f.name).exists():
            os.symlink(os.path.relpath(f, dst), dst / f.name)
    (dst / "config.json").write_text(json.dumps(cfg, indent=2) + "\n")
    print(f"wrote {dst}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
