#!/bin/sh
# terminal/build-local.sh - the Qwen4-35B-A3B engine: compiled from this checkout and installed
# as the engine setup and `strata launch` use. No engine download.
# This file is part of the fork (a tracked file), so a sync with upstream keeps it: upstream has no
# file at this path, so the merge never touches it. The engine that is built here and the pin that
# points at it go to Strata's own data folder, ~/.local/share/strata/components/, which git also never
# touches. Nothing outside the checkout and Strata's data folder is written.
#
#   sh terminal/build-local.sh                # build terminal/engine-q4_lite, install, pin
#   sh terminal/build-local.sh --all          # EVERY engine of this checkout: the q4_lite shape
#                                                      engine, the main one (terminal/engine-main),
#                                                      strata-glimmer (terminal/engine-glimmer) and
#                                                      strata-nemochonk (terminal/engine-nemochonk)
#   sh terminal/build-local.sh --glimmer      # only the Muse-Glimmer engine (strata-glimmer)
#   sh terminal/build-local.sh --nemochonk    # only the NemoChonk engine (strata-nemochonk)
#   sh terminal/build-local.sh --no-build     # install + pin the build that is already there
#   sh terminal/build-local.sh --status       # what setup and `strata launch` will use, and the pin
#   VERSION=0.1.99 sh terminal/build-local.sh --no-build   # stay ahead of the release feed
#   CUDA_ARCHS=... JOBS=4 sh terminal/build-local.sh   # override auto-detection when needed
#
# --all also builds the default-geometry engine and installs it as a local, unsigned engine package
# (strata_control/local_engine.py add_build, the same path as `strata components add-build`), pinned as
# the "qwen" family engine. That is the engine every model that is not Qwen4-35B-A3B runs on; without it
# that one still comes from the release feed. --all costs a second CUDA compile; Ninja is incremental, so
# an unchanged checkout rebuilds in seconds.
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
MAIN_DIR=${MAIN_DIR:-$REPO/terminal/engine-main}
GLIMMER_DIR=${GLIMMER_DIR:-$REPO/terminal/engine-glimmer}
NEMOCHONK_DIR=${NEMOCHONK_DIR:-$REPO/terminal/engine-nemochonk}
CUDA_ARCHS=${CUDA_ARCHS:-}
JOBS=${JOBS:-$(nproc)}
NVCC=${NVCC:-}
VERSION=${VERSION:-}
BUILD=1
CHOOSE=1
STATUS=0
MAIN=0
GLIMMER=0
NEMOCHONK=0

while [ $# -gt 0 ]; do
    case "$1" in
        --no-build) BUILD=0; shift ;;
        --no-choose) CHOOSE=0; shift ;;
        --status) STATUS=1; BUILD=0; CHOOSE=0; shift ;;
        --all) MAIN=1; GLIMMER=1; NEMOCHONK=1; shift ;;
        --glimmer) GLIMMER=1; shift ;;
        --nemochonk) NEMOCHONK=1; shift ;;
        --arch) CUDA_ARCHS=$2; shift 2 ;;
        --build-dir) BUILD_DIR=$2; shift 2 ;;
        --main-dir) MAIN_DIR=$2; shift 2 ;;
        --glimmer-dir) GLIMMER_DIR=$2; shift 2 ;;
        --nemochonk-dir) NEMOCHONK_DIR=$2; shift 2 ;;
        --repo) REPO=$2; shift 2 ;;
        *) echo "usage: $0 [--all] [--glimmer] [--nemochonk] [--no-build] [--no-choose] [--status] [--arch 75[,89]] [--build-dir DIR] [--main-dir DIR] [--glimmer-dir DIR] [--nemochonk-dir DIR] [--repo DIR]" >&2; exit 2 ;;
    esac
done
[ -f "$REPO/terminal/setup.py" ] || { echo "$REPO is not a Strata checkout (no terminal/setup.py)" >&2; exit 2; }

