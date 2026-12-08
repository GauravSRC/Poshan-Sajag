#!/usr/bin/env bash
# Rebuild every offline artifact: synth -> linkage -> features -> model -> evaluation -> evidence.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/backend"
if [ -x .venv/bin/python ]; then VPY=.venv/bin/python; else VPY=.venv/Scripts/python.exe; fi
"$VPY" -m pip install -q -r requirements-pipeline.txt
"$VPY" -m poshan.pipeline.build_all "$@"
