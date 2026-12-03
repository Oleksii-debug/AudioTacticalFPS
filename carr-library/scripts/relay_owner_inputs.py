"""One-use private Library input relay; never publishes a release or public payload.

The receiver creates an anonymously hidden owner draft and generates the only
session key. The coordinator sends an authenticated ciphertext packet through a
fresh public branch. Original Library helpers and complete transfer objects are
decrypted only in private temporary storage and never copied into the repository.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote
import zipfile

APPLICATION_REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
APPLICATION_COMMIT = "47616c6d0940060fe7286db22a475fbfc279778b"
PACKET_PREFIX = "resonance/private-library-packet-20261203-764ac38"
PACKET_PATH = "relay-packets/packet.json"
PACKET_SCHEMA = "resonance.private-library-relay.packet.v1"
PAYLOAD_SCHEMA = "resonance.private-library-relay.payload.v1"
SESSION_SCHEMA = "resonance.private-library-relay.session.v1"
WAIT_SECONDS = 45 * 60
TOTAL_SECONDS = 80 * 60
MAX_PACKET = 900_000
MAX_PLAINTEXT = 384 * 1024
MAX_FILES = 8
MAX_ASSET = 1_900_000_000
LOG_LIMIT = 1024 * 1024
PUBLISHER_BLOB = "7abbd74f15771e593894add35c5b6873ea5d23b0"
NACL_BLOB = "7ea5fb5883289b49f8d543f2d48af7132c3c6a6d"
NACL_SHA256 = "6bcd37a3b20dce913f82d4b23e4e2b661058b4b953df8a3f8c45d56ac4f72447"
LICENSE_BLOB = "cf1ab25da0349f84a3fdd40032f0ce99db813b8b"
HELPER_PINS = {
    "library_file_transfer.py": (22298, "b80c8f64ce1296a55ac1592810d3085e408384f595f101c12da88573f7ccafc1c86e513f59ae2851d0a09dab264f89496b3d6734708ad41ef5932beb8370d4e3"),
    "library_hosted_apps.py": (16329, "f9b70ced514b2d888bf8c12417406941101688d1626fc2860d77181711b683d3d827751c319a1c515654edbeee12660e4715b756456915f71d5eeb9ea74d2761"),
}
CONTEXT_KEYS = {
    "repository", "run_id", "run_attempt", "application_repository",
    "application_commit", "qualification_commit", "release_id",
    "expires_at_unix", "packet_branch", "packet_path",
}
KNOWN_ORPHAN = {
    "id": 467956780,
    "tag": "untagged-01065e0c019f2bb54b0d",
    "container_commit": "576c60ad86bae377cf5645908ad18e2c86aa72b8",
    "name": "Resonance owner handoff",
    "prerelease": True,
    "context": {
        "application_commit": "47616c6d0940060fe7286db22a475fbfc279778b",
        "application_repository": "Oleksii-debug/AudioTacticalFPS",
        "expires_at_unix": 1796314793,
        "packet_branch": "resonance/private-library-packet-20261203-764ac38-47139886554-1",
        "packet_path": "relay-packets/packet.json",
        "qualification_commit": "584412b7ed58387196d7fd231fe1d7e51b2dc561",
        "release_id": 467956780,
        "repository": "Oleksii-debug/AudioTacticalFPS",
        "run_attempt": "1",
        "run_id": "47139886554"
    },
    "body_bytes": 685,
    "body_sha512": "d89df3a8efecf7e62b3d03437bdaad657a5edee5ce3702d553e756e9d0cc9a6b798ca4ea0fe300d75db7f1e00adfb8d5e6c79d7d3430f654936fdf4542242aa3"
}
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


class RelayError(RuntimeError):
    """A fixed public error code; never include private input in the message."""


class RelayStopped(SystemExit):
    pass


def stop_controller(_number=None, _frame=None):
    # Existing owned-process cleanup explicitly defers SystemExit until quiescent.
    # Deliver the deadline once; do not interrupt that cleanup every second.
    signal.setitimer(signal.ITIMER_REAL, 0)
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    raise RelayStopped()


def require(value, code):
    if not value:
        raise RelayError(code)


def unique(pairs):
    result = {}
    for name, value in pairs:
        require(name not in result, "duplicate_json_key")
        result[name] = value
    return result


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, allow_nan=False) + "\n").encode("ascii")


def decode(raw, maximum):
    require(type(raw) is bytes and 0 < len(raw) <= maximum, "json_size")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def blob_hash(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def safe_code(error, publisher=None):
    if isinstance(error, RelayStopped):
        return "controller_stopped"
    approved = isinstance(error, RelayError) or (
        publisher is not None and isinstance(error, publisher.DeliveryError))
    if approved and re.fullmatch(r"[a-z0-9_]{1,96}", str(error)):
        return str(error)
    return "bounded_transport_or_input_failure"


def private_write(path, raw, mode=0o600):
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.chmod(path, mode)


def public_record(status, context):
    value = {"status": status, "release_id": context["release_id"],
             "run_id": context["run_id"], "run_attempt": context["run_attempt"],
             "source": context["application_commit"],
             "expires_at_unix": context["expires_at_unix"]}
    return value


def validate_context(value):
    require(type(value) is dict and set(value) == CONTEXT_KEYS, "context_shape")
    require(value["repository"] == APPLICATION_REPOSITORY
            and value["application_repository"] == APPLICATION_REPOSITORY
            and value["application_commit"] == APPLICATION_COMMIT, "application_context")
    require(all(type(value[key]) is str and re.fullmatch(r"[1-9][0-9]{0,19}", value[key])
                for key in ("run_id", "run_attempt")), "run_context")
    require(type(value["qualification_commit"]) is str
            and re.fullmatch(r"[0-9a-f]{40}", value["qualification_commit"]), "qualification_context")
    require(type(value["release_id"]) is int and value["release_id"] > 0
            and type(value["expires_at_unix"]) is int and value["expires_at_unix"] > 0,
            "session_context")
    branch = PACKET_PREFIX + "-" + value["run_id"] + "-" + value["run_attempt"]
    require(value["packet_branch"] == branch and value["packet_path"] == PACKET_PATH,
            "packet_context")
    return value


def validate_packet(value, context, now):
    validate_context(context)
    require(type(value) is dict and set(value) == {"schema", "context", "ciphertext_hex"}
            and value["schema"] == PACKET_SCHEMA and value["context"] == context,
            "packet_identity")
    require(now < context["expires_at_unix"], "session_expired")
    text = value["ciphertext_hex"]
    require(type(text) is str and 32 <= len(text) <= (MAX_PLAINTEXT + 16) * 2
            and len(text) % 2 == 0 and re.fullmatch(r"[0-9a-f]+", text), "ciphertext_encoding")
    return text


def validate_payload(value, context):
    require(type(value) is dict and set(value) == {"schema", "context", "helpers", "files"}
            and value["schema"] == PAYLOAD_SCHEMA and value["context"] == context,
            "authenticated_context")
    helpers = value["helpers"]
    require(type(helpers) is dict and set(helpers) == set(HELPER_PINS), "helper_set")
    verified = {}
    for name, (size, expected) in HELPER_PINS.items():
        require(type(helpers[name]) is str, "helper_encoding")
        raw = helpers[name].encode("utf-8")
        require(len(raw) == size and hashlib.sha512(raw).hexdigest() == expected,
                "helper_identity")
        verified[name] = raw
    files = value["files"]
    require(type(files) is list and 1 <= len(files) <= MAX_FILES, "file_count")
    names = set()
    for row in files:
        require(type(row) is dict
                and set(row) == {"asset_name", "expected_bytes", "expected_sha256", "transfer"},
                "file_shape")
        name = row["asset_name"]
        require(type(name) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,159}", name)
                and name != "resonance-access-probe.txt" and name.casefold() not in names,
                "asset_name")
        names.add(name.casefold())
        require(type(row["expected_bytes"]) is int and 0 < row["expected_bytes"] <= MAX_ASSET,
                "input_size")
        expected = row["expected_sha256"]
        require(expected is None or type(expected) is str and re.fullmatch(r"[0-9a-f]{64}", expected),
                "input_digest")
        transfer = row["transfer"]
        require(type(transfer) is dict and transfer.get("workspace_path") is None
                and type(transfer.get("download_url")) is str and bool(transfer["download_url"]),
                "signed_transfer_required")
    return verified, files


def child_environment(private):
    # No GitHub, connector, proxy or other parent secret is inherited.
    result = {key: os.environ[key] for key in ("PATH", "LANG", "LC_ALL")
              if key in os.environ}
    result.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", TMPDIR=str(private))
    return result


def load_bound_tools(commit):
    require(ROOT.is_dir() and not ROOT.is_symlink(), "source_root")
    actual = subprocess.check_output(
        ["git", "--no-replace-objects", "-C", str(ROOT), "rev-parse", "HEAD"],
        text=True, timeout=15).strip()
    require(actual == commit, "qualification_checkout")
    paths = ("carr-library/scripts/relay_owner_inputs.py",
             "carr-library/scripts/decrypt_owner_packet.cjs",
             "carr-library/scripts/publish_owner_draft.py",
             "carr-library/scripts/owner_relay_vendor/nacl-fast.js",
             "carr-library/scripts/owner_relay_vendor/LICENSE")
    for relative in paths:
        raw = (ROOT / relative).read_bytes()
        committed = subprocess.check_output(
            ["git", "--no-replace-objects", "-C", str(ROOT), "show", commit + ":" + relative],
            timeout=15)
        require(raw == committed, "qualification_source_changed")
    publisher_path = HERE / "publish_owner_draft.py"
    require(blob_hash(publisher_path.read_bytes()) == PUBLISHER_BLOB, "publisher_identity")
    nacl = (HERE / "owner_relay_vendor/nacl-fast.js").read_bytes()
    require(blob_hash(nacl) == NACL_BLOB and hashlib.sha256(nacl).hexdigest() == NACL_SHA256,
            "crypto_source_identity")
    require(blob_hash((HERE / "owner_relay_vendor/LICENSE").read_bytes()) == LICENSE_BLOB,
            "crypto_license_identity")
    difference = subprocess.run(
        ["git", "--no-replace-objects", "-C", str(ROOT), "diff", "--quiet",
         APPLICATION_COMMIT, "--", "carr-library/src", "carr-library/bootstrap"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
    require(difference.returncode == 0, "owner_source_changed")
    spec = importlib.util.spec_from_file_location("private_owner_publisher", publisher_path)
    publisher = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(publisher)
    # Tooling-only source use: keep the existing tested process-family owner.
    sys.path.insert(0, str(ROOT / "carr-library/src"))
    from carr_library.audio import capture_process
    require(Path(capture_process.__file__).resolve() ==
            ROOT / "carr-library/src/carr_library/audio/capture_process.py", "owner_origin")
    return publisher, capture_process


def http_category(host, method, path):
    """Only closed route labels enter diagnostics; no URLs, query or asset names."""
    path = path.partition("?")[0]
    base = "/repos/" + APPLICATION_REPOSITORY
    if host == "github.com":
        return "anonymous_release_download"
    if host == "uploads.github.com":
        return "release_asset_upload"
    if path == base:
        return "repository_metadata"
    if path.startswith(base + "/commits/"):
        return "container_commit"
    if path.startswith(base + "/git/commits/"):
        return "application_commit"
    if path.startswith(base + "/git/ref/heads/"):
        return "packet_branch"
    if path.startswith(base + "/contents/"):
        return "packet_file"
    if path == base + "/releases":
        return "release_create"
    if path.startswith(base + "/releases/assets/"):
        return "release_asset_metadata"
    if re.fullmatch(re.escape(base) + r"/releases/[0-9]+/assets", path):
        return "release_asset_inventory"
    if re.fullmatch(re.escape(base) + r"/releases/[0-9]+", path):
        return "release_metadata"
    return "other_github_request"


def rate_headers(response):
    values = {}
    for name in ("X-RateLimit-Remaining", "X-RateLimit-Reset", "Retry-After"):
        value = response.getheader(name)
        valid = type(value) is str and re.fullmatch(r"[0-9]{1,12}", value)
        if name == "Retry-After" and type(value) is str:
            valid = valid or re.fullmatch(
                r"(Mon|Tue|Wed|Thu|Fri|Sat|Sun), [0-9]{2} "
                r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) "
                r"[0-9]{4} [0-9]{2}:[0-9]{2}:[0-9]{2} GMT", value)
        values[name] = value if valid else None
    return values


def error_message(raw):
    # Fixed recognized prefixes only, never arbitrary server text or identifiers.
    if type(raw) is not bytes or len(raw) > 8192:
        return None
    try:
        value = json.loads(raw).get("message")
    except (ValueError, UnicodeError, AttributeError):
        return None
    if type(value) is not str:
        return None
    for prefix in ("Not Found", "Bad credentials", "Resource not accessible by integration",
                   "Resource not accessible by personal access token", "Forbidden",
                   "API rate limit exceeded", "You have exceeded a secondary rate limit",
                   "This API request has been rate limited"):
        if value == prefix or value.startswith(prefix + " ") or value.startswith(prefix + "."):
            return prefix
    return None


class ObservedResponse:
    def __init__(self, response, row):
        self.response, self.row = response, row

    def __getattr__(self, name):
        return getattr(self.response, name)

    def read(self, *args, **kwargs):
        raw = self.response.read(*args, **kwargs)
        # Only observe bytes the unchanged publisher itself asks to read.
        # In particular, a failed status check never triggers an extra body read.
        if self.row["status"] is not None and self.row["status"] >= 400:
            self.row["message"] = error_message(raw)
            self.row["message_source"] = "ORIGINAL_CALLER_READ"
        return raw


class ObservedConnection:
    def __init__(self, connection, host, rows):
        self.connection, self.host, self.rows = connection, host, rows
        self.method, self.path, self.authenticated = "UNKNOWN", "", False

    def __getattr__(self, name):
        return getattr(self.connection, name)

    def request(self, method, path, *args, **kwargs):
        self.method, self.path = method, path
        headers = kwargs.get("headers", args[1] if len(args) > 1 else {})
        self.authenticated = any(str(name).casefold() == "authorization" for name in headers)
        return self.connection.request(method, path, *args, **kwargs)

    def putrequest(self, method, path, *args, **kwargs):
        self.method, self.path, self.authenticated = method, path, False
        return self.connection.putrequest(method, path, *args, **kwargs)

    def putheader(self, name, *values):
        if name.casefold() == "authorization":
            self.authenticated = True
        return self.connection.putheader(name, *values)

    def getresponse(self):
        row = {"category": http_category(self.host, self.method, self.path),
               "method": self.method if self.method in ("GET", "POST", "PATCH", "DELETE") else "OTHER",
               "api_request": self.host == "api.github.com",
               "authenticated": self.authenticated, "status": None,
               "rate_headers": {name: None for name in
                                ("X-RateLimit-Remaining", "X-RateLimit-Reset", "Retry-After")},
               "message": None, "message_source": "BODY_NOT_READ",
               "observed_at_unix": int(time.time())}
        self.rows.append(row)
        if len(self.rows) > 128:
            del self.rows[0]
        response = self.connection.getresponse()
        row.update(status=response.status, rate_headers=rate_headers(response))
        return ObservedResponse(response, row)


def observe_http(api, rows):
    original = api._connection

    def connection(host):
        return ObservedConnection(original(host), host, rows)

    api._connection = connection
    return api


def failed_http(error, publisher, rows):
    if isinstance(error, publisher.DeliveryError):
        match = re.fullmatch(r"http_([0-9]{3})", str(error))
        if match and rows and rows[-1]["status"] == int(match[1]):
            return dict(rows[-1])
    return None


def last_anonymous_api_request(rows):
    """Return already observed API quota only; no request or response body read."""
    for row in reversed(rows):
        if (row.get("api_request") is True and row.get("authenticated") is False
                and type(row.get("status")) is int):
            value = {key: row[key] for key in
                     ("category", "method", "api_request", "authenticated", "status",
                      "observed_at_unix")}
            value["rate_headers"] = dict(row["rate_headers"])
            return value
    return None


def api_optional(api, publisher, suffix):
    try:
        return api.get(suffix)
    except publisher.DeliveryError as error:
        if str(error) == "http_404":
            return None
        raise


def guard_session(api, publisher, state):
    suffix = "/releases/" + str(state["id"])
    publisher.draft_identity(api.get(suffix), state)
    api.hidden(suffix)
    publisher.draft_identity(api.get(suffix), state)


def delete_session(api, publisher, state):
    guard_session(api, publisher, state)
    suffix = "/releases/" + str(state["id"])
    api.delete(suffix)
    require(api_optional(api, publisher, suffix) is None, "session_delete_unconfirmed")


def session_budget_name(observation):
    """Safe pre-final-guard quota metadata on the already required private PATCH."""
    observation = observation or {}
    headers = observation.get("rate_headers") or {}

    def number(value):
        return value if type(value) is str and re.fullmatch(r"[0-9]{1,12}", value) else "unknown"

    observed = observation.get("observed_at_unix")
    observed = str(observed) if type(observed) is int and 0 <= observed < 10**12 else "unknown"
    return ("Resonance owner handoff | BEFORE_FINAL_GUARD remaining="
            + number(headers.get("X-RateLimit-Remaining")) + " reset="
            + number(headers.get("X-RateLimit-Reset")) + " observed=" + observed)


def session_patch(state, session, before, *, anonymous_api=None):
    require(before.get("name") == "Resonance owner handoff" and before.get("prerelease") is True,
            "session_release_metadata")
    return {"tag_name": state["tag"], "target_commitish": state["container_commit"],
            "name": session_budget_name(anonymous_api), "draft": True, "prerelease": True,
            "make_latest": "false", "body": json_bytes(session).decode("ascii")}


def session_metadata(phase, value):
    # Explicit safe metadata only. Never capture the release body or API headers.
    row = {key: value.get(key) for key in
           ("id", "tag_name", "target_commitish", "name", "draft", "prerelease", "published_at")}
    row["phase"] = phase
    require(len(json_bytes(row)) <= 2048, "session_metadata_size")
    return row


def cleanup_known_orphan(api, publisher):
    expected = KNOWN_ORPHAN
    suffix = "/releases/" + str(expected["id"])
    value = api_optional(api, publisher, suffix)
    if value is None:
        api.hidden(suffix)
        return {"status": "KNOWN_SESSION_ABSENT", "release_id": expected["id"]}

    def verify(current):
        publisher.draft_identity(current, expected)
        require(current.get("name") == expected["name"]
                and current.get("prerelease") is True, "orphan_release_metadata")
        body = current.get("body")
        require(type(body) is str
                and len(body.encode("utf-8")) == expected["body_bytes"]
                and hashlib.sha512(body.encode("utf-8")).hexdigest() == expected["body_sha512"],
                "orphan_body_identity")
        session = decode(body.encode("utf-8"), MAX_PACKET)
        require(type(session) is dict
                and set(session) == {"schema", "context", "key_hex", "nonce_hex"}
                and session["schema"] == SESSION_SCHEMA
                and session["context"] == expected["context"], "orphan_session_context")
        validate_context(session["context"])
        require(type(session["key_hex"]) is str and type(session["nonce_hex"]) is str
                and re.fullmatch(r"[0-9a-f]{64}", session["key_hex"])
                and re.fullmatch(r"[0-9a-f]{48}", session["nonce_hex"]), "orphan_session_shape")
        require(api.get(suffix + "/assets?per_page=100") == [], "orphan_assets_not_empty")

    verify(value)
    api.hidden(suffix)
    verify(api.get(suffix))
    api.delete(suffix)
    require(api_optional(api, publisher, suffix) is None, "orphan_delete_unconfirmed")
    api.hidden(suffix)
    return {"status": "KNOWN_SESSION_DELETED", "release_id": expected["id"]}


def receive_packet(api, publisher, context):
    deadline = time.monotonic() + WAIT_SECONDS
    suffix = "/git/ref/heads/" + quote(context["packet_branch"], safe="/")
    while time.monotonic() < deadline:
        require(time.time() < context["expires_at_unix"], "session_expired")
        ref = api_optional(api, publisher, suffix)
        if ref is not None:
            require(ref.get("ref") == "refs/heads/" + context["packet_branch"]
                    and ref.get("object", {}).get("type") == "commit", "packet_ref")
            commit = ref["object"].get("sha")
            require(type(commit) is str and re.fullmatch(r"[0-9a-f]{40}", commit), "packet_commit")
            # Read the one immutable commit once. A bad packet is never retried.
            value = api.get("/contents/" + PACKET_PATH + "?ref=" + commit)
            require(value.get("type") == "file" and value.get("path") == PACKET_PATH
                    and type(value.get("size")) is int and 0 < value["size"] <= MAX_PACKET
                    and value.get("encoding") == "base64", "packet_file")
            encoded = value.get("content")
            require(type(encoded) is str, "packet_file_encoding")
            raw = base64.b64decode("".join(encoded.split()), validate=True)
            require(len(raw) == value["size"] and blob_hash(raw) == value.get("sha"),
                    "packet_git_identity")
            packet = decode(raw, MAX_PACKET)
            validate_packet(packet, context, time.time())
            return packet, {"commit": commit, "git_blob": value["sha"],
                            "sha256": hashlib.sha256(raw).hexdigest()}
        time.sleep(10)
    raise RelayError("packet_timeout")


def run_private(owner, command, raw_input, private, label, seconds, diagnostics):
    require(re.fullmatch(r"[a-z0-9_-]+", label), "private_label")
    input_path = private / (label + ".stdin")
    stdout_path, stderr_path = private / (label + ".stdout"), private / (label + ".stderr")
    private_write(input_path, raw_input)
    diagnostics.extend((stdout_path, stderr_path))
    process = None
    try:
        with input_path.open("rb") as incoming, stdout_path.open("xb", buffering=0) as stdout, \
                stderr_path.open("xb", buffering=0) as stderr:
            try:
                process = owner.start_owned_process(
                    command, cwd=str(private), env=child_environment(private),
                    stdin_file=incoming, stdout=stdout, stderr=stderr)
                deadline = time.monotonic() + seconds
                while process.poll() is None:
                    require(time.monotonic() < deadline, "private_child_timeout")
                    require(os.fstat(stdout.fileno()).st_size + os.fstat(stderr.fileno()).st_size <= LOG_LIMIT,
                            "private_log_limit")
                    time.sleep(.1)
                result = process.returncode
            finally:
                if process is not None:
                    require(owner.stop_owned_process(process), "private_child_cleanup")
            require(os.fstat(stdout.fileno()).st_size + os.fstat(stderr.fileno()).st_size <= LOG_LIMIT,
                    "private_log_limit")
        require(result == 0, "private_child_failed")
    finally:
        input_path.unlink(missing_ok=True)


def materialize_files(owner, publisher, private, helpers, files, diagnostics):
    helper_root, input_root = private / "helpers", private / "inputs"
    helper_root.mkdir(mode=0o700)
    input_root.mkdir(mode=0o700)
    for name, raw in helpers.items():
        private_write(helper_root / name, raw, 0o700)
    require(shutil.disk_usage(private).free >= sum(row["expected_bytes"] for row in files) + 128 * 1024**2,
            "input_disk_capacity")
    manifest_rows = []
    for index, row in enumerate(files):
        relative = "input-" + str(index).zfill(3)
        destination = input_root / relative
        require(not os.path.lexists(destination), "input_destination_exists")
        command = [sys.executable, "-B", "-X", "utf8",
                   str(helper_root / "library_file_transfer.py"), "materialize", str(destination)]
        if row["expected_sha256"] is not None:
            command += ["--expected-sha256", row["expected_sha256"]]
        run_private(owner, command, json_bytes(row["transfer"]), private,
                    "materialize-" + str(index).zfill(3), 900, diagnostics)
        info = destination.lstat()
        require(stat.S_ISREG(info.st_mode) and not destination.is_symlink()
                and info.st_nlink == 1 and info.st_size == row["expected_bytes"], "materialized_identity")
        checksum, size, _identity = publisher.hash_file(destination)
        require(row["expected_sha256"] is None or checksum == row["expected_sha256"],
                "materialized_digest")
        manifest_rows.append({"name": row["asset_name"], "file": relative,
                              "bytes": size, "sha256": checksum})
    manifest = input_root / "owner-files.json"
    private_write(manifest, json_bytes({"schema": 1, "application_commit": APPLICATION_COMMIT,
                                       "files": manifest_rows}))
    return publisher.read_manifest(input_root, manifest, APPLICATION_COMMIT)


def diagnostic_rows(publisher, private, diagnostics, code, stage, *, metadata_rows=(), cleanup_code=None, http_rows=()):
    path = private / "relay-diagnostics.zip"
    with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("failure.json", json_bytes(
            {"status": "FAIL", "code": code, "stage": stage, "cleanup_code": cleanup_code}))
        if metadata_rows:
            archive.writestr("session-metadata.json", json_bytes(list(metadata_rows)))
        if http_rows:
            archive.writestr("http-metadata.json", json_bytes(list(http_rows)))
        for entry in diagnostics:
            # Only explicitly registered stdout/stderr. Never include stdin,
            # decrypted objects, helper sources or session-key material.
            require(entry.parent == private and entry.suffix in (".stdout", ".stderr")
                    and not entry.is_symlink(), "diagnostic_path")
            if not entry.exists():
                continue
            require(entry.stat().st_size <= LOG_LIMIT, "diagnostic_size")
            archive.write(entry, "logs/" + entry.name)
    checksum, size, identity = publisher.hash_file(path)
    return [dict(path=path, name="relay-diagnostics.zip", bytes=size, sha256=checksum, identity=identity)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cleanup-known-orphan", action="store_true",
                        help="Delete only the exact failed session467956780 after its closed identity checks.")
    args = parser.parse_args()
    require(os.environ.get("GITHUB_ACTIONS") == "true" and sys.platform == "linux"
            and sys.flags.isolated and sys.dont_write_bytecode, "actions_runtime_required")
    require(os.environ.get("GITHUB_REPOSITORY") == APPLICATION_REPOSITORY, "repository_scope")
    run_id, attempt, commit = (os.environ.get(key, "") for key in
                               ("GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT", "GITHUB_SHA"))
    require(re.fullmatch(r"[1-9][0-9]{0,19}", run_id) and re.fullmatch(r"[1-9][0-9]{0,19}", attempt)
            and re.fullmatch(r"[0-9a-f]{40}", commit), "workflow_identity")
    token = os.environ.pop("GH_TOKEN", None) or os.environ.pop("GITHUB_TOKEN", None)
    # Remove both names even if the first one was present.
    os.environ.pop("GH_TOKEN", None)
    os.environ.pop("GITHUB_TOKEN", None)
    require(type(token) is str and len(token) >= 20, "token_missing")
    publisher, owner = load_bound_tools(commit)
    http_rows = []
    api = observe_http(publisher.GitHub(APPLICATION_REPOSITORY, token), http_rows)
    if args.cleanup_known_orphan:
        try:
            result = cleanup_known_orphan(api, publisher)
        except Exception as error:
            print(json.dumps({"status": "KNOWN_SESSION_CLEANUP_FAILED",
                              "release_id": KNOWN_ORPHAN["id"],
                              "code": safe_code(error, publisher),
                              "failed_request": failed_http(error, publisher, http_rows)}, sort_keys=True), flush=True)
            return 1
        print(json.dumps(result, sort_keys=True), flush=True)
        return 0
    node = shutil.which("node")
    require(node is not None and Path(node).is_absolute(), "node_missing")
    node = str(Path(node).resolve(strict=True))
    packet_branch = PACKET_PREFIX + "-" + run_id + "-" + attempt
    require(api_optional(api, publisher, "/git/ref/heads/" + quote(packet_branch, safe="/")) is None,
            "packet_branch_already_exists")
    previous_umask = os.umask(0o077)
    old_alarm, old_term = signal.getsignal(signal.SIGALRM), signal.getsignal(signal.SIGTERM)
    started = time.monotonic()
    key_state, delivery_state, diagnostic_state = {}, {}, {}
    context, diagnostics, metadata_rows = None, [], []
    session_deleted, code, cleanup_code, stage = False, None, None, "session"
    primary_http, cleanup_http = None, None
    key, nonce = bytearray(), bytearray()

    def watchdog(_number, _frame):
        if time.monotonic() - started >= TOTAL_SECONDS:
            stop_controller()

    def remember(target):
        def capture(value):
            target.clear()
            target.update(value)
        return capture

    try:
        with tempfile.TemporaryDirectory(prefix="resonance-private-input-", dir=os.environ["RUNNER_TEMP"]) as directory:
            private = Path(directory).resolve(strict=True)
            os.chmod(private, 0o700)
            try:
                signal.signal(signal.SIGTERM, stop_controller)
                signal.signal(signal.SIGALRM, watchdog)
                signal.setitimer(signal.ITIMER_REAL, 1, 1)
                publisher.publish(api, APPLICATION_COMMIT, [], run_id, attempt, remember(key_state),
                                  probe_only=False, application_repository=APPLICATION_REPOSITORY)
                guard_session(api, publisher, key_state)
                context = validate_context({
                    "repository": APPLICATION_REPOSITORY, "run_id": run_id, "run_attempt": attempt,
                    "application_repository": APPLICATION_REPOSITORY,
                    "application_commit": APPLICATION_COMMIT, "qualification_commit": commit,
                    "release_id": key_state["id"], "expires_at_unix": int(time.time()) + WAIT_SECONDS,
                    "packet_branch": packet_branch, "packet_path": PACKET_PATH,
                })
                key, nonce = bytearray(secrets.token_bytes(32)), bytearray(secrets.token_bytes(24))
                session = {"schema": SESSION_SCHEMA, "context": context,
                           "key_hex": key.hex(), "nonce_hex": nonce.hex()}
                suffix = "/releases/" + str(key_state["id"])
                before = api.get(suffix)
                publisher.draft_identity(before, key_state)
                metadata_rows.append(session_metadata("before_patch", before))
                reply = api.request("PATCH", api.base + suffix,
                                    body=session_patch(key_state, session, before,
                                        anonymous_api=last_anonymous_api_request(http_rows)))
                metadata_rows.append(session_metadata("patch_reply", reply))
                after = api.get(suffix)
                metadata_rows.append(session_metadata("after_get", after))
                publisher.draft_identity(reply, key_state)
                publisher.draft_identity(after, key_state)
                guard_session(api, publisher, key_state)
                require(decode(after["body"].encode("utf-8"), MAX_PACKET) == session,
                        "session_body_changed")
                ready = public_record("SESSION_READY", context)
                ready["last_anonymous_api_request"] = last_anonymous_api_request(http_rows)
                print(json.dumps(ready), flush=True)
                stage = "packet"
                packet, packet_identity = receive_packet(api, publisher, context)
                stage = "decrypt"
                plaintext = private / "authenticated-payload.json"
                run_private(owner, [node, str(HERE / "decrypt_owner_packet.cjs"), str(plaintext)],
                            json_bytes({"key_hex": key.hex(), "nonce_hex": nonce.hex(),
                                        "ciphertext_hex": packet["ciphertext_hex"]}),
                            private, "decrypt", 30, diagnostics)
                value = decode(plaintext.read_bytes(), MAX_PLAINTEXT)
                helpers, files = validate_payload(value, context)
                require(len(files) == 8, "expected_input_count")
                plaintext.unlink()
                # Consume the one-use session before executing any private helper.
                delete_session(api, publisher, key_state)
                session_deleted = True
                key[:] = b"\0" * len(key)
                nonce[:] = b"\0" * len(nonce)
                session.clear()
                stage = "materialize"
                rows = materialize_files(owner, publisher, private, helpers, files, diagnostics)
                stage = "owner_delivery"
                publisher.publish(api, APPLICATION_COMMIT, rows, run_id, attempt, remember(delivery_state),
                                  probe_only=False, application_repository=APPLICATION_REPOSITORY)
                require(delivery_state.get("status") == "PASS"
                        and len(delivery_state.get("assets", ())) == len(files), "owner_delivery_incomplete")
                stage = "complete"
            except BaseException as error:
                code = safe_code(error, publisher)
                primary_http = failed_http(error, publisher, http_rows)
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
                cleanup_expired = [False]

                def cleanup_timeout(_number, _frame):
                    cleanup_expired[0] = True
                    raise RelayStopped()

                # Leave a five-minute cleanup reserve inside the 90-minute job.
                signal.signal(signal.SIGALRM, cleanup_timeout)
                signal.setitimer(signal.ITIMER_REAL, 300, 0)
                key[:] = b"\0" * len(key)
                nonce[:] = b"\0" * len(nonce)
                if key_state.get("id") and not session_deleted:
                    try:
                        delete_session(api, publisher, key_state)
                        session_deleted = True
                    except BaseException as error:
                        cleanup_code = "session_cleanup_unconfirmed"
                        cleanup_http = failed_http(error, publisher, http_rows)
                        if code is None:
                            code = cleanup_code
                if code is not None and key_state.get("id") and not cleanup_expired[0]:
                    try:
                        rows = diagnostic_rows(publisher, private, diagnostics, code, stage,
                                               metadata_rows=metadata_rows, cleanup_code=cleanup_code,
                                               http_rows=http_rows)
                        publisher.publish(api, APPLICATION_COMMIT, rows, run_id, attempt,
                                          remember(diagnostic_state), probe_only=False,
                                          application_repository=APPLICATION_REPOSITORY)
                    except BaseException:
                        pass
                signal.setitimer(signal.ITIMER_REAL, 0)
            if code is not None:
                print(json.dumps({"status": "RELAY_FAILED", "code": code, "stage": stage,
                    "cleanup_code": cleanup_code, "failed_request": primary_http,
                    "cleanup_failed_request": cleanup_http, "run_id": run_id, "run_attempt": attempt, "source": APPLICATION_COMMIT,
                    "session_release_id": key_state.get("id"),
                    "session_deleted": session_deleted,
                    "input_release_id": delivery_state.get("id"),
                    "diagnostic_release_id": diagnostic_state.get("id")}), flush=True)
                return 1
            require(session_deleted, "session_cleanup_unconfirmed")
            print(json.dumps({"status": "PRIVATE_INPUTS_READY", "run_id": run_id,
                "run_attempt": attempt, "source": APPLICATION_COMMIT,
                "release_id": delivery_state["id"], "asset_count": len(delivery_state["assets"]),
                "session_deleted": True, "packet_commit": packet_identity["commit"]}), flush=True)
            return 0
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old_alarm)
        signal.signal(signal.SIGTERM, old_term)
        os.umask(previous_umask)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        print('{"status":"RELAY_FAILED","code":"preflight_or_cleanup_failure"}', file=sys.stderr)
        raise SystemExit(1)