PY=python3
[ -x "$REPO/terminal/.venv/bin/python" ] && PY="$REPO/terminal/.venv/bin/python"

# Every compile needs the compute capability of the cards in this PC. An explicit
# CUDA_ARCHS environment value or --arch option still wins over detection.
if [ "$BUILD" = 1 ] && [ -z "$CUDA_ARCHS" ]; then
    echo "== detecting CUDA architectures from nvidia-smi"
    CUDA_ARCHS=$(cd "$REPO/terminal" && "$PY" - <<'PY'
from strata_control import engine_component as ec
archs = sorted({int(a[3:]) for a in ec.cuda_archs_present()
                if a.startswith("sm_") and a[3:].isdigit()})
if not archs:
    raise SystemExit("no NVIDIA GPU architecture detected; set CUDA_ARCHS or use --arch")
print(",".join(str(a) for a in archs))
PY
)
fi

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
    print("fix: sh terminal/build-local.sh --no-build   (installs the build and pins it)")

root = ec.components_dir()
print()
print("the engine of every other model (the default geometry), packages in", ec.engine_dir(root))
for item in sorted(ec.scan(root)[0], key=lambda i: i.version)[-3:]:
    print(f"  {item.root.name}  version {item.version}  {item.backend}  local={item.local}")
print("pinned:", ec.pinned_folder(root) or "(none): the newest installed package, and a download if the feed is newer")
try:
    main = ec.resolve(root)
    print(f"in use: {main.version}  {main.exe}")
except ec.EngineMissing as exc:
    print(f"nothing usable: {exc}")
