"""Real publisher calls against finite in-memory HTTP and clock doubles.

The fixed publisher and numeric observer remain imported intact. No test opens
a network connection, waits in real time, alters a status, or uploads a payload.
"""
from contextlib import contextmanager
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


publisher = load("_rate_wait_original_publisher", "scripts/publish_owner_draft.py")
observer = load("_rate_wait_original_observer", "scripts/observe_owner_publisher.py")
waiting = load("_rate_wait_policy", "scripts/wait_owner_publisher.py")
SOURCE_PATH = "/repos/owner/repo/git/commits/" + "a" * 40
TOKEN = "TOKEN_NOT_FOR_OBSERVATION"
PRIVATE_QUERY = "SIGNED_QUERY_NOT_FOR_OBSERVATION"
PRIVATE_BODY = "BODY_NOT_FOR_OBSERVATION"


class Clock:
    def __init__(self):
        self.epoch = 1796359086.0
        self.mono = 100.0
        self.sleeps = []
        self.connections = []
        self.after_sleep = None
        self.advance = True

    def time(self):
        return self.epoch

    def monotonic(self):
        return self.mono

    def sleep(self, seconds):
        if not all(connection.closed for connection in self.connections):
            raise AssertionError("A connection remained open during the wait")
        if not 0 < seconds <= 30:
            raise AssertionError("Unbounded sleep slice")
        self.sleeps.append(seconds)
        if self.advance:
            self.epoch += seconds
            self.mono += seconds
        if self.after_sleep is not None:
            self.after_sleep(self, seconds)


class Response:
    def __init__(self, status=200, headers=None, payload=b'{"ok": true}'):
        self.status = status
        self.headers = {key.lower(): value for key, value in (headers or {}).items()}
        self.payload = payload
        self.reads = []

    def getheader(self, name):
        return self.headers.get(name.lower())

    def read(self, count):
        self.reads.append(count)
        return self.payload[:count]


def quota(delay=2, *, status=403, replacements=None, absent=(), retry_after=None):
    def response(clock):
        headers = {
            "X-RateLimit-Limit": "60",
            "X-RateLimit-Remaining": "0",
            "X-RateLimit-Reset": str(int(clock.time()) + delay),
        }
        if retry_after is not None:
            headers["Retry-After"] = retry_after
        headers.update(replacements or {})
        for key in absent:
            headers.pop(key, None)
        return Response(status, headers, b"RATE_BODY_NOT_FOR_OBSERVATION")
    return response


class Connection:
    def __init__(self, scenario, host, timeout, reply):
        self.scenario, self.host, self.timeout, self.reply = scenario, host, timeout, reply
        self.calls, self.closed, self.response = [], False, None

    def request(self, *args, **kwargs):
        copied = dict(kwargs)
        if "headers" in copied:
            copied["headers"] = dict(copied["headers"])
        self.calls.append(("request", args, copied))
        self.scenario.events.append(("request", len(self.scenario.connections)))

    def putrequest(self, *args, **kwargs):
        self.calls.append(("putrequest", args, dict(kwargs)))

    def putheader(self, *args):
        self.calls.append(("putheader", args))

    def endheaders(self):
        self.calls.append(("endheaders",))

    def send(self, data):
        self.calls.append(("send", data))

    def getresponse(self):
        if isinstance(self.reply, BaseException):
            raise self.reply
        self.response = self.reply(self.scenario.clock) if callable(self.reply) else self.reply
        return self.response

    def close(self):
        self.closed = True
        self.scenario.events.append(("close", len(self.scenario.connections)))


class Scenario:
    def __init__(self, replies, clock=None):
        self.replies = list(replies)
        self.clock = clock or Clock()
        self.connections = self.clock.connections
        self.events, self.saved = [], []
        self.report = {"records": [], "waits": []}
        self.on_change = None

    def connect(self, host, timeout):
        if not self.replies:
            raise AssertionError("Unexpected HTTP attempt")
        connection = Connection(self, host, timeout, self.replies.pop(0))
        self.connections.append(connection)
        return connection

    def changed(self):
        self.saved.append(json.loads(json.dumps(self.report, allow_nan=False)))
        if self.on_change is not None:
            self.on_change(self)

    def api(self):
        return publisher.GitHub("owner/repo", TOKEN)

    def source(self, path=SOURCE_PATH, **options):
        return self.api().request("GET", path, authenticated=False, **options)


