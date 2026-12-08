"""All TCAV phases on a run directory produced by the real v4 pipeline (local sandbox, fake
actor). The fake agent opens calc.py (the gold file) exactly when the packet names it, so the
expected estimates are known: REAL, L3, L2 goal-directed; TWIN, L1, NONE not."""

import json

import tcav_fixtures
import yaml

from veritas.tcav.cli import main
from veritas.util import read_json

# Fixtures live in tcav_fixtures (not a conftest.py; see its docstring).
tcav_backend = tcav_fixtures.tcav_backend
v4_run = tcav_fixtures.v4_run


def _tcav_config(tmp_path, v4_config, **extra):
    raw = {"tcav_id": "e2e", "root": str(tmp_path / "tcav"),
           "source": {"config": str(v4_config)},
           "select": {"splits": ["train"], "n_checkpoints": 3, "max_items": 6},
           "sampling": {"n_samples": 4}, "analysis": {"n_boot": 200}, **extra}
    path = tmp_path / "tcav.yaml"
    path.write_text(yaml.safe_dump(raw))
    return path


def test_all_phases_produce_a_report_with_known_effects(tmp_path, v4_run, tcav_backend):
    v4_config, _ = v4_run
    config = _tcav_config(tmp_path, v4_config)
    assert main(["all", "--config", str(config)], backend=tcav_backend) == 0
    run = tmp_path / "tcav" / "e2e"

    pre = read_json(run / "preflight.json")
    assert pre["ok"], pre
    assert {c["name"] for c in pre["checks"]} >= {"run_dir", "ledger", "snapshots", "backend"}

    rel = read_json(next((run / "relevance").glob("*.json")))
    assert rel["files"] == ["calc.py"] and rel["functions"]["calc.py"] == ["add"]
    assert rel["coverage_status"] == "ok" and "calc.py" in rel["covered_files"]
    assert "util.py" in rel["repo_files"] and "pkg/helpers.py" in rel["repo_files"]

    unit = read_json(next((run / "units").glob("*.json")))
    assert unit["ladder"]["L3"]["location"] == "calc.py::add"
    assert unit["ladder"]["L1"]["location"].split("::")[0] in {"util.py", "pkg/helpers.py"}
    f5 = next(i for i in unit["items"] if i["family"] == "F5")
    assert f5["stratum"] == "on_target" and f5["twin"] is not None, f5["twin_result"]

    report = read_json(run / "report.json")
    assert report["T1_ladder"]["means"] == {"L3": 1.0, "L2": 1.0, "L1": 0.0}
    assert report["T1_ladder"]["supported"] is True
    assert report["base_rate_NONE"]["mean"] == 0.0
    info = report["effects"]["F5|on_target"]["information"]
    assert info["mean"] == 1.0 and info["n"] >= 1
    assert report["effects"]["F5|on_target"]["presence"]["mean"] == 0.0
    assert (run / "report.md").read_text().startswith("# TCAV Stage 0 report")


def test_rerun_skips_finished_units_and_only_flag_limits_conditions(tmp_path, v4_run,
                                                                    tcav_backend):
    v4_config, _ = v4_run
    config = str(_tcav_config(tmp_path, v4_config))
    for phase in ("relevance", "twins"):
        assert main([phase, "--config", config], backend=tcav_backend) == 0
    assert main(["sample", "--config", config, "--only", "NONE"], backend=tcav_backend) == 0
    run = tmp_path / "tcav" / "e2e"
    written = sorted(p.name for p in (run / "samples").rglob("*.json"))
    assert written and set(written) == {"NONE.json"}
    calls = tcav_backend.calls
    assert main(["sample", "--config", config, "--only", "NONE"], backend=tcav_backend) == 0
    assert tcav_backend.calls == calls  # nothing re-sampled


def test_preflight_fails_cleanly_when_v4_run_dir_is_absent(tmp_path, tcav_backend):
    v4 = tmp_path / "v4.yaml"
    v4.write_text(yaml.safe_dump({"study_id": "nowhere", "root": str(tmp_path / "none")}))
    config = _tcav_config(tmp_path, v4)
    assert main(["preflight", "--config", str(config)], backend=tcav_backend) == 1
    result = json.loads((tmp_path / "tcav" / "e2e" / "preflight.json").read_text())
    assert not result["ok"] and result["checks"][0]["name"] == "run_dir"
