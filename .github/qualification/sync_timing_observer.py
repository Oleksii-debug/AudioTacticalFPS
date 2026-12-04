"""Log-only pytest timing for the unchanged canonical-D sync source batch.

PYTEST_DONT_REWRITE: this diagnostic plugin contains no test assertions.
It never changes collection, reports, exit status, skips, or resource limits.
"""

import hashlib
import json
import os
from pathlib import Path
import sys
import time

import pytest


_clock = time.perf_counter
_dumps = json.dumps
_state = {}


def _record(event, **fields):
    """Flush ordinary writes, without fsync or a verdict/phase-uniqueness guard."""
    stream = _state.get("stream")
    if stream is None or _state.get("write_error"):
        return
    try:
        _state["sequence"] += 1
        row = {"event": event, "sequence": _state["sequence"],
               "elapsed_seconds": round(_clock() - _state["started"], 6), **fields}
        stream.write(_dumps(row, ensure_ascii=True, separators=(",", ":")) + "\n")
        stream.flush()
    except Exception as exc:
        # A diagnostic write must not replace a test's actual result/exception.
        _state["write_error"] = type(exc).__name__ + ": " + str(exc)
        try:
            _state["stderr"].write("SYNC_TIMING_WRITE_ERROR " + _state["write_error"] + "\n")
            _state["stderr"].flush()
        except Exception:
            pass


def pytest_addoption(parser):
    parser.addoption("--sync-timing-events", help="Fresh diagnostic-only JSONL file")


def pytest_configure(config):
    root = Path.cwd().resolve(strict=True)
    actual = Path(__file__).resolve(strict=True)
    expected = root / "_sync_timing_diagnostic.py"
    expected_hash = os.environ.get("CARR_SYNC_TIMING_OBSERVER_SHA256", "")
    data = actual.read_bytes()
    if actual != expected or hashlib.sha256(data).hexdigest() != expected_hash:
        raise pytest.UsageError("Timing observer origin/hash differs from its control pin")
    policy = sys.modules.get("_carr_sync_platform_policy")
    policy_file = Path(policy.__file__).resolve(strict=True) if policy is not None else None
    if policy_file != root / "scripts" / "sync_platform_policy.py":
        raise pytest.UsageError("Timing requires the original explicit source policy")
    policy_data = policy_file.read_bytes()
    policy_oid = hashlib.sha1(b"blob " + str(len(policy_data)).encode("ascii")
                             + b"\0" + policy_data).hexdigest()
    if policy_oid != "7ab9db11322f99b013c08f89445c54c5dfb66e84":
        raise pytest.UsageError("Timing source policy bytes changed")
    report = config.getoption("--sync-timing-events")
    if not report:
        raise pytest.UsageError("Timing needs an explicit diagnostic JSONL path")
    path = (root / report).resolve()
    if path.parent != root / "sync-ci-results":
        raise pytest.UsageError("Timing output must remain in the diagnostic result directory")
    _state.clear()
    _state.update(stream=path.open("x", encoding="utf-8", newline="\n"),
                  stderr=sys.__stderr__, sequence=0, started=_clock(), starts={})
    _record("configured", schema="resonance.sync-source-timing/1", pid=os.getpid(),
            python=sys.executable, version=sys.version, root=str(root),
            observer_origin=str(actual), observer_sha256=expected_hash,
            policy_origin=str(policy_file), policy_git_blob=policy_oid)


def pytest_collection_finish(session):
    nodeids = [item.nodeid for item in session.items]
    _record("collection", selected=len(nodeids), nodeids=nodeids,
            ordered_nodeids_sha256=hashlib.sha256(
                ("\n".join(nodeids) + "\n").encode("utf-8")).hexdigest())


def pytest_collectreport(report):
    if report.failed or report.skipped:
        _record("collection_report", nodeid=report.nodeid, outcome=report.outcome)


def pytest_runtest_logstart(nodeid, location):
    _state.get("starts", {})[nodeid] = _clock()
    _record("start", nodeid=nodeid)


def pytest_runtest_logreport(report):
    # Pytest 9 SubtestReport is a separate observation, not a parent call phase.
    # There is intentionally no uniqueness/count assertion for either kind.
    _record("report", nodeid=report.nodeid, when=report.when,
            report_type=type(report).__name__, duration_seconds=report.duration,
            outcome=report.outcome, has_wasxfail=hasattr(report, "wasxfail"))


def pytest_runtest_logfinish(nodeid, location):
    started = _state.get("starts", {}).pop(nodeid, None)
    _record("finish", nodeid=nodeid,
            elapsed_node_seconds=None if started is None else round(_clock() - started, 6))


def pytest_sessionfinish(session, exitstatus):
    _record("sessionfinish", pytest_exit=int(exitstatus),
            testscollected=session.testscollected, testsfailed=session.testsfailed)


def pytest_unconfigure(config):
    stream = _state.get("stream")
    if stream is not None:
        try:
            stream.close()
        except Exception as exc:
            try:
                _state["stderr"].write("SYNC_TIMING_CLOSE_ERROR " + type(exc).__name__
                                       + ": " + str(exc) + "\n")
                _state["stderr"].flush()
            except Exception:
                pass
        _state["stream"] = None
