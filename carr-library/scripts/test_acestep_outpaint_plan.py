#!/usr/bin/env python3
"""Synthetic qualification-plan and multi-window checkpoint chain tests."""
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import wave

import acestep_turbo_outpaint_qualification as q


class OutpaintPlanTests(unittest.TestCase):
    def test_windows_network_boundary_requires_venv_and_offline_policy(self):
        a = SimpleNamespace(parent_netns=None, blocked_ip="8.8.8.8", root=Path(sys.prefix))
        env = dict(TORCH_FORCE_WEIGHTS_ONLY_LOAD="1", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
        with patch.object(q.sys, "platform", "win32"), patch.dict(q.os.environ, env, clear=True), patch("acestep_windows_qualification.require_blocked", return_value={"status": "BLOCKED"}) as blocked:
            receipt = q.network_boundary(a)
            self.assertFalse(receipt["network_isolated"])
            self.assertEqual(receipt["network_scope"], "windows-scoped-program-block")
            self.assertEqual(receipt["scoped_outbound_block_probe"]["status"], "BLOCKED")
            blocked.assert_called_once_with(a.blocked_ip)
            for key, value in (("parent_netns", "linux"), ("blocked_ip", None), ("root", a.root / "wrong")):
                with self.subTest(key=key), patch.object(a, key, value), self.assertRaises(RuntimeError):
                    q.network_boundary(a)
            for key in env:
                with self.subTest(key=key), patch.dict(q.os.environ, {key: "0"}), self.assertRaises(RuntimeError):
                    q.network_boundary(a)
            self.assertEqual(blocked.call_count, 1)

    def test_linux_network_boundary_requires_distinct_namespace(self):
        a = SimpleNamespace(parent_netns="net:[1]", blocked_ip=None, root=Path(sys.prefix))
        with patch.object(q.sys, "platform", "linux"), patch.dict(q.os.environ, {"TORCH_FORCE_WEIGHTS_ONLY_LOAD":"1"}), patch.object(q.os, "readlink", return_value="net:[2]"):
            self.assertTrue(q.network_boundary(a)["network_isolated"])
            with patch.object(q.os, "readlink", return_value=a.parent_netns), self.assertRaises(RuntimeError):
                q.network_boundary(a)
            with patch.object(a, "blocked_ip", "8.8.8.8"), self.assertRaises(RuntimeError):
                q.network_boundary(a)

    def test_windows_final_receipt_only_after_post_render_block(self):
        a = SimpleNamespace(parent_netns=None, blocked_ip="8.8.8.8", root=Path(sys.prefix), results=Path("unused"))
        network = dict(network_isolated=False, network_scope="windows-scoped-program-block")
        with patch.object(q.sys, "platform", "win32"), patch.object(q, "network_boundary", return_value=network), patch.object(q, "render", side_effect=lambda *args: dict(windows=2, **network)), patch("acestep_windows_qualification.TreeRSS") as mem, patch("acestep_windows_qualification.require_blocked", return_value={"status":"BLOCKED"}) as blocked, patch.object(q, "dump") as dump:
            mem.return_value.__enter__.return_value = mem.return_value
            mem.return_value.receipt.return_value = {"sampled_tree_peak_rss_bytes": 100}
            q.run(a)
            receipt = dump.call_args.args[1]
            self.assertEqual(receipt["windows_native"], "PASS")
            self.assertIsNone(receipt["child_peak_rss_kib"])
            self.assertEqual(receipt["sampled_process_tree_memory"]["sampled_tree_peak_rss_bytes"], 100)
            dump.reset_mock()
            blocked.side_effect = RuntimeError("network restored")
            with self.assertRaises(RuntimeError):
                q.run(a)
            dump.assert_not_called()

    def test_all_bounded_plans(self):
        for windows in range(2, 13):
            for stop in range(1, windows):
                with self.subTest(windows=windows, stop=stop):
                    self.assertEqual(q.window_plan(windows, stop),
                                     (10 * windows, windows, stop))

    def test_reject_invalid_plans(self):
        for windows, stop in ((1, 1), (13, 1), (6, 0), (6, 6), (6, 7),
                              (True, 1), (6, False), (6.0, 3), (6, 3.0)):
            with self.subTest(windows=windows, stop=stop), self.assertRaises(ValueError):
                q.window_plan(windows, stop)

    def test_all_ordered_second_stops(self):
        for windows in range(3, 13):
            for first in range(1, windows - 1):
                for second in range(first + 1, windows):
                    with self.subTest(windows=windows, first=first, second=second):
                        self.assertEqual(q.window_plan(windows, first, second),
                                         (10 * windows, windows, first))

    def test_reject_invalid_second_stops(self):
        for second in (0, 1, 3, 6, 7, True, False, 4.0, "4"):
            with self.subTest(second=second), self.assertRaises(ValueError):
                q.window_plan(6, 3, second)
        self.assertEqual(q.window_plan(6, 3, None), (60, 6, 3))
        self.assertEqual(q.window_plan(12, 4, 8), (120, 12, 4))

    def test_output_budget_covers_container_overhead(self):
        for windows in range(2, 13):
            seconds = windows * q.CHUNK
            frames = seconds * q.RATE
            with self.subTest(windows=windows):
                self.assertEqual(q.qualification_output_budget(seconds),
                                 max(8 * 1024**2, frames * 2 + 4096))
                self.assertGreaterEqual(q.qualification_output_budget(seconds),
                                        frames * 2 + 114)
        self.assertEqual(q.qualification_output_budget(120), 11524096)

    def test_three_window_parent_chain_and_reject_wrong_parent(self):
        with tempfile.TemporaryDirectory() as root, patch.object(q, "RATE", 8):
            work = Path(root)
            state = {"settings": {"acestep_outpaint_revision": 1}, "chunks": {}}
            parent = None
            for i in range(3):
                path = work / f"part-{i:08d}.wav"
                with wave.open(str(path), "wb") as stream:
                    stream.setnchannels(1)
                    stream.setsampwidth(2)
                    stream.setframerate(8)
                    stream.writeframes((i + 1).to_bytes(2, "little") * 80)
                digest = q.sha(path)
                state["chunks"][str(i)] = dict(sha256=digest, frames=80, parent_sha256=parent)
                parent = digest
            q.dump(work / "state.json", state)
            verified = q.verify_prefix(work, 3, 60)
            self.assertEqual(len(verified), 3)
            self.assertEqual(verified[2]["parent_sha256"], verified[1]["sha256"])
            self.assertEqual(sum(row["frames"] for row in verified), 240)
            state["chunks"]["2"]["parent_sha256"] = verified[0]["sha256"]
            q.dump(work / "state.json", state)
            with self.assertRaisesRegex(ValueError, "identity or parent"):
                q.verify_prefix(work, 3, 60)


if __name__ == "__main__":
    unittest.main()
