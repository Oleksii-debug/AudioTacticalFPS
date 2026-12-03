"""Private relay boundary contracts; no network, Library input or owner payload."""
import base64
from contextlib import redirect_stdout
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


relay = load("owner_input_relay_contracts", SCRIPTS / "relay_owner_inputs.py")
publisher = load("owner_input_publisher_contracts", SCRIPTS / "publish_owner_draft.py")


def context():
    return dict(repository=relay.APPLICATION_REPOSITORY, run_id="12345", run_attempt="1",
                application_repository=relay.APPLICATION_REPOSITORY,
                application_commit=relay.APPLICATION_COMMIT, qualification_commit="a" * 40,
                release_id=42, expires_at_unix=2000000000,
                packet_branch=relay.PACKET_PREFIX + "-12345-1", packet_path=relay.PACKET_PATH)


def payload():
    return dict(schema=relay.PAYLOAD_SCHEMA, context=context(),
                helpers={"library_file_transfer.py": "synthetic transfer fixture\n",
                         "library_hosted_apps.py": "synthetic reporting fixture\n"},
                files=[dict(asset_name="original.zip", expected_bytes=3, expected_sha256=None,
                            transfer={"download_url": "private-synthetic-transfer",
                                      "headers": {"Private": "do-not-log"},
                                      "library_file_id": "synthetic-library-file",
                                      "xattrs": [{"name": "user.example", "value": "retained"}]})])


def fixture_pins(value):
    return {name: (len(text.encode("utf-8")), hashlib.sha512(text.encode("utf-8")).hexdigest())
            for name, text in value["helpers"].items()}


def orphan_fixture():
    expected = json.loads(json.dumps(relay.KNOWN_ORPHAN))
    session = dict(schema=relay.SESSION_SCHEMA, context=context(),
                   key_hex="00" * 32, nonce_hex="11" * 24)
    session["context"]["release_id"] = expected["id"]
    expected["context"] = session["context"]
    body = relay.json_bytes(session).decode("ascii")
    expected["body_bytes"] = len(body.encode())
    expected["body_sha512"] = hashlib.sha512(body.encode()).hexdigest()
    release = dict(id=expected["id"], draft=True, published_at=None,
                   tag_name=expected["tag"], target_commitish=expected["container_commit"],
                   name=expected["name"], prerelease=True, body=body)
    records = {expected["id"]: release}
    events, assets = [], []

    class API:
        def get(self, suffix):
            events.append(("get", suffix))
            if suffix.endswith("/assets?per_page=100"):
                return list(assets)
            if expected["id"] not in records:
                raise publisher.DeliveryError("http_404")
            return dict(records[expected["id"]])

        def hidden(self, suffix):
            events.append(("hidden", suffix))

        def delete(self, suffix):
            events.append(("delete", suffix))
            del records[expected["id"]]

    return API(), expected, records, events, assets


class Owner:
    def __init__(self, callback=None, code=0, running=False):
        self.callback, self.code, self.running = callback, code, running
        self.calls, self.stops = [], []

    def start_owned_process(self, command, **kwargs):
        self.calls.append((command, kwargs))
        self.input = kwargs["stdin_file"].read()
        self.environ = kwargs["env"]
        if self.callback:
            self.callback(command, kwargs, self.input)
        kwargs["stdout"].write(b"private fixture output\n")
        return SimpleNamespace(returncode=self.code, poll=lambda: None if self.running else self.code)

    def stop_owned_process(self, _process):
        kwargs = self.calls[-1][1]
        self.stops.append(all(not kwargs[key].closed for key in ("stdin_file", "stdout", "stderr")))
        return True


class ResponseFixture:
    def __init__(self, status, *, headers=None, raw=b""):
        self.status, self.headers, self.raw = status, headers or {}, raw
        self.reads = []

    def getheader(self, name):
        return self.headers.get(name)

    def read(self, *args, **kwargs):
        self.reads.append((args, kwargs))
        return self.raw


class ConnectionFixture:
    def __init__(self, response):
        self.response = response
        self.requests, self.headers, self.closed = [], [], False

    def request(self, *args, **kwargs):
        self.requests.append((args, kwargs))

    def putrequest(self, *args, **kwargs):
        self.requests.append((args, kwargs))

    def putheader(self, *args):
        self.headers.append(args)

    def getresponse(self):
        return self.response

    def close(self):
        self.closed = True


