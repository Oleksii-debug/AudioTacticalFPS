"""Finite exact-download and measured server-wait deadline contracts."""
from contextlib import contextmanager
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]


def loaded(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


q = loaded("_setup_wait_contracts", "scripts/read_standard_setup_with_server_wait.py")
reader = loaded("_setup_unchanged_download_contracts", "scripts/read_setup_asset_bytes.py")
stock = loaded("_setup_unchanged_publisher_contracts", "scripts/publish_owner_draft.py")


class Clock:
    def __init__(self):
        self.now = 100.0

    def monotonic(self):
        return self.now


class SetupWaitContracts(unittest.TestCase):
    def test_no_wait_preserves_exact_shared_absolute_deadline_operations(self):
        report = {"cumulative_wait_seconds": 0}
        deadline = q.ServerWaitDeadline(1000, report)
        for now in (0, 100, 999, 1000, 1001):
            with self.subTest(now=now):
                self.assertEqual(now < deadline, now < 1000)
                self.assertEqual(deadline - now, 1000 - now)

    def test_snapshot_excludes_prior_wait_and_credits_only_completed_later_wait(self):
        report = {"cumulative_wait_seconds": 102, "waits": [{"planned_wait_seconds": 3000}]}
        deadline = q.ServerWaitDeadline(1000, report)
        self.assertEqual(deadline - 100, 900)
        report["cumulative_wait_seconds"] = 153
        self.assertEqual(deadline - 151, 900)
        report["waits"].append({"planned_wait_seconds": 2000})
        self.assertEqual(deadline - 152, 899)

    def test_invalid_clock_wait_type_nonfinite_bound_and_regression_refused(self):
        for value in (True, None, "0", -1, float("nan"), float("inf")):
            with self.subTest(deadline=value):
                with self.assertRaises(ValueError):
                    q.ServerWaitDeadline(value, {"cumulative_wait_seconds": 0})
            with self.subTest(wait=value):
                with self.assertRaises(ValueError):
                    q.ServerWaitDeadline(1000, {"cumulative_wait_seconds": value})
        with self.assertRaises(ValueError):
            q.ServerWaitDeadline(1000, {"cumulative_wait_seconds": 3606})
        report = {"cumulative_wait_seconds": 0}
        deadline = q.ServerWaitDeadline(1000, report)
        report["cumulative_wait_seconds"] = 51
        self.assertEqual(deadline - 200, 851)
        report["cumulative_wait_seconds"] = 50
        with self.assertRaisesRegex(ValueError, "regression"):
            _ = 200 < deadline
        for value in (True, "0", -1, float("nan"), float("inf")):
            with self.subTest(current=value):
                with self.assertRaises(ValueError):
                    _ = q.ServerWaitDeadline(1000, {"cumulative_wait_seconds": 0}) - value

    def actual_download(self, root, cost):
        """Run the exact unchanged streaming function against finite queued HTTP."""
        clock = Clock()
        report = {"records": [], "waits": []}
        payloads = {21: b"first exact retained Setup bytes", 22: b"exact qualification bytes"}
        rows = {key: {"id": item, "name": name, "bytes": len(payloads[item]),
                      "sha256": hashlib.sha256(payloads[item]).hexdigest()}
                for key, item, name in (("setup", 21, "retained.exe"),
                                        ("qualification", 22, "qualification.zip"))}
        metadata = {row["id"]: {"id": row["id"], "name": row["name"], "state": "uploaded",
                    "size": row["bytes"], "digest": "sha256:" + row["sha256"]}
                    for row in rows.values()}
        connections, deadlines, stages, context_events, guards = [], [], [], [], []
        tester = self
        class Api:
            base = "/repos/owner/repo"
            token = "TOKEN_NEVER_RETAINED"
            def get(self, path):
                return metadata[int(path.rsplit("/", 1)[1])]
            def hidden(self, path, binary=False):
                if not binary:
                    clock.now += 51
                    report["cumulative_wait_seconds"] += 51
        api = Api()
        class Connection:
            def __init__(self, host, timeout, context):
                tester.assertEqual(host, "api.github.com")
                tester.assertGreater(timeout, 0)
                tester.assertLessEqual(timeout, 45)
                self.closed, self.payload, self.sent = False, b"", False
                connections.append(self)
            def request(self, method, path, headers):
                tester.assertEqual(method, "GET")
                tester.assertEqual(headers["Authorization"], "Bearer " + api.token)
                self.payload = payloads[int(path.rsplit("/", 1)[1])]
            def getresponse(self):
                return self
            status = 200
            def getheader(self, name):
                return str(len(self.payload)) if name == "Content-Length" else None
            def read(self, amount):
                if self.sent:
                    return b""
                self.sent = True
                clock.now += cost
                tester.assertGreaterEqual(amount, len(self.payload))
                return self.payload
            def close(self):
                self.closed = True
        @contextmanager
        def observed_waiting(publisher, observer, output, changed):
            self.assertIs(output, report)
            report["cumulative_wait_seconds"] = 0
            context_events.append("entered")
            try:
                yield
            finally:
                context_events.append("restored")
        def guard(api_value, publisher, admitted):
            self.assertIs(api_value, api)
            guards.append("guard")
            clock.now += 10
            if len(guards) == 1:
                clock.now += 102
                report["cumulative_wait_seconds"] += 102
        def download(api_value, publisher, row, output, deadline):
            deadlines.append(deadline)
            return reader.download(api_value, publisher, row, output, deadline)
        publisher = SimpleNamespace(GitHub=lambda repository, token: api,
                                    verify_asset=stock.verify_asset,
                                    DeliveryError=stock.DeliveryError)
        waiting = SimpleNamespace(rate_waiting_publisher=observed_waiting)
        with patch.object(reader, "http", SimpleNamespace(client=SimpleNamespace(
                    HTTPSConnection=Connection))), patch.object(reader, "time", clock):
            result = q.transfer(SimpleNamespace(guard=guard, download=download), publisher,
                waiting, object(), {"files": rows}, api.token, root, report, lambda: None,
                stages.append, clock=clock)
        return result, rows, payloads, connections, deadlines, stages, context_events, clock, report

    def test_unchanged_download_two_assets_share_budget_and_exact_bytes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            result, rows, payloads, conns, deadlines, stages, events, clock, report = (
                self.actual_download(root, 100))
            self.assertEqual(set(result), {"setup", "qualification"})
            self.assertEqual(len(deadlines), 2)
            self.assertIs(deadlines[0], deadlines[1])
            self.assertEqual(deadlines[0].initial_wait, 102)
            self.assertEqual(report["cumulative_wait_seconds"], 204)
            self.assertEqual(deadlines[0] - clock.monotonic(), 660)
            self.assertEqual(len(conns), 2)
            self.assertTrue(all(conn.closed for conn in conns))
            self.assertEqual(events, ["entered", "restored"])
            self.assertEqual(stages, ["PRIVATE_RELEASE", "SETUP", "QUALIFICATION"])
            for key, row in rows.items():
                self.assertEqual((root / row["name"]).read_bytes(), payloads[row["id"]])
                self.assertEqual(result[key]["bytes"], row["bytes"])
                self.assertEqual(result[key]["sha256"], row["sha256"])
            self.assertFalse(any(root.glob("*.partial")))

    def test_unchanged_download_refuses_exhausted_normal_work_before_second_asset(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with self.assertRaisesRegex(ValueError, "input_deadline"):
                self.actual_download(root, 880)
            self.assertTrue((root / "retained.exe").is_file())
            self.assertFalse((root / "qualification.zip").exists())
            self.assertFalse(any(root.glob("*.partial")))

    def test_original_guard_failure_propagates_without_download_and_restores_context(self):
        events = []
        @contextmanager
        def waiting(publisher, observer, report, changed):
            report["cumulative_wait_seconds"] = 0
            events.append("enter")
            try:
                yield
            finally:
                events.append("exit")
        error = stock.DeliveryError("http_403")
        def guard(*args):
            raise error
        def forbidden(*args):
            self.fail("A failed original guard cannot start a download.")
        publisher = SimpleNamespace(GitHub=lambda *args: object())
        with self.assertRaises(stock.DeliveryError) as caught:
            q.transfer(SimpleNamespace(guard=guard, download=forbidden), publisher,
                SimpleNamespace(rate_waiting_publisher=waiting), object(), {}, "unused",
                Path("."), {}, lambda: None, events.append)
        self.assertIs(caught.exception, error)
        self.assertEqual(events, ["enter", "PRIVATE_RELEASE", "exit"])

    def test_safe_observation_keeps_http_code_without_exception_text(self):
        self.assertEqual(q.safe_error(stock.DeliveryError("http_403"), stock),
                         {"error_type": "DeliveryError", "bounded_error_code": "http_403"})
        for error in (stock.DeliveryError("https://private.invalid/?token=PRIVATE_CANARY"),
                      ValueError("PRIVATE_CANARY"), RuntimeError("PRIVATE_CANARY"),
                      type("PRIVATE_CANARY", (Exception,), {})("PRIVATE_CANARY")):
            result = q.safe_error(error, stock)
            self.assertIsNone(result["bounded_error_code"])
            self.assertNotIn("PRIVATE_CANARY", json.dumps(result))
            self.assertNotIn("private.invalid", json.dumps(result))

    def test_measured_wait_never_restores_consumed_nonwait_budget(self):
        report = {"cumulative_wait_seconds": 0}
        deadline = q.ServerWaitDeadline(1000, report)
        self.assertFalse(1001 < deadline)
        report["cumulative_wait_seconds"] = 3605
        self.assertFalse(4606 < deadline)
        self.assertEqual(deadline - 4606, -1)
        report["cumulative_wait_seconds"] = 3605.1
        with self.assertRaises(ValueError):
            _ = 4606 < deadline


if __name__ == "__main__":
    unittest.main()
