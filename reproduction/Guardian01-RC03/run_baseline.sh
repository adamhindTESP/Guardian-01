#!/bin/sh
# Called with the fresh run directory reserved by run_merged.sh.
set -eu
umask 077
cd -P "$(dirname "$0")"
[ "$#" = 1 ] || exit 64
python3 -IBS verify_tree.py
exec python3 -IB baseline.py "$1"
