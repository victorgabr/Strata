"""Terminal contract checks that run without model weights or a GPU."""

import contextlib
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from strata_cli.cli import main
from strata_cli.client import (card_link, normalize_legacy, normalize_status_only,
                               sanitize_telemetry, server_url)
from strata_cli.render import display_width, field, render_view, safe
from serve.server import (configure_batch_telemetry_env, parse_batch_window_sample,
                          parse_engine_stage_line, read_engine_stage_log, visible_device_order)


def four_gpu_snapshot():
    metrics = {
        "time": 1_790_000_000.0,
        "engine": {"model": "test-model", "batch_groups": 4},
        "live": {"parallel": 8, "running": 6, "queued": 5, "waiting": 2,
                 "slots": [{"slot": i, "group": i // 2, "state": "decoding" if i < 6 else "idle",
                            "prompt_tokens": 400 + i, "generated": i * 10} for i in range(8)]},
        "hardware_static": {"gpu_count": 4, "gpu_name": "aggregate"},
        "hardware": {"gpu_mem_used": 1000,
                     "gpus": [{"index": i, "name": f"GPU-{i}", "mem_used": 12 * 2**30,
                               "mem_total": 24 * 2**30, "util": 50 + i, "temp": 60 + i,
                               "power": 200 + i} for i in range(4)]},
        "requests": [{"finish": "stop", "prompt_tokens": 100, "output_tokens": 20}],
        "totals": {"requests": 1, "output_tokens": 20},
    }
    status = {"service": "strata", "model": "test-model", "loaded": True,
              "concurrency": {"serving": 8}, "started": 1_789_999_000}
    return normalize_legacy(metrics, status)


