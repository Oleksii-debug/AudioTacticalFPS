"""Headless scheduling contracts for the actual native focus probe.

These exercise the probe's original nested callbacks without wx or a model.
Actual window focus and full installed f317 execution are separate required gates.
"""
import ast
from pathlib import Path
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


@pytest.fixture
def callbacks():
    path = Path(__file__).resolve().parents[2] / "scripts/windows_modeless_job_focus_smoke.py"
    parsed = ast.parse(path.read_text(encoding="utf-8"))
    names = {"fail", "tick"}
    nodes = [node for node in ast.walk(parsed) if isinstance(node, ast.FunctionDef) and node.name in names]
    assert len(nodes) == len(names)
    state = {"panel": None, "finished": False, "failed": False,
             "closing": False, "pending": None, "deadline": None}
    report = {"errors": [], "observations": []}
    closed, persisted, snapshot = Mock(), Mock(), Mock()
    release = threading.Event()
    scheduled = []
    env = dict(state=state, report=report, release=release, persist=persisted,
               snapshot=snapshot, close_owned=closed, timers=[],
               time=SimpleNamespace(monotonic=lambda: 100), global_deadline=90,
               traceback=__import__("traceback"),
               gui=SimpleNamespace(IsMainLoopRunning=lambda: True),
               wx=SimpleNamespace(CallLater=lambda delay, callback:
                   scheduled.append((delay, callback)) or Mock()))
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), env)
    return env, closed, persisted, snapshot, scheduled


def test_first_deadline_failure_is_retained_then_next_turn_performs_owned_cleanup(callbacks):
    env, closed, _, snapshot, scheduled = callbacks
    env["tick"]()
    assert env["state"]["failed"] and env["release"].is_set()
    assert len(env["report"]["errors"]) == 1
    assert "exceeded 90 seconds" in env["report"]["errors"][0]
    original = env["report"]["errors"][0]
    closed.assert_not_called()
    env["tick"]()
    closed.assert_called_once_with()
    assert env["report"]["errors"] == [original]
    snapshot.assert_called_once_with("before-failure-cleanup")
    assert [delay for delay, _ in scheduled] == [25, 25]


def test_completed_sequence_closes_owned_windows_even_at_the_existing_deadline(callbacks):
    env, closed, _, snapshot, _ = callbacks
    env["state"]["finished"] = True
    env["tick"]()
    closed.assert_called_once_with()
    assert not env["state"]["failed"] and env["report"]["errors"] == []
    snapshot.assert_not_called()


def test_repeated_cleanup_errors_are_bounded_without_replacing_the_first_failure(callbacks):
    env, _, _, snapshot, _ = callbacks
    original = "The actual observed focus failure — Ω"
    env["fail"](original)
    for _ in range(20):
        env["fail"]("same cleanup failure")
    for index in range(20):
        env["fail"]("different cleanup failure " + str(index) + "x" * 5000)
    errors = env["report"]["errors"]
    assert errors[0] == original and len(errors) == 4
    assert errors.count("same cleanup failure") == 1
    assert all(len(error) <= 2048 for error in errors[1:])
    assert env["release"].is_set()
    snapshot.assert_called_once_with("before-failure-cleanup")


def test_failed_readonly_observation_cannot_hide_the_actual_first_error(callbacks):
    env, _, _, snapshot, _ = callbacks
    snapshot.side_effect = OSError("Synthetic destroyed native window")
    env["fail"]("Original native sequence failure")
    assert env["report"]["errors"] == ["Original native sequence failure"]
    assert env["report"]["observation_error"] == "OSError"
    assert env["state"]["failed"] and env["release"].is_set()
