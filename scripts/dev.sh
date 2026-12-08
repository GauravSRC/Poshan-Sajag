#!/usr/bin/env bash
# One-command local run: venv + deps (if missing) -> API (seeds itself) + Vite dev server.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

find_python() {
  if command -v py >/dev/null 2>&1 && py -3.12 --version >/dev/null 2>&1; then echo "py -3.12"; return; fi
  if command -v python3.12 >/dev/null 2>&1; then echo "python3.12"; return; fi
  if command -v conda >/dev/null 2>&1; then
    local p; p="$(conda run -n poshan312 python -c 'import sys;print(sys.executable)' 2>/dev/null || true)"
    if [ -n "$p" ]; then echo "$p"; return; fi
  fi
  if command -v python3 >/dev/null 2>&1 && python3 -c 'import sys; sys.exit(0 if sys.version_info[:2]==(3,12) else 1)'; then echo "python3"; return; fi
  echo ""
}

if [ -x backend/.venv/bin/python ]; then VPY=backend/.venv/bin/python
elif [ -x backend/.venv/Scripts/python.exe ]; then VPY=backend/.venv/Scripts/python.exe
else
  PY="$(find_python)"
  if [ -z "$PY" ]; then echo "Python 3.12 not found. Install it (or: conda create -y -n poshan312 python=3.12)"; exit 1; fi
  echo "Creating backend/.venv with $PY"
  $PY -m venv backend/.venv
  if [ -x backend/.venv/bin/python ]; then VPY=backend/.venv/bin/python; else VPY=backend/.venv/Scripts/python.exe; fi
fi

STAMP=backend/.venv/.req-stamp
if [ ! -f "$STAMP" ] || [ backend/requirements.txt -nt "$STAMP" ]; then
  "$VPY" -m pip install -q --upgrade pip
  "$VPY" -m pip install -q -r backend/requirements.txt
  touch "$STAMP"
fi

command -v node >/dev/null 2>&1 || { echo "Node 20+ is required (https://nodejs.org)"; exit 1; }
[ -d frontend/node_modules ] || (cd frontend && npm install --no-audit --no-fund)

(cd backend && "../$VPY" -m uvicorn poshan.api.main:app --host 127.0.0.1 --port 8000) &
API_PID=$!
trap 'kill $API_PID 2>/dev/null || true' EXIT

echo ""
echo "  API      http://127.0.0.1:8000   (OpenAPI: /docs)"
echo "  Web app  http://localhost:5173"
echo "  Demo login: pick a role, PIN 1234 (synthetic data only)"
echo ""
cd frontend && npm run dev