class ContractTests(unittest.TestCase):
    def test_model_vision_is_preserved_only_when_reported_as_a_boolean(self):
        for enabled in (True, False, 1, "true", None):
            with self.subTest(enabled=enabled):
                status = {"model": "vision-model", "vision": {"enabled": enabled}}
                for snapshot in (normalize_status_only(status), normalize_legacy({}, status)):
                    model = sanitize_telemetry(snapshot)["model"]
                    self.assertEqual(model["id"], "vision-model")
                    if isinstance(enabled, bool):
                        self.assertIs(model["vision"], enabled)
                    else:
                        self.assertNotIn("vision", model)
        self.assertNotIn("vision", sanitize_telemetry({"model": {"vision": "true"}})["model"])

    def test_display_cells_preserve_wide_and_combining_clusters(self):
        self.assertEqual(safe("漢字", 3), "漢")
        self.assertEqual(display_width(safe("漢字", 3)), 2)
        self.assertEqual(safe("x\u0338Y", 1), "x\u0338")
        self.assertEqual(display_width(safe("x\u0338Y", 1)), 1)
        self.assertEqual(safe("🇭🇷next", 1), "")
        self.assertEqual(safe("🇭🇷next", 2), "🇭🇷")
        self.assertEqual(safe("👩‍💻next", 2), "👩‍💻")
        self.assertEqual(safe("\u202e漢", 2), "漢")
        self.assertEqual(display_width(field("漢A", 4)), 4)
        self.assertEqual(field("漢A", 4), "漢A ")
        snapshot = four_gpu_snapshot()
        snapshot["devices"][0]["name"] = "漢字GPUx\u0338"
        snapshot["work"]["requests"] = [{"id": "漢字reqx\u0338", "state": "decoding",
                                         "slot": 0, "group": 0, "generated": 3}]
        for width, height in ((110, 30), (80, 24), (60, 16), (40, 12)):
            with self.subTest(width=width):
                for name in ("hardware", "serving", "requests"):
                    view = render_view(snapshot, name, width, height)
                    self.assertTrue(all(display_width(line) <= width for line in view.splitlines()), name)

    def test_batch_telemetry_opt_in_and_explicit_disable_are_reversible(self):
        env = {"STRATA_BATCH_TELEMETRY": "1"}
        configure_batch_telemetry_env(env, {}, None)
        self.assertEqual(env["STRATA_BATCH_TELEMETRY"], "1")
        configure_batch_telemetry_env(env, {"batch_telemetry": False}, None)
        self.assertNotIn("STRATA_BATCH_TELEMETRY", env)
        configure_batch_telemetry_env(env, {"batch_telemetry": False}, True)
        self.assertEqual(env["STRATA_BATCH_TELEMETRY"], "1")
        configure_batch_telemetry_env(env, {"batch_telemetry": True}, False)
        self.assertNotIn("STRATA_BATCH_TELEMETRY", env)

    def test_batch_window_sample_distinguishes_processed_rows_from_active_slots(self):
        self.assertEqual(parse_batch_window_sample("BSTAT 3 18 9 1000\n"),
                         {"windows": 3, "processed_rows": 18, "active_rows": 9, "elapsed_ms": 1000})
        for invalid in ("BSTAT 0 2 1 100", "BSTAT 1 9 1 100", "BSTAT 1 4 5 100", "BSTAT 2 2 0 100",
                        "BSTAT 1 1 1 0", "BSTAT 1 1 1 extra", "BSTAT " + "9" * 100):
            self.assertIsNone(parse_batch_window_sample(invalid))
        sample = four_gpu_snapshot()
        sample["work"].update(batch_sample_windows=3, batch_sample_rows=18,
                              batch_sample_active_rows=9, batch_sample_span_s=1.0,
                              batch_sample_age_s=1.5,
                              effective_rows_window=999)
        sample["quality"]["batch_window_rows"] = "measured"
        clean = sanitize_telemetry(sample)
        self.assertEqual(clean["work"]["effective_rows_window"], 6.0)
        self.assertEqual(clean["work"]["batch_active_rows_window"], 3.0)
        self.assertEqual(clean["quality"]["batch_window_rows"], "measured")
        self.assertEqual(clean["quality"]["batch_window_source"], "engine_bstat")
        serving = render_view(clean, "serving", 110, 30)
        self.assertIn("6.0 processed / 3.0 active", serving)
        sample["work"]["batch_sample_rows"] = 25
        rejected = sanitize_telemetry(sample)
        self.assertIsNone(rejected["work"]["effective_rows_window"])
        self.assertEqual(rejected["quality"]["batch_window_rows"], "unavailable")

    def test_engine_stage_log_is_bounded_and_reports_only_valid_final_ranges(self):
        line = ("strata serve: layer split: layers 0-11 (CUDA0), 12-23 (CUDA1), "
                "24-35 (CUDA2), 36-47 (CUDA3), one hand-off per window")
        self.assertEqual([row["layer_start"] for row in parse_engine_stage_line(line)], [0, 12, 24, 36])
        for bad in (line.replace("12-23", "13-23"), line.replace("CUDA3", "CUDA99"),
                    line.replace("0-11", "0" * 6000 + "-11"),
                    line.replace("one hand-off per window", "unverified")):
            self.assertIsNone(parse_engine_stage_line(bad))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "engine.log"
            path.write_text(line + "\n", encoding="utf-8")
            offset = path.stat().st_size
            self.assertEqual(read_engine_stage_log(str(path), offset), [])
            with path.open("a", encoding="utf-8") as target:
                target.write("INFO engine=0.1.42\n" + line + "\nREADY 4096 stop\n")
            self.assertEqual(len(read_engine_stage_log(str(path), offset)), 4)
            self.assertEqual(read_engine_stage_log(str(path), offset, limit=12), [])
        cuda_env = {"CUDA_VISIBLE_DEVICES": "2,0,3,1", "CUDA_DEVICE_ORDER": "PCI_BUS_ID"}
        self.assertEqual(visible_device_order(cuda_env, "cuda"), [2, 0, 3, 1])
        self.assertEqual(visible_device_order({"CUDA_VISIBLE_DEVICES": "2,0,3,1"}, "cuda"), [])
        self.assertEqual(visible_device_order({"HIP_VISIBLE_DEVICES": "1,0"}, "hip"), [1, 0])
        self.assertEqual(visible_device_order({**cuda_env, "CUDA_VISIBLE_DEVICES": "2,2"}, "cuda"), [])
        self.assertEqual(visible_device_order({**cuda_env, "CUDA_VISIBLE_DEVICES": "9" * 6000}, "cuda"), [])
        self.assertEqual(visible_device_order({"CUDA_VISIBLE_DEVICES": "2,0"}, "sycl"), [])

    def test_reported_stage_ranges_render_and_invalid_remote_map_is_rejected(self):
        s = four_gpu_snapshot()
        s["topology"] = {"mode": "layer split (engine reported)", "resolved": True,
                         "source": "engine_start_log", "stages": [
                             {"stage": i, "layer_start": i * 12, "layer_end": i * 12 + 11,
                              "engine_ordinal": i, "device_index": i} for i in range(4)]}
        clean = sanitize_telemetry(s)
        self.assertTrue(clean["topology"]["resolved"])
        engine = render_view(clean, "engine", 80, 24)
        device = render_view(clean, "hardware", 80, 24, selected=3, detail=True)
        wide = render_view(clean, "serving", 110, 30)
        self.assertIn("Stage 3  Engine GPU 3  Device 3  Layers 36-47", engine)
        self.assertIn("Stage/layers 3:36-47 [engine log]", device)
        self.assertIn("GPU 3: 36-47", wide)
        s["topology"]["stages"][1]["layer_start"] = 13
        rejected = sanitize_telemetry(s)
        self.assertEqual(rejected["topology"]["stages"], [])
        self.assertFalse(rejected["topology"]["resolved"])
        self.assertEqual(rejected["quality"]["placement"], "unavailable")

    def test_remote_url_requires_tls_and_no_embedded_credentials(self):
        for url in ("http://example.com:8080", "https://key@example.com", "https://example.com/v1",
                    "https://example.com/#fragment"):
            with self.assertRaises(ValueError, msg=url):
                server_url(url)
        self.assertEqual(server_url("http://127.0.0.1:8080/"), "http://127.0.0.1:8080")

    def test_parallel_fields_do_not_invent_window_metrics(self):
        s = four_gpu_snapshot()
        self.assertEqual(len(s["devices"]), 4)
        self.assertEqual(s["work"]["groups"], 4)
        self.assertEqual(s["work"]["active"], 6)
        self.assertEqual(s["work"]["occupied_slots"], 6)
        self.assertEqual(s["work"]["queued"], 5)
        self.assertIsNone(s["work"]["effective_rows_window"])
        self.assertIsNone(s["work"]["slots_requested"])
        self.assertIsNone(s["topology"]["mode"])
        serving = render_view(s, "serving", 110, 30)
        self.assertIn("GPU 3", serving)
        self.assertIn("group 3", serving)
        self.assertIn("rows/window --", serving)
        self.assertIn("Engine waiting 2", serving)
        self.assertIn("Slots occupied 6/8", serving)
        self.assertIn("Stage/layer mapping unavailable", serving)
        self.assertNotIn("aggregate", serving)
        s["work"]["requests"] = [{"id": "queued-1", "state": "queued", "queued_at": 1_790_000_000.0,
                                   "slot": None, "group": None, "prompt_tokens": 512}]
        requests = render_view(s, "serving", 80, 24, serving_pane="requests")
        groups = render_view(s, "serving", 80, 24, serving_pane="groups")
        request_view = render_view(s, "requests", 80, 24)
        self.assertIn("queued-1", requests)
        self.assertIn("group 3", groups)
        last_group = render_view(s, "serving", 80, 24, serving_pane="groups", selected=7)
        self.assertIn("slot 7", last_group)
        self.assertIn("group 3", last_group)
        self.assertIn("queued-1", request_view)
        s["work"]["requests"] = [{"id": f"r{i:02d}", "state": "queued" if i > 5 else "decoding",
                                   "queued_at": 1_790_000_000.0} for i in range(11)]
        scrolled = render_view(s, "serving", 80, 24, serving_pane="requests", selected=10)
        self.assertIn("r10", scrolled)
        self.assertIn("queued", scrolled)

    def test_occupied_slot_count_requires_complete_report(self):
        metrics = {"live": {"slots": [{"slot": i, "state": "decoding" if i < 6 else "idle"}
                                         for i in range(8)]}}
        status = {"concurrency": {"serving": 8}}
        complete = normalize_legacy(metrics, status)
        self.assertEqual(complete["work"]["occupied_slots"], 6)
        complete["work"]["occupied_slots"] = 99
        self.assertEqual(sanitize_telemetry(complete)["work"]["occupied_slots"], 6)
        metrics["live"]["slots"] = metrics["live"]["slots"][:-1]
        partial = normalize_legacy(metrics, status)
        self.assertIsNone(partial["work"]["occupied_slots"])
        partial["work"]["occupied_slots"] = 6
        self.assertIsNone(sanitize_telemetry(partial)["work"]["occupied_slots"])
        metrics["live"]["slots"].append({"slot": 0, "state": "decoding"})
        self.assertIsNone(normalize_legacy(metrics, status)["work"]["occupied_slots"])
        metrics["live"]["slots"] = [{"slot": i, "state": "decoding"} for i in range(70)]
        status["concurrency"]["serving"] = 70
        self.assertEqual(len(normalize_legacy(metrics, status)["work"]["slots"]), 64)
        self.assertIsNone(normalize_legacy(metrics, status)["work"]["occupied_slots"])

    def test_admission_pressure_is_preserved_in_monitor_contract(self):
        s = four_gpu_snapshot()
        s["work"].update(admission_reserved=8, admission_limit=8, max_queue=0,
                         admission_rejected=3, oldest_queue_s=0, client_disconnect_cancels=2)
        clean = sanitize_telemetry(s)
        self.assertEqual(clean["work"]["max_queue"], 0)
        display = render_view(clean, "serving", 110, 30)
        self.assertIn("Admission 8/8", display)
        self.assertIn("Queue cap 0", display)
        self.assertIn("Rejected 3", display)
        self.assertIn("Disconnect cancels 2", display)

    def test_wide_parallel_layout_keeps_no_slot_requests_visible(self):
        s = four_gpu_snapshot()
        s["work"]["requests"] = [
            {"id": f"r{i:02d}", "state": "decoding" if i < 8 else "admitted",
             "slot": i if i < 8 else None, "group": i // 2 if i < 8 else None}
            for i in range(12)]
        display = render_view(s, "serving", 110, 30)
        self.assertIn("r11", display)
        self.assertIn("more requests", display)

    def test_parallel_prompt_progress_and_frozen_queue_age(self):
        s = four_gpu_snapshot()
        s["work"]["requests"] = [
            {"id": "reading-1", "state": "reading", "slot": 0, "group": 0,
             "queued_at": 1_789_999_998.0, "admitted_at": 1_789_999_999.0,
             "prompt_tokens": 1000, "prompt_read": 250, "generated": 0},
            {"id": "queued-2", "state": "queued", "slot": None, "group": None,
             "queued_at": 1_789_999_995.0, "admitted_at": None,
             "prompt_tokens": 900, "prompt_read": None, "generated": None},
        ]
        for width, height, pane in ((110, 30, "devices"), (80, 24, "requests"), (40, 12, "requests")):
            shown = render_view(s, "serving", width, height, serving_pane=pane)
            self.assertIn("read 250 new", shown)
            self.assertLessEqual(len(shown.splitlines()), height)
            self.assertTrue(all(len(line) <= width for line in shown.splitlines()))
        with mock.patch("strata_cli.render.time.time", return_value=1_800_000_000.0):
            shown = render_view(s, "serving", 80, 24, serving_pane="requests")
        self.assertIn("wait 5.0 s", shown)
        self.assertIn("wait 1.0 s", shown)
        small = render_view(s, "requests", 40, 12, selected=1)
        self.assertIn("queued-2", small)
        self.assertIn("Pre-admit 5", small)
        detail = render_view(s, "serving", 80, 24, serving_pane="requests", detail=True)
        self.assertIn("REQUEST DETAIL", detail)
        self.assertIn("Prompt 1,000 tokens", detail)
        self.assertIn("First engine token --", detail)
        self.assertNotIn("prompt body", detail.lower())
        fitted = render_view(s, "serving", 78, 22, serving_pane="requests", detail=True)
        self.assertIn("First engine token --", fitted)
        self.assertIn("Sample age", fitted)
        self.assertIn("q quit", fitted)
        filtered = render_view(s, "serving", 110, 30, filter_text="queued-2")
        self.assertIn("queued-2", filtered)
        self.assertNotIn("reading-1", filtered)
        compact_detail = render_view(s, "serving", 60, 16, serving_pane="requests", selected=1, detail=True)
        self.assertIn("queued-2", compact_detail)
        self.assertIn("Wait 5.0 s", compact_detail)
        s["work"]["requests"][0]["first_engine_token_s"] = 1.234
        self.assertIn("First engine token 1.234 s", render_view(s, "serving", 80, 24,
                                                                serving_pane="requests", detail=True))
        s["recent"] = [{"finish": "stop", "first_engine_token_s": 1.234}]
        self.assertIn("First engine token 1.234 s", render_view(s, "overview", 80, 24))
        self.assertIn("First engine token 1.234 s", render_view(s, "serving", 110, 30))

    def test_small_layout_and_untrusted_text(self):
        s = four_gpu_snapshot()
        s["model"]["id"] = "\x1b[2Jfake\u202emodel"
        for width, height in ((110, 30), (80, 24), (60, 16), (40, 12)):
            output = render_view(s, "overview", width, height)
            self.assertNotIn("\x1b", output)
            self.assertNotIn("\u202e", output)
            self.assertLessEqual(len(output.splitlines()), height)
            self.assertTrue(all(len(line) <= width for line in output.splitlines()))
            if (width, height) == (40, 12):
                self.assertEqual(output.count("More: strata status --json"), 1)

    def test_recent_request_detail_scrolls_and_wide_serving_tabs_select_panes(self):
        s = four_gpu_snapshot()
        s["work"]["requests"] = [{"id": "live-1", "state": "decoding", "slot": 0, "group": 0}]
        s["recent"] = [{"id": f"done-{i:02d}", "finish": "stop", "prompt_tokens": 100 + i,
                        "reused": i, "output_tokens": 12, "duration_s": 1.25,
                        "prompt_ms": 200, "decode_ms": 400, "first_engine_token_s": 0.7}
                       for i in range(20)]
        wide_requests = render_view(s, "serving", 110, 30, serving_pane="requests")
        wide_groups = render_view(s, "serving", 110, 30, serving_pane="groups", selected=7)
        self.assertIn("Pane: Requests", wide_requests)
        self.assertIn("live-1", wide_requests)
        self.assertIn("Pane: Groups", wide_groups)
        self.assertIn("slot 7", wide_groups)
        for width, height in ((60, 16), (40, 12)):
            devices = render_view(s, "serving", width, height, serving_pane="devices")
            requests = render_view(s, "serving", width, height, serving_pane="requests")
            groups = render_view(s, "serving", width, height, serving_pane="groups", selected=7)
            self.assertIn("GPU 0", devices)
            self.assertIn("live-1", requests)
            self.assertIn("slot 7", groups)
        detail = render_view(s, "requests", 80, 24, selected=17, detail=True)
        self.assertIn("done-16", detail)
        self.assertIn("RECENT REQUEST DETAIL", detail)
        self.assertIn("First engine token 0.700 s", detail)
        self.assertIn("Sample age", detail)
        self.assertLessEqual(len(detail.splitlines()), 24)
        self.assertTrue(all(len(line) <= 80 for line in detail.splitlines()))
        small = render_view(s, "requests", 40, 12, selected=17, detail=True)
        self.assertIn("done-16", small)
        self.assertIn("Engine first 0.70 s", small)
        self.assertIn("Prompt 116", small)
        s["work"]["requests"] = []
        only_recent = render_view(s, "requests", 40, 12, selected=0, detail=True)
        self.assertIn("done-00", only_recent)
        self.assertIn("Engine first 0.70 s", only_recent)

    def test_device_and_slot_details_fit_standard_and_compact_views(self):
        s = four_gpu_snapshot()
        s["work"]["slots"][7]["request_id"] = "request-7"
        for view, pane, width, height, selected, marker in (
            ("serving", "devices", 80, 24, 3, "GPU 3"),
            ("serving", "groups", 80, 24, 7, "Slot 7"),
            ("hardware", "devices", 80, 24, 3, "GPU 3"),
            ("serving", "devices", 60, 16, 3, "GPU 3"),
            ("serving", "groups", 40, 12, 7, "slot 7"),
            ("hardware", "devices", 40, 12, 3, "GPU 3"),
        ):
            with self.subTest(view=view, pane=pane, width=width):
                display = render_view(s, view, width, height, serving_pane=pane,
                                      selected=selected, detail=True)
                self.assertIn(marker, display)
                self.assertLessEqual(len(display.splitlines()), height)
                self.assertTrue(all(len(line) <= width for line in display.splitlines()))
                self.assertIn("q quit", display)
                if width == 80:
                    self.assertIn("DETAIL  (read only)", display)
                    self.assertIn("Sample age", display)
        device = render_view(s, "serving", 80, 24, serving_pane="devices", selected=3, detail=True)
        slot = render_view(s, "serving", 80, 24, serving_pane="groups", selected=7, detail=True)
        self.assertIn("Stage/layer mapping unavailable", device)
        self.assertIn("Request request-7", slot)
        self.assertIn("not a GPU assignment", slot)

    def test_each_card_keeps_its_own_pcie_link_into_the_snapshot(self):
        """The detail page names the link of the card you selected, so a row's own link has to survive both ways in:
        it used to be dropped, so an x4 card could only ever read as one card's number."""
        links = ((5, 8), (5, 4), (None, None), (None, None))
        sample = four_gpu_snapshot()
        for row, (gen, width) in zip(sample["devices"], links):
            row["pcie_gen"] = row["pcie_gen_max"] = gen
            row["pcie_width"] = width
        self.assertEqual([card_link(row) for row in sanitize_telemetry(sample)["devices"]],
                         ["Gen5 x8", "Gen5 x4", "", ""])
        raw = {"hardware": {"gpus": [{"index": i, "name": f"GPU-{i}", "pcie_gen": g, "pcie_gen_max": g,
                                      "pcie_width": w} for i, (g, w) in enumerate(links)]}}
        self.assertEqual([card_link(row) for row in normalize_legacy(raw, {})["devices"]],
                         ["Gen5 x8", "Gen5 x4", "", ""])

    def test_a_capped_card_and_its_own_power_ceiling_survive_the_snapshot(self):
        """A card running at x8 under one at x16 needs its own pair, and the card you selected needs its own power
        ceiling: the tile above the cards adds the two ceilings together, so a row that loses `power_limit` leaves the
        detail page with no number to compare the card's watts against."""
        capped = ((5, 8, 16, 180.0), (5, 4, 4, 170.0), (None, None, None, None), (None, None, None, None))
        sample = four_gpu_snapshot()
        for row, (gen, width, cap, limit) in zip(sample["devices"], capped):
            row["pcie_gen"] = row["pcie_gen_max"] = gen
            row["pcie_width"], row["pcie_width_max"], row["power_limit"] = width, cap, limit
        rows = sanitize_telemetry(sample)["devices"]
        self.assertEqual([card_link(r) for r in rows], ["Gen5 x8 of x16", "Gen5 x4", "", ""])
        self.assertEqual([r["power_limit"] for r in rows], [180.0, 170.0, None, None])
        raw = {"hardware": {"gpus": [{"index": i, "name": f"GPU-{i}", "pcie_gen": g, "pcie_width": w,
                                      "pcie_width_max": c, "power_limit": p}
                                     for i, (g, w, c, p) in enumerate(capped[:2])]}}
        rows = normalize_legacy(raw, {})["devices"]
        self.assertEqual([card_link(r) for r in rows], ["Gen5 x8 of x16", "Gen5 x4"])
        self.assertEqual([r["power_limit"] for r in rows], [180.0, 170.0])
        old = normalize_legacy({"hardware_static": {"gpu_count": 1, "gpu_name": "NVIDIA GeForce RTX 5060 Ti"},
                                "hardware": {"gpu_pcie_gen": 5, "gpu_pcie_width": 8, "gpu_pcie_width_max": 16,
                                             "gpu_power_limit": 180.0}}, {})
        self.assertEqual(card_link(old["devices"][0]), "Gen5 x8 of x16")      # an old server: one row, both numbers
        self.assertEqual(old["devices"][0]["power_limit"], 180.0)

    def test_wide_serving_scrolls_to_selected_device(self):
        s = four_gpu_snapshot()
        s["devices"] = [{"index": i, "name": f"Card-{i}", "mem_used": 8 * 2**30,
                         "mem_total": 24 * 2**30, "util": i, "temp": 40 + i,
                         "power": 100 + i} for i in range(16)]
        display = render_view(s, "serving", 110, 30, selected=15)
        self.assertIn("> GPU 15", display)
        self.assertIn("GPU SENSORS  (", display)
        self.assertIn("q quit", display)
        self.assertLessEqual(len(display.splitlines()), 30)

    def test_zero_is_not_unknown(self):
        s = normalize_legacy({"live": {"queued": 0, "tok_s": 0}, "hardware": {},
                              "totals": {"requests": 0}}, {"concurrency": {"serving": 1}})
        self.assertEqual(s["work"]["queued"], 0)
        self.assertEqual(s["rates"]["answer_tok_s"], 0)
        self.assertIsNone(s["rates"]["prefill_tok_s"])

    def test_v1_snapshot_excludes_unknown_and_untrusted_content(self):
        clean = sanitize_telemetry({"schema_version": 1, "secret": "do not render",
                                    "model": {"id": "\x1b[2Jmodel", "prompt": "private"},
                                    "work": {"slots": [{"slot": 0, "state": "decoding",
                                                        "prompt": "private"}],
                                             "requests": [{"id": "req-1", "state": "queued",
                                                           "first_engine_token_s": float("nan"),
                                                           "input": "private"}]},
                                    "rates": {"answer_tok_s": float("nan")}})
        serialized = json.dumps(clean)
        self.assertNotIn("private", serialized)
        self.assertNotIn("do not render", serialized)
        self.assertNotIn("\x1b", serialized)
        self.assertIsNone(clean["rates"]["answer_tok_s"])
        self.assertIsNone(clean["work"]["requests"][0]["first_engine_token_s"])

    def test_activity_feed_is_bounded_redacted_and_visible_at_terminal_sizes(self):
        raw = four_gpu_snapshot()
        raw["activity"] = {"last_seq": 70, "events": [
            {"seq": i, "at": 1_790_000_000.0, "request_id": f"{i:012x}",
             "event": "finished", "outcome": "stop", "prompt": "private"}
            for i in range(1, 71)
        ]}
        raw["activity"]["events"][-1]["event"] = "\x1b[2Jforged"
        clean = sanitize_telemetry(raw)
        self.assertTrue(clean["activity"]["available"])
        self.assertLessEqual(len(clean["activity"]["events"]), 32)
        self.assertNotIn("private", json.dumps(clean))
        self.assertNotIn("forged", json.dumps(clean))
        self.assertEqual(clean["activity"]["events"][-1]["seq"], 69)
        for width, height in ((110, 30), (80, 24), (60, 16), (40, 12)):
            display = render_view(clean, "logs", width, height)
            self.assertIn("activity", display)
            self.assertIn("finished", display)
            self.assertNotIn("private", display)
            self.assertNotIn("\x1b", display)
            self.assertLessEqual(len(display.splitlines()), height)
            self.assertTrue(all(len(line) <= width for line in display.splitlines()))
        legacy = render_view(four_gpu_snapshot(), "logs", 80, 24)
        self.assertIn("unavailable", legacy)
        raw["activity"] = {"last_seq": [], "events": [{"event": []}]}
        self.assertFalse(sanitize_telemetry(raw)["activity"]["available"])

    def test_cli_rejects_invalid_serve_flags_before_loading_engine(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(["serve", "--profile", "missing.json", "--parallel", "0"]), 2)

    def test_offline_server_rejects_remote_image_before_fetch(self):
        from serve.server import ByteTokenizer, ChatTemplate, MockEngine, Service
        tok = ByteTokenizer()
        svc = Service(MockEngine(tok, "ok"), tok,
                      ChatTemplate(Path(__file__).resolve().parents[2] / "serve/chat_template.jinja"))
        svc.offline = True
        messages = [{"role": "user", "content": [{"type": "image", "source": "https://example.com/p.png"}]}]
        with self.assertRaisesRegex(ValueError, "offline mode cannot download"):
            svc.prepare(messages, [], {})

    def test_direct_server_remote_bind_without_key_reaches_engine_load(self):
        # no early exit over the key any more: every way of saying "no key" gets past the key check
        import serve.server as server
        cases = [('{"args":[]}', []), ('{"args":[],"api_key":"none"}', []), ('{"args":[]}', ["--no-api-key"]),
                 ('{"args":[]}', ["--api-key", "none"])]
        for body, extra in cases:
            with tempfile.TemporaryDirectory() as directory:
                profile = Path(directory) / "model.json"
                profile.write_text(body, encoding="utf-8")
                err = io.StringIO()
                with mock.patch.dict(os.environ, {}, clear=True), contextlib.redirect_stderr(err):
                    with self.assertRaises(SystemExit):
                        server.main(["--engine", "strata", "--config", str(profile),
                                     "--host", "0.0.0.0", "--port", "0", *extra])
                self.assertIn("tokenizer is missing", err.getvalue(), (body, extra))   # past the key check, stopped later

    def test_code_run_uses_missing_component_exit_until_shared_harness_arrives(self):
        output = io.StringIO()
        with redirect_stdout(output):
            code = main(["code", "run", "--prompt-file", "task.md", "--policy", "policy.json",
                         "--output", "jsonl"])
        self.assertEqual(code, 5)
        self.assertEqual(json.loads(output.getvalue())["error"]["code"], 5)


if __name__ == "__main__":
    unittest.main()
