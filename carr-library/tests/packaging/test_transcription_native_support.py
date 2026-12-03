"""Retained native-helper contracts; synthetic observations grant no native PASS.

The native text-buffer cases and modal-unwind fixtures are reused unchanged
from the reviewed donor's local-companion and NVDA contract suites. They load
only the source-pinned ASR support definitions through the actual probe loader.
"""
from copy import deepcopy
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "asr_native_support_contract_probe", ROOT / "scripts/windows_transcription_package_gui_smoke.py")
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)
NativeWindows, installed_identity = probe.utilities()
native_window_belongs_to, NativeModalFailureUnwind = probe.modal_failure_utilities()
PROBE = {"NativeWindows": NativeWindows}


def test_native_class_buffer_preserves_the_actual_dialog_class():
    """Replay the observed oversize class-API failure; native execution is separate."""
    import ctypes
    from types import SimpleNamespace
    observed = []
    def read_class(window, buffer, count):
        observed.append((window, count))
        if count >= 32768:
            return 0
        buffer.value = "#32770"
        return len(buffer.value)
    native = object.__new__(PROBE["NativeWindows"])
    native.c = SimpleNamespace(create_unicode_buffer=ctypes.create_unicode_buffer,
                               get_last_error=lambda: 87)
    native.user = SimpleNamespace(GetClassNameW=read_class)
    assert native.text(123, class_name=True) == "#32770"
    assert observed == [(123, 512)]


def test_native_class_failure_propagates_its_real_error():
    import ctypes
    from types import SimpleNamespace
    native = object.__new__(PROBE["NativeWindows"])
    native.c = SimpleNamespace(create_unicode_buffer=ctypes.create_unicode_buffer,
                               get_last_error=lambda: 1400)
    native.user = SimpleNamespace(GetClassNameW=lambda *args: 0)
    with pytest.raises(OSError, match="GetClassNameW") as caught:
        native.text(123, class_name=True)
    assert caught.value.errno == 1400


def test_native_class_truncation_cannot_satisfy_any_chooser_predicate():
    import ctypes
    from types import SimpleNamespace
    def truncated(window, buffer, count):
        buffer.value = "x" * (count - 1)
        return count - 1
    native = object.__new__(PROBE["NativeWindows"])
    native.c = SimpleNamespace(create_unicode_buffer=ctypes.create_unicode_buffer,
                               get_last_error=lambda: 0)
    native.user = SimpleNamespace(GetClassNameW=truncated)
    with pytest.raises(ValueError, match="truncated"):
        native.text(123, class_name=True)


def test_native_empty_title_keeps_its_existing_independent_buffer():
    import ctypes
    from types import SimpleNamespace
    calls = []
    def empty_title(window, buffer, count):
        calls.append((window, count))
        return 0
    native = object.__new__(PROBE["NativeWindows"])
    native.c = SimpleNamespace(create_unicode_buffer=ctypes.create_unicode_buffer)
    native.user = SimpleNamespace(GetWindowTextW=empty_title)
    assert native.text(123) == ""
    assert calls == [(123, 32768)]


class CleanupTimer:
    def __init__(self, callback, *, stop_error=None):
        self.callback, self.stop_error = callback, stop_error
        self.stopped = False

    def Stop(self):
        if self.stop_error is not None:
            raise self.stop_error
        self.stopped = True

    def fire(self):
        assert not self.stopped
        self.callback()


class CleanupDialog:
    def __init__(self, name, parent):
        self.name, self.parent = name, parent
        self.modal = True
        self.codes = []
        self.return_error = None

    def GetParent(self):
        return self.parent

    def IsModal(self):
        return self.modal

    def SetReturnCode(self, code):
        if self.return_error is not None:
            raise self.return_error
        self.codes.append(code)

    def EndModal(self, _code):
        raise AssertionError("An outer dialog must not exit its inactive modal loop.")


class CleanupLoop:
    def __init__(self, fixture, name, dialog=None):
        self.fixture, self.name, self.dialog = fixture, name, dialog
        self.requested = False
        self.exit_error = None

    def ScheduleExit(self, code):
        assert self.fixture.stack[-1] is self, "Only the current native loop may exit."
        assert code == self.fixture.wx.ID_CANCEL
        self.fixture.exits.append(self.name)
        if self.exit_error is not None:
            raise self.exit_error
        self.requested = True


