"""Unit and Textual TUI tests for #10925: deleting local model files from disk via TUI."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

TERMINAL_DIR = Path(__file__).resolve().parents[2]
if str(TERMINAL_DIR) not in sys.path:
    sys.path.insert(0, str(TERMINAL_DIR))

from strata_control import model_delete  # noqa: E402


class ModelDeleteControlTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.data = self.root / "strata_data"
        (self.data / "models").mkdir(parents=True)
        (self.data / "packs").mkdir(parents=True)
        self.install = self.root / "install"
        self.install.mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    def _write_cfg(self, name: str, args: list[str], extra: dict | None = None) -> Path:
        cfg = {"model_name": name, "arch": "qwen4exp_q4_lite", "args": args}
        if extra:
            cfg.update(extra)
        p = self.install / f"strata-{name}.json"
        p.write_text(json.dumps(cfg), encoding="utf-8")
        return p

    def test_deletes_managed_shards_pack_and_sidecars_and_prunes_empty_subdir(self):
        mdir = self.data / "models" / "qwen4" / "UD-Q4_K_XL"
        mdir.mkdir(parents=True)
        s1 = mdir / "Qwen4-00001-of-00002.gguf"
        s2 = mdir / "Qwen4-00002-of-00002.gguf"
        s1.write_bytes(b"a" * 4096)
        s2.write_bytes(b"b" * 2048)
        (mdir / (s1.name + ".done")).write_text("ok", encoding="utf-8")
        pdir = self.data / "packs" / "qwen4-ud-q4"
        pdir.mkdir(parents=True)
        (pdir / "experts.bin").write_bytes(b"c" * 1024)
        cfg = self._write_cfg("qwen4-ud-q4", ["--native", str(s1), "--pack", str(pdir)])

        plan = model_delete.plan_delete(cfg, all_configs=[cfg])
        self.assertTrue(plan["can_delete_disk"])
        self.assertGreaterEqual(plan["disk_bytes"], 4096 + 2048 + 1024)

        res = model_delete.apply_delete(plan, delete_files=True, running_check=lambda _p: False)
        self.assertFalse(s1.exists())
        self.assertFalse(s2.exists())
        self.assertFalse((mdir / (s1.name + ".done")).exists())
        self.assertFalse(pdir.exists())
        self.assertFalse(cfg.exists())
        self.assertFalse(mdir.exists())  # empty model subdir pruned
        self.assertTrue((self.data / "models").is_dir())  # root models/ preserved
        self.assertTrue((self.data / "packs").is_dir())   # root packs/ preserved
        self.assertGreaterEqual(res["bytes_freed"], 4096 + 2048 + 1024)

    def test_keeps_shared_files_used_by_another_installed_model(self):
        mdir = self.data / "models" / "qwen4"
        mdir.mkdir(parents=True)
        w_a = mdir / "Compact.strata"
        w_b = mdir / "Balanced.strata"
        shared_ple = mdir / "PLE.gguf"
        w_a.write_bytes(b"a" * 2048)
        w_b.write_bytes(b"b" * 2048)
        shared_ple.write_bytes(b"p" * 1024)
        cfg_a = self._write_cfg("qwen4-compact", ["--native", str(w_a), "--ple-gguf", str(shared_ple)])
        cfg_b = self._write_cfg("qwen4-balanced", ["--native", str(w_b), "--ple-gguf", str(shared_ple)])

        plan = model_delete.plan_delete(cfg_a, all_configs=[cfg_a, cfg_b])
        self.assertTrue(plan["can_delete_disk"])
        self.assertIn(shared_ple, plan["kept_shared"])
        model_delete.apply_delete(plan, delete_files=True, running_check=lambda _p: False)
        self.assertFalse(w_a.exists())
        self.assertTrue(w_b.exists())
        self.assertTrue(shared_ple.exists())

    def test_never_deletes_custom_external_or_hf_cache_weights(self):
        ext = self.root / "my_external_weights" / "model.gguf"
        ext.parent.mkdir(parents=True)
        ext.write_bytes(b"x" * 2048)
        cfg = self._write_cfg("custom-one", ["--native", str(ext)], extra={"custom_model": True, "display_name": "My Build"})
        plan = model_delete.plan_delete(cfg, all_configs=[cfg])
        self.assertFalse(plan["can_delete_disk"])
        self.assertIn(ext, plan["kept_external"])
        model_delete.apply_delete(plan, delete_files=True, running_check=lambda _p: False)
        self.assertTrue(ext.is_file())   # external file preserved
        self.assertFalse(cfg.exists())   # only config removed

        hf_file = self.root / "hf" / "models--org--repo" / "snapshots" / "abc" / "model.gguf"
        hf_file.parent.mkdir(parents=True)
        hf_file.write_bytes(b"h" * 2048)
        cfg_hf = self._write_cfg("hf-ref", ["--native", str(hf_file)])
        plan_hf = model_delete.plan_delete(cfg_hf, all_configs=[cfg_hf], managed_roots=[self.root / "hf"])
        self.assertFalse(plan_hf["can_delete_disk"])
        self.assertTrue(hf_file.is_file())

    def test_refuses_disk_delete_while_model_is_running(self):
        mdir = self.data / "models" / "qwen4"
        mdir.mkdir(parents=True)
        w = mdir / "Compact.strata"
        w.write_bytes(b"a" * 1024)
        cfg = self._write_cfg("qwen4-compact", ["--native", str(w)])
        plan = model_delete.plan_delete(cfg, all_configs=[cfg])
        with self.assertRaises(model_delete.ModelDeleteError):
            model_delete.apply_delete(plan, delete_files=True, running_check=lambda _p: True)
        self.assertTrue(w.is_file())
        self.assertTrue(cfg.is_file())


if __name__ == "__main__":
    unittest.main()