class RelayBoundaryContracts(unittest.TestCase):
    def test_context_rejects_cross_run_repository_and_branch_identity(self):
        self.assertEqual(relay.validate_context(context()), context())
        for key, wrong in (("repository", "another/repository"),
                           ("application_commit", "b" * 40), ("run_attempt", "0"),
                           ("packet_branch", "reused-branch"), ("release_id", True)):
            with self.subTest(key=key):
                value = context()
                value[key] = wrong
                with self.assertRaises(relay.RelayError):
                    relay.validate_context(value)

    def test_packet_requires_exact_current_session_and_expiry(self):
        packet = dict(schema=relay.PACKET_SCHEMA, context=context(), ciphertext_hex="00" * 16)
        self.assertEqual(relay.validate_packet(packet, context(), 1), "00" * 16)
        with self.assertRaisesRegex(relay.RelayError, "session_expired"):
            relay.validate_packet(packet, context(), context()["expires_at_unix"])
        for key in ("release_id", "application_commit", "run_attempt", "qualification_commit"):
            altered = json.loads(json.dumps(packet))
            altered["context"][key] = "different"
            with self.subTest(key=key), self.assertRaisesRegex(relay.RelayError, "packet_identity"):
                relay.validate_packet(altered, context(), 1)

    def test_packet_rejects_malformed_or_oversized_ciphertext(self):
        for ciphertext in ("", "0", "ab" * 15, "AB" * 16, "gg" * 16,
                           "00" * (relay.MAX_PLAINTEXT + 17)):
            with self.subTest(length=len(ciphertext)), self.assertRaises(relay.RelayError):
                relay.validate_packet(dict(schema=relay.PACKET_SCHEMA, context=context(),
                                           ciphertext_hex=ciphertext), context(), 1)

    def test_authenticated_plaintext_context_cannot_be_replaced_by_public_header(self):
        value = payload()
        value["context"]["release_id"] += 1
        with patch.dict(relay.HELPER_PINS, fixture_pins(value), clear=True):
            with self.assertRaisesRegex(relay.RelayError, "authenticated_context"):
                relay.validate_payload(value, context())

    def test_helper_set_size_and_full_sha512_are_required(self):
        original = payload()
        pins = fixture_pins(original)
        with patch.dict(relay.HELPER_PINS, pins, clear=True):
            accepted, files = relay.validate_payload(original, context())
            self.assertEqual(accepted["library_file_transfer.py"],
                             original["helpers"]["library_file_transfer.py"].encode())
            self.assertIs(files, original["files"])
            for mutation in ("same_size", "longer", "extra", "missing"):
                value = payload()
                if mutation == "same_size":
                    value["helpers"]["library_file_transfer.py"] = "x" + value["helpers"]["library_file_transfer.py"][1:]
                elif mutation == "longer":
                    value["helpers"]["library_file_transfer.py"] += "\n"
                elif mutation == "extra":
                    value["helpers"]["another.py"] = "unapproved"
                else:
                    del value["helpers"]["library_hosted_apps.py"]
                with self.subTest(mutation=mutation), self.assertRaises(relay.RelayError):
                    relay.validate_payload(value, context())

    def test_original_names_are_unique_safe_owner_asset_names(self):
        original = payload()
        with patch.dict(relay.HELPER_PINS, fixture_pins(original), clear=True):
            for name in ("../original.zip", "/original.zip", "part/original.zip",
                         "part\\original.zip", "original:zip", "resonance-access-probe.txt"):
                value = payload()
                value["files"][0]["asset_name"] = name
                with self.subTest(name=name), self.assertRaisesRegex(relay.RelayError, "asset_name"):
                    relay.validate_payload(value, context())
            value = payload()
            value["files"].append({**value["files"][0], "asset_name": "ORIGINAL.ZIP"})
            with self.assertRaisesRegex(relay.RelayError, "asset_name"):
                relay.validate_payload(value, context())

    def test_bytes_are_required_and_unknown_digest_is_explicit(self):
        original = payload()
        with patch.dict(relay.HELPER_PINS, fixture_pins(original), clear=True):
            relay.validate_payload(original, context())
            for size in (True, 0, -1, relay.MAX_ASSET + 1):
                value = payload()
                value["files"][0]["expected_bytes"] = size
                with self.subTest(size=size), self.assertRaisesRegex(relay.RelayError, "input_size"):
                    relay.validate_payload(value, context())
            for digest in ("", "A" * 64, "0" * 63):
                value = payload()
                value["files"][0]["expected_sha256"] = digest
                with self.subTest(digest=digest), self.assertRaisesRegex(relay.RelayError, "input_digest"):
                    relay.validate_payload(value, context())

    def test_remote_transfer_stays_whole_and_local_workspace_alias_is_refused(self):
        value = payload()
        transfer = value["files"][0]["transfer"]
        with patch.dict(relay.HELPER_PINS, fixture_pins(value), clear=True):
            _, rows = relay.validate_payload(value, context())
            self.assertIs(rows[0]["transfer"], transfer)
            transfer["workspace_path"] = None
            _, rows = relay.validate_payload(value, context())
            self.assertIs(rows[0]["transfer"], transfer)
            transfer["workspace_path"] = "/some/other/computer/file"
            with self.assertRaisesRegex(relay.RelayError, "signed_transfer_required"):
                relay.validate_payload(value, context())

    def test_child_environment_never_inherits_parent_tokens_or_proxy(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"PATH": "/usr/bin", "LANG": "C.UTF-8",
                    "GH_TOKEN": "private-github", "GITHUB_TOKEN": "other-private",
                    "CODEX_APPS_AUTHORIZATION": "private-connector",
                    "HTTPS_PROXY": "private-proxy", "SSLKEYLOGFILE": "private-log"}, clear=True):
                result = relay.child_environment(Path(directory))
            self.assertEqual(set(result), {"PATH", "LANG", "PYTHONUTF8",
                                          "PYTHONDONTWRITEBYTECODE", "TMPDIR"})
            for secret in ("private-github", "other-private", "private-connector", "private-proxy", "private-log"):
                self.assertNotIn(secret, result.values())

    def test_private_write_is_exclusive_and_owner_only(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "value"
            relay.private_write(path, b"first")
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            with self.assertRaises(FileExistsError):
                relay.private_write(path, b"replacement")
            self.assertEqual(path.read_bytes(), b"first")

    def test_only_absent_packet_is_polled_again(self):
        api = SimpleNamespace(get=lambda _path: (_ for _ in ()).throw(publisher.DeliveryError("http_404")))
        self.assertIsNone(relay.api_optional(api, publisher, "/absent"))
        api.get = lambda _path: (_ for _ in ()).throw(publisher.DeliveryError("http_403"))
        with self.assertRaisesRegex(publisher.DeliveryError, "http_403"):
            relay.api_optional(api, publisher, "/forbidden")

    def test_packet_is_read_once_from_immutable_commit_and_full_git_blob(self):
        packet = dict(schema=relay.PACKET_SCHEMA, context=context(), ciphertext_hex="00" * 16)
        raw = relay.json_bytes(packet)
        requests = []

        def get(path):
            requests.append(path)
            if path.startswith("/git/ref/"):
                return {"ref": "refs/heads/" + context()["packet_branch"],
                        "object": {"type": "commit", "sha": "b" * 40}}
            self.assertEqual(path, "/contents/" + relay.PACKET_PATH + "?ref=" + "b" * 40)
            return {"type": "file", "path": relay.PACKET_PATH, "size": len(raw),
                    "encoding": "base64", "content": base64.b64encode(raw).decode(),
                    "sha": relay.blob_hash(raw)}

        value, identity = relay.receive_packet(SimpleNamespace(get=get), publisher, context())
        self.assertEqual(value, packet)
        self.assertEqual(identity["commit"], "b" * 40)
        self.assertEqual(len(requests), 2)

    def test_changed_packet_blob_is_a_hard_failure_without_retry(self):
        raw = relay.json_bytes(dict(schema=relay.PACKET_SCHEMA, context=context(), ciphertext_hex="00" * 16))
        requests = []

        def get(path):
            requests.append(path)
            if path.startswith("/git/ref/"):
                return {"ref": "refs/heads/" + context()["packet_branch"],
                        "object": {"type": "commit", "sha": "b" * 40}}
            return {"type": "file", "path": relay.PACKET_PATH, "size": len(raw),
                    "encoding": "base64", "content": base64.b64encode(raw).decode(), "sha": "0" * 40}

        with self.assertRaisesRegex(relay.RelayError, "packet_git_identity"):
            relay.receive_packet(SimpleNamespace(get=get), publisher, context())
        self.assertEqual(len(requests), 2)

    def test_owned_child_receives_private_readonly_stdin_and_settles_before_close(self):
        with tempfile.TemporaryDirectory() as directory:
            root, diagnostics = Path(directory), []
            owner = Owner()
            raw = relay.json_bytes(payload()["files"][0]["transfer"])
            relay.run_private(owner, [sys.executable, "-I", "synthetic.py"], raw,
                              root, "materialize-000", 1, diagnostics)
            self.assertEqual(owner.input, raw)
            self.assertEqual(owner.stops, [True])
            self.assertFalse((root / "materialize-000.stdin").exists())
            self.assertEqual({entry.suffix for entry in diagnostics}, {".stdout", ".stderr"})

    def test_failed_or_timed_out_child_still_settles_and_removes_stdin(self):
        for running in (False, True):
            with self.subTest(running=running), tempfile.TemporaryDirectory() as directory:
                root, diagnostics = Path(directory), []
                owner = Owner(code=1, running=running)
                with patch.object(relay.time, "monotonic", side_effect=(0, 2)):
                    with self.assertRaises(relay.RelayError):
                        relay.run_private(owner, [sys.executable, "-I", "synthetic.py"], b"private-input",
                                          root, "materialize-000", 1, diagnostics)
                self.assertEqual(owner.stops, [True])
                self.assertFalse((root / "materialize-000.stdin").exists())

    def test_materializer_keeps_full_transfer_and_known_digest_argument(self):
        with tempfile.TemporaryDirectory() as directory:
            root, diagnostics = Path(directory), []
            value = payload()
            row = value["files"][0]
            row["expected_sha256"] = hashlib.sha256(b"abc").hexdigest()

            def materialize(command, kwargs, raw):
                self.assertEqual(json.loads(raw), row["transfer"])
                self.assertEqual(command[-2:], ["--expected-sha256", row["expected_sha256"]])
                self.assertEqual(command[:4], [sys.executable, "-B", "-X", "utf8"])
                self.assertNotIn("-I", command)
                helper = Path(command[4])
                self.assertEqual(stat.S_IMODE(helper.stat().st_mode), 0o700)
                Path(command[command.index("materialize") + 1]).write_bytes(b"abc")

            owner = Owner(callback=materialize)
            rows = relay.materialize_files(owner, publisher, root,
                {name: text.encode() for name, text in value["helpers"].items()}, value["files"], diagnostics)
            self.assertEqual(len(owner.calls), 1)
            self.assertEqual(rows[0]["sha256"], row["expected_sha256"])
            self.assertEqual(rows[0]["name"], "original.zip")
            self.assertEqual(rows[0]["path"].read_bytes(), b"abc")

    def test_wrong_materialized_size_stops_without_second_transfer(self):
        with tempfile.TemporaryDirectory() as directory:
            root, diagnostics = Path(directory), []
            value = payload()
            value["files"].append({**value["files"][0], "asset_name": "second.zip"})

            def materialize(command, _kwargs, _raw):
                Path(command[command.index("materialize") + 1]).write_bytes(b"wrong-size")

            owner = Owner(callback=materialize)
            with self.assertRaisesRegex(relay.RelayError, "materialized_identity"):
                relay.materialize_files(owner, publisher, root,
                    {name: text.encode() for name, text in value["helpers"].items()}, value["files"], diagnostics)
            self.assertEqual(len(owner.calls), 1)

    def test_diagnostics_never_include_unregistered_key_helper_or_object_spools(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            log = root / "materialize-000.stderr"
            log.write_bytes(b"private synthetic failure detail")
            for name in ("decrypt.stdin", "authenticated-payload.json", "library_file_transfer.py"):
                (root / name).write_bytes(b"must-not-be-uploaded")
            rows = relay.diagnostic_rows(publisher, root, [log], "private_child_failed", "materialize")
            with zipfile.ZipFile(rows[0]["path"]) as archive:
                self.assertEqual(set(archive.namelist()),
                                 {"failure.json", "logs/materialize-000.stderr"})
                self.assertNotIn(b"must-not-be-uploaded", b"".join(archive.read(name) for name in archive.namelist()))

    def test_public_status_and_errors_exclude_key_nonce_transfer_and_helper_data(self):
        record = relay.public_record("SESSION_READY", context())
        self.assertEqual(set(record), {"status", "release_id", "run_id", "run_attempt",
                                       "source", "expires_at_unix"})
        self.assertEqual(relay.safe_code(ValueError("private signed transfer contents")),
                         "bounded_transport_or_input_failure")
        self.assertEqual(relay.safe_code(relay.RelayError("private_child_failed")), "private_child_failed")
        self.assertEqual(relay.safe_code(publisher.DeliveryError("draft_identity_changed"), publisher),
                         "draft_identity_changed")
        self.assertEqual(relay.safe_code(relay.RelayError("private signed transfer contents")),
                         "bounded_transport_or_input_failure")

    def test_http_observer_preserves_original_403_without_body_read_or_retry(self):
        response = ResponseFixture(403, headers={"X-RateLimit-Remaining": "0",
            "X-RateLimit-Reset": "2000000000", "Retry-After": "30"},
            raw=b'{"message":"API rate limit exceeded for private-detail"}')
        connection = ConnectionFixture(response)
        api = publisher.GitHub(relay.APPLICATION_REPOSITORY, "synthetic-private-token")
        api._connection = lambda _host: connection
        rows = []
        relay.observe_http(api, rows)
        with self.assertRaisesRegex(publisher.DeliveryError, "http_403") as failure:
            api.get("/releases/42")
        self.assertEqual(len(connection.requests), 1)
        self.assertEqual(response.reads, [])
        self.assertTrue(connection.closed)
        self.assertEqual(rows[0]["category"], "release_metadata")
        self.assertTrue(rows[0]["authenticated"])
        self.assertEqual(rows[0]["status"], 403)
        self.assertEqual(rows[0]["rate_headers"]["X-RateLimit-Remaining"], "0")
        self.assertIsNone(rows[0]["message"])
        self.assertEqual(rows[0]["message_source"], "BODY_NOT_READ")
        self.assertEqual(relay.failed_http(failure.exception, publisher, rows)["status"], 403)
        self.assertNotIn("synthetic-private-token", json.dumps(rows))
        self.assertNotIn("/releases/42", json.dumps(rows))

    def test_http_observer_keeps_anonymous_404_gate_and_only_fixed_message_prefix(self):
        raw = b'{"message":"Not Found private-detail","body":"must-not-be-retained"}'
        response = ResponseFixture(404, raw=raw)
        connection = ConnectionFixture(response)
        api = publisher.GitHub(relay.APPLICATION_REPOSITORY, "synthetic-private-token")
        api._connection = lambda _host: connection
        rows = []
        relay.observe_http(api, rows)
        api.hidden("/releases/42")
        self.assertFalse(rows[0]["authenticated"])
        self.assertEqual(rows[0]["status"], 404)
        self.assertEqual(rows[0]["message"], "Not Found")
        self.assertEqual(response.reads, [((8192,), {})])
        self.assertNotIn("private-detail", json.dumps(rows))
        self.assertNotIn("must-not-be-retained", json.dumps(rows))
        self.assertTrue(connection.closed)

    def test_http_observer_preserves_streamed_request_and_response_without_private_names(self):
        raw = b'{"private_asset_body":"never-recorded"}'
        response = ResponseFixture(201, raw=raw)
        connection, rows = ConnectionFixture(response), []
        observed = relay.ObservedConnection(connection, "uploads.github.com", rows)
        path = "/repos/" + relay.APPLICATION_REPOSITORY + "/releases/42/assets?name=private-file.zip"
        observed.putrequest("POST", path)
        observed.putheader("Authorization", "Bearer synthetic-private-token")
        observed.putheader("Content-Type", "application/octet-stream")
        self.assertEqual(observed.getresponse().read(8192), raw)
        self.assertEqual(connection.requests, [(("POST", path), {})])
        self.assertEqual(connection.headers[0], ("Authorization", "Bearer synthetic-private-token"))
        self.assertEqual(rows[0]["category"], "release_asset_upload")
        self.assertTrue(rows[0]["authenticated"])
        for private in ("private-file.zip", "synthetic-private-token", "never-recorded"):
            self.assertNotIn(private, json.dumps(rows))

    def test_http_observer_limits_headers_and_never_exposes_unknown_server_message(self):
        response = ResponseFixture(403, headers={"X-RateLimit-Remaining": "private-token",
            "X-RateLimit-Reset": "arbitrary-value", "Retry-After": "Thu, 03 Dec 2026 16:00:00 GMT"})
        self.assertEqual(relay.rate_headers(response),
                         {"X-RateLimit-Remaining": None, "X-RateLimit-Reset": None,
                          "Retry-After": "Thu, 03 Dec 2026 16:00:00 GMT"})
        self.assertIsNone(relay.error_message(b'{"message":"unknown private server text"}'))
        self.assertIsNone(relay.error_message(b"x" * 8193))
        self.assertEqual(relay.error_message(b'{"message":"API rate limit exceeded for private-ip"}'),
                         "API rate limit exceeded")

    def test_original_http_failure_snapshot_is_not_replaced_by_cleanup_requests(self):
        row = dict(category="release_metadata", method="GET", authenticated=False, status=403,
                   rate_headers={"X-RateLimit-Remaining": "0"}, message=None)
        rows = [row]
        self.assertIsNone(relay.failed_http(relay.RelayError("packet_timeout"), publisher, rows))
        self.assertIsNone(relay.failed_http(publisher.DeliveryError("http_404"), publisher, rows))
        retained = relay.failed_http(publisher.DeliveryError("http_403"), publisher, rows)
        rows.append({**row, "status": 404})
        self.assertEqual(retained["status"], 403)
        self.assertIsNot(retained, row)

    def test_http_observer_keeps_only_the_last_128_bounded_metadata_records(self):
        rows = []
        for _ in range(130):
            connection = relay.ObservedConnection(ConnectionFixture(ResponseFixture(404)),
                                                   "api.github.com", rows)
            connection.request("GET", "/repos/" + relay.APPLICATION_REPOSITORY + "/releases/42",
                               headers={"Accept": "application/json"})
            connection.getresponse()
        self.assertEqual(len(rows), 128)
        self.assertTrue(all(row["category"] == "release_metadata" and row["status"] == 404 for row in rows))

    def test_session_ready_quota_uses_only_latest_anonymous_api_headers_without_private_data(self):
        self.assertIsNone(relay.last_anonymous_api_request([]))
        rows, responses, connections = [], [], []
        routes = (
            ("api.github.com", False, "53"),
            ("api.github.com", False, "52"),
            ("api.github.com", True, "4998"),
            ("github.com", False, "51"),
            ("uploads.github.com", False, "50"),
        )
        for host, authenticated, remaining in routes:
            response = ResponseFixture(404, headers={"X-RateLimit-Remaining": remaining,
                "X-RateLimit-Reset": "1796316875"}, raw=b"private response body")
            connection = ConnectionFixture(response)
            observed = relay.ObservedConnection(connection, host, rows)
            headers = {"Authorization": "Bearer private-token"} if authenticated else {}
            observed.request("GET", "/repos/" + relay.APPLICATION_REPOSITORY +
                             "/releases/42?private=signed-value", headers=headers)
            observed.getresponse()
            responses.append(response)
            connections.append(connection)
        rows.append({**rows[1], "status": None})
        rows[1]["unexpected_private_key"] = "private-key"
        ready = relay.public_record("SESSION_READY", context())
        ready["last_anonymous_api_request"] = relay.last_anonymous_api_request(rows)
        projected = ready["last_anonymous_api_request"]
        self.assertEqual(projected["rate_headers"]["X-RateLimit-Remaining"], "52")
        self.assertEqual(projected["rate_headers"]["X-RateLimit-Reset"], "1796316875")
        self.assertTrue(projected["api_request"])
        self.assertIs(projected["authenticated"], False)
        self.assertEqual(projected["status"], 404)
        self.assertEqual(set(projected), {"category", "method", "api_request", "authenticated",
                                         "status", "observed_at_unix", "rate_headers"})
        self.assertTrue(all(not response.reads for response in responses))
        self.assertTrue(all(len(connection.requests) == 1 for connection in connections))
        for private in ("private", "signed-value", "Bearer", "github.com", "key_hex", "nonce_hex"):
            self.assertNotIn(private, json.dumps(ready))
        state = dict(id=42, tag="resonance-owner-fixed", container_commit="b" * 40)
        before = dict(name="Resonance owner handoff", prerelease=True)
        session = dict(schema=relay.SESSION_SCHEMA, context=context(),
                       key_hex="00" * 32, nonce_hex="11" * 24)
        update = relay.session_patch(state, session, before, anonymous_api=projected)
        self.assertEqual(update["name"], "Resonance owner handoff | BEFORE_FINAL_GUARD "
                         "remaining=52 reset=1796316875 observed=" + str(projected["observed_at_unix"]))
        self.assertEqual(json.loads(update["body"]), session)
        self.assertNotIn("key_hex", update["name"])
        self.assertEqual(relay.session_budget_name({"rate_headers": {
            "X-RateLimit-Remaining": "private-token", "X-RateLimit-Reset": "signed-url"},
            "observed_at_unix": True}),
            "Resonance owner handoff | BEFORE_FINAL_GUARD remaining=unknown reset=unknown observed=unknown")
        projected["rate_headers"]["X-RateLimit-Remaining"] = "0"
        self.assertEqual(rows[1]["rate_headers"]["X-RateLimit-Remaining"], "52")

    def test_session_patch_retains_every_private_draft_identity_field(self):
        state = dict(id=42, tag="resonance-owner-fixed", container_commit="b" * 40)
        before = dict(id=42, tag_name=state["tag"], target_commitish=state["container_commit"],
                      name="Resonance owner handoff", draft=True, prerelease=True, published_at=None)
        session = dict(schema=relay.SESSION_SCHEMA, context=context(),
                       key_hex="00" * 32, nonce_hex="11" * 24)
        body = relay.session_patch(state, session, before)
        self.assertEqual(set(body), {"tag_name", "target_commitish", "name", "draft",
                                     "prerelease", "make_latest", "body"})
        self.assertEqual(body["tag_name"], state["tag"])
        self.assertEqual(body["target_commitish"], state["container_commit"])
        self.assertIs(body["draft"], True)
        self.assertIs(body["prerelease"], True)
        self.assertEqual(body["name"], "Resonance owner handoff | BEFORE_FINAL_GUARD "
                         "remaining=unknown reset=unknown observed=unknown")
        self.assertEqual(body["make_latest"], "false")
        self.assertEqual(json.loads(body["body"]), session)
        with self.assertRaisesRegex(relay.RelayError, "session_release_metadata"):
            relay.session_patch(state, session, {**before, "prerelease": False})

    def test_session_metadata_is_a_body_free_bounded_whitelist(self):
        raw = dict(id=42, tag_name="original", target_commitish="b" * 40,
                   name="Resonance owner handoff", draft=True, prerelease=True,
                   published_at=None, body="private-key-and-nonce",
                   headers={"Authorization": "private-token"})
        row = relay.session_metadata("after_get", raw)
        self.assertEqual(set(row), {"phase", "id", "tag_name", "target_commitish",
                                   "name", "draft", "prerelease", "published_at"})
        self.assertNotIn("private", json.dumps(row))
        with self.assertRaisesRegex(relay.RelayError, "session_metadata_size"):
            relay.session_metadata("after_get", {**raw, "name": "x" * 3000})

    def test_known_orphan_cleanup_is_guarded_and_confirms_absence(self):
        api, expected, records, events, _assets = orphan_fixture()
        with patch.dict(relay.KNOWN_ORPHAN, expected, clear=True):
            result = relay.cleanup_known_orphan(api, publisher)
            self.assertEqual(result, dict(status="KNOWN_SESSION_DELETED", release_id=expected["id"]))
            repeated = relay.cleanup_known_orphan(api, publisher)
        self.assertEqual(repeated["status"], "KNOWN_SESSION_ABSENT")
        self.assertEqual(records, {})
        self.assertEqual(sum(kind == "delete" for kind, _ in events), 1)
        deleted = next(index for index, event in enumerate(events) if event[0] == "delete")
        self.assertGreaterEqual(sum(event[0] == "get" for event in events[:deleted]), 4)
        self.assertTrue(any(event[0] == "hidden" for event in events[:deleted]))
        self.assertTrue(any(event[0] == "get" for event in events[deleted + 1:]))

    def test_known_orphan_cleanup_refuses_changed_metadata_or_private_body(self):
        mutations = (("id", 123), ("draft", False), ("published_at", "2026-12-03T00:00:00Z"),
                     ("tag_name", "another-tag"), ("target_commitish", "e" * 40),
                     ("name", "different handoff"), ("prerelease", False),
                     ("body", "another-private-session"))
        for field, wrong in mutations:
            with self.subTest(field=field):
                api, expected, records, events, _assets = orphan_fixture()
                records[expected["id"]][field] = wrong
                with patch.dict(relay.KNOWN_ORPHAN, expected, clear=True):
                    with self.assertRaises((relay.RelayError, publisher.DeliveryError)):
                        relay.cleanup_known_orphan(api, publisher)
                self.assertFalse(any(kind == "delete" for kind, _ in events))

    def test_known_orphan_cleanup_cannot_delete_a_draft_with_any_asset(self):
        api, expected, _records, events, assets = orphan_fixture()
        assets.append({"id": 1, "name": "must-remain"})
        with patch.dict(relay.KNOWN_ORPHAN, expected, clear=True):
            with self.assertRaisesRegex(relay.RelayError, "orphan_assets_not_empty"):
                relay.cleanup_known_orphan(api, publisher)
        self.assertFalse(any(kind == "delete" for kind, _ in events))

    def test_controller_stop_is_compatible_with_owner_cleanup_and_disarms_repeated_signals(self):
        with patch.object(relay.signal, "setitimer") as timer, \
                patch.object(relay.signal, "signal") as handler:
            with self.assertRaises(SystemExit) as stopped:
                relay.stop_controller(relay.signal.SIGTERM, None)
        self.assertIsInstance(stopped.exception, relay.RelayStopped)
        timer.assert_called_once_with(relay.signal.ITIMER_REAL, 0)
        handler.assert_called_once_with(relay.signal.SIGTERM, relay.signal.SIG_IGN)

    def test_key_draft_is_deleted_after_timeout_or_stop_and_only_private_diagnostics_are_requested(self):
        for failure, cleanup_fails in ((relay.RelayError("packet_timeout"), False),
                                        (relay.RelayStopped(), False),
                                        (relay.RelayError("packet_timeout"), True)):
            with self.subTest(failure=type(failure).__name__, cleanup_fails=cleanup_fails), tempfile.TemporaryDirectory() as directory:
                releases, deleted, published = {}, [], []
                counter = [41]

                class API:
                    base = "/repos/" + relay.APPLICATION_REPOSITORY

                    def get(self, suffix):
                        if suffix.startswith("/git/ref/"):
                            raise publisher.DeliveryError("http_404")
                        release_id = int(suffix.rsplit("/", 1)[1])
                        if release_id not in releases:
                            raise publisher.DeliveryError("http_404")
                        return dict(releases[release_id])

                    def hidden(self, _suffix):
                        return None

                    def request(self, method, path, *, body):
                        self.assert_method = method
                        release_id = int(path.rsplit("/", 1)[1])
                        releases[release_id]["body"] = body["body"]
                        return dict(releases[release_id])

                    def delete(self, suffix):
                        if cleanup_fails:
                            raise publisher.DeliveryError("http_403")
                        release_id = int(suffix.rsplit("/", 1)[1])
                        deleted.append(release_id)
                        releases.pop(release_id)

                api = API()

                def publish(_api, _application, files, _run, _attempt, progress, **_options):
                    counter[0] += 1
                    release_id = counter[0]
                    state = dict(id=release_id, tag="synthetic-" + str(release_id),
                                 container_commit="d" * 40, assets=[{"name": row["name"]} for row in files],
                                 status="PASS")
                    releases[release_id] = dict(id=release_id, draft=True, published_at=None,
                        tag_name=state["tag"], target_commitish=state["container_commit"],
                        name="Resonance owner handoff", prerelease=True, body="")
                    published.append([row["name"] for row in files])
                    progress(state)
                    return state

                fake = SimpleNamespace(GitHub=lambda *_args: api, publish=publish,
                    DeliveryError=publisher.DeliveryError, draft_identity=publisher.draft_identity,
                    hash_file=publisher.hash_file)
                env = {"GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": relay.APPLICATION_REPOSITORY,
                       "GITHUB_RUN_ID": "12345", "GITHUB_RUN_ATTEMPT": "1", "GITHUB_SHA": "a" * 40,
                       "GH_TOKEN": "private-github-token-value", "RUNNER_TEMP": directory}
                output = io.StringIO()
                flags = SimpleNamespace(**{name: getattr(sys.flags, name)
                                           for name in dir(sys.flags) if not name.startswith("_")})
                flags.isolated = True
                with patch.dict(os.environ, env, clear=True), patch.object(sys, "argv", ["relay"]), \
                        patch.object(relay.sys, "flags", flags), \
                        patch.object(relay.sys, "dont_write_bytecode", True), \
                        patch.object(relay, "load_bound_tools", return_value=(fake, Owner())), \
                        patch.object(relay, "observe_http", side_effect=lambda api, _rows: api), \
                        patch.object(relay.shutil, "which", return_value=sys.executable), \
                        patch.object(relay, "receive_packet", side_effect=failure), \
                        patch.object(relay.signal, "signal"), patch.object(relay.signal, "setitimer"), \
                        patch.object(relay.secrets, "token_bytes", side_effect=(b"k" * 32, b"n" * 24)), \
                        redirect_stdout(output):
                    self.assertEqual(relay.main(), 1)
                self.assertEqual(deleted, [] if cleanup_fails else [42])
                self.assertEqual(published, [[], ["relay-diagnostics.zip"]])
                self.assertNotIn("key_hex", output.getvalue())
                self.assertNotIn("6b" * 32, output.getvalue())
                result = json.loads(output.getvalue().splitlines()[-1])
                self.assertEqual(result["session_deleted"], not cleanup_fails)
                self.assertEqual(result["status"], "RELAY_FAILED")
                self.assertEqual(result["code"], "packet_timeout" if isinstance(failure, relay.RelayError)
                                 else "controller_stopped")
                self.assertEqual(result["cleanup_code"], "session_cleanup_unconfirmed" if cleanup_fails else None)


if __name__ == "__main__":
    unittest.main()
