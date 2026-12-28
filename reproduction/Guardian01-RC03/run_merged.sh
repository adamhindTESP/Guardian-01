#!/bin/sh
# RC03. No independent stage may mask a predecessor. Only batch, benchmark or all produce COMPLETE.json.
set -eu
umask 077
cd -P "$(dirname "$0")"
ROOT=$(pwd -P)
MODE=${1:-all}
[ "$#" -le 1 ] || exit 64
case "$MODE" in all|batch|benchmark|ui-check|ui) ;; *) echo 'Unknown mode' >&2; exit 64;; esac
export OUT=${OUT:-/out}
unset PYTHONHOME PYTHONOPTIMIZE PYTHONINSPECT PYTHONUSERBASE PYTHONSTARTUP PYTHONPYCACHEPREFIX PYTHONWARNINGS PYTHONBREAKPOINT
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 PYTHONSAFEPATH=1 PYTHONHASHSEED=0 DRAWERRR_NO_NETWORK=1
export PYTHONPATH="$ROOT/source:$ROOT/mobility_replay:$ROOT/benchmark/sources/eval-harness-core/src:$ROOT/benchmark/sources/eval-mobility/src:$ROOT/benchmark/registry"
stage() {
    stage_name=$1
    shift
    if "$@"; then
        printf '%s_exit=0\n' "$stage_name"
    else
        rc=$?
        printf '%s_exit=%s\n' "$stage_name" "$rc" >&2
        exit "$rc"
    fi
}
stage manifest python3 -IBS "$ROOT/verify_tree.py"
stage readiness python3 -BP "$ROOT/check_run.py" ready "$MODE" "$OUT"
if [ "$MODE" = ui ]; then
    exec python3 -BP "$ROOT/mobility_replay/handoff_ui.py" --host 127.0.0.1 --port 8080 --out "$OUT" --require-frozen-validator
fi
if [ "$MODE" = ui-check ]; then
    exit 0
fi
if [ "$MODE" != benchmark ]; then
    stage baseline /bin/sh "$ROOT/run_baseline.sh" "$OUT"
    stage replay python3 -BP "$ROOT/mobility_replay/replay.py" --out "$OUT" --require-frozen-validator
    stage parity python3 -BP "$ROOT/parity_crosscheck.py" "$ROOT/source" "$OUT" "$ROOT/mobility_replay"
    stage batch_evidence python3 -BP "$ROOT/check_run.py" batch "$MODE" "$OUT"
fi
if [ "$MODE" != batch ]; then
    stage mapping python3 -BP "$ROOT/benchmark/check_clearance.py" "$OUT/mapping.json"
    for group in full scoped; do
        stage "$group" python3 -BP -m drawerrr_eval run --outcome mobility --adapter "$ROOT/benchmark/adapter.py" --cases "$ROOT/benchmark/cases/$group.jsonl" --out "$OUT/$group.json"
    done
fi
stage final_manifest python3 -IBS "$ROOT/verify_tree.py"
stage final_evidence python3 -BP "$ROOT/check_run.py" finish "$MODE" "$OUT"