class NestedLoopFixture:
    """Model wx's nested-loop ownership boundary, without claiming native execution."""
    def __init__(self, modal_count=2):
        self.frame = object()
        self.dialogs = []
        self.stack, self.exits, self.timers, self.delays = [], [], [], []
        self.wx = SimpleNamespace(Dialog=CleanupDialog, ID_CANCEL=5101,
            GetTopLevelWindows=lambda: [*self.dialogs, self.foreign],
            EventLoopBase=SimpleNamespace(GetActive=lambda: self.stack[-1] if self.stack else None),
            CallLater=self.call_later)
        self.stack.append(CleanupLoop(self, "main"))
        parent = self.frame
        for index in range(modal_count):
            dialog = CleanupDialog("modal-" + str(index), parent)
            self.dialogs.append(dialog)
            self.stack.append(CleanupLoop(self, dialog.name, dialog))
            parent = dialog
        self.foreign = CleanupDialog("unrelated", None)

    def call_later(self, delay, callback):
        self.delays.append(delay)
        timer = CleanupTimer(callback)
        self.timers.append(timer)
        return timer

    def return_active_loop(self):
        current = self.stack[-1]
        assert current.requested, "The next loop cannot activate before the current one returns."
        self.stack.pop()
        if current.dialog is not None:
            current.dialog.modal = False

    def unwinder(self, failures, **options):
        return NativeModalFailureUnwind(self.wx, failures,
            lambda window: native_window_belongs_to(window, self.frame), **options)


@pytest.mark.parametrize("modal_count", [1, 2, 3])
def test_native_failure_unwinds_only_one_active_loop_per_turn_and_keeps_the_first_error(modal_count):
    fixture, failures = NestedLoopFixture(modal_count), []
    unwind = fixture.unwinder(failures)
    reason = "Original exact NVDA edit observation timed out."
    unwind.fail(reason)
    assert fixture.exits == ["modal-" + str(modal_count - 1)]
    assert failures == [reason] and unwind.info["started"] and not unwind.info["finished"]
    unwind.fail(reason)
    assert fixture.exits == ["modal-" + str(modal_count - 1)] and failures == [reason]
    expected = ["modal-" + str(index) for index in reversed(range(modal_count))] + ["main"]
    for expected_name in expected[1:]:
        fixture.return_active_loop()
        fixture.timers[-1].fire()
        assert fixture.exits[-1] == expected_name
    fixture.return_active_loop()
    driver = CleanupTimer(lambda: pytest.fail("A stopped sequence timer fired."))
    owned = [driver]
    unwind.stop(owned)
    assert fixture.exits == expected and fixture.foreign.codes == []
    assert all(dialog.codes and set(dialog.codes) == {5101} for dialog in fixture.dialogs)
    assert all(delay == 25 for delay in fixture.delays)
    assert failures == [reason] and unwind.info["finished"] and unwind.info["main_loop_returned"]
    assert unwind.closed and driver.stopped and fixture.timers[-1].stopped and owned == []
    assert not unwind.info["errors"]


@pytest.mark.parametrize("broken", [0, 1])
def test_a_modal_return_code_error_cannot_prevent_the_actual_current_loop_exit(broken):
    fixture, failures = NestedLoopFixture(), []
    fixture.dialogs[broken].return_error = AssertionError("Synthetic native return-code failure")
    unwind = fixture.unwinder(failures)
    unwind.fail("Primary NVDA failure")
    assert fixture.exits == ["modal-1"] and fixture.stack[-1].requested
    assert failures == ["Primary NVDA failure"]
    assert any(row["stage"] == "set owned modal cancellation" for row in unwind.info["errors"])
    # The inactive outer modal is never passed to EndModal or ScheduleExit.
    assert not fixture.stack[-2].requested


