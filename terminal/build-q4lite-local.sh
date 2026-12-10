#!/bin/sh
# terminal/build-q4lite-local.sh - the Qwen4-35B-A3B engine: compiled from this checkout and installed
# as the engine setup and `strata launch` use. No engine download.
# This file is part of the fork (a tracked file), so a sync with upstream keeps it: upstream has no
# file at this path, so the merge never touches it. The engine that is built here and the pin that
# points at it go to Strata's own data folder, ~/.local/share/strata/components/, which git also never
# touches. Nothing outside the checkout and Strata's data folder is written.
#
#   sh terminal/build-q4lite-local.sh                # build terminal/engine-q4_lite, install, pin
#   sh terminal/build-q4lite-local.sh --no-build     # install + pin the build that is already there
#   sh terminal/build-q4lite-local.sh --status       # what setup and `strata launch` will use, and the pin
#   VERSION=0.1.99 sh terminal/build-q4lite-local.sh --no-build   # stay ahead of the release feed
#   CUDA_ARCHS=75 JOBS=4 sh terminal/build-q4lite-local.sh       # the arch must name this PC's card
#
# Why this needs no change to setup.py:
#   * A shape's engine is read from
#     ~/.local/share/strata/components/shapes/q4_lite/engine/<package>/engine-component.json -
#     strata_control/shape_engine.py hand_install_note names that place. An unsigned manifest with
#     "local": true passes engine_component.verify_signature unless STRATA_REQUIRE_SIGNED_COMPONENTS
#     is set.
#   * A "local" package is never picked by itself (engine_component.resolve), so it is pinned the way
#     `strata components use` pins it: engine.pinned in the shape's own .updates/state.json
#     (engine_library._use_shape). resolve() returns it at every model start.
#   * shape_engine.ensure() - setup step 4 and `strata launch` - downloads only when the feed's
#     version is NEWER than the newest installed one (update_one: pkg.version <= have -> "current").
#     The engine version compiled from the merged source equals the feed's, so after a sync plus this
#     script setup and launch report the engine as current and fetch nothing.
#   * Upstream cannot do this itself: `strata components add-build` (strata_control/local_engine.py
#     add_build) hardcodes the strata-engine manifest id, so a shape engine needs this manifest.
#
# Two things the checkout still needs to BUILD the q4_lite CUDA engine: engine/cmake/
# strata_gpu_engine.cmake must link strata_kernels_cpu into strata_core (else "undefined reference to
# strata::kernels::cpu::expert_layout()"), and -DCMAKE_CUDA_ARCHITECTURES must name this PC's card,
# else shape_engine.find() refuses the package as built for other cards.
#
# The .strata tiers need the standalone host program `strata-q4-lite` (shape_engine.EXTRA_PROGRAMS);
# the main CMake builds only `strata`, so a .strata build would say "needs a newer engine". The GGUF
# builds (Unsloth UD-*, q2_0 .. q8_0) run on the `strata` program installed here.

set -eu

# The checkout: the folder this script lives in (it sits in terminal/), unless STRATA_REPO or --repo
# names another. STRATA_REPO also reaches the build directory below.
HERE=$(cd -- "$(dirname -- "$0")/.." && pwd)
REPO=${STRATA_REPO:-$HERE}
BUILD_DIR=${BUILD_DIR:-$REPO/terminal/engine-q4_lite}
CUDA_ARCHS=${CUDA_ARCHS:-75}
JOBS=${JOBS:-4}
NVCC=${NVCC:-}
VERSION=${VERSION:-}
BUILD=1
CHOOSE=1
STATUS=0

while [ $# -gt 0 ]; do
    case "$1" in
        --no-build) BUILD=0; shift ;;
        --no-choose) CHOOSE=0; shift ;;
        --status) STATUS=1; BUILD=0; CHOOSE=0; shift ;;
        --arch) CUDA_ARCHS=$2; shift 2 ;;
        --build-dir) BUILD_DIR=$2; shift 2 ;;
        --repo) REPO=$2; shift 2 ;;
        *) echo "usage: $0 [--no-build] [--no-choose] [--status] [--arch 75[,89]] [--build-dir DIR] [--repo DIR]" >&2; exit 2 ;;
    esac
done
[ -f "$REPO/terminal/setup.py" ] || { echo "$REPO is not a Strata checkout (no terminal/setup.py)" >&2; exit 2; }

PY=python3
[ -x "$REPO/terminal/.venv/bin/python" ] && PY="$REPO/terminal/.venv/bin/python"

if [ "$STATUS" = 1 ]; then
    cd "$REPO/terminal"
    exec "$PY" - <<'PY'
from strata_control import engine_component as ec, shape_engine as se
from strata_control.qwen4_family import SHAPE

base = se.root(SHAPE)
print("packages in", ec.engine_dir(base))
for item in ec.scan(base, se.component_id(SHAPE))[0]:
    print(f"  {item.root.name}  version {item.version}  {item.backend} {','.join(item.cuda_archs)}  local={item.local}")
print("pinned:", ec.pinned_folder(base) or "(none)")
try:
    chosen = se.find(SHAPE)
    print(f"setup and `strata launch` will use: {chosen.version}  {chosen.exe}")
except ec.EngineMissing as exc:
    print(f"nothing usable: {exc}")
    print("fix: sh terminal/build-q4lite-local.sh --no-build   (installs the build and pins it)")
PY
fi

