#!/bin/sh
# check-fork.sh - the checks this fork needs after a sync, in the order that catches breakage early.
#
# `python tools/check` (the whole thing) takes an hour and a half on this PC: it runs 6,662 test cases,
# most of them fixture set-up, and it compiles the CUDA, HIP and CPU engines. Most of it is worth running
# before a merge, and almost none of it is what this PC needs to know after taking an upstream release:
# does the Terminal still plan and start a server here, does the engine stay built here (not fetched),
# does the Control plane still work, does the server still answer.
#
# This runs those parts: the Terminal's plan/feed/pin paths, the Control plane and the server suite; no engine
# compiles. This fork has no screens (LOCAL.md), so there is nothing here to skip: what is left is what this PC uses.
# It is not a replacement for `python tools/check`: a hardware table or an engine build can still be broken
# here. Run the whole check before you merge, and this one to know that the PC you use is fine.
#
#   sh terminal/tools/check-fork.sh            the checks
#   sh terminal/tools/check-fork.sh -k engine  pass -k/-m filters straight to pytest
# `pytest-timeout` is not installed here, so nothing passes --timeout: a hung case hangs this too.
set -e
cd "$(dirname "$0")/.."                                    # now in terminal/
HERE=$(pwd)
FILTERS="$*"
PY=${PYTHON:-python}
# Run the suites in parallel: the serve tests bind ephemeral ports (serve(svc, port=0)) and conftest gives
# every xdist worker its own temp XDG folder, so workers do not collide. JOBS=1 runs them one at a time.
JOBS=${JOBS:-$(( $(nproc 2>/dev/null || echo 4) / 2 ))}
JOBS=$(( JOBS > 16 ? 16 : (JOBS <  1 ? 1 : JOBS) ))
fails=0
start=$(date +%s)

say() { printf '\n== %s\n' "$1"; }
run() { label=$1; shift; say "$label"; if "$@"; then echo "ok"; else echo "FAILED: $label"; fails=$((fails + 1)); fi; }

# 1. The fork's own rules: build-and-pin, no engine from the feed, and nothing screens-coupled left by a sync.
run "this fork's own tests" \
    "$PY" -m pytest -q -p no:cacheprovider tests/terminal/test_q4_programs.py \
        tests/terminal/test_fork_no_ui_tests.py

# 2. What setup and `strata launch` decide: shapes, families, fit, feeds, pins, the guard.
PLAN=$(ls tests/terminal/test_launch*.py tests/terminal/test_install*.py tests/terminal/test_feed*.py \
          tests/terminal/test_engine*.py 2>/dev/null)
run "setup, plan, shapes, feed, engine component" \
    "$PY" -m pytest -q -p no:cacheprovider -n "$JOBS" $PLAN \
        tests/terminal/test_shape_engine.py tests/terminal/test_make_guard.py \
        tests/terminal/test_component_start.py tests/terminal/test_doctor_signed_engine.py \
        tests/terminal/test_q4_programs.py $FILTERS

# 3. The Control plane and the running server: what an agent talks to.
CONTROL=$(ls tests/terminal/test_control*.py tests/terminal/test_procs.py 2>/dev/null)
run "Control plane, lifecycle, processes" \
    "$PY" -m pytest -q -p no:cacheprovider -n "$JOBS" $CONTROL tests/terminal/test_runtime.py \
        tests/terminal/test_lifecycle_matrix.py tests/terminal/test_bench_stop.py $FILTERS

# 4. The server and its API pages (its own step of the whole check).
run "serve: the server and its API" \
    "$PY" ../tools/check --only py-serve --jobs "$JOBS"

printf '\n== %s\n' "$(date +%s | awk -v s="$start" '{printf "%d s", $1 - s}')"
if [ "$fails" -eq 0 ]; then echo "check-fork: all steps passed"; else echo "check-fork: $fails step(s) failed"; fi
exit "$fails"
