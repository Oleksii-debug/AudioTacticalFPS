"""Wait for explicit exhausted-quota resets on unchanged anonymous publisher GETs.

The pinned publisher still checks every genuine response. This opt-in caller
never retries a mutation, upload, authenticated request, redirect or transport
error; it never substitutes HTTP status, credentials, URL or request body.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time

PUBLISHER = "7abbd74f15771e593894add35c5b6873ea5d23b0"
OBSERVER = "2b42f92e6ce47808215ae489dc9aacddb8a35f2e"
MAX_CUMULATIVE_WAIT_SECONDS = 3605
MAX_RETRIES_PER_GET = 2
MAX_WAIT_EVENTS = 8
MAX_SLEEP_SECONDS = 30
MAX_SLEEP_SLICES = 256
STAGE_EXPECTED = {
    "application_source_commit": 200,
    "anonymous_draft_visibility": 404,
    "anonymous_asset_metadata_visibility": 404,
    "anonymous_asset_binary_visibility": 404,
}

def require(value, code):
    if not value:
        raise RuntimeError(code)

def clock_number(value):
    require(type(value) in (int, float) and math.isfinite(value) and value >= 0,
            "publisher_wait_clock")
    return float(value)

class HeaderAdmissionConnection:
    """Add only presence/validity flags; keep the original response object."""
    def __init__(self, original, observer, changed):
        self.original, self.observer, self.changed = original, observer, changed

    def __getattr__(self, name):
        return getattr(self.original, name)

    def getresponse(self):
        response = self.original.getresponse()
        row = self.original.row
        require(type(row) is dict, "publisher_wait_observation")
        validity = {}
        for name in self.observer.NUMERIC_HEADERS:
            raw = response.getheader(name)
            parsed = self.observer.numeric(raw)
            validity[name.lower()] = (None if raw is None else
                                      parsed is not None and parsed == row["numeric_headers"][name.lower()])
        row["rate_wait_header_validity"] = validity
        self.changed()
        return response

def _wait_plan(row, *, method, body, expected, authenticated, host, now):
    if not (type(row) is dict and method == "GET" and body is None
            and authenticated is False and host == "api.github.com"
            and type(expected) is int and expected in (200, 404)
            and row.get("method") == method and row.get("authenticated") is False
            and row.get("host") == host and row.get("closed") is True
            and type(row.get("status")) is int and row["status"] in (403, 429)
            and STAGE_EXPECTED.get(row.get("stage")) == expected):
        return None
    numeric, valid = row.get("numeric_headers"), row.get("rate_wait_header_validity")
    if type(numeric) is not dict or type(valid) is not dict:
        return None
    if any(valid.get(name) is not True for name in
           ("x-ratelimit-limit", "x-ratelimit-remaining", "x-ratelimit-reset")):
        return None
    limit, remaining, reset = (numeric.get("x-ratelimit-" + name)
                               for name in ("limit", "remaining", "reset"))
    responded = row.get("responded_at_epoch")
    if not (type(limit) is int and 0 < limit <= 1_000_000
            and type(remaining) is int and remaining == 0
            and type(reset) is int and type(responded) is int
            and 0 <= responded < reset and reset >= math.floor(now)):
        return None
    retry_valid, retry_after = valid.get("retry-after"), numeric.get("retry-after")
    # A present malformed Retry-After is a refusal, not an absent header.
    if retry_valid is None:
        if retry_after is not None:
            return None
    elif retry_valid is True:
        if type(retry_after) is not int or retry_after < 0:
            return None
    else:
        return None
    not_before = max(reset + 1, responded + retry_after + 1
                     if retry_after is not None else reset + 1)
    seconds = math.ceil(not_before - now)
    if not (0 < seconds <= MAX_CUMULATIVE_WAIT_SECONDS):
        return None
    return {"reset_epoch": reset, "retry_after_seconds": retry_after,
            "not_before_epoch": not_before, "planned_wait_seconds": seconds}

def _wait_for_server(plan, row, report, changed, clock, budget):
    started = clock_number(clock.monotonic())
    available = MAX_CUMULATIVE_WAIT_SECONDS - budget["seconds"]
    require(plan["planned_wait_seconds"] <= available, "publisher_wait_budget")
    record = {"request_sequence": row["sequence"], "stage": row["stage"],
              "status": row["status"], **plan, "state": "WAITING",
              "elapsed_wait_seconds": 0.0}
    report["waits"].append(record)
    monotonic_not_before = started + plan["planned_wait_seconds"]
    hard_deadline = started + available
    changed()
    try:
        for _ in range(MAX_SLEEP_SLICES):
            now_mono, now_epoch = clock_number(clock.monotonic()), clock_number(clock.time())
            require(now_mono >= started, "publisher_wait_clock_regression")
            remaining = max(monotonic_not_before - now_mono,
                            plan["not_before_epoch"] - now_epoch)
            if remaining <= 0:
                record["state"] = "COMPLETED"
                return
            require(now_mono < hard_deadline and remaining <= hard_deadline - now_mono,
                    "publisher_wait_budget")
            clock.sleep(min(MAX_SLEEP_SECONDS, remaining))
            record["elapsed_wait_seconds"] = clock_number(clock.monotonic()) - started
            changed()
        raise RuntimeError("publisher_wait_slice_bound")
    except BaseException:
        record["state"] = "INTERRUPTED_OR_REFUSED"
        raise
    finally:
        elapsed = clock_number(clock.monotonic()) - started
        require(0 <= elapsed <= available, "publisher_wait_elapsed_bound")
        budget["seconds"] += elapsed
        report["cumulative_wait_seconds"] = budget["seconds"]
        record["elapsed_wait_seconds"] = elapsed
        changed()

@contextmanager
def rate_waiting_publisher(publisher, observer, report, changed, *, clock=time):
    """Use the original request implementation for every attempt and verdict."""
    require(type(report.get("records")) is list and not report["records"]
            and type(report.get("waits")) is list and not report["waits"],
            "publisher_wait_fresh_observation")
    original = publisher.GitHub
    budget = {"seconds": 0.0}
    report["cumulative_wait_seconds"] = 0.0
    report["server_wait_policy"] = {
        "max_cumulative_wait_seconds": MAX_CUMULATIVE_WAIT_SECONDS,
        "max_retries_per_identical_get": MAX_RETRIES_PER_GET,
        "max_wait_events": MAX_WAIT_EVENTS, "max_sleep_seconds": MAX_SLEEP_SECONDS,
        "eligible": "anonymous_api_get_exhausted_quota_with_explicit_reset",
        "genuine_original_expected_status_required": True,
        "post_delete_upload_retries": False, "credentials_changed": False,
    }
    try:
        with observer.observed_publisher(publisher, report["records"], changed):
            observed = publisher.GitHub
            class RateWaitingGitHub(observed):
                def _connection(self, host):
                    return HeaderAdmissionConnection(super()._connection(host), observer, changed)

                def request(self, method, path, *, body=None, expected=200, authenticated=True,
                            accept="application/vnd.github+json", host="api.github.com"):
                    for attempt in range(MAX_RETRIES_PER_GET + 1):
                        before = len(report["records"])
                        try:
                            return super().request(method, path, body=body, expected=expected,
                                                   authenticated=authenticated, accept=accept, host=host)
                        except publisher.DeliveryError as error:
                            if len(report["records"]) != before + 1:
                                raise
                            row = report["records"][-1]
                            if str(error) != "http_" + str(row.get("status")):
                                raise
                            plan = _wait_plan(row, method=method, body=body, expected=expected,
                                              authenticated=authenticated, host=host,
                                              now=clock_number(clock.time()))
                            if (plan is None or attempt >= MAX_RETRIES_PER_GET
                                    or len(report["waits"]) >= MAX_WAIT_EVENTS
                                    or plan["planned_wait_seconds"] >
                                    MAX_CUMULATIVE_WAIT_SECONDS - budget["seconds"]):
                                raise
                            _wait_for_server(plan, row, report, changed, clock, budget)
                    raise RuntimeError("publisher_wait_unreachable")
            publisher.GitHub = RateWaitingGitHub
            try:
                yield
            finally:
                publisher.GitHub = observed
    finally:
        require(publisher.GitHub is original, "publisher_wait_class_not_restored")

def admitted(root, commit):
    root = root.resolve(strict=True)
    require(re.fullmatch("[0-9a-f]{40}", commit), "qualification_commit")
    def git(*args):
        return subprocess.check_output(["git", "--no-replace-objects", "-C", str(root), *args],
                                       timeout=30)
    require(git("rev-parse", "HEAD").decode().strip() == commit, "qualification_head")
    git("diff", "--exit-code", "HEAD", "--")
    own = Path(__file__).resolve(strict=True)
    observer_path = root / "carr-library/scripts/observe_owner_publisher.py"
    publisher_path = root / "carr-library/scripts/publish_owner_draft.py"
    require(own.is_relative_to(root), "publisher_wait_source_origin")
    records = {}
    for path in (own, observer_path, publisher_path):
        info = path.lstat()
        require(stat.S_ISREG(info.st_mode) and not path.is_symlink()
                and info.st_nlink == 1 and not getattr(info, "st_file_attributes", 0) & 0x400,
                "ordinary_publisher_wait_source")
        raw = path.read_bytes()
        relative = path.relative_to(root).as_posix()
        require(raw == git("show", commit + ":" + relative), "committed_publisher_wait_source")
        records[relative] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
            "git_blob": hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()}
    require(records[observer_path.relative_to(root).as_posix()]["git_blob"] == OBSERVER
            and records[publisher_path.relative_to(root).as_posix()]["git_blob"] == PUBLISHER,
            "original_publisher_observer_identity")
    spec = importlib.util.spec_from_file_location("_server_wait_numeric_observer", observer_path)
    observer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(observer)
    publisher, original_records = observer.admitted(root, commit)
    require(all(records.get(path) == row for path, row in original_records.items()),
            "publisher_wait_admission_agreement")
    return observer, publisher, records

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
    require(sys.flags.isolated and sys.dont_write_bytecode, "isolated_publisher_wait")
    observation = args.observation.absolute()
    require(not os.path.lexists(observation) and observation.parent.is_dir(), "new_wait_observation")
    for parent in observation.parents:
        info = parent.lstat()
        require(stat.S_ISDIR(info.st_mode) and not stat.S_ISLNK(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & 0x400, "ordinary_wait_output_parent")
    observer, publisher, before = admitted(args.qualification_root, args.qualification_commit)
    report = {"schema": "resonance-owner-publisher-rate-wait/1", "status": "RUNNING",
        "qualification_commit": args.qualification_commit, "source_before": before,
        "publisher_blob": PUBLISHER, "numeric_observer_blob": OBSERVER,
        "records": [], "waits": [], "publisher_guards_changed": False,
        "retry_or_wait_added": True, "response_bodies_retained": False,
        "numeric_observer_scope": "Unchanged observation component; outer wait policy is disclosed separately."}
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
            with rate_waiting_publisher(publisher, observer, report, changed):
                publisher.main()
            outcome = 0
        except BaseException as error:
            report["error_type"] = type(error).__name__
            code = str(error) if isinstance(error, publisher.DeliveryError) else None
            report["bounded_error_code"] = code if code and re.fullmatch("[a-z0-9_]{1,80}", code) else None
        finally:
            sys.argv = original_argv
            report["publisher_class_restored"] = publisher.GitHub is original_class
            try:
                _, _, after = admitted(args.qualification_root, args.qualification_commit)
                report["source_after"] = after
                require(after == before and report["publisher_class_restored"],
                        "publisher_wait_restoration")
            except BaseException as error:
                outcome = 1
                report["restoration_error_type"] = type(error).__name__
            report["status"] = ("PASS_ORIGINAL_PUBLISHER_WITH_SERVER_WAIT" if outcome == 0
                                else "FAIL_ORIGINAL_PUBLISHER_WITH_SERVER_WAIT")
            changed()
    print(json.dumps({"status": report["status"], "requests": len(report["records"]),
        "waits": len(report["waits"]), "waited_seconds": report.get("cumulative_wait_seconds", 0),
        "bounded_error_code": report.get("bounded_error_code")}, sort_keys=True))
    return outcome

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError):
        print('{"status":"PUBLISHER_WAIT_FAILED_BEFORE_OR_AFTER_ORIGINAL_CALL"}', file=sys.stderr)
        raise SystemExit(1)