class PublisherServerWaitContracts(unittest.TestCase):
    @contextmanager
    def session(self, scenario):
        original = publisher.GitHub
        original_request = original.request
        try:
            with patch.object(publisher.http.client, "HTTPSConnection", scenario.connect):
                with patch.object(observer, "time", scenario.clock):
                    with waiting.rate_waiting_publisher(
                            publisher, observer, scenario.report, scenario.changed,
                            clock=scenario.clock):
                        yield scenario
        finally:
            self.assertIs(publisher.GitHub, original)
            self.assertIs(original.request, original_request)
            self.assertTrue(all(connection.closed for connection in scenario.connections))

    def assert_no_wait(self, scenario, count=1):
        self.assertEqual(len(scenario.connections), count)
        self.assertEqual(scenario.clock.sleeps, [])
        self.assertEqual(scenario.report["waits"], [])
        self.assertEqual(scenario.report["cumulative_wait_seconds"], 0)
        self.assertTrue(all(row["closed"] for row in scenario.report["records"]))

    def test_successful_original_200_and_genuine_hidden_404_remain_unchanged(self):
        first, second = Response(200), Response(404, payload=b"not found")
        scenario = Scenario([first, second])
        with self.session(scenario):
            self.assertEqual(scenario.api().get(""), {"ok": True})
            self.assertIsNone(scenario.api().hidden("/releases/123"))
        self.assert_no_wait(scenario, 2)
        self.assertEqual(first.reads, [publisher.MAX_REPLY + 1])
        self.assertEqual(second.reads, [8192])
        first_call, second_call = (connection.calls[0] for connection in scenario.connections)
        self.assertEqual(first_call[2]["headers"]["Authorization"], "Bearer " + TOKEN)
        self.assertNotIn("Authorization", second_call[2]["headers"])
        self.assertEqual([row["status"] for row in scenario.report["records"]], [200, 404])

    def test_measured_102_second_reset_closes_then_replays_the_exact_get(self):
        scenario = Scenario([quota(102), Response(200)])
        path = SOURCE_PATH + "?signature=" + PRIVATE_QUERY
        with self.session(scenario):
            self.assertEqual(scenario.source(path), {"ok": True})
        self.assertEqual(len(scenario.connections), 2)
        self.assertEqual(scenario.connections[0].calls, scenario.connections[1].calls)
        self.assertEqual([connection.host for connection in scenario.connections],
                         ["api.github.com", "api.github.com"])
        self.assertEqual([connection.timeout for connection in scenario.connections], [180, 180])
        self.assertEqual(scenario.connections[0].response.reads, [])
        self.assertEqual(scenario.clock.sleeps, [30, 30, 30, 13])
        self.assertEqual(scenario.events[:2], [("request", 1), ("close", 1)])
        self.assertEqual([row["status"] for row in scenario.report["records"]], [403, 200])
        self.assertEqual(scenario.report["waits"][0]["state"], "COMPLETED")
        self.assertEqual(scenario.report["waits"][0]["planned_wait_seconds"], 103)
        self.assertEqual(scenario.report["cumulative_wait_seconds"], 103)
        for saved in scenario.saved:
            if saved["waits"]:
                self.assertTrue(saved["records"][0]["closed"])

    def test_hidden_metadata_and_binary_wait_for_actual_404(self):
        for binary in (False, True):
            with self.subTest(binary=binary):
                scenario = Scenario([quota(), Response(404, payload=b"not found")])
                with self.session(scenario):
                    self.assertIsNone(scenario.api().hidden("/releases/assets/123", binary=binary))
                self.assertEqual(scenario.connections[0].calls, scenario.connections[1].calls)
                self.assertEqual([row["status"] for row in scenario.report["records"]], [403, 404])
                self.assertEqual(len(scenario.report["waits"]), 1)
                self.assertEqual(scenario.connections[1].response.reads, [8192])

    def test_visible_200_after_wait_still_fails_original_privacy_verdict(self):
        scenario = Scenario([quota(), Response(200)])
        with self.assertRaisesRegex(publisher.DeliveryError, "^http_200$"):
            with self.session(scenario):
                scenario.api().hidden("/releases/123")
        self.assertEqual(len(scenario.connections), 2)
        self.assertEqual([row["status"] for row in scenario.report["records"]], [403, 200])
        self.assertEqual(len(scenario.report["waits"]), 1)
        self.assertEqual(scenario.connections[1].response.reads, [])

    def test_429_needs_the_same_explicit_exhausted_server_reset(self):
        scenario = Scenario([quota(status=429), Response(200)])
        with self.session(scenario):
            self.assertEqual(scenario.source(), {"ok": True})
        self.assertEqual([row["status"] for row in scenario.report["records"]], [429, 200])
        self.assertEqual(scenario.report["waits"][0]["status"], 429)
        self.assertEqual(scenario.clock.sleeps, [3])

    def test_present_malformed_retry_after_is_a_refusal(self):
        invalid = ("", "-1", "1.0", " 3", "3 ", "3\r\n4", "３",
                   "0" * 17, "Fri, 04 Dec 2026 04:40:00 GMT", 3, True)
        for value in invalid:
            with self.subTest(value=value):
                scenario = Scenario([quota(retry_after=value)])
                with self.assertRaisesRegex(publisher.DeliveryError, "^http_403$"):
                    with self.session(scenario):
                        scenario.source()
                self.assert_no_wait(scenario)
                self.assertFalse(scenario.report["records"][0]["rate_wait_header_validity"]["retry-after"])

    def test_valid_retry_after_uses_later_boundary_without_changing_request(self):
        for delay, retry_after, wait in ((2, "10", 11), (10, "2", 11), (2, "0", 3)):
            with self.subTest(delay=delay, retry_after=retry_after):
                scenario = Scenario([quota(delay, retry_after=retry_after), Response(200)])
                with self.session(scenario):
                    self.assertEqual(scenario.source(), {"ok": True})
                self.assertEqual(sum(scenario.clock.sleeps), wait)
                self.assertEqual(scenario.report["waits"][0]["retry_after_seconds"], int(retry_after))
                self.assertEqual(scenario.connections[0].calls, scenario.connections[1].calls)

    def test_missing_invalid_or_nonexhausted_rate_fields_never_wait(self):
        cases = [
            {"absent": ("X-RateLimit-Limit",)},
            {"absent": ("X-RateLimit-Remaining",)},
            {"absent": ("X-RateLimit-Reset",)},
            {"replacements": {"X-RateLimit-Limit": "0"}},
            {"replacements": {"X-RateLimit-Limit": "1000001"}},
            {"replacements": {"X-RateLimit-Limit": True}},
            {"replacements": {"X-RateLimit-Remaining": "1"}},
            {"replacements": {"X-RateLimit-Remaining": "-1"}},
            {"replacements": {"X-RateLimit-Remaining": 0}},
            {"replacements": {"X-RateLimit-Remaining": "0, 0"}},
            {"replacements": {"X-RateLimit-Reset": "1.5"}},
            {"replacements": {"X-RateLimit-Reset": "179635９１８８"}},
            {"replacements": {"X-RateLimit-Reset": "9" * 17}},
            {"replacements": {"X-RateLimit-Reset": True}},
        ]
        for options in cases:
            with self.subTest(options=options):
                scenario = Scenario([quota(**options)])
                with self.assertRaisesRegex(publisher.DeliveryError, "^http_403$"):
                    with self.session(scenario):
                        scenario.source()
                self.assert_no_wait(scenario)

    def test_nonquota_status_wrong_stage_host_auth_body_and_expected_type_do_not_wait(self):
        cases = [
            ("GET", SOURCE_PATH, {"authenticated": False}, 500),
            ("GET", SOURCE_PATH, {"authenticated": False}, 301),
            ("GET", SOURCE_PATH, {"authenticated": False}, True),
            ("GET", "/repos/owner/repo", {"authenticated": False}, 403),
            ("GET", SOURCE_PATH, {"authenticated": True}, 403),
            ("GET", SOURCE_PATH, {"authenticated": 0}, 403),
            ("GET", SOURCE_PATH, {"authenticated": False, "body": {"private": PRIVATE_BODY}}, 403),
            ("GET", SOURCE_PATH, {"authenticated": False, "expected": 404}, 403),
            ("GET", SOURCE_PATH, {"authenticated": False, "expected": 200.0}, 403),
            ("GET", "/owner/repo/releases/download/tag/file.zip",
             {"authenticated": False, "host": "github.com", "expected": 404}, 403),
            ("GET", "/repos/owner/repo/releases/1/assets",
             {"authenticated": False, "host": "uploads.github.com", "expected": 404}, 403),
        ]
        for method, path, options, status in cases:
            with self.subTest(path=path, options=options, status=status):
                scenario = Scenario([quota(status=status)])
                with self.assertRaises(publisher.DeliveryError):
                    with self.session(scenario):
                        scenario.api().request(method, path, **options)
                self.assert_no_wait(scenario)

    def test_post_delete_and_real_stream_upload_are_never_retried(self):
        for method, expected, body in (("POST", 201, {"private": PRIVATE_BODY}),
                                       ("DELETE", 204, None)):
            with self.subTest(method=method):
                scenario = Scenario([quota()])
                with self.assertRaisesRegex(publisher.DeliveryError, "^http_403$"):
                    with self.session(scenario):
                        scenario.api().request(method, "/repos/owner/repo/releases",
                                               expected=expected, body=body)
                self.assert_no_wait(scenario)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "probe.txt"
            payload = b"Harmless synthetic upload contract.\n"
            path.write_bytes(payload)
            digest, size, identity = publisher.hash_file(path)
            row = {"path": path, "name": path.name, "bytes": size, "sha256": digest,
                   "identity": identity}
            scenario = Scenario([quota()])
            with self.assertRaisesRegex(publisher.DeliveryError, "^upload_http_403$"):
                with self.session(scenario):
                    scenario.api().upload(123, row)
            self.assert_no_wait(scenario)
            self.assertEqual(scenario.report["records"][0]["stage"], "asset_upload")
            self.assertTrue(scenario.report["records"][0]["authenticated"])
            self.assertEqual(b"".join(call[1] for call in scenario.connections[0].calls
                                     if call[0] == "send"), payload)

    def test_past_or_overbudget_reset_is_refused_but_exact_total_bound_is_finite(self):
        for delay in (-1, 0, 3605):
            with self.subTest(delay=delay):
                scenario = Scenario([quota(delay)])
                with self.assertRaisesRegex(publisher.DeliveryError, "^http_403$"):
                    with self.session(scenario):
                        scenario.source()
                self.assert_no_wait(scenario)
        scenario = Scenario([quota(3604), Response(200)])
        with self.session(scenario):
            self.assertEqual(scenario.source(), {"ok": True})
        self.assertEqual(sum(scenario.clock.sleeps), 3605)
        self.assertEqual(len(scenario.clock.sleeps), 121)
        self.assertEqual(scenario.report["cumulative_wait_seconds"], 3605)

    def test_per_get_cap_preserves_all_three_actual_failures(self):
        scenario = Scenario([quota(), quota(), quota()])
        with self.assertRaisesRegex(publisher.DeliveryError, "^http_403$"):
            with self.session(scenario):
                scenario.source()
        self.assertEqual(len(scenario.connections), 3)
        self.assertEqual(len(scenario.report["waits"]), 2)
        self.assertEqual(scenario.report["cumulative_wait_seconds"], 6)
        self.assertEqual([row["status"] for row in scenario.report["records"]], [403, 403, 403])
        self.assertTrue(all(connection.calls == scenario.connections[0].calls
                            for connection in scenario.connections))

    def test_global_event_cap_is_shared_across_separate_gets(self):
        replies = []
        for _ in range(8):
            replies.extend((quota(), Response(200)))
        replies.append(quota())
        scenario = Scenario(replies)
        with self.session(scenario):
            for index in range(8):
                self.assertEqual(scenario.source(SOURCE_PATH[:-40] + format(index, "040x")), {"ok": True})
            with self.assertRaisesRegex(publisher.DeliveryError, "^http_403$"):
                scenario.source(SOURCE_PATH[:-40] + format(8, "040x"))
        self.assertEqual(len(scenario.connections), 17)
        self.assertEqual(len(scenario.report["waits"]), 8)
        self.assertEqual(scenario.report["cumulative_wait_seconds"], 24)
        self.assertEqual(len(scenario.report["records"]), 17)

    def test_cumulative_seconds_bound_is_shared_across_separate_gets(self):
        scenario = Scenario([quota(1801), Response(200), quota(1802), Response(200), quota()])
        with self.session(scenario):
            self.assertEqual(scenario.source(), {"ok": True})
            self.assertEqual(scenario.source(), {"ok": True})
            with self.assertRaisesRegex(publisher.DeliveryError, "^http_403$"):
                scenario.source()
        self.assertEqual(len(scenario.connections), 5)
        self.assertEqual(len(scenario.report["waits"]), 2)
        self.assertEqual(scenario.report["cumulative_wait_seconds"], 3605)
        self.assertEqual(sum(scenario.clock.sleeps), 3605)

    def test_cancellation_during_wait_closes_and_restores_without_replay(self):
        scenario = Scenario([quota(102)])
        def cancel(clock, seconds):
            raise KeyboardInterrupt("PRIVATE_CANCELLATION_TEXT")
        scenario.clock.after_sleep = cancel
        with self.assertRaises(KeyboardInterrupt):
            with self.session(scenario):
                scenario.source()
        self.assertEqual(len(scenario.connections), 1)
        self.assertEqual(scenario.report["waits"][0]["state"], "INTERRUPTED_OR_REFUSED")
        self.assertEqual(scenario.report["cumulative_wait_seconds"], 30)
        self.assertNotIn("PRIVATE_CANCELLATION_TEXT", json.dumps(scenario.report))

    def test_transport_failure_preserves_original_exception_and_cleanup(self):
        error = TimeoutError("https://private.invalid/" + PRIVATE_QUERY)
        scenario = Scenario([error])
        with self.assertRaises(TimeoutError) as caught:
            with self.session(scenario):
                scenario.source()
        self.assertIs(caught.exception, error)
        self.assert_no_wait(scenario)
        self.assertEqual(scenario.report["records"][0]["transport_error_type"], "TimeoutError")
        self.assertNotIn(PRIVATE_QUERY, json.dumps(scenario.report))

    def test_observation_failure_during_wait_restores_without_another_request(self):
        scenario = Scenario([quota(102)])
        failed = []
        def changed(selected):
            waits = selected.report["waits"]
            if waits and waits[-1]["elapsed_wait_seconds"] > 0 and not failed:
                failed.append(True)
                raise OSError("SYNTHETIC_OBSERVATION_WRITE_FAILURE")
        scenario.on_change = changed
        with self.assertRaisesRegex(OSError, "SYNTHETIC_OBSERVATION_WRITE_FAILURE"):
            with self.session(scenario):
                scenario.source()
        self.assertEqual(len(scenario.connections), 1)
        self.assertEqual(scenario.report["waits"][0]["state"], "INTERRUPTED_OR_REFUSED")
        self.assertEqual(scenario.report["cumulative_wait_seconds"], 30)

    def test_stalled_clock_hits_slice_bound_without_retry_or_real_sleep(self):
        scenario = Scenario([quota()])
        scenario.clock.advance = False
        with self.assertRaisesRegex(RuntimeError, "^publisher_wait_slice_bound$"):
            with self.session(scenario):
                scenario.source()
        self.assertEqual(len(scenario.connections), 1)
        self.assertEqual(len(scenario.clock.sleeps), 256)
        self.assertEqual(scenario.report["cumulative_wait_seconds"], 0)
        self.assertEqual(scenario.report["waits"][0]["state"], "INTERRUPTED_OR_REFUSED")

    def test_wall_clock_rollback_cannot_expand_the_total_wait_budget(self):
        scenario = Scenario([quota(102)])
        def rollback(clock, seconds):
            clock.epoch -= 4000
            clock.after_sleep = None
        scenario.clock.after_sleep = rollback
        with self.assertRaisesRegex(RuntimeError, "^publisher_wait_budget$"):
            with self.session(scenario):
                scenario.source()
        self.assertEqual(len(scenario.connections), 1)
        self.assertEqual(scenario.report["cumulative_wait_seconds"], 30)
        self.assertEqual(scenario.report["waits"][0]["state"], "INTERRUPTED_OR_REFUSED")

    def test_monotonic_regression_refuses_and_restores(self):
        scenario = Scenario([quota(102)])
        def rollback(clock, seconds):
            clock.mono = 99
            clock.after_sleep = None
        scenario.clock.after_sleep = rollback
        with self.assertRaisesRegex(RuntimeError, "^publisher_wait_(clock_regression|elapsed_bound)$"):
            with self.session(scenario):
                scenario.source()
        self.assertEqual(len(scenario.connections), 1)
        self.assertEqual(scenario.report["waits"][0]["state"], "INTERRUPTED_OR_REFUSED")

    def test_forward_wall_clock_jump_does_not_skip_monotonic_wait(self):
        scenario = Scenario([quota(102), Response(200)])
        def jump(clock, seconds):
            clock.epoch += 4000
            clock.after_sleep = None
        scenario.clock.after_sleep = jump
        with self.session(scenario):
            self.assertEqual(scenario.source(), {"ok": True})
        self.assertEqual(scenario.clock.sleeps, [30, 30, 30, 13])
        self.assertEqual(scenario.report["cumulative_wait_seconds"], 103)
        self.assertEqual(scenario.connections[0].calls, scenario.connections[1].calls)

    def test_reports_omit_request_paths_bodies_tokens_and_unparsed_header_text(self):
        scenario = Scenario([quota(), Response(200)])
        with self.session(scenario):
            scenario.source(SOURCE_PATH + "?signature=" + PRIVATE_QUERY)
        encoded = json.dumps(scenario.report) + json.dumps(scenario.saved)
        for private in (SOURCE_PATH, PRIVATE_QUERY, TOKEN, "RATE_BODY_NOT_FOR_OBSERVATION"):
            self.assertNotIn(private, encoded)
        self.assertIn(PRIVATE_QUERY, repr(scenario.connections[0].calls))
        malformed = Scenario([quota(retry_after=PRIVATE_BODY)])
        with self.assertRaises(publisher.DeliveryError):
            with self.session(malformed):
                malformed.source()
        self.assertNotIn(PRIVATE_BODY, json.dumps(malformed.report))
        mutation = Scenario([quota()])
        with self.assertRaises(publisher.DeliveryError):
            with self.session(mutation):
                mutation.api().create({"private": PRIVATE_BODY})
        encoded = json.dumps(mutation.report) + json.dumps(mutation.saved)
        self.assertNotIn(PRIVATE_BODY, encoded)
        self.assertNotIn(TOKEN, encoded)
        self.assertIn(PRIVATE_BODY, repr(mutation.connections[0].calls))
        self.assertIn(TOKEN, repr(mutation.connections[0].calls))

    def test_nonfresh_observation_is_refused_before_any_connection(self):
        for key in ("records", "waits"):
            with self.subTest(key=key):
                scenario = Scenario([])
                scenario.report[key].append({"sequence": 1})
                with self.assertRaisesRegex(RuntimeError, "^publisher_wait_fresh_observation$"):
                    with self.session(scenario):
                        self.fail("Nonfresh report entered the publisher context")
                self.assertEqual(scenario.connections, [])
                self.assertEqual(scenario.clock.sleeps, [])

    def test_original_body_and_size_failures_are_never_retried(self):
        for response, error in (
                (Response(200, payload=b"INVALID_JSON_WITH_PRIVATE_TEXT"), json.JSONDecodeError),
                (Response(200, payload=b"x" * (publisher.MAX_REPLY + 1)), publisher.DeliveryError)):
            with self.subTest(error=error.__name__):
                scenario = Scenario([response])
                with self.assertRaises(error):
                    with self.session(scenario):
                        scenario.source()
                self.assert_no_wait(scenario)
                self.assertNotIn("INVALID_JSON_WITH_PRIVATE_TEXT", json.dumps(scenario.report))


if __name__ == "__main__":
    unittest.main()