def test_window_enumeration_failure_still_schedules_the_current_owned_loop_exit():
    fixture, failures = NestedLoopFixture(), []
    def broken():
        raise AssertionError("Synthetic window enumeration failure")
    fixture.wx.GetTopLevelWindows = broken
    unwind = fixture.unwinder(failures)
    unwind.fail("Primary observation failure")
    assert fixture.exits == ["modal-1"] and fixture.stack[-1].requested
    assert failures == ["Primary observation failure"]
    fixture.stack.clear()
    unwind.stop([])
    assert not unwind.info["finished"]  # An unknown window inventory is not claimed clean.
    assert any(row["stage"] == "enumerate owned windows" for row in unwind.info["errors"])


def test_unwind_retries_are_bounded_and_cannot_replace_the_original_failure():
    fixture, failures = NestedLoopFixture(), []
    fixture.stack[-1].exit_error = AssertionError("Synthetic ScheduleExit failure")
    unwind = fixture.unwinder(failures, maximum_turns=2)
    unwind.fail("Original timeout")
    fixture.timers[-1].fire()
    assert failures == ["Original timeout"] and len(fixture.exits) == 2
    assert len(fixture.timers) == 1 and unwind.timer is None
    assert unwind.info["turns"] == 2 and unwind.info["attempt_limit_reached"]
    assert not unwind.info["finished"]
    assert any(row["stage"] == "schedule active native loop exit" for row in unwind.info["errors"])
    unwind._turn()
    assert len(fixture.exits) == 2


def test_stopped_unwind_callback_cannot_touch_a_later_loop_or_append_a_late_failure():
    fixture, failures = NestedLoopFixture(1), []
    unwind = fixture.unwinder(failures)
    unwind.fail("Original timeout")
    queued = fixture.timers[-1].callback
    fixture.return_active_loop()
    queued()
    fixture.return_active_loop()
    unwind.stop([])
    before = deepcopy(unwind.info), list(fixture.exits), list(failures)
    fixture.stack.append(CleanupLoop(fixture, "later unrelated dispatch"))
    queued()  # Even a previously queued callable is inert after stop, not just its timer.
    unwind.fail("Late callback")
    assert (unwind.info, fixture.exits, failures) == before


def test_stopping_one_bad_timer_continues_other_owned_stops_and_preserves_the_primary_error():
    fixture, failures = NestedLoopFixture(0), []
    unwind = fixture.unwinder(failures)
    unwind.fail("Original timeout")
    fixture.return_active_loop()
    bad = CleanupTimer(lambda: None, stop_error=AssertionError("Synthetic timer stop failure"))
    good = CleanupTimer(lambda: None)
    timers = [bad, good]
    unwind.stop(timers)
    assert good.stopped and fixture.timers[-1].stopped and timers == []
    assert failures == ["Original timeout"] and unwind.info["finished"]
    assert any(row["stage"] == "stop owned timer" for row in unwind.info["errors"])


def test_success_teardown_stops_owned_callbacks_without_inventing_a_failure_or_loop_exit():
    fixture, failures = NestedLoopFixture(0), []
    unwind = fixture.unwinder(failures)
    timer = CleanupTimer(lambda: pytest.fail("Success teardown left a callback running."))
    fixture.stack.clear()
    timers = [timer]
    unwind.stop(timers)
    assert timer.stopped and timers == [] and failures == []
    assert fixture.exits == [] and not unwind.info["started"] and unwind.info["main_loop_returned"]


def test_owned_modal_parent_chain_refuses_an_unrelated_or_cyclic_window():
    frame = object()
    outer = CleanupDialog("outer", frame)
    inner = CleanupDialog("inner", outer)
    assert native_window_belongs_to(inner, frame)
    assert not native_window_belongs_to(CleanupDialog("foreign", None), frame)
    assert not native_window_belongs_to(inner, None)
    cyclic = CleanupDialog("cycle", None)
    cyclic.parent = cyclic
    assert not native_window_belongs_to(cyclic, frame)


@pytest.mark.parametrize("maximum_turns", [0, 33, True, 1.5])
def test_native_cleanup_turn_allowance_is_explicitly_bounded(maximum_turns):
    fixture = NestedLoopFixture()
    with pytest.raises(ValueError, match="bounded turn allowance"):
        fixture.unwinder([], maximum_turns=maximum_turns)


