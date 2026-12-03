"""Finite observation contracts use the unchanged publisher and in-memory HTTP doubles."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value
observer = load("_publisher_numeric_observer_tests", "scripts/observe_owner_publisher.py")
publisher = load("_publisher_original_tests", "scripts/publish_owner_draft.py")

class Response:
    def __init__(self, status=403):
        self.status, self.reads = status, []
        self.headers = {"X-RateLimit-Limit": "60", "X-RateLimit-Remaining": "0",
                        "X-RateLimit-Reset": "1796341164", "Retry-After": "not numeric"}
    def getheader(self, name):
        return self.headers.get(name)
    def read(self, size):
        self.reads.append(size)
        return b""

class Connection:
    def __init__(self, response):
        self.response, self.calls, self.closed = response, [], False
    def request(self, *args, **kwargs):
        self.calls.append(("request", args, kwargs))
    def putrequest(self, *args, **kwargs):
        self.calls.append(("putrequest", args, kwargs))
    def putheader(self, *args):
        self.calls.append(("putheader", args))
    def getresponse(self):
        if isinstance(self.response, BaseException):
            raise self.response
        return self.response
    def close(self):
        self.closed = True

class PublisherObservationContracts(unittest.TestCase):
    def test_metadata_observation_forwards_exact_request_without_url_body_or_credentials(self):
        response = Response()
        original = Connection(response)
        rows, saved = [], []
        observed = observer.ConnectionObservation(original, "api.github.com", rows, lambda: saved.append(len(rows)))
        arguments = ("GET", "/repos/owner/repo/releases/assets/123?secret=signed-value")
        options = {"body": b"private-body", "headers": {"Authorization": "Bearer private-token",
                   "Accept": "application/vnd.github+json"}}
        observed.request(*arguments, **options)
        self.assertIs(observed.getresponse(), response)
        observed.close()
        self.assertEqual(original.calls, [("request", arguments, options)])
        self.assertEqual(rows[0]["status"], 403)
        self.assertEqual(rows[0]["stage"], "asset_metadata")
        self.assertEqual(rows[0]["numeric_headers"]["x-ratelimit-remaining"], 0)
        self.assertIsNone(rows[0]["numeric_headers"]["retry-after"])
        self.assertTrue(rows[0]["closed"])
        text = json.dumps(rows)
        for secret in ("private-token", "private-body", "signed-value", "/repos/"):
            self.assertNotIn(secret, text)

    def test_original_anonymous403_remains_refusal_and_class_is_restored(self):
        response, rows = Response(403), []
        original = Connection(response)
        prior = publisher.GitHub
        with patch.object(prior, "_connection", lambda _api, _host: original):
            with self.assertRaisesRegex(publisher.DeliveryError, "^http_403$"):
                with observer.observed_publisher(publisher, rows, lambda: None):
                    publisher.GitHub("owner/repo", "not-used-by-anonymous-call").hidden("/releases/123")
        self.assertIs(publisher.GitHub, prior)
        self.assertEqual(response.reads, [])
        self.assertTrue(original.closed)
        self.assertEqual(rows[0]["stage"], "anonymous_draft_visibility")
        self.assertEqual(rows[0]["status"], 403)

    def test_genuine404_passes_only_through_the_unchanged_original_check(self):
        response, rows = Response(404), []
        original = Connection(response)
        prior = publisher.GitHub
        with patch.object(prior, "_connection", lambda _api, _host: original):
            with observer.observed_publisher(publisher, rows, lambda: None):
                result = publisher.GitHub("owner/repo", "unused").hidden("/releases/assets/123", binary=True)
        self.assertIsNone(result)
        self.assertIs(publisher.GitHub, prior)
        self.assertEqual(response.reads, [8192])
        self.assertEqual(rows[0]["stage"], "anonymous_asset_binary_visibility")
        self.assertTrue(rows[0]["closed"])

    def test_transport_failure_reports_only_type_and_keeps_original_cleanup(self):
        original, rows = Connection(TimeoutError("private transport text")), []
        prior = publisher.GitHub
        with patch.object(prior, "_connection", lambda _api, _host: original):
            with self.assertRaises(TimeoutError):
                with observer.observed_publisher(publisher, rows, lambda: None):
                    publisher.GitHub("owner/repo", "unused").get("")
        self.assertIs(publisher.GitHub, prior)
        self.assertTrue(original.closed)
        self.assertEqual(rows[0]["transport_error_type"], "TimeoutError")
        self.assertNotIn("private transport text", json.dumps(rows))

    def test_streaming_upload_method_headers_and_arguments_are_unchanged(self):
        original, rows = Connection(Response(201)), []
        observed = observer.ConnectionObservation(original, "uploads.github.com", rows, lambda: None)
        observed.putrequest("POST", "/repos/owner/repo/releases/1/assets?name=private-file.zip")
        observed.putheader("Authorization", "Bearer private-token")
        observed.putheader("Content-Length", "7")
        self.assertEqual(original.calls, [
            ("putrequest", ("POST", "/repos/owner/repo/releases/1/assets?name=private-file.zip"), {}),
            ("putheader", ("Authorization", "Bearer private-token")),
            ("putheader", ("Content-Length", "7"))])
        self.assertEqual(rows[0]["stage"], "asset_upload")
        self.assertTrue(rows[0]["authenticated"])
        self.assertNotIn("private", json.dumps(rows))

    def test_malformed_numeric_headers_and_excess_requests_are_refused_or_omitted(self):
        for value in (None, "", "-1", "1.5", "1\r\nbad", "１", "0" * 17):
            self.assertIsNone(observer.numeric(value))
        self.assertEqual(observer.numeric("0"), 0)
        original, rows = Connection(Response()), [{} for _ in range(observer.MAX_REQUESTS)]
        with self.assertRaisesRegex(RuntimeError, "observed_request_bound"):
            observer.ConnectionObservation(original, "api.github.com", rows, lambda: None).request(
                "GET", "/repos/owner/repo")
        self.assertEqual(original.calls, [])
        self.assertEqual(len(rows), observer.MAX_REQUESTS)

if __name__ == "__main__":
    unittest.main()