print("no download means: newest installed >= the feed, and a local package only while pinned")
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

    if [ "$MAIN" = 1 ]; then
        # The default geometry: the engine every model that is not Qwen4-35B-A3B runs on. The same
        # compile, no -DSTRATA_GEOMETRY, so the shape's own build above is untouched.
        echo "== configuring $MAIN_DIR (the default geometry, CUDA sm_$(echo "$CUDA_ARCHS" | tr ',' ' '))"
        # shellcheck disable=SC2086
        cmake -S "$REPO/engine" -B "$MAIN_DIR" -G Ninja \
            -DCMAKE_BUILD_TYPE=Release \
            -DSTRATA_ENABLE_CUDA=ON -DSTRATA_ENABLE_HIP=OFF \
            -DSTRATA_BUILD_TESTS=OFF \
            -DCMAKE_CUDA_ARCHITECTURES="$CUDA_ARCHS" \
            -DCMAKE_CUDA_FLAGS="-Xcompiler -march=x86-64-v2" \
            $CMAKE_CUDA_COMPILER
        echo "== building strata for the other models ($JOBS jobs)"
        cmake --build "$MAIN_DIR" --target strata -j "$JOBS"
    fi
    if [ "$GLIMMER" = 1 ]; then
        # strata-glimmer (Meta Muse-Glimmer 1.5 30B): standalone from engine/src/glimmer, the release recipe
        # (tools/packaging/glimmer/build.py). Native CUDA only; -DCMAKE_CUDA_ARCHITECTURES names this PC's card.
        echo "== configuring $GLIMMER_DIR (strata-glimmer, CUDA sm_$(echo "$CUDA_ARCHS" | tr ',' ' '))"
        # shellcheck disable=SC2086
        cmake -S "$REPO/engine/src/glimmer" -B "$GLIMMER_DIR" -G Ninja \
            -DCMAKE_BUILD_TYPE=Release \
            -DSTRATA_ENABLE_CUDA=ON -DSTRATA_ENABLE_HIP=OFF \
            -DSTRATA_BUILD_TESTS=OFF \
            -DCMAKE_CUDA_ARCHITECTURES="$CUDA_ARCHS" \
            -DCMAKE_BUILD_RPATH='$ORIGIN' -DCMAKE_INSTALL_RPATH='$ORIGIN' \
            -DCMAKE_BUILD_WITH_INSTALL_RPATH=ON -DCMAKE_SKIP_BUILD_RPATH=OFF \
            $CMAKE_CUDA_COMPILER
        echo "== building strata-glimmer ($JOBS jobs)"
        cmake --build "$GLIMMER_DIR" --target strata-glimmer -j "$JOBS"
    fi
    if [ "$NEMOCHONK" = 1 ]; then
        # strata-nemochonk (Mistral 5 NemoChonk-Nano-95B-A7B): the program the release ships is the `ncx` pack
        # runtime copied under the name strata-nemochonk (tools/packaging/nemochonk/build.py: cmake_target) - it
        # loads the .strata packs and the GSQ-RCO GGUF builds and takes their flags (--serve, --ram-gib, --vram-gib,
        # --vision ...).  The tree's `strata-nemochonk` target is the PR #10138 engine (nc_main.cpp), which exits 2
        # on those flags.  Standalone from engine/src/nemochonk; the CMakeLists enables CUDA itself and names sm_75,
        # so -DCMAKE_CUDA_ARCHITECTURES names this PC's card; native CUDA only.
        echo "== configuring $NEMOCHONK_DIR (strata-nemochonk, CUDA sm_$(echo "$CUDA_ARCHS" | tr ',' ' '))"
        # shellcheck disable=SC2086
        cmake -S "$REPO/engine/src/nemochonk" -B "$NEMOCHONK_DIR" -G Ninja \
            -DCMAKE_BUILD_TYPE=Release \
            -DCMAKE_CUDA_ARCHITECTURES="$CUDA_ARCHS" \
            -DCMAKE_BUILD_RPATH='$ORIGIN' -DCMAKE_INSTALL_RPATH='$ORIGIN' \
            -DCMAKE_BUILD_WITH_INSTALL_RPATH=ON -DCMAKE_SKIP_BUILD_RPATH=OFF \
            $CMAKE_CUDA_COMPILER
        echo "== building the ncx pack runtime, installed as strata-nemochonk ($JOBS jobs)"
        cmake --build "$NEMOCHONK_DIR" --target ncx -j "$JOBS"
        cp "$NEMOCHONK_DIR/ncx" "$NEMOCHONK_DIR/strata-nemochonk"   # the release recipe: the ncx binary is copied under the program name
    fi
fi

install_shape_engine() {
# $1 = build dir, $2 = shape (q4_lite, glimmer, nemochonk). Installs the build as a local, unsigned shape engine
# component and pins it, so setup step 4 and `strata launch` read it as current and download nothing.
cd "$REPO/terminal"
CUDA_ARCHS="$CUDA_ARCHS" VERSION="$VERSION" CHOOSE="$CHOOSE" STRATA_SHAPE="$2" "$PY" - "$1" <<'PY'
"""Install a shape engine build as <components>/shapes/<shape>/engine/<version>-<platform>-cuda-local and pin it."""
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
from strata_control.targets import host_platform

SHAPE = os.environ["STRATA_SHAPE"]                  # the shape to install: q4_lite or glimmer
folder = Path(sys.argv[1]).resolve()
exe_name = se.exe_name(SHAPE)                       # q4_lite runs `strata`; glimmer runs `strata-glimmer`
exe = folder / exe_name
if not exe.is_file():
    sys.exit(f"{exe} is not built: run this without --no-build")

reported = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=120).stdout
found = re.search(r"\d+\.\d+\.\d+[0-9A-Za-z.+-]*", reported or "")
if not found:
    sys.exit(f"{exe} --version did not name a version: {reported.strip()!r}")
version = os.environ.get("VERSION", "").strip() or found.group(0).rstrip(".")

