"""python -m veritas.tcav <phase> --config configs/tcav/<file>.yaml"""

from __future__ import annotations

import argparse
import json
import sys

from ..backend import Backend
from .analysis import build_report
from .config import CONDITIONS, load_tcav_config
from .evaluate import run_evaluate
from .kstep import run_kstep
from .pipeline import run_relevance, run_sample, run_twins
from .preflight import preflight
from .store import Source, Store, make_agent_backend, token_counter

PHASES = ("format-gate", "preflight", "relevance", "twins", "sample", "kstep", "report", "train-selector",
          "evaluate", "all")


def main(argv: list[str] | None = None, backend: Backend | None = None,
         image_exists=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m veritas.tcav")
    parser.add_argument("phase", choices=PHASES)
    parser.add_argument("--config", required=True)
    parser.add_argument("--workers", type=int, default=1,
                        help="parallel units (sampling: concurrent requests to the server)")
    parser.add_argument("--only", nargs="+", choices=CONDITIONS,
                        help="sample only these conditions (e.g. NONE for the Stage 0a base rate)")
    args = parser.parse_args(argv)

    cfg = load_tcav_config(args.config)
    source = Source(cfg)
    store = Store(cfg)
    needs_model = args.phase in ("format-gate", "preflight", "twins", "sample", "kstep", "train-selector",
                                 "evaluate", "all")
    agent = backend if backend is not None else (make_agent_backend(cfg, source)
                                                 if needs_model else None)
    count = token_counter(cfg, agent) if agent is not None else None
    results: dict = {}
    phases = (["preflight", "relevance", "twins", "sample", "report"] if args.phase == "all"
              else [args.phase])
    for phase in phases:
        if phase == "format-gate":
            from .formatgate import run_format_gate

            results[phase] = run_format_gate(cfg, source, store, agent, count, args.workers)
        elif phase == "preflight":
            results[phase] = preflight(cfg, source, store, agent, count, image_exists)
            if not results[phase]["ok"]:
                print(json.dumps(results, indent=2))
                return 1
        elif phase == "relevance":
            results[phase] = run_relevance(cfg, source, store, args.workers)
        elif phase == "twins":
            results[phase] = run_twins(cfg, source, store, agent, count, args.workers)
        elif phase == "sample":
            results[phase] = run_sample(cfg, source, store, agent, count, args.workers,
                                        set(args.only) if args.only else None)
        elif phase == "kstep":
            results[phase] = run_kstep(cfg, source, store, agent, count, args.workers)
        elif phase == "train-selector":
            from .selector import train_selector

            report = train_selector(cfg, source, store, count)
            results[phase] = {"n_units": report["n_units"],
                              "acceptance_passed": report["acceptance"]["passed"],
                              "report": str(store.dir / "selector" / "report.json")}
        elif phase == "evaluate":
            results[phase] = run_evaluate(cfg, source, store, agent, count, args.workers)
        elif phase == "report":
            report = build_report(cfg, source, store)
            results[phase] = {"T1_supported": report["T1_ladder"]["supported"],
                              "report": str(store.dir / "report.md")}
    print(json.dumps(results, indent=2, default=str))
    failed = sum(r.get("failed", 0) for r in results.values() if isinstance(r, dict))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
