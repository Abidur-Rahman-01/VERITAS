"""Build the N2 ladder cards for every checkpoint of a source run without scoring them (fills the
scorer's repo_files cache and reports how each card was built). Usage:
    python scripts/ladder_dryrun.py SCORER_CONFIG SOURCE_RUN OUT_JSON
"""
import json
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from veritas.config import load_config
from veritas.study import Study
from veritas.util import read_json
from veritas.variants import VariantScorer

scorer = Study(load_config(sys.argv[1]))
vs = VariantScorer(scorer, sys.argv[2], "ladder")
keys = vs.src.checkpoint_keys()
# one container per task for the file list, then the cards
tasks = sorted({k.rsplit("__", 2)[0] for k in keys})
with ThreadPoolExecutor(4) as pool:
    list(pool.map(vs.repo_files, tasks))
out, rules, symbols, errors = {}, Counter(), Counter(), []
for key in keys:
    export = read_json(vs.source / "checkpoints" / f"{key}.json")
    if not export["items"]:
        continue
    try:
        built = vs.ladder_cards(export)
    except Exception as exc:  # noqa: BLE001
        errors.append((key, repr(exc)))
        continue
    out[key] = {k: built[k] for k in ("gold", "wrong_file", "wrong_file_rule", "l0_donor")}
    out[key]["locations"] = {k: c["location"] for k, c in built["cards"].items()}
    rules[built["wrong_file_rule"]] += 1
    symbols["symbol" if built["gold"]["symbol"] else "no symbol"] += 1
summary = {"checkpoints": len(out), "errors": errors, "wrong_file_rule": rules,
           "gold_symbol": symbols, "l0_missing": sum(v["l0_donor"] is None for v in out.values())}
json.dump({"summary": summary, "cards": out}, open(sys.argv[3], "w"), indent=1)
print(json.dumps(summary, indent=1))
