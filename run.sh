#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

# Dev mode after setup: in terminal 1 activate .venv, then run
# python -m uvicorn app.main:app --app-dir backend --reload
# In terminal 2 run: cd frontend && npm run dev
if [[ ! -d .venv ]]; then
  if command -v python3 >/dev/null && python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
    python3 -m venv .venv
  else
    python -m venv .venv
  fi
fi

# Windows and Unix virtual environments place their executables in different folders.
python_bin=.venv/bin/python
if [[ -f .venv/Scripts/python.exe ]]; then
  python_bin=.venv/Scripts/python.exe
fi
if [[ ! -f .venv/.redpen-deps || backend/requirements.txt -nt .venv/.redpen-deps ]]; then
  "$python_bin" -m pip install --disable-pip-version-check -r backend/requirements.txt
  touch .venv/.redpen-deps
fi

(
  cd frontend
  if [[ ! -f node_modules/.redpen-deps || package.json -nt node_modules/.redpen-deps || package-lock.json -nt node_modules/.redpen-deps ]]; then
    if [[ -f package-lock.json ]]; then
      npm ci --no-audit --no-fund
    else
      npm install --no-audit --no-fund
    fi
    touch node_modules/.redpen-deps
  fi
  if [[ ! -f dist/index.html ]] || [[ -n "$(find src index.html vite.config.mjs tsconfig.json package.json package-lock.json node_modules/.redpen-deps -newer dist/index.html -print -quit)" ]]; then
    npm run build
  fi
)

exec "$python_bin" -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
