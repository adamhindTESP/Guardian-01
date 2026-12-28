#!/bin/sh
# Run in a network-disabled Linux/amd64 environment. Never installs into the host Python.
set -eu
umask 077
cd -P "$(dirname "$0")"
[ "$#" = 1 ] || { echo "Supply one fresh absolute venv path outside the kit." >&2; exit 64; }
python3 -IBS verify_tree.py
python3 -IBS - "$1" <<'PY'
import os, platform, sys
from pathlib import Path
p = Path(sys.argv[1])
if not p.is_absolute() or p.resolve().is_relative_to(Path.cwd()) or p.resolve()!=p:
    raise SystemExit('Use an absolute canonical path outside the kit')
if (sys.platform != 'linux' or platform.machine() != 'x86_64' or
        sys.implementation.name != 'cpython' or sys.version_info[:2] not in ((3,11),(3,12))):
    raise SystemExit('This wheelhouse targets CPython 3.11/3.12 on Linux amd64')
p.mkdir(mode=0o700,exist_ok=False)
PY
export PIP_CONFIG_FILE=/dev/null
python3 -IBm venv "$1"
"$1/bin/python3" -IBm pip --isolated install --disable-pip-version-check --no-cache-dir --no-index --no-compile --find-links=./wheels --require-hashes --only-binary=:all: -r requirements.lock
"$1/bin/python3" -IBm pip --isolated check
