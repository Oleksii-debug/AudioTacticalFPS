"""Observe the unchanged private publisher using numeric request metadata only.

No response body, URL, token or header value other than bounded numeric rate
fields is retained. The stock publisher still decides every expected status.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time

PUBLISHER = "7abbd74f15771e593894add35c5b6873ea5d23b0"
MAX_REQUESTS = 512
NUMERIC_HEADERS = ("X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset", "Retry-After")

def require(value, message):
    if not value:
        raise RuntimeError(message)

def numeric(value):
    return int(value) if isinstance(value, str) and 0 < len(value) <= 16 and value.isascii() and value.isdecimal() else None

def stage(host, method, path, authenticated, accept):
    require(host in ("api.github.com", "uploads.github.com", "github.com"), "observed_host")
    require(method in ("GET", "POST", "DELETE"), "observed_method")
    require(isinstance(path, str) and path.startswith("/"), "observed_path")
    route = path.split("?", 1)[0]
    if host == "uploads.github.com":
        return "asset_upload"
    if host == "github.com":
        return "anonymous_browser_download_visibility"
    if re.fullmatch(r"/repos/[^/]+/[^/]+/git/commits/[0-9a-f]{40}", route):
        return "application_source_commit"
    if re.fullmatch(r"/repos/[^/]+/[^/]+/commits/.+", route):
        return "default_container_commit"
    if re.fullmatch(r"/repos/[^/]+/[^/]+", route):
        return "repository_metadata"
    if route.endswith("/releases") and method == "POST":
        return "draft_creation"
    if re.fullmatch(r"/repos/[^/]+/[^/]+/releases/assets/[0-9]+", route):
        if method == "DELETE":
            return "asset_deletion"
        return "asset_metadata" if authenticated else (
            "anonymous_asset_binary_visibility" if accept == "application/octet-stream"
            else "anonymous_asset_metadata_visibility")
    if re.fullmatch(r"/repos/[^/]+/[^/]+/releases/[0-9]+/assets", route):
        return "final_asset_inventory"
    if re.fullmatch(r"/repos/[^/]+/[^/]+/releases/[0-9]+", route):
        if method == "DELETE":
            return "probe_draft_deletion"
        return "draft_metadata" if authenticated else "anonymous_draft_visibility"
    return "other_bounded_publisher_request"

class ConnectionObservation:
    def __init__(self, original, host, records, changed):
        self.original, self.host = original, host
        self.records, self.changed = records, changed
        self.row = None

    def __getattr__(self, name):
        return getattr(self.original, name)

    def _begin(self, method, path, headers):
        require(self.row is None and len(self.records) < MAX_REQUESTS, "observed_request_bound")
        authenticated = any(str(key).lower() == "authorization" for key in headers)
        accepts = [value for key, value in headers.items() if str(key).lower() == "accept"]
        accept = accepts[0] if len(accepts) == 1 else None
        self.row = {"sequence": len(self.records) + 1, "method": method,
                    "stage": stage(self.host, method, path, authenticated, accept),
                    "authenticated": authenticated, "host": self.host,
                    "started_at_epoch": int(time.time()), "closed": False,
                    "request_url_or_body_recorded": False}
        self.records.append(self.row)
        self.changed()

    def request(self, *args, **kwargs):
        method = args[0] if args else kwargs["method"]
        path = args[1] if len(args) > 1 else kwargs["url"]
        headers = args[3] if len(args) > 3 else kwargs.get("headers", {})
        self._begin(method, path, headers)
        return self.original.request(*args, **kwargs)

    def putrequest(self, *args, **kwargs):
        method = args[0] if args else kwargs["method"]
        path = args[1] if len(args) > 1 else kwargs["url"]
        self._begin(method, path, {})
        return self.original.putrequest(*args, **kwargs)

    def putheader(self, header, *values):
        if str(header).lower() == "authorization":
            require(self.row is not None, "observed_header_order")
            self.row["authenticated"] = True
            self.changed()
        return self.original.putheader(header, *values)

    def getresponse(self):
        try:
            response = self.original.getresponse()
        except BaseException as error:
            require(self.row is not None, "observed_response_order")
            self.row["transport_error_type"] = type(error).__name__
            self.changed()
            raise
        require(self.row is not None, "observed_response_order")
        self.row["status"] = response.status
        self.row["responded_at_epoch"] = int(time.time())
        self.row["numeric_headers"] = {name.lower(): numeric(response.getheader(name)) for name in NUMERIC_HEADERS}
        self.changed()
        return response

    def close(self):
        try:
            return self.original.close()
        finally:
            if self.row is not None:
                self.row["closed"] = True
                self.changed()

@contextmanager
def observed_publisher(publisher, records, changed):
    original = publisher.GitHub
    class ObservedGitHub(original):
        def _connection(self, host):
            return ConnectionObservation(super()._connection(host), host, records, changed)
    publisher.GitHub = ObservedGitHub
    try:
        yield
    finally:
        publisher.GitHub = original
        require(publisher.GitHub is original, "publisher_class_not_restored")

def admitted(root, commit):
    root = root.resolve(strict=True)
    require(re.fullmatch("[0-9a-f]{40}", commit), "qualification_commit")
    def git(*args):
        return subprocess.check_output(["git", "--no-replace-objects", "-C", str(root), *args], timeout=30)
    require(git("rev-parse", "HEAD").decode().strip() == commit, "qualification_head")
    git("diff", "--exit-code", "HEAD", "--")
    own = Path(__file__).resolve(strict=True)
    require(own.is_relative_to(root), "observer_source_origin")
    path = root / "carr-library/scripts/publish_owner_draft.py"
    records = {}
    for selected in (own, path):
        raw = selected.read_bytes()
        relative = selected.relative_to(root).as_posix()
        require(raw == git("show", commit + ":" + relative), "committed_observer_source")
        records[relative] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                            "git_blob": hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()}
    require(records[path.relative_to(root).as_posix()]["git_blob"] == PUBLISHER, "publisher_source_identity")
    spec = importlib.util.spec_from_file_location("_observed_original_owner_publisher", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, records

def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--qualification-root", type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    parser.add_argument("--observation", type=Path, required=True)
    parser.add_argument("publisher_arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    selected = args.publisher_arguments
    require(selected and selected[0] == "--", "publisher_argument_separator")
    selected = selected[1:]
    require(selected and "--receipt" in selected, "publisher_receipt_required")
    require(sys.flags.isolated and sys.dont_write_bytecode, "isolated_observer")
    observation = args.observation.absolute()
    require(not os.path.lexists(observation) and observation.parent.is_dir(), "new_observation_output")
    for parent in observation.parents:
        info = parent.lstat()
        require(stat.S_ISDIR(info.st_mode) and not stat.S_ISLNK(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & 0x400, "ordinary_observation_parent")
    publisher, before = admitted(args.qualification_root, args.qualification_commit)
    report = {"schema": "resonance-owner-publisher-request-observation/1", "status": "RUNNING",
              "qualification_commit": args.qualification_commit, "source_before": before,
              "publisher_blob": PUBLISHER, "records": [], "publisher_guards_changed": False,
              "retry_or_wait_added": False, "response_bodies_retained": False}
    original_argv, original_class = sys.argv, publisher.GitHub
    outcome = 1
    with observation.open("x", encoding="utf-8", newline="\n") as stream:
        def changed():
            stream.seek(0)
            json.dump(report, stream, ensure_ascii=True, indent=2, sort_keys=True, allow_nan=False)
            stream.write("\n")
            stream.truncate()
            stream.flush()
            os.fsync(stream.fileno())
        changed()
        try:
            sys.argv = [str(args.qualification_root / "carr-library/scripts/publish_owner_draft.py"), *selected]
            with observed_publisher(publisher, report["records"], changed):
                publisher.main()
            report["status"] = "PASS_ORIGINAL_PUBLISHER"
            outcome = 0
        except BaseException as error:
            report["status"] = "FAIL_ORIGINAL_PUBLISHER"
            report["error_type"] = type(error).__name__
            code = str(error) if isinstance(error, publisher.DeliveryError) else None
            report["bounded_error_code"] = code if code and re.fullmatch("[a-z0-9_]{1,80}", code) else None
        finally:
            sys.argv = original_argv
            report["publisher_class_restored"] = publisher.GitHub is original_class
            _, after = admitted(args.qualification_root, args.qualification_commit)
            report["source_after"] = after
            require(after == before and report["publisher_class_restored"], "publisher_observer_restoration")
            changed()
    print(json.dumps({"status": report["status"], "requests": len(report["records"]),
                      "bounded_error_code": report.get("bounded_error_code")}, sort_keys=True))
    return outcome

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError):
        print('{"status":"PUBLISHER_OBSERVER_FAILED_BEFORE_OR_AFTER_ORIGINAL_CALL"}', file=sys.stderr)
        raise SystemExit(1)
