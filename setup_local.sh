#!/bin/sh
# Run source setup without acquiring anything from the network.
# setup.sh is intentionally unchanged. This wrapper uses an existing Python
# environment and Control's component resolver so installed/pinned engines are
# used instead of terminal/engine or a prebuilt download.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
if [ -f "$ROOT/terminal/setup.py" ]; then
    TERMINAL=$ROOT/terminal
elif [ -f "$ROOT/setup.py" ]; then
    TERMINAL=$ROOT
else
    echo "setup_local.sh: cannot find setup.py in this checkout" >&2
    exit 5
fi

# These modes can pull source, compile, or fetch before setup.py's acquisition
# guard gets a chance to refuse them. They are not part of local-only setup.
for arg in "$@"; do
    case $arg in
        --update|--build|--update-tier|--refresh-draft-layer|--prepare-pack|--move-to-main)
            echo "setup_local.sh: $arg is not allowed in local-only mode" >&2
            exit 2
            ;;
        --update-tier=*|--refresh-draft-layer=*|--prepare-pack=*|--move-to-main=*)
            echo "setup_local.sh: $arg is not allowed in local-only mode" >&2
            exit 2
            ;;
    esac
done

# Never create a venv, install Python, or install packages here. An existing
# interpreter is required; STRATA_PYTHON overrides the default selection.
if [ -n "${STRATA_PYTHON:-}" ]; then
    PYTHON=$STRATA_PYTHON
elif [ -x "$TERMINAL/python/bin/python3" ]; then
    PYTHON=$TERMINAL/python/bin/python3
elif [ -x "$TERMINAL/.venv/bin/python" ]; then
    PYTHON=$TERMINAL/.venv/bin/python
else
    echo "setup_local.sh: no existing Python environment; create terminal/.venv or set STRATA_PYTHON" >&2
    exit 5
fi
if [ ! -x "$PYTHON" ]; then
    echo "setup_local.sh: Python is not executable: $PYTHON" >&2
    exit 5
fi
if ! "$PYTHON" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
    echo "setup_local.sh: Python 3.10 or newer is required: $PYTHON" >&2
    exit 5
fi

# Control mode writes component references and resolves engines from the
# component store. NO_ACQUIRE refuses feed, pip, model, and build acquisition;
# shape_engine.ensure then falls back to an installed pinned shape engine.
# LOCAL_PREP is consumed by setup.py so only bundled local preparation tools
# can run, and it is not inherited by their children.
STRATA_CONTROL_INSTALL=1
STRATA_INSTALL_DIR=${STRATA_INSTALL_DIR:-$TERMINAL}
STRATA_NO_ACQUIRE=1
STRATA_LOCAL_PREP=1
STRATA_NO_AUTO_UPDATE=1
STRATA_OFFLINE=1
HF_HUB_OFFLINE=1
TRANSFORMERS_OFFLINE=1
PIP_NO_INDEX=1
PIP_DISABLE_PIP_VERSION_CHECK=1
FETCHCONTENT_FULLY_DISCONNECTED=ON
GIT_TERMINAL_PROMPT=0
PYTHONNOUSERSITE=1
STRATA_CMAKE_EXTRA="${STRATA_CMAKE_EXTRA:+$STRATA_CMAKE_EXTRA }-DFETCHCONTENT_FULLY_DISCONNECTED=ON"
export STRATA_CONTROL_INSTALL STRATA_INSTALL_DIR STRATA_NO_ACQUIRE STRATA_LOCAL_PREP STRATA_NO_AUTO_UPDATE
export STRATA_OFFLINE HF_HUB_OFFLINE TRANSFORMERS_OFFLINE PIP_NO_INDEX
export PIP_DISABLE_PIP_VERSION_CHECK FETCHCONTENT_FULLY_DISCONNECTED GIT_TERMINAL_PROMPT
export PYTHONNOUSERSITE PYTHON STRATA_CMAKE_EXTRA
# Do not let an inherited opt-in turn a missing engine into a download run.
unset STRATA_ALLOW_NO_ENGINE

cd "$TERMINAL"
exec "$PYTHON" setup.py "$@"
