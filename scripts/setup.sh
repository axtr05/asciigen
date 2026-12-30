#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
python_bin="${PYTHON:-python3.12}"
if [ ! -x .venv/bin/python ]; then
    "$python_bin" -c 'import sys; assert sys.version_info >= (3, 11), "Python 3.11+ required"'
    "$python_bin" -m venv .venv
fi
.venv/bin/python scripts/setup.py "$@"
