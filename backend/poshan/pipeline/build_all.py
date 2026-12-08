"""Offline pipeline: rebuild every committed artifact, deterministically.

    python -m poshan.pipeline.build_all              # all stages
    python -m poshan.pipeline.build_all --from link  # resume from a stage
    python -m poshan.pipeline.build_all --only synth

Stages run in order and write to backend/artifacts/ (plus generated docs). The API never imports
this module or any pipeline-only dependency.
"""

from __future__ import annotations

import argparse
import importlib
import time
from collections.abc import Callable

from poshan.core.logging import configure_logging, get_logger

log = get_logger("poshan.pipeline")

# (name, module, function)
STAGES: list[tuple[str, str, str]] = [
    ("synth", "poshan.synth.generator", "main"),
    ("dq", "poshan.dq.evaluate", "main"),
    ("link", "poshan.linkage.train_splink", "main"),
    ("features", "poshan.risk.dataset", "main"),
    ("train", "poshan.risk.train", "main"),          # includes calibration and cut-offs
    ("evaluate", "poshan.risk.evaluate", "main"),
    ("fairness", "poshan.risk.fairness", "main"),
    ("drift", "poshan.risk.drift", "main"),
    ("backtest", "poshan.impact.backtest", "main"),
    ("card", "poshan.risk.model_card", "main"),
    ("export_js", "poshan.risk.export_js", "main"),
    ("seed", "poshan.pipeline.export_seed", "main"),   # runtime seed bundle for the API
]


def _resolve(module: str, func: str) -> Callable[[], object]:
    fn: Callable[[], object] = getattr(importlib.import_module(module), func)
    return fn


def run(start: str | None = None, only: str | None = None) -> None:
    names = [s[0] for s in STAGES]
    if only and only not in names:
        raise SystemExit(f"unknown stage {only!r}; choose from {names}")
    if start and start not in names:
        raise SystemExit(f"unknown stage {start!r}; choose from {names}")
    active = start is None
    t_all = time.perf_counter()
    for name, module, func in STAGES:
        if start == name:
            active = True
        if not active or (only and name != only):
            continue
        t0 = time.perf_counter()
        print(f"\n=== stage: {name} ===", flush=True)
        _resolve(module, func)()
        print(f"=== {name} done in {time.perf_counter() - t0:.1f}s ===", flush=True)
    print(f"\npipeline finished in {time.perf_counter() - t_all:.1f}s")


def main() -> None:
    configure_logging("WARNING")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--from", dest="start")
    ap.add_argument("--only")
    args = ap.parse_args()
    run(args.start, args.only)


if __name__ == "__main__":
    main()
