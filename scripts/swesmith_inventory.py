"""Inventory SWE-smith and its overlap with SWE-Lego's training data (contamination screen).

Reads only the needed parquet columns over HTTP (no trajectories are downloaded) and writes
data/swesmith/{instances.parquet, swelego_synthetic_ids.json, overlap.json}.
Run: python scripts/swesmith_inventory.py
"""

import json
from collections import Counter
from pathlib import Path

import pyarrow.parquet as pq
from huggingface_hub import HfApi, HfFileSystem

OUT = Path("data/swesmith")
OUT.mkdir(parents=True, exist_ok=True)
fs = HfFileSystem()
api = HfApi()


def parquet_files(repo: str) -> list[str]:
    files = [f for f in api.list_repo_files(repo, repo_type="dataset") if f.endswith(".parquet")]
    return [f"datasets/{repo}/{f}" for f in files]


def read(repo: str, columns: list[str]):
    tables = []
    for path in parquet_files(repo):
        with fs.open(path, "rb") as fh:
            pf = pq.ParquetFile(fh)
            cols = [c for c in columns if c in pf.schema_arrow.names]
            tables.append(pf.read(columns=cols))
            print(path, pf.metadata.num_rows, "rows; columns", pf.schema_arrow.names)
    return tables


smith = read("SWE-bench/SWE-smith", ["instance_id", "repo", "image_name", "patch",
                                      "FAIL_TO_PASS", "PASS_TO_PASS", "problem_statement"])
import pyarrow as pa  # noqa: E402

smith_t = pa.concat_tables(smith)
pq.write_table(smith_t, OUT / "instances.parquet")
rows = smith_t.to_pylist()
print("SWE-smith instances:", len(rows))

lego = read("Lego-X/SWE-Lego-Synthetic-Data", ["instance_id", "image_name", "repo"])
lego_rows = [r for t in lego for r in t.to_pylist()]
lego_ids = sorted({r["instance_id"] for r in lego_rows if r.get("instance_id")})
(OUT / "swelego_synthetic_ids.json").write_text(json.dumps(lego_ids))


def repo_key(instance_id: str) -> str:  # "<owner>__<repo>.<commit8>" prefix of the id
    return instance_id.split(".")[0] + "." + instance_id.split(".")[1]


lego_repos = Counter(repo_key(i) for i in lego_ids if i.count(".") >= 2)
smith_repos = Counter(repo_key(r["instance_id"]) for r in rows)
overlap_ids = set(lego_ids) & {r["instance_id"] for r in rows}
with_ps = [r for r in rows if (r.get("problem_statement") or "").strip()]
clean = [r for r in with_ps if r["instance_id"] not in overlap_ids]
clean_repo_free = [r for r in clean if repo_key(r["instance_id"]) not in lego_repos]
report = {
    "smith_instances": len(rows), "smith_repos": len(smith_repos),
    "smith_with_problem_statement": len(with_ps),
    "lego_synthetic_instances": len(lego_ids), "lego_repos": len(lego_repos),
    "instance_overlap": len(overlap_ids),
    "repo_overlap": len(set(lego_repos) & set(smith_repos)),
    "eligible_not_in_lego": len(clean),
    "eligible_repo_unseen_by_lego": len(clean_repo_free),
    "repos_unseen_by_lego": sorted(Counter(repo_key(r["instance_id"])
                                           for r in clean_repo_free).items(),
                                   key=lambda kv: -kv[1]),
    "lego_repo_sample": lego_repos.most_common(15),
}
(OUT / "overlap.json").write_text(json.dumps(report, indent=2))
print(json.dumps({k: v for k, v in report.items() if k != "repos_unseen_by_lego"}, indent=2))
print("repos unseen by SWE-Lego (instances with problem statements):",
      report["repos_unseen_by_lego"][:40])