if [ "$BUILD" = 1 ]; then
    [ -z "$NVCC" ] && [ -x /opt/cuda/bin/nvcc ] && NVCC=/opt/cuda/bin/nvcc
    if [ -n "$NVCC" ]; then CMAKE_CUDA_COMPILER="-DCMAKE_CUDA_COMPILER=$NVCC"; else CMAKE_CUDA_COMPILER=""; fi
    echo "== configuring $BUILD_DIR (geometry q4_lite, CUDA sm_$(echo "$CUDA_ARCHS" | tr ',' ' '))"
    # shellcheck disable=SC2086
    cmake -S "$REPO/engine" -B "$BUILD_DIR" -G Ninja \
        -DCMAKE_BUILD_TYPE=Release \
        -DSTRATA_GEOMETRY=q4_lite \
        -DSTRATA_ENABLE_CUDA=ON -DSTRATA_ENABLE_HIP=OFF \
        -DSTRATA_BUILD_TESTS=OFF \
        -DCMAKE_CUDA_ARCHITECTURES="$CUDA_ARCHS" \
        -DCMAKE_CUDA_FLAGS="-Xcompiler -march=x86-64-v2" \
        $CMAKE_CUDA_COMPILER
    echo "== building strata ($JOBS jobs)"
    cmake --build "$BUILD_DIR" --target strata -j "$JOBS"
fi

cd "$REPO/terminal"
CUDA_ARCHS="$CUDA_ARCHS" VERSION="$VERSION" CHOOSE="$CHOOSE" "$PY" - "$BUILD_DIR" <<'PY'
"""Install the build folder as <components>/shapes/q4_lite/engine/<version>-<platform>-cuda-local and pin it."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from strata_control import engine_component as ec, engine_library as lib, shape_engine as se, updater
from strata_control.qwen4_family import SHAPE
from strata_control.targets import host_platform

folder = Path(sys.argv[1]).resolve()
exe_name = se.exe_name(SHAPE)                       # q4_lite runs the Strata engine program itself
exe = folder / exe_name
if not exe.is_file():
    sys.exit(f"{exe} is not built: run this without --no-build")

reported = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=120).stdout
found = re.search(r"\d+\.\d+\.\d+[0-9A-Za-z.+-]*", reported or "")
if not found:
    sys.exit(f"{exe} --version did not name a version: {reported.strip()!r}")
version = os.environ.get("VERSION", "").strip() or found.group(0).rstrip(".")

backend = "cuda"
archs = [f"sm_{a.strip()}" for a in os.environ.get("CUDA_ARCHS", "75").split(",") if a.strip()]
record_path = folder / "BUILD.json"
record = {}
if record_path.is_file():
    record = json.loads(record_path.read_text(encoding="utf-8"))
    backend = str(record.get("backend") or backend)
    named = [a for a in re.split(r"[,; ]+", str(record.get("archs") or "")) if a]
    if named:
        archs = [a if a.startswith("sm_") else f"sm_{a}" for a in named]

_LIB = re.compile(r"\.so(\.\d+)*$")
files = [exe] + sorted(p for p in folder.iterdir()
                       if p.is_file() and p != exe and (_LIB.search(p.name) or p.name in {"BUILD.json", "SYSTEM-LIBS.txt"}))

manifest = {"schema_version": 2, "id": se.component_id(SHAPE), "name": se.component_id(SHAPE),
            "version": version, "platform": host_platform(), "backend": backend, "archs": archs,
            "min_driver": {}, "min_runtime": None, "build_id": f"local:{version}+{record.get('source', 'cmake')}",
            "entrypoint": exe_name, "shape": SHAPE,
            "files": [{"path": p.name, "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                       "bytes": p.stat().st_size} for p in files],
            "signature": None, "local": True,
            "notes": "built on this computer from a Strata checkout (terminal/build-q4lite-local.sh); not signed by Strata"}

place = ec.engine_dir(se.root(SHAPE))
name = f"{version}-{manifest['platform']}-{backend}-local"
final = place / name
place.mkdir(parents=True, exist_ok=True)
staging = Path(tempfile.mkdtemp(prefix=".add-", dir=place))
try:
    for src in files:
        dst = staging / src.name
        shutil.copy2(src, dst)
        if dst.name == exe_name:
            dst.chmod(0o755)
    (staging / ec.MANIFEST).write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    component = ec.read_manifest(staging, se.component_id(SHAPE))   # the reader setup and launch use
    ec.verify(component, full=True)                                 # every file hashed before it is kept
    if final.exists():
        shutil.rmtree(final)
        print(f"replaced the local engine package {final}")
    os.replace(staging, final)
finally:
    if staging.exists():
        shutil.rmtree(staging, ignore_errors=True)

if os.environ.get("CHOOSE") == "1":
    hardware = updater.detect_hardware()
    ctx = updater.Context(components=ec.components_dir(), source="none", trusted={}, hardware=hardware,
                          emit=lambda event: None, serving=updater.serving_now)
    try:
        out = lib.use_engine(ctx, lib.SHAPE_PREFIX + SHAPE, name)
        print(f"pinned as the engine in use: {out['status']} ({out['folder']})")
    except lib.SwitchBusy:
        # lib.use_engine refuses while a model is serving. That is not a problem when the pin already
        # names this package (the usual case: the same version rebuilt), so keep going; the running
        # model keeps the engine it started with. A pin to another package is a real failure: raise.
        if ec.pinned_folder(se.root(SHAPE)) != name:
            raise
        print(f"the pin already names this package: {name} (a model is serving, so nothing was switched)")

chosen = se.find(SHAPE)
print(f"engine for {se.shown(SHAPE)} {chosen.version}: {chosen.exe}")
print(f"package: {final}")
PY
