#!/usr/bin/env python3
"""Build native Strata engine packages, install them locally, and pin them.

This is a thin wrapper around the repository's native build/package recipes.  It
does not call ``setup.sh``, write CMake commands, or generate packages itself.
Each selected recipe is given a fresh package output folder.  The wrapper then
verifies that one native package, copies it into the appropriate component
folder, marks the manifest as a local unsigned package, and uses the normal
``engine_library.use_engine`` pin/resolver path.

The wrapper invokes no update or model downloader.  The delegated recipes use
local sources and toolchains for the covered paths; the main Linux SYCL recipe
is forced to its portable, no-fetch mode.  Caller-supplied CMake extras must
not introduce downloads.  Combinations without an audited native
recipe are refused rather than reimplemented here.  In particular, Inkling has
no dedicated local build/package recipe in this checkout, and NemoChonk's CPU
mode is a simulator rather than a release engine.

Examples (from the repository root):

    python3 tools/build_source_engines.py --engine flash_next --backend cuda
    python3 tools/build_source_engines.py --engine q4_lite --backend cuda --archs 86;120
    python3 tools/build_source_engines.py --engine nemochonk --backend cuda --dry-run
    python3 tools/build_source_engines.py --engine hy4 --backend cuda --variant cuda13
    python3 tools/build_source_engines.py --engine ling32 --backend hip --archs gfx1100;gfx1201

``--engine`` may be repeated or comma-separated.  Architecture and variant
defaults belong to the native recipes; use ``--archs``/``--variant`` to override
them.  A pin selects the local package; it does not disable an explicit future
``strata update``.  Use ``STRATA_NO_AUTO_UPDATE=1`` for launches that must not
check for a newer shape engine, and an existing local model or ``--model-path``
when a launch must not download a model.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TERMINAL = REPO / "terminal"
PACKAGING = REPO / "tools" / "packaging"
for import_path in (str(TERMINAL), str(PACKAGING)):
    if import_path not in sys.path:
        sys.path.insert(0, import_path)

from ling32.engine_version import engine_version  # noqa: E402
from strata_control import engine_component as ec  # noqa: E402
from strata_control import engine_library, shape_engine, updater  # noqa: E402
from strata_control.targets import host_platform  # noqa: E402


class BuildError(RuntimeError):
    """A native recipe, local package, or pin could not be completed safely."""


@dataclass(frozen=True)
class Spec:
    name: str
    shape: str


SPECS = {
    "flash_next": Spec("flash_next", ""),
    "q4_lite": Spec("q4_lite", "q4_lite"),
    "hy4": Spec("hy4", "hy4"),
    "ling32": Spec("ling32", "ling32"),
    "inkling2": Spec("inkling2", "inkling2"),
    "nemochonk": Spec("nemochonk", "nemochonk"),
    "glimmer": Spec("glimmer", "glimmer"),
    "dsv41": Spec("dsv41", "dsv41"),
}
ALIASES = {
    "strata": "flash_next",
    "qwen": "flash_next",
    "strata-q4-lite": "q4_lite",
    "strata-hy4": "hy4",
    "strata-ling32": "ling32",
    "strata-inkling": "inkling2",
    "strata-nemochonk": "nemochonk",
    "strata-glimmer": "glimmer",
    "strata-dsv41": "dsv41",
}
PYTHON_RECIPES = {
    "nemochonk": PACKAGING / "nemochonk" / "build.py",
    "glimmer": PACKAGING / "glimmer" / "build.py",
    "dsv41": PACKAGING / "dsv41" / "build.py",
}


@dataclass(frozen=True)
class Recipe:
    command: tuple[str, ...]
    env: dict[str, str]
    output: Path
    native_dry_run: bool = False


def offline_env() -> dict[str, str]:
    env = dict(os.environ)
    env.update({
        "STRATA_NO_ACQUIRE": "1",
        "STRATA_NO_AUTO_UPDATE": "1",
        "FETCHCONTENT_FULLY_DISCONNECTED": "ON",
        "GIT_TERMINAL_PROMPT": "0",
        "PIP_NO_INDEX": "1",
        "PYTHON": sys.executable,
    })
    extra = env.get("STRATA_CMAKE_EXTRA", "")
    env["STRATA_CMAKE_EXTRA"] = (extra + " -DFETCHCONTENT_FULLY_DISCONNECTED=ON").strip()
    return env


def normalize_engines(values: list[str]) -> list[str]:
    names: list[str] = []
    for value in values:
        for raw in value.split(","):
            raw = raw.strip().lower()
            if not raw:
                continue
            name = ALIASES.get(raw, raw)
            if name not in SPECS:
                raise BuildError(f"unknown engine {raw!r}; choose from {', '.join(SPECS)}")
            if name not in names:
                names.append(name)
    return names or ["flash_next"]


def resolve_backend(requested: str) -> str:
    if requested != "auto":
        return requested
    detected, _how = ec.detect_backend({})
    return detected or "cpu"


def explicit_archs(value: str | None) -> str | None:
    if value is None or value.strip().lower() in ("", "native"):
        return None
    return value.strip()


def source_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=REPO, text=True,
            stderr=subprocess.DEVNULL, timeout=30,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def component_base(spec: Spec, components: Path) -> Path:
    return shape_engine.root(spec.shape, components) if spec.shape else components


def component_id(spec: Spec) -> str:
    return shape_engine.component_id(spec.shape) if spec.shape else ec.COMPONENT_ID


def no_recipe(spec: Spec, backend: str, platform: str, detail: str = "") -> BuildError:
    suffix = f" ({detail})" if detail else ""
    return BuildError(f"{spec.name}: no audited native build/package recipe for {backend} on {platform}{suffix}")


def make_recipe(spec: Spec, backend: str, work: Path, out: Path, archs: str | None, variant: str | None,
                oneapi: str | None = None, vcvars: str | None = None) -> Recipe:
    """Select a native recipe without implementing any of its build steps."""
    platform = host_platform()
    oneapi = oneapi or os.environ.get("ONEAPI_ROOT") or os.environ.get("ONEAPI")
    vcvars = vcvars or os.environ.get("VCVARS") or os.environ.get("VCVARS64")
    if spec.name == "inkling2":
        raise BuildError("inkling2: this checkout has no dedicated local build/package recipe; use its documented source/Docker workflow instead")
    if backend == "cpu":
        raise BuildError(f"{spec.name}: CPU has no native release package recipe (NemoChonk CPU is only a simulator)")
    if archs is not None and backend in ("metal", "cpu"):
        raise BuildError(f"{spec.name}: {backend} architectures are fixed by the native recipe")

    build = work / "build"
    if spec.name in ("flash_next", "q4_lite"):
        shape = spec.shape
        if platform == "linux-x86_64" and backend == "cuda":
            env = {"OUT": str(out), "BUILD": str(build), "BUILD_VISION_DIR": str(work / "vision")}
            if archs is not None:
                env["ARCHS"] = archs
            if variant is not None:
                env["VARIANT"] = variant
            if shape:
                env["SHAPE"] = shape
            return Recipe(("sh", str(PACKAGING / "build_cuda_linux.sh")), env, out)
        if platform == "linux-aarch64" and backend == "cuda":
            if archs is not None or (variant is not None and variant != "cuda13"):
                raise BuildError("linux-aarch64 CUDA uses the native recipe's fixed sm_110/sm_121 and cuda13 settings")
            env = {"OUT": str(out), "COMMIT": source_commit(), "BUILD_VISION_DIR": str(work / "vision")}
            if shape:
                env["SHAPE"] = shape
            return Recipe(("sh", str(PACKAGING / "build_cuda_linux_aarch64.sh")), env, out)
        if platform.startswith("windows") and backend == "cuda":
            command = [sys.executable, str(PACKAGING / "build_cuda_windows.py"), variant or "cuda13"]
            env = {
                "OUT": str(out), "BUILD": str(build), "BUILD_VISION_DIR": str(work / "vision"),
                "COMMIT": source_commit(), "PYTHON": sys.executable,
            }
            if archs is not None:
                env["ARCHS"] = archs
            if shape:
                env["SHAPE"] = shape
                env["MIN_RUNTIME"] = "0.1.84"
            return Recipe(tuple(command), env, out)
        if platform.startswith("windows") and backend == "hip":
            raise BuildError("main Windows HIP: the legacy recipe downloads ROCm wheels and produces a zip, not a canonical component package")
        if platform.startswith("windows") and backend == "sycl":
            if variant is not None or not oneapi or not vcvars:
                raise BuildError("main Windows SYCL needs --oneapi and --vcvars; --variant is not used")
            command = [
                sys.executable, str(PACKAGING / "build_sycl_windows.py"),
                "--oneapi", oneapi, "--vcvars", vcvars,
                "--build-dir", str(build), "--out", str(out),
                "--extra-cmake=-DFETCHCONTENT_FULLY_DISCONNECTED=ON",
            ]
            if archs is not None:
                command += ["--aot", archs]
            env = {"SHAPE": shape, "MIN_RUNTIME": "0.1.84"} if shape else {}
            return Recipe(tuple(command), env, out)
        if platform == "macos-arm64" and backend == "metal":
            if archs is not None or variant is not None:
                raise BuildError("main macOS Metal uses the native recipe's fixed Apple GPU settings")
            command = [
                "bash", str(PACKAGING / "mac" / "build_engine.sh"),
                "--version", engine_version(), "--work", str(out),
                "--build-id", source_commit(), "--stages", "engine vision pkg",
            ]
            env = {"SHAPE": shape} if shape else {}
            return Recipe(tuple(command), env, out / "pkg-mac")
        if platform == "linux-x86_64" and backend == "hip":
            chosen = variant
            if chosen is None:
                if archs is None:
                    raise BuildError("main HIP needs --variant (for example rx9070) or an explicit --archs list")
                chosen = "source"  # the native script accepts a custom variant with ARCHS
            env = {
                "OUT": str(out), "VARIANT": chosen, "PKGVER": engine_version(),
                "COMMIT": source_commit(), "PYTHON": sys.executable,
            }
            if archs is not None:
                env["ARCHS"] = archs
            rocm = os.environ.get("HP") or os.environ.get("HIP_PATH") or os.environ.get("ROCM_PATH")
            if rocm:
                env["HP"] = rocm
            if shape:
                env["SHAPE"] = shape
                env["MIN_RUNTIME"] = "0.1.84"
            return Recipe(("bash", str(PACKAGING / "build_hip_linux.sh")), env, out)
        if platform == "linux-x86_64" and backend == "sycl":
            if variant not in (None, "portable") or archs is not None:
                raise BuildError("main Linux SYCL is wrapped in portable offline mode; use build_sycl_linux.sh directly for AOT/local sycl-tla builds")
            env = {
                "OUT": str(out), "BUILD": str(build), "VARIANT": "portable",
                "AOT": "", "SKIP_SYCL_TLA": "1", "COMMIT": source_commit(),
                "PYTHON": sys.executable,
            }
            if shape:
                env["SHAPE"] = shape
            return Recipe(("sh", str(PACKAGING / "build_sycl_linux.sh")), env, out)
        raise no_recipe(spec, backend, platform)

    if spec.name == "ling32":
        if platform.startswith("linux"):
            if backend not in ("cuda", "hip", "sycl"):
                raise no_recipe(spec, backend, platform)
            if backend != "cuda" and variant is not None:
                raise BuildError("ling32: use --archs for HIP/SYCL; --variant is CUDA-only")
            env = {"BACKEND": backend, "OUT": str(out), "BUILD": str(build), "PYTHON": sys.executable}
            if backend == "cuda":
                if variant is not None:
                    env["VARIANT"] = variant
                if archs is not None:
                    env["ARCHS"] = archs
            elif backend == "hip" and archs is not None:
                env["HIP_ARCHS"] = archs
            elif backend == "sycl" and archs is not None:
                env["SYCL_TARGETS"] = archs
            return Recipe(("sh", str(PACKAGING / "ling32" / "build_linux.sh")), env, out)
        if platform.startswith("windows"):
            if backend not in ("cuda", "hip", "sycl"):
                raise no_recipe(spec, backend, platform)
            if backend == "sycl" and (not oneapi or not vcvars):
                raise BuildError("ling32 Windows SYCL needs --oneapi and --vcvars")
            command = [
                sys.executable, str(PACKAGING / "ling32" / "build_windows.py"),
                "--backend", backend, "--build-dir", str(build), "--out", str(out),
                "--extra-cmake=-DFETCHCONTENT_FULLY_DISCONNECTED=ON",
            ]
            if oneapi:
                command += ["--oneapi", oneapi]
            if vcvars:
                command += ["--vcvars", vcvars]
            if backend == "cuda":
                if variant is not None:
                    command += ["--cuda-variant", variant]
                if archs is not None:
                    command += ["--cuda-archs", archs]
            elif backend == "hip":
                if variant is not None:
                    raise BuildError("ling32 Windows HIP uses --archs, not --variant")
                if archs is not None:
                    command += ["--hip-archs", archs]
            elif backend == "sycl":
                if variant is not None:
                    raise BuildError("ling32 Windows SYCL uses --archs, not --variant")
                if archs is not None:
                    command += ["--sycl-targets", archs]
            return Recipe(tuple(command), {}, out)
        if platform == "macos-arm64" and backend == "metal":
            if archs is not None or variant is not None:
                raise BuildError("ling32 Metal uses the native recipe's fixed Apple GPU settings")
            return Recipe(
                ("bash", str(PACKAGING / "ling32" / "build_mac.sh")),
                {"WORK": str(build), "OUT": str(out), "PYTHON": sys.executable}, out,
            )
        raise no_recipe(spec, backend, platform)

    if spec.name == "hy4":
        if backend != "cuda":
            raise no_recipe(spec, backend, platform, "the native Hy4 recipe is CUDA-only")
        command = [
            sys.executable, str(PACKAGING / "hy4" / "build_cuda.py"),
            "--platform", platform, "--build-dir", str(build), "--out", str(out),
        ]
        if variant is not None:
            command += ["--variant", variant]
        if archs is not None:
            command += ["--archs", archs]
        return Recipe(tuple(command), {}, out, native_dry_run=True)

    if spec.name in PYTHON_RECIPES:
        if backend == "sycl" and platform.startswith("windows") and (not oneapi or not vcvars):
            raise BuildError(f"{spec.name} Windows SYCL needs --oneapi and --vcvars")
        command = [
            sys.executable, str(PYTHON_RECIPES[spec.name]),
            "--backend", backend, "--platform", platform,
            "--build-dir", str(build), "--out", str(out),
        ]
        if backend != "metal":
            command += ["--extra-cmake=-DFETCHCONTENT_FULLY_DISCONNECTED=ON"]
            if oneapi:
                command += ["--oneapi", oneapi]
            if vcvars:
                command += ["--vcvars", vcvars]
        if backend == "cuda":
            if variant is not None:
                command += ["--variant", variant]
            if archs is not None:
                command += ["--cuda-archs", archs]
        elif backend == "hip":
            if variant is not None:
                command += ["--variant", variant]
            if archs is not None:
                command += ["--hip-archs", archs]
        elif backend == "sycl":
            if variant is not None:
                raise BuildError(f"{spec.name}: --variant is only for CUDA/HIP")
            if archs is not None:
                command += ["--sycl-targets", archs]
        elif variant is not None:
            raise BuildError(f"{spec.name}: --variant is only for CUDA/HIP")
        return Recipe(tuple(command), {}, out, native_dry_run=True)

    raise no_recipe(spec, backend, platform)


def run_recipe(recipe: Recipe, *, dry_run: bool) -> None:
    command = list(recipe.command)
    if dry_run and recipe.native_dry_run:
        command.append("--dry-run")
    env = offline_env()
    env.update(recipe.env)
    print("+ " + " ".join(shlex.quote(part) for part in command), flush=True)
    if recipe.env:
        print("  native environment: " + " ".join(f"{key}={value}" for key, value in sorted(recipe.env.items())), flush=True)
    if dry_run and not recipe.native_dry_run:
        print("  dry-run: native shell recipe not executed", flush=True)
        return
    try:
        subprocess.run(command, cwd=REPO, env=env, check=True)
    except subprocess.CalledProcessError as exc:
        raise BuildError(f"native recipe failed with exit code {exc.returncode}: {command[0]}") from None
    except OSError as exc:
        raise BuildError(f"could not run native recipe {command[0]}: {exc}") from None


def find_native_package(root: Path, spec: Spec, backend: str, platform: str) -> Path:
    if not root.is_dir():
        raise BuildError(f"native recipe produced no package output folder {root}")
    found: list[Path] = []
    for manifest in sorted(root.rglob(ec.MANIFEST)):
        try:
            data = json.loads(manifest.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            raise BuildError(f"cannot read native package manifest {manifest}: {exc}") from None
        if (data.get("shape") or "") == spec.shape and data.get("backend") == backend and data.get("platform") == platform:
            found.append(manifest.parent)
    if len(found) != 1:
        raise BuildError(f"expected one {spec.name}/{backend} package under {root}, found {len(found)}")
    return found[0]


def package_identity(data: dict) -> dict:
    # local and notes intentionally change when a native package is installed.
    keys = ("schema_version", "id", "name", "shape", "version", "platform", "backend", "entrypoint",
            "archs", "build_id", "files", "features", "min_driver", "min_runtime", "signature", "variant")
    return {key: data.get(key) for key in keys}


def install_native_package(source: Path, spec: Spec, backend: str, components: Path) -> Path:
    platform = host_platform()
    package = ec.read_manifest(source, component_id(spec))
    if package.shape != spec.shape or package.backend != backend or package.platform != platform:
        raise BuildError(f"native package {source} does not match {spec.name}/{backend}/{platform}")
    if package.signature is not None:
        raise BuildError(f"native package {source} is signed; refusing to alter its manifest into a local package")
    ec.verify(package, full=True)

    base = component_base(spec, components)
    engines = ec.engine_dir(base)
    final = engines / f"{source.name}-local"
    if final.exists():
        existing = ec.read_manifest(final, component_id(spec))
        old_data = json.loads((final / ec.MANIFEST).read_text(encoding="utf-8-sig"))
        new_data = json.loads((source / ec.MANIFEST).read_text(encoding="utf-8-sig"))
        if package_identity(old_data) != package_identity(new_data):
            raise BuildError(f"local package {final} already exists with a different build; switch away and remove it first")
        ec.verify(existing, full=True)
        return final

    engines.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".install-", dir=engines))
    try:
        shutil.copytree(source, staging, dirs_exist_ok=True)
        path = staging / ec.MANIFEST
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        data["local"] = True
        note = "installed as a local source package by tools/build_source_engines.py"
        data["notes"] = f"{data.get('notes', '')}; {note}" if data.get("notes") else note
        path.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
        installed = ec.read_manifest(staging, component_id(spec))
        ec.verify(installed, full=True)
        os.replace(staging, final)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return final


def pin_package(spec: Spec, backend: str, folder: Path, components: Path) -> dict:
    env = offline_env()
    env[ec.ENV_BACKEND] = backend
    hardware = updater.detect_hardware(env)
    ctx = updater.Context(
        components=components, source="", trusted={}, hardware=hardware,
        serving=updater.serving_now, environ=env,
    )
    family = engine_library.SHAPE_PREFIX + spec.shape if spec.shape else engine_library.QWEN
    result = engine_library.use_engine(ctx, family, folder.name)
    base = component_base(spec, components)
    if ec.pinned_folder(base) != folder.name:
        raise BuildError(f"the component switch did not leave a pin on {folder.name}")
    chosen = ec.resolve(
        base, backend=backend, full=True, runtime=hardware.get("runtime"),
        component_id=component_id(spec),
    )
    if chosen.root.resolve() != folder.resolve():
        raise BuildError(f"the resolver did not select the pinned package {folder}")
    return result


def build_one(spec: Spec, backend: str, archs: str | None, variant: str | None,
              build_root: Path, components: Path, dry_run: bool,
              oneapi: str | None = None, vcvars: str | None = None) -> tuple[Path | None, dict | None]:
    platform = host_platform()
    work = build_root / f"{spec.name}-{backend}"
    if dry_run:
        recipe = make_recipe(spec, backend, work, work / "packages", archs, variant, oneapi, vcvars)
        run_recipe(recipe, dry_run=True)
        base = component_base(spec, components)
        family = engine_library.SHAPE_PREFIX + spec.shape if spec.shape else engine_library.QWEN
        print(f"  install: verified native package -> {ec.engine_dir(base)}/<package>-local")
        print(f"  pin: engine_library.use_engine({family}, <package>-local)")
        return None, None

    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="packages-", dir=work) as temporary:
        out = Path(temporary)
        recipe = make_recipe(spec, backend, work, out, archs, variant, oneapi, vcvars)
        run_recipe(recipe, dry_run=False)
        source = find_native_package(out, spec, backend, platform)
        folder = install_native_package(source, spec, backend, components)
        result = pin_package(spec, backend, folder, components)
    return folder, result


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--engine", action="append", default=None, metavar="NAME",
                    help="engine to build; repeat or comma-separate (default: flash_next)")
    ap.add_argument("--backend", choices=("auto", "cuda", "hip", "sycl", "metal", "cpu"), default="auto")
    ap.add_argument("--archs", default=None, help="native recipe architecture list; 'native' means use its default")
    ap.add_argument("--variant", default=None, help="native recipe variant, where supported")
    ap.add_argument("--oneapi", default=None, help="native oneAPI toolchain folder (Windows SYCL requires it)")
    ap.add_argument("--vcvars", default=None, help="native vcvars64.bat (Windows SYCL requires it)")
    ap.add_argument("--components-dir", type=Path, default=None, help="component folder (default: the per-user Strata folder)")
    ap.add_argument("--build-dir", type=Path, default=REPO / "build" / "source-engines-native",
                    help="parent for native recipe work/build folders")
    ap.add_argument("--dry-run", action="store_true", help="run native Python dry-runs or print shell recipe plans; do not compile/install/pin")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        names = normalize_engines(args.engine or ["flash_next"])
        backend = resolve_backend(args.backend)
        build_root = args.build_dir.expanduser().resolve()
        components = (args.components_dir or ec.components_dir()).expanduser().resolve()
        archs = explicit_archs(args.archs)
        for name in names:
            spec = SPECS[name]
            folder, result = build_one(spec, backend, archs, args.variant, build_root, components, args.dry_run, args.oneapi, args.vcvars)
            if not args.dry_run:
                print(f"installed and pinned {name}: {folder} ({result.get('status', 'switched')})")
        if not args.dry_run:
            print("Local packages are unsigned and are used only after this explicit choice.")
            print("For no shape-engine update check during Terminal launch, use STRATA_NO_AUTO_UPDATE=1; use an existing local model or --model-path to avoid model downloads.")
        return 0
    except (BuildError, updater.UpdateError, ec.ComponentProblem, ec.EngineMissing, OSError) as exc:
        print(f"strata-source-build: {exc}", file=sys.stderr)
        return int(getattr(exc, "exit_code", 1) or 1)
    except KeyboardInterrupt:
        print("strata-source-build: interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
