"""#6952: a shape engine compiled with --build (strata-inkling, strata-hy4) gets code for the cards in the PC, like the Strata engine.
Its CMake step had no CMAKE_CUDA_ARCHITECTURES, so engine/cmake/backends/cuda.cmake built it for sm_120 only, and on an RTX 3090
strata-inkling launched no kernel and answered "!!!!" at ~1,000 tok/s.

    python -m unittest tools.test_setup_shape_build
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import setup  # noqa: E402
from strata_control import engine_component as ec  # noqa: E402
from strata_control import engine_library, targets, updater  # noqa: E402
from strata_control import shape_engine  # noqa: E402

NVCC = "/usr/local/cuda-13.1/bin/nvcc"


def card(index, arch, vram=24.0):
    return {"index": index, "arch": arch, "vram_gb": vram, "name": f"card{index}"}


class ShapeEngineBuild(unittest.TestCase):
    def build(self, shape, gpu, *, hip=False, cards=(), nvcc=NVCC):
        """build_shape_engine with the commands recorded instead of run; returns (the CMake configure command, the install_build_tools mock)."""
        tools = mock.Mock(return_value=(nvcc, None))
        cmds = []
        with tempfile.TemporaryDirectory() as tmp:
            src, home = Path(tmp) / "engine", Path(tmp) / "terminal"
            src.mkdir()
            home.mkdir()
            (src / "CMakeLists.txt").write_text("", encoding="utf-8")

            def fake_run(cmd, *args, **kw):
                cmds.append([str(c) for c in cmd])
                if "--build" in cmd:                   # the compile: leave the executable where the build puts it
                    exe = src / f"build-{shape}" / shape_engine.exe_name(shape)
                    exe.parent.mkdir(parents=True, exist_ok=True)
                    exe.write_text("", encoding="utf-8")

            with mock.patch.object(setup, "engine_src", return_value=src), \
                    mock.patch.object(setup, "home", return_value=home), \
                    mock.patch.object(setup, "run", side_effect=fake_run), \
                    mock.patch.object(setup, "gpus", return_value=list(cards)), \
                    mock.patch.object(setup, "install_build_tools", tools), \
                    mock.patch.object(setup.shutil, "which", side_effect=lambda name: f"/usr/bin/{name}"), \
                    mock.patch.object(setup.sys, "platform", "linux"), \
                    contextlib.redirect_stdout(io.StringIO()):
                setup.build_shape_engine(shape, gpu, hip, 13, True)
        return cmds[0], tools

    def test_inkling_is_built_for_the_card_in_the_pc(self):
        cfg, tools = self.build(shape_engine.INKLING_SHAPE, {"arch": 86, "archs": [86]}, cards=[card(0, 86)])
        self.assertIn("-DCMAKE_CUDA_ARCHITECTURES=86", cfg)
        self.assertIn(f"-DCMAKE_CUDA_COMPILER={NVCC}", cfg)
        self.assertEqual(tools.call_args.args[0]["archs"], [86])
        self.assertEqual(tools.call_args.args[0]["toolkit"], 13)

    def test_hy4_is_built_for_the_card_in_the_pc(self):
        cfg, _ = self.build(shape_engine.HY4_SHAPE, {"arch": 89, "archs": [89]}, cards=[card(0, 89)])
        self.assertIn("-DCMAKE_CUDA_ARCHITECTURES=89", cfg)
        self.assertIn(f"-DCMAKE_CUDA_COMPILER={NVCC}", cfg)

    def test_every_usable_card_in_the_pc_gets_code(self):
        cfg, _ = self.build(shape_engine.INKLING_SHAPE, {"arch": 86, "archs": [86]}, cards=[card(0, 86), card(1, 120, 32.0)])
        self.assertIn("-DCMAKE_CUDA_ARCHITECTURES=86;120", cfg)

    def test_windows_paths_get_forward_slashes(self):
        """#5694: CMake stops on a back-slashed CMAKE_CUDA_COMPILER, and this configure does not go through cmake_build."""
        nvcc = r"C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.1\bin\nvcc.exe"
        with mock.patch.object(setup, "WIN", True):
            cfg, _ = self.build(shape_engine.INKLING_SHAPE, {"arch": 86, "archs": [86]}, cards=[card(0, 86)], nvcc=nvcc)
        self.assertIn("-DCMAKE_CUDA_COMPILER=C:/Program Files/NVIDIA GPU Computing Toolkit/CUDA/v13.1/bin/nvcc.exe", cfg)

    def build_with_meta(self, shape, gpu, *, hip=False, cards=(), nvcc=NVCC):
        """build_shape_engine with commands recorded; returns (cmake_cfg_cmd, install_build_tools_mock, BUILD.json dict)."""
        tools = mock.Mock(return_value=(nvcc, None))
        cmds = []
        meta = {}
        with tempfile.TemporaryDirectory() as tmp:
            src, home = Path(tmp) / "engine", Path(tmp) / "terminal"
            src.mkdir()
            home.mkdir()
            (src / "CMakeLists.txt").write_text("", encoding="utf-8")

            def fake_run(cmd, *args, **kw):
                cmds.append([str(c) for c in cmd])
                if "--build" in cmd:                   # the compile: leave the executable where the build puts it
                    exe = src / f"build-{shape}" / shape_engine.exe_name(shape)
                    exe.parent.mkdir(parents=True, exist_ok=True)
                    exe.write_text("", encoding="utf-8")

            with mock.patch.object(setup, "engine_src", return_value=src), \
                    mock.patch.object(setup, "home", return_value=home), \
                    mock.patch.object(setup, "run", side_effect=fake_run), \
                    mock.patch.object(setup, "gpus", return_value=list(cards)), \
                    mock.patch.object(setup, "install_build_tools", tools), \
                    mock.patch.object(setup.shutil, "which", side_effect=lambda name: f"/usr/bin/{name}"), \
                    mock.patch.object(setup.sys, "platform", "linux"), \
                    contextlib.redirect_stdout(io.StringIO()):
                out_dir = setup.build_shape_engine(shape, gpu, hip, 13, True)
                meta = setup.json.loads((out_dir / "BUILD.json").read_text(encoding="utf-8"))
        return cmds[0], tools, meta

    def test_hy4_cuda_builds_released_hy4_flash_target(self):
        cfg, _, meta = self.build_with_meta(shape_engine.HY4_SHAPE, {"arch": 89, "archs": [89]}, cards=[card(0, 89)])
        self.assertIn("-DSTRATA_BUILD_HY4_FLASH=ON", cfg)
        self.assertIn("-DSTRATA_BUILD_HY4=OFF", cfg)
        self.assertEqual(meta.get("archs"), ["89"])

    def test_hip_gets_no_cuda_options(self):
        for shape in (shape_engine.INKLING_SHAPE, shape_engine.HY4_SHAPE):
            cfg, tools = self.build(shape, {"arch": 86, "archs": [86]}, hip=True)
            self.assertFalse([d for d in cfg if d.startswith("-DCMAKE_CUDA")], shape)
            tools.assert_not_called()
    def components_build(self, shape, gpu, *, hip=False, cards=(), nvcc=NVCC,
                         version_out="strata-inkling 0.2.34\n", probe_raises=False,
                         source_version="0", verify_raises=False, pin_raises=None):
        """build_shape_engine with cmake recorded and `--version` faked; returns a snapshot taken inside the temp dir."""
        tools = mock.Mock(return_value=(nvcc, None))
        cmds = []
        snapshot = {}
        with tempfile.TemporaryDirectory() as tmp:
            src, home, components = Path(tmp) / "engine", Path(tmp) / "terminal", Path(tmp) / "components"
            src.mkdir()
            home.mkdir()
            (src / "CMakeLists.txt").write_text("", encoding="utf-8")

            def fake_run(cmd, *args, **kw):
                cmds.append([str(c) for c in cmd])
                if "--build" in cmd:
                    exe = src / f"build-{shape}" / shape_engine.exe_name(shape)
                    exe.parent.mkdir(parents=True, exist_ok=True)
                    exe.write_text("", encoding="utf-8")

            def fake_sp_run(cmd, *args, **kw):
                if "--version" in [str(c) for c in cmd]:
                    if probe_raises:
                        raise OSError("no version")
                    return SimpleNamespace(stdout=version_out, stderr="", return_value=0, returncode=0)
                raise AssertionError(f"unexpected subprocess.run: {cmd}")

            use_mock = mock.Mock(return_value={"status": "already", "folder": "x"})
            if pin_raises is not None:
                use_mock.side_effect = pin_raises
            verify_ctx = (mock.patch.object(ec, "verify", side_effect=RuntimeError("verify failed"))
                          if verify_raises else contextlib.nullcontext())
            with mock.patch.dict(os.environ, {"STRATA_COMPONENTS_DIR": str(components)}), \
                    mock.patch.object(setup, "engine_src", return_value=src), \
                    mock.patch.object(setup, "home", return_value=home), \
                    mock.patch.object(setup, "run", side_effect=fake_run), \
                    mock.patch.object(setup, "gpus", return_value=list(cards)), \
                    mock.patch.object(setup, "install_build_tools", tools), \
                    mock.patch.object(setup.shutil, "which", side_effect=lambda name: f"/usr/bin/{name}"), \
                    mock.patch.object(setup.sys, "platform", "linux"), \
                    mock.patch.object(setup.subprocess, "run", side_effect=fake_sp_run), \
                    mock.patch.object(setup, "source_version", return_value=source_version), \
                    mock.patch.object(targets, "host_platform", return_value="linux-x86_64"), \
                    mock.patch.object(updater, "detect_hardware", return_value={"backend": "cuda", "platform": "linux-x86_64"}), \
                    mock.patch.object(updater, "serving_now", return_value=[]), \
                    mock.patch.object(engine_library, "use_engine", use_mock), \
                    verify_ctx, \
                    contextlib.redirect_stdout(io.StringIO()):
                result = setup.build_shape_engine(shape, gpu, hip, 13, True)
            snapshot["result"] = str(result) if result else None
            snapshot["home"] = str(home)
            snapshot["components"] = str(components)
            home_dir = home / f"engine-{shape}"
            snapshot["home_exe"] = (home_dir / shape_engine.exe_name(shape)).is_file()
            snapshot["home_build"] = json.loads((home_dir / "BUILD.json").read_text(encoding="utf-8")) \
                if (home_dir / "BUILD.json").is_file() else None
            place = components / "shapes" / shape / "engine"
            pkgs = sorted(place.iterdir()) if place.is_dir() else []
            snapshot["packages"] = [p.name for p in pkgs]
            if pkgs and (pkgs[-1] / ec.MANIFEST).is_file():
                snapshot["manifest"] = json.loads((pkgs[-1] / ec.MANIFEST).read_text(encoding="utf-8"))
            snapshot["use_calls"] = [(c.args, c.kwargs) for c in use_mock.call_args_list]
        return snapshot

    def test_components_install_writes_hashed_manifest_and_returns_package(self):
        snap = self.components_build(shape_engine.INKLING_SHAPE, {"arch": 86, "archs": [86]},
                                    cards=[card(0, 86)])
        pkg_name = "0.2.34-linux-x86_64-cuda-local"
        self.assertEqual(snap["result"], f"{snap['components']}/shapes/inkling2/engine/{pkg_name}")
        self.assertEqual(snap["packages"], [pkg_name])
        self.assertTrue(snap["home_exe"])                                    # the home install is still made
        manifest = snap["manifest"]
        self.assertEqual(manifest["schema_version"], 2)
        self.assertEqual(manifest["id"], shape_engine.component_id("inkling2"))
        self.assertEqual(manifest["name"], manifest["id"])
        self.assertEqual(manifest["shape"], "inkling2")
        self.assertEqual(manifest["entrypoint"], "strata-inkling")
        self.assertEqual(manifest["version"], "0.2.34")
        self.assertEqual(manifest["platform"], "linux-x86_64")
        self.assertEqual(manifest["backend"], "cuda")
        self.assertEqual(manifest["archs"], ["sm_86"])
        self.assertEqual(manifest["min_driver"], {})
        self.assertIsNone(manifest["min_runtime"])
        self.assertEqual(manifest["build_id"], "local:0.2.34+local")
        self.assertIsNone(manifest["signature"])
        self.assertIs(manifest["local"], True)
        by_path = {f["path"]: f for f in manifest["files"]}
        self.assertIn("strata-inkling", by_path)
        self.assertEqual(by_path["strata-inkling"]["sha256"], hashlib.sha256(b"").hexdigest())
        self.assertEqual(by_path["strata-inkling"]["bytes"], 0)
        self.assertIn("BUILD.json", by_path)
        self.assertEqual(len(snap["use_calls"]), 1)
        args, _kwargs = snap["use_calls"][0]
        self.assertEqual(args[1], "shape:inkling2")
        self.assertEqual(args[2], pkg_name)
        self.assertEqual(str(args[0].components), snap["components"])

    def test_components_install_falls_back_when_probe_and_source_have_no_version(self):
        snap = self.components_build(shape_engine.INKLING_SHAPE, {"arch": 86, "archs": [86]},
                                    version_out="no version here\n", source_version="0")
        self.assertEqual(snap["result"], f"{snap['home']}/engine-inkling2")
        self.assertEqual(snap["packages"], [])
        self.assertEqual(snap["use_calls"], [])
        self.assertTrue(snap["home_exe"])
        self.assertEqual(snap["home_build"]["source"], "local")

    def test_components_install_falls_back_when_verify_fails(self):
        snap = self.components_build(shape_engine.INKLING_SHAPE, {"arch": 86, "archs": [86]},
                                    verify_raises=True)
        self.assertEqual(snap["result"], f"{snap['home']}/engine-inkling2")
        self.assertEqual(snap["packages"], [])
        self.assertEqual(snap["use_calls"], [])
        self.assertTrue(snap["home_exe"])

    def test_components_install_uses_source_version_when_probe_fails(self):
        snap = self.components_build(shape_engine.INKLING_SHAPE, {"arch": 86, "archs": [86]},
                                    probe_raises=True, source_version="0.2.34")
        self.assertEqual(snap["packages"], ["0.2.34-linux-x86_64-cuda-local"])
        self.assertEqual(snap["manifest"]["version"], "0.2.34")

    def test_components_install_keeps_package_when_pin_fails(self):
        snap = self.components_build(shape_engine.INKLING_SHAPE, {"arch": 86, "archs": [86]},
                                    pin_raises=RuntimeError("busy"))
        self.assertEqual(snap["packages"], ["0.2.34-linux-x86_64-cuda-local"])
        self.assertEqual(snap["result"], f"{snap['components']}/shapes/inkling2/engine/0.2.34-linux-x86_64-cuda-local")
        self.assertEqual(len(snap["use_calls"]), 1)

    def test_components_install_hip_uses_gfx_archs(self):
        snap = self.components_build(shape_engine.INKLING_SHAPE,
                                    {"arch": "gfx1200", "archs": ["gfx1200"]}, hip=True)
        self.assertEqual(snap["packages"], ["0.2.34-linux-x86_64-hip-local"])
        self.assertEqual(snap["manifest"]["backend"], "hip")
        self.assertEqual(snap["manifest"]["archs"], ["gfx1200"])

    def test_shape_engine_step_reads_component_manifest(self):
        setup.SHAPE_ENGINE.clear()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                pkg = Path(tmp) / "0.2.34-linux-x86_64-cuda-local"
                pkg.mkdir()
                (pkg / "strata-inkling").write_bytes(b"ELF")
                (pkg / ec.MANIFEST).write_text(json.dumps({
                    "schema_version": 2, "id": "strata-inkling", "name": "strata-inkling",
                    "version": "0.2.34", "platform": "linux-x86_64", "backend": "cuda",
                    "archs": ["sm_86"], "entrypoint": "strata-inkling", "shape": "inkling2",
                    "files": [], "signature": None, "local": True}), encoding="utf-8")
                setup.SHAPE_ENGINE["shape"] = "inkling2"
                a = SimpleNamespace(build=True, yes=True)
                with mock.patch.object(setup, "CONTROL", False), \
                        mock.patch.object(setup, "build_shape_engine", return_value=pkg), \
                        mock.patch.object(setup, "cuda_lib_dirs", return_value=[]):
                    _l, eng, meta, _libs, _g, _v = setup.shape_engine_step(
                        a, {"index": 0}, "none", hip=False)
                self.assertEqual(eng, pkg)
                self.assertEqual(meta["version"], "0.2.34")
                self.assertEqual(meta["source"], "local")
                self.assertNotIn("local_exe", setup.SHAPE_ENGINE)
                self.assertEqual(setup.engine_exe(eng), "component:strata-inkling")
        finally:
            setup.SHAPE_ENGINE.clear()

    def test_hip_passes_gpu_architectures_and_writes_build_json_9064(self):
        for shape in (shape_engine.INKLING_SHAPE, shape_engine.HY4_SHAPE, shape_engine.LING32_SHAPE):
            cfg, tools, meta = self.build_with_meta(
                shape, {"arch": "gfx1201", "archs": ["gfx1201"]},
                hip=True, cards=[card(0, "gfx1201"), card(1, "gfx1100")],
            )
            self.assertIn("-DCMAKE_HIP_ARCHITECTURES=gfx1201;gfx1100", cfg, shape)
            self.assertEqual(meta.get("archs"), ["gfx1201", "gfx1100"], shape)
            tools.assert_not_called()
            if shape == shape_engine.LING32_SHAPE:
                self.assertIn("-DLING32_HIP=ON", cfg)
                self.assertIn("-DLING32_HIP_ARCH=gfx1201;gfx1100", cfg)


if __name__ == "__main__":
    unittest.main()