backend = "cuda"
archs = [f"sm_{a.strip()}" for a in os.environ.get("CUDA_ARCHS", "").split(",") if a.strip()]
record_path = folder / "BUILD.json"
record = {}
if record_path.is_file():
    record = json.loads(record_path.read_text(encoding="utf-8"))
    backend = str(record.get("backend") or backend)
    named = [a for a in re.split(r"[,; ]+", str(record.get("archs") or "")) if a]
    if named:
        archs = [a if a.startswith("sm_") else f"sm_{a}" for a in named]

# --no-build may have a BUILD.json with its own architectures. If it does not,
# use the same hardware probe instead of assuming a card.
if not archs:
    archs = list(ec.cuda_archs_present())
if not archs:
    sys.exit("no CUDA architectures detected; set CUDA_ARCHS or use --arch")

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
            "notes": "built on this computer from a Strata checkout (terminal/build-local.sh); not signed by Strata"}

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
}

install_shape_engine "$BUILD_DIR" q4_lite
if [ "$GLIMMER" = 1 ]; then
echo
echo "== the Muse-Glimmer engine: install and pin $GLIMMER_DIR"
install_shape_engine "$GLIMMER_DIR" glimmer
fi
if [ "$NEMOCHONK" = 1 ]; then
echo
echo "== the NemoChonk engine: install and pin $NEMOCHONK_DIR"
install_shape_engine "$NEMOCHONK_DIR" nemochonk
fi

if [ "$MAIN" = 1 ]; then
    echo
    echo "== the engine of every other model: install and pin $MAIN_DIR"
    cd "$REPO/terminal"
    CHOOSE="$CHOOSE" "$PY" - "$MAIN_DIR" <<'PY'
"""Install the default-geometry build as a local engine package and pin it, so setup step 4 and
`strata launch` call the engine current and download nothing. Upstream's own route for a build made on
this computer: strata_control/local_engine.py add_build + the "qwen" family switch of engine_library."""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from strata_control import engine_component as ec, engine_library as lib, local_engine as le, updater

folder = Path(sys.argv[1]).resolve()
exe = folder / "strata"
if not exe.is_file():
    sys.exit(f"{exe} is not built: run this with --all and without --no-build")

reported = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=120).stdout
found = re.search(r"\d+\.\d+\.\d+[0-9A-Za-z.+-]*", reported or "")
if not found:
    sys.exit(f"{exe} --version did not name a version: {reported.strip()!r}")
version = found.group(0).rstrip(".")

root = ec.components_dir()
# add_build refuses a version that is already added, which is the normal case here: the same release
# rebuilt after a sync. Drop the LOCAL package of that version (a downloaded package is never touched)
# and add the new build in its place.
for item in ec.scan(root)[0]:
    if item.local and item.version == version:
        shutil.rmtree(item.root)
        print(f"replaced the local engine package {item.root.name}")
added = le.add_build(root, folder, backend="cuda", detected=None)
print(f"added {added['folder']}: {added['bytes'] // (1024 * 1024)} MB in {added['files']} files")

if os.environ.get("CHOOSE") == "1":
    hardware = updater.detect_hardware()
    ctx = updater.Context(components=root, source="none", trusted={}, hardware=hardware,
                          emit=lambda event: None, serving=updater.serving_now)
    try:
        out = lib.use_engine(ctx, lib.QWEN, added["folder"])
        print(f"pinned as the engine in use: {out['status']} ({out['folder']})")
    except lib.SwitchBusy:
        # Not switched while a model is serving (updater.Busy, exit 7). Fine when the pin already names
        # this package; a pin to another one is a real failure, so let that raise.
        if ec.pinned_folder(root) != added["folder"]:
            raise
        print(f"the pin already names this package: {added['folder']} (a model is serving, so nothing was switched)")

try:
    main = ec.resolve(root)
    print(f"engine for the other models {main.version}: {main.exe}")
except ec.EngineMissing as exc:
    sys.exit(f"the package was added but is not usable: {exc}")
PY
fi
