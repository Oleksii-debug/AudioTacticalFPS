"""Reject misleading screen-reader records without claiming native NVDA execution."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from tests.ui.native_nvda_research_smoke import (
    QUOTE, RAW_SOURCE, edit_text_observed, list_item_observed, native_caret_line,
    short_quotation_fixture_hit,
    native_edit_line_actions, press_nvda_current_line,
    control_release_observed, release_owned_control,
    held_control_observed, held_control_chord, close_native_input_sequence,
    named_edit_speech_observed, native_window_belongs_to, NativeModalFailureUnwind,
    SearchFocusObservation,
    dialog_caption_speech_observed, press_nvda_current_focus, initial_dialog_edit_speech,
)


CAPTION = "Timed subtitle cues"
ITEM = "2. 00:00:01.000 — 00:00:02.000 — Second NVDA subtitle cue"
SPOKEN = "Second NVDA subtitle cue"
PID = 42
HWND = 64000


def record(kind="generated_speech", caption=CAPTION):
    native_list = dict(role="LIST", name=caption, process_id=PID, window_handle=HWND)
    return dict(kind=kind, text=caption + " " + SPOKEN,
                focus=dict(role="LISTITEM", name=ITEM, process_id=PID,
                           window_handle=HWND, ancestors=[native_list]))


def observed(rows, *, kind="generated_speech", caption=CAPTION, **overrides):
    expected = dict(event_kind=kind, process_id=PID, window_handle=HWND,
                    caption=caption, item_name=ITEM, spoken_value=SPOKEN)
    expected.update(overrides)
    return list_item_observed(rows, **expected)


@pytest.mark.parametrize("kind", ["generated_speech", "synth_speech"])
@pytest.mark.parametrize("caption", [CAPTION, "Сегменти субтитрів із часовими мітками"])
def test_exact_native_list_and_selected_item_require_real_scoped_speech(kind, caption):
    assert observed([record(kind, caption)], kind=kind, caption=caption)


def test_list_entry_and_item_movement_may_be_separate_real_utterances():
    entry, selected = record(), record()
    entry["focus"] = deepcopy(entry["focus"]["ancestors"][0])
    entry["text"], selected["text"] = CAPTION, SPOKEN
    assert observed([entry, selected])


@pytest.mark.parametrize("target,field,value", [
    ("event", "kind", "focus"),
    ("event", "text", CAPTION),
    ("event", "text", SPOKEN),
    ("focus", "process_id", PID + 1),
    ("focus", "window_handle", HWND + 1),
    ("focus", "role", "BUTTON"),
    ("focus", "name", "Another subtitle cue"),
    ("focus", "ancestors", []),
    ("ancestor", "process_id", PID + 1),
    ("ancestor", "window_handle", HWND + 1),
    ("ancestor", "role", "DIALOG"),
    ("ancestor", "name", "Different native list"),
])
def test_caption_text_cannot_replace_native_identity_or_an_actual_utterance(target, field, value):
    row = record()
    node = {"event": row, "focus": row["focus"], "ancestor": row["focus"]["ancestors"][0]}[target]
    node[field] = value
    assert not observed([row])


@pytest.mark.parametrize("field,value", [
    ("process_id", PID + 1),
    ("window_handle", HWND + 1),
])
def test_caption_from_another_window_cannot_complete_the_current_item_observation(field, value):
    foreign, selected = record(), record()
    foreign["text"], selected["text"] = CAPTION, SPOKEN
    foreign["focus"][field] = value
    assert not observed([foreign, selected])


def test_a_real_list_caption_without_its_focused_native_item_is_insufficient():
    row = record()
    row["focus"] = deepcopy(row["focus"]["ancestors"][0])
    assert not observed([row])


@pytest.mark.parametrize("field", ["caption", "item_name", "spoken_value"])
def test_empty_expected_identity_cannot_create_a_vacuous_pass(field):
    assert not observed([record()], **{field: ""})



EDIT_CAPTION = "Selected source details, excerpt and verification status"


def edit_record(kind="generated_speech", text=QUOTE):
    return dict(kind=kind, text=text, focus=dict(role="EDITABLETEXT", name=EDIT_CAPTION,
                process_id=PID, window_handle=HWND, value=QUOTE))


def observed_edit(rows, *, kind="generated_speech", required=(QUOTE,)):
    return edit_text_observed(rows, event_kind=kind, process_id=PID,
                              window_handle=HWND, caption=EDIT_CAPTION, required=required)


@pytest.mark.parametrize("kind", ["generated_speech", "synth_speech"])
def test_native_edit_reading_accepts_real_text_longer_than_the_selection_announcement_limit(kind):
    assert observed_edit([edit_record(kind, "Native source details. " * 40 + QUOTE)], kind=kind)


def test_a_selection_count_and_accessible_value_cannot_replace_captured_source_speech():
    # This is the actual stock NVDA result that failed the Windows details probe.
    assert not observed_edit([edit_record(text="635 characters selected")])


@pytest.mark.parametrize("target,field,value", [
    ("event", "kind", "focus"),
    ("event", "text", EDIT_CAPTION),
    ("focus", "process_id", PID + 1),
    ("focus", "window_handle", HWND + 1),
    ("focus", "role", "LISTITEM"),
    ("focus", "name", "Another source details field"),
])
def test_native_edit_text_must_come_from_the_exact_observed_control(target, field, value):
    row = edit_record()
    (row if target == "event" else row["focus"])[field] = value
    assert not observed_edit([row])


def test_native_edit_reading_accumulates_real_utterance_chunks_from_the_same_control():
    first = edit_record(text="Railway libraries")
    last = edit_record(text="support academic research.")
    assert observed_edit([first, last])
    last["focus"]["window_handle"] += 1
    assert not observed_edit([first, last])


@pytest.mark.parametrize("required", [(), ("",), (QUOTE, "")])
def test_empty_native_edit_text_expectations_are_refused(required):
    assert not observed_edit([edit_record()], required=required)


def keyboard_fixture():
    control = object()
    state = {"focus": control, "foreground": HWND}
    owner = SimpleNamespace(GetHandle=lambda: HWND)
    wx = SimpleNamespace(WXK_INSERT=322, WXK_UP=315,
                         Window=SimpleNamespace(FindFocus=lambda: state["focus"]),
                         GetTopLevelParent=lambda focus: owner)
    simulator = Mock(spec=("KeyDown", "Char", "KeyUp"))
    simulator.KeyDown.return_value = True
    simulator.Char.return_value = True
    simulator.KeyUp.return_value = True
    actions = []

    def invoke():
        press_nvda_current_line(wx, simulator, lambda: state["foreground"], control, actions)

    return wx, simulator, state, actions, invoke


def test_current_line_delivers_real_modifier_chord_and_releases_it():
    wx, simulator, _, actions, invoke = keyboard_fixture()
    invoke()
    assert simulator.mock_calls == [call.KeyDown(wx.WXK_INSERT),
                                    call.Char(wx.WXK_UP), call.KeyUp(wx.WXK_INSERT)]
    assert actions == [{"key": wx.WXK_UP, "nvda_modifier": wx.WXK_INSERT}]


@pytest.mark.parametrize("field,value", [("focus", None), ("focus", object()),
                                        ("foreground", HWND + 1)])
def test_current_line_refuses_keyboard_delivery_without_the_exact_foreground_edit(field, value):
    _, simulator, state, actions, invoke = keyboard_fixture()
    state[field] = value
    with pytest.raises(RuntimeError, match="foreground input"):
        invoke()
    assert simulator.mock_calls == []
    assert actions == []


@pytest.mark.parametrize("field,value", [("focus", object()), ("foreground", HWND + 1)])
def test_current_line_releases_insert_if_native_focus_changes_after_keydown(field, value):
    wx, simulator, state, actions, invoke = keyboard_fixture()

    def changed(_):
        state[field] = value
        return True

    simulator.KeyDown.side_effect = changed
    with pytest.raises(RuntimeError, match="foreground input"):
        invoke()
    simulator.Char.assert_not_called()
    simulator.KeyUp.assert_called_once_with(wx.WXK_INSERT)
    assert actions == []


@pytest.mark.parametrize("method", ["KeyDown", "Char"])
@pytest.mark.parametrize("raises", [False, True])
def test_current_line_releases_insert_after_each_keyboard_delivery_failure(method, raises):
    wx, simulator, _, actions, invoke = keyboard_fixture()
    if raises:
        getattr(simulator, method).side_effect = RuntimeError("native delivery failed")
    else:
        getattr(simulator, method).return_value = False
    with pytest.raises(RuntimeError):
        invoke()
    simulator.KeyUp.assert_called_once_with(wx.WXK_INSERT)
    assert actions == []


def test_current_line_cannot_report_success_when_modifier_release_is_rejected():
    _, simulator, _, actions, invoke = keyboard_fixture()
    simulator.KeyUp.return_value = False
    with pytest.raises(RuntimeError, match="release the NVDA modifier"):
        invoke()
    assert actions == []



class NativeEditFixture:
    """Controlled MSW coordinates; these tests do not simulate NVDA speech."""
    def __init__(self, lines):
        self.lines = list(lines)
        self.value = "\n".join(lines)
        self.line = 0
        self.coordinates_valid = True

    def GetValue(self):
        return self.value

    def GetNumberOfLines(self):
        return len(self.lines)

    def GetInsertionPoint(self):
        return sum(len(text) + 2 for text in self.lines[:self.line])

    def PositionToXY(self, position):
        assert position == self.GetInsertionPoint()
        return self.coordinates_valid, 0, self.line


@pytest.mark.parametrize("lines", [
    ["single source line"],
    ["first source line", "", "last source line"],
    ["wrapped source beginning", "wrapped source continuation", ""],
])
def test_native_caret_traversal_visits_first_last_and_blank_display_lines_exactly_once(lines):
    control = NativeEditFixture(lines)
    actions = []
    for action, index in native_edit_line_actions(control, control.GetValue()):
        actions.append((action, index))
        if action == "down":
            assert index == control.line + 1
            control.line += 1
    assert [index for action, index in actions if action == "report"] == list(range(len(lines)))
    assert [index for action, index in actions if action == "down"] == list(range(1, len(lines)))
    assert actions[-1] == ("report", len(lines) - 1)
    assert control.GetValue() == "\n".join(lines)


@pytest.mark.parametrize("target", [0, 2])
def test_native_caret_traversal_refuses_stalled_or_skipped_down_movement(target):
    control = NativeEditFixture(["first", "middle", "last"])
    actions = native_edit_line_actions(control, control.GetValue())
    assert next(actions) == ("report", 0)
    assert next(actions) == ("down", 1)
    control.line = target
    with pytest.raises(AssertionError, match="skipped a line"):
        next(actions)


@pytest.mark.parametrize("changed", ["value", "lines", "coordinates"])
def test_native_caret_traversal_refuses_source_layout_or_coordinate_changes(changed):
    control = NativeEditFixture(["first", "last"])
    actions = native_edit_line_actions(control, control.GetValue())
    assert next(actions) == ("report", 0)
    assert next(actions) == ("down", 1)
    control.line = 1
    if changed == "value":
        control.value = "changed source"
    elif changed == "lines":
        control.lines.append("new line")
    else:
        control.coordinates_valid = False
    with pytest.raises(AssertionError, match="skipped a line"):
        next(actions)


def test_native_caret_traversal_checks_the_source_after_the_last_report():
    control = NativeEditFixture(["only source line"])
    actions = native_edit_line_actions(control, control.GetValue())
    assert next(actions) == ("report", 0)
    control.value = "changed after report"
    with pytest.raises(AssertionError, match="changed its source"):
        next(actions)


@pytest.mark.parametrize("count", [0, 129])
def test_native_caret_traversal_refuses_an_unbounded_or_invalid_fixture(count):
    control = NativeEditFixture(["line"] * count)
    with pytest.raises(AssertionError, match="line count"):
        next(native_edit_line_actions(control, control.GetValue()))


def test_native_caret_line_uses_the_phoenix_success_column_line_tuple():
    control = NativeEditFixture(["first", "last"])
    control.line = 1
    assert native_caret_line(control) == 1
    control.coordinates_valid = False
    assert native_caret_line(control) == -1


def test_native_quote_fixture_matches_actual_short_presentation_and_verified_copy(tmp_path):
    from carr_library.application import LibraryApp
    from carr_library.search.federated import FederatedSearch
    library = LibraryApp(tmp_path / "library")
    workspace = library.create_workspace("NVDA synthetic library")
    imported = library.add_text(workspace, "NVDA source title", RAW_SOURCE,
                                authors=("NVDA synthetic author",), language="en")
    original = library.assets.resolve(imported["asset"])
    before = original.read_bytes()
    literal, = library.search(workspace, "Railway")
    assert literal.quote == "Railway" and literal.quote != QUOTE
    retained = short_quotation_fixture_hit(library, workspace)
    assert retained.quote == QUOTE
    service = FederatedSearch(library)
    page = service.search_page((workspace,), "Railway", mode="phrase",
                               result_mode="short", limit_per_library=10)
    selected, = page.session.hits
    assert selected.result.quote == retained.quote == QUOTE
    assert service.copy(selected, "quote") == QUOTE
    assert library.copy(workspace, retained.ref, retained.revision, "quote") == QUOTE
    assert original.read_bytes() == before


CONTEXT_CAPTION = "Verified original source context"


def named_context_observed(rows):
    return named_edit_speech_observed(rows, event_kind="synth_speech",
        process_id=8372, window_handle=5898780, caption=CONTEXT_CAPTION)


def test_reader_name_waits_for_the_later_exact_edit_utterance_in_the_actual_event_order():
    # The observed native order that exposed the premature caption-only wait.
    # This replays records only; no NVDA, audio driver or native window is created.
    dialog = dict(sequence=115, monotonic=211.6738344, kind="synth_speech",
        text=CONTEXT_CAPTION + " dialog", focus=dict(
            process_id=8372, window_handle=3605022, role="DIALOG", name=CONTEXT_CAPTION))
    focus = dict(sequence=116, monotonic=211.675, kind="focus",
        process_id=8372, window_handle=5898780, role="EDITABLETEXT", name=CONTEXT_CAPTION)
    generated = dict(sequence=117, monotonic=211.6772686, kind="generated_speech",
        text=CONTEXT_CAPTION + " edit read only multi line",
        focus=dict(process_id=8372, window_handle=5898780,
                   role="EDITABLETEXT", name=CONTEXT_CAPTION))
    spoken = deepcopy(generated)
    spoken.update(sequence=119, monotonic=212.617316, kind="synth_speech")
    rows = [dialog, focus, generated]
    assert CONTEXT_CAPTION in dialog["text"]  # The previous wait was already true here.
    assert not named_context_observed(rows)
    rows.append(spoken)
    assert named_context_observed(rows)
    assert 0 < spoken["monotonic"] - dialog["monotonic"] < 12


@pytest.mark.parametrize("target,field,value", [
    ("event", "kind", "generated_speech"),
    ("event", "text", "635 characters selected"),
    ("focus", "process_id", 8373),
    ("focus", "window_handle", 3605022),
    ("focus", "role", "DIALOG"),
    ("focus", "name", "Another editable field"),
])
def test_named_reader_wait_does_not_accept_an_unrelated_event_or_native_identity(target, field, value):
    row = dict(kind="synth_speech", text=CONTEXT_CAPTION, focus=dict(
        process_id=8372, window_handle=5898780, role="EDITABLETEXT", name=CONTEXT_CAPTION))
    (row if target == "event" else row["focus"])[field] = value
    assert not named_context_observed([row])


def test_empty_reader_caption_cannot_satisfy_a_name_wait():
    assert not named_edit_speech_observed([edit_record(text=CONTEXT_CAPTION)],
        event_kind="generated_speech", process_id=PID, window_handle=HWND, caption="")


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


def release_rows():
    raw = dict(kind="control_key_up", sequence=100, pid=9001, vk_code=0xA2,
               scan_code=0, extended=False, pressed=False, injected=True,
               ignored_injected=False)
    settled = dict(kind="control_release", sequence=101, pid=9001,
                   key_up_sequence=100, vk_code=0xA2, scan_code=0,
                   extended=False, modifiers=[],
                   focus=dict(process_id=PID, window_handle=HWND,
                              role="EDITABLETEXT", name="Verified original source context"))
    return [raw, settled]


def released(rows, **changes):
    expected = dict(observer_pid=9001, process_id=PID, window_handle=HWND,
                    caption="Verified original source context")
    expected.update(changes)
    return control_release_observed(rows, **expected)


def test_control_release_requires_the_real_key_up_and_later_same_edit_state():
    assert released(release_rows())
    rows = release_rows()
    rows[1]["modifiers"] = [[0xA2, False]]
    assert not released(rows)
    # The observer records state; it never clears it to make this pass.
    assert rows[1]["modifiers"] == [[0xA2, False]]


def test_stale_or_reordered_release_cannot_admit_the_next_reading_key():
    raw, settled = release_rows()
    assert not released([settled, raw])
    assert not released([settled])  # Previous raw record lies before the new mark.
    assert not released([raw])
    assert not released([])


@pytest.mark.parametrize("row,field,value", [
    (0, "kind", "focus"), (0, "pid", 9002), (0, "vk_code", 0x10),
    (0, "pressed", True), (0, "injected", False), (0, "ignored_injected", True),
    (0, "sequence", 99), (0, "extended", None),
    (1, "pid", 9002), (1, "sequence", 100), (1, "key_up_sequence", 99),
    (1, "vk_code", 0x11), (1, "scan_code", 5), (1, "extended", True),
    (1, "modifiers", [[0x10, False]]), (1, "modifiers", None),
])
def test_different_ignored_or_incomplete_key_observations_do_not_release_control(row, field, value):
    rows = release_rows()
    rows[row][field] = value
    assert not released(rows)


@pytest.mark.parametrize("field,value", [
    ("process_id", PID + 1), ("window_handle", HWND + 1),
    ("role", "DIALOG"), ("name", "Another field"),
])
def test_release_acknowledgment_belongs_to_the_intended_native_edit(field, value):
    rows = release_rows()
    rows[1]["focus"][field] = value
    assert not released(rows)


@pytest.mark.parametrize("changes", [
    {"caption": ""}, {"observer_pid": None}, {"observer_pid": 0},
    {"observer_pid": True},
])
def test_release_identity_cannot_be_unspecified(changes):
    assert not released(release_rows(), **changes)


def control_keyboard_fixture():
    control = object()
    owner = SimpleNamespace(GetHandle=lambda: HWND)
    state = {"focus": control, "foreground": HWND}
    wx = SimpleNamespace(WXK_CONTROL=308, Window=SimpleNamespace(
        FindFocus=lambda: state["focus"]), GetTopLevelParent=lambda focus: owner)
    simulator, actions = Mock(), []
    simulator.KeyUp.return_value = True
    def invoke():
        release_owned_control(wx, simulator, lambda: state["foreground"], control, actions)
    return wx, simulator, state, actions, invoke


def test_owned_control_release_sends_only_key_up():
    wx, simulator, _, actions, invoke = control_keyboard_fixture()
    invoke()
    assert simulator.mock_calls == [call.KeyUp(wx.WXK_CONTROL)]
    assert actions == [{"key_up": wx.WXK_CONTROL, "owned_modifier_release": True}]


@pytest.mark.parametrize("field,value", [
    ("focus", None), ("focus", object()), ("foreground", HWND + 1),
])
def test_control_release_refuses_input_to_another_native_window(field, value):
    _, simulator, state, actions, invoke = control_keyboard_fixture()
    state[field] = value
    with pytest.raises(RuntimeError, match="foreground input"):
        invoke()
    assert not simulator.mock_calls and not actions


@pytest.mark.parametrize("raises", [False, True])
def test_control_release_delivery_failure_is_not_an_observed_success(raises):
    _, simulator, _, actions, invoke = control_keyboard_fixture()
    if raises:
        simulator.KeyUp.side_effect = OSError("native release failed")
    else:
        simulator.KeyUp.return_value = False
    with pytest.raises((OSError, RuntimeError)):
        invoke()
    assert not actions


@pytest.fixture
def raw_control_observer(monkeypatch):
    """Execute the actual observer methods with explicit NVDA API doubles."""
    import importlib.util
    import io
    import json
    import os
    from pathlib import Path
    import sys
    import threading
    from types import ModuleType
    pending, focus_reads = [], []
    core = ModuleType("core")
    core.callLater = lambda delay, function, *args: pending.append((delay, function, args))
    keyboard = ModuleType("keyboardHandler")
    keyboard.ignoreInjected = False
    keyboard.currentModifiers = {(0xA2, False)}
    scripts = SimpleNamespace(running=None, waiting=False)
    script_handler = ModuleType("scriptHandler")
    script_handler.getCurrentScript = lambda: scripts.running
    script_handler.isScriptWaiting = lambda: scripts.waiting
    config = ModuleType("config")
    config.conf = {"keyboard": {"handleInjectedKeys": True}}
    modules = {"api": ModuleType("api"), "core": core, "keyboardHandler": keyboard,
               "config": config, "scriptHandler": script_handler, "inputCore": ModuleType("inputCore"),
               "globalPluginHandler": ModuleType("globalPluginHandler"),
               "globalVars": ModuleType("globalVars"),
               "synthDriverHandler": ModuleType("synthDriverHandler"),
               "versionInfo": ModuleType("versionInfo"),
               "speech": ModuleType("speech"), "speech.extensions": ModuleType("speech.extensions")}
    modules["globalPluginHandler"].GlobalPlugin = object
    modules["speech"].__path__ = []
    modules["speech"].extensions = modules["speech.extensions"]
    modules["speech.extensions"].pre_speech = object()
    for name, value in modules.items():
        monkeypatch.setitem(sys.modules, name, value)
    spec = importlib.util.spec_from_file_location(
        "_nvda_release_observer_contract", Path(__file__).with_name("nvda_capture_plugin.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    clock = [0.0]
    module.time = SimpleNamespace(monotonic=lambda: clock[0])
    observer = module.GlobalPlugin.__new__(module.GlobalPlugin)
    observer._terminated, observer._sequence = False, 0
    observer._lock, observer._stream = threading.Lock(), io.StringIO()
    def focus():
        focus_reads.append(True)
        return dict(process_id=PID, window_handle=HWND,
                    role="EDITABLETEXT", name="Verified original source context")
    observer._focus = focus
    def rows():
        return [json.loads(line) for line in observer._stream.getvalue().splitlines()]
    return SimpleNamespace(observer=observer, keyboard=keyboard, config=config,
        core=core, pending=pending, focus_reads=focus_reads, rows=rows, pid=os.getpid(),
        scripts=scripts, clock=clock)


def test_raw_observer_queues_actual_state_read_without_touching_nvda_or_speech(raw_control_observer):
    fixture = raw_control_observer
    before = set(fixture.keyboard.currentModifiers)
    assert fixture.observer._raw_key(0xA2, 0, False, False, True) is True
    assert fixture.keyboard.currentModifiers == before
    assert not fixture.focus_reads
    assert len(fixture.pending) == 1 and fixture.pending[0][0] == 0
    assert [row["kind"] for row in fixture.rows()] == ["control_key_up"]
    # Only the simulated real NVDA handler, outside the observer, clears Ctrl.
    fixture.keyboard.currentModifiers.clear()
    _, callback, args = fixture.pending.pop()
    callback(*args)
    assert fixture.keyboard.currentModifiers == set()
    assert fixture.focus_reads == [True]
    assert released(fixture.rows(), observer_pid=fixture.pid)


@pytest.mark.parametrize("case", ["down", "physical", "ignored", "disabled", "other-key", "terminated"])
def test_raw_observer_never_consumes_input_or_admits_ignored_releases(raw_control_observer, case):
    fixture = raw_control_observer
    vk, pressed, injected = 0xA2, False, True
    if case == "down":
        pressed = True
    elif case == "physical":
        injected = False
    elif case == "ignored":
        fixture.keyboard.ignoreInjected = True
    elif case == "disabled":
        fixture.config.conf["keyboard"]["handleInjectedKeys"] = False
    elif case == "other-key":
        vk = 0x42
    else:
        fixture.observer._terminated = True
    before = set(fixture.keyboard.currentModifiers)
    assert fixture.observer._raw_key(vk, 0, False, pressed, injected) is True
    assert fixture.keyboard.currentModifiers == before
    if case == "down":
        assert len(fixture.pending) == 1
        assert [row["kind"] for row in fixture.rows()] == ["control_chord_key"]
        assert not released(fixture.rows(), observer_pid=fixture.pid)
    else:
        assert not fixture.pending and not fixture.rows()
    assert not fixture.focus_reads


def test_queued_observer_cannot_write_or_inspect_focus_after_termination(raw_control_observer):
    fixture = raw_control_observer
    fixture.observer._raw_key(0xA2, 0, False, False, True)
    before = fixture.observer._stream.getvalue()
    fixture.observer._terminated = True
    fixture.observer._stream.close()
    _, callback, args = fixture.pending.pop()
    callback(*args)
    assert not fixture.focus_reads and before


def test_observation_scheduling_failure_cannot_change_the_real_key_decision(raw_control_observer):
    fixture = raw_control_observer
    def fail(*args):
        raise RuntimeError("observation queue unavailable")
    fixture.core.callLater = fail
    before = set(fixture.keyboard.currentModifiers)
    assert fixture.observer._raw_key(0xA2, 0, False, False, True) is True
    assert fixture.keyboard.currentModifiers == before
    assert [row["kind"] for row in fixture.rows()] == ["control_key_up", "observer_error"]
    assert not released(fixture.rows(), observer_pid=fixture.pid)
    assert not fixture.focus_reads


def held_rows(vk_code=0x24, pressed=False, *, sequence=200, ignored=False):
    raw = dict(kind="control_chord_key", sequence=sequence, pid=9001,
               vk_code=vk_code, scan_code=0, extended=False, pressed=pressed,
               injected=True, ignored_injected=ignored)
    settled = dict(kind="control_chord_settled", sequence=sequence + 1, pid=9001,
                   key_sequence=sequence, vk_code=vk_code, scan_code=0,
                   extended=False, pressed=pressed, ignored_injected=False,
                   script_running=False, scripts_waiting=False,
                   modifiers=[[0xA2, False]], focus=deepcopy(release_rows()[1]["focus"]))
    return [raw, settled]


def held(rows, *, vk_code=0x24, pressed=False, **changes):
    expected = dict(observer_pid=9001, process_id=PID, window_handle=HWND,
                    caption="Verified original source context", vk_code=vk_code, pressed=pressed)
    expected.update(changes)
    return held_control_observed(rows, **expected)


@pytest.mark.parametrize("vk,pressed,ignored", [
    (0xA2, True, False), (0x41, False, False), (0x24, False, False),
    (0x41, False, True), (0x24, False, True),
])
def test_held_ctrl_requires_real_key_then_later_idle_state(vk, pressed, ignored):
    rows = held_rows(vk, pressed, ignored=ignored)
    assert held(rows, vk_code=0x11 if pressed else vk, pressed=pressed)
    assert rows[1]["modifiers"] == [[0xA2, False]]


@pytest.mark.parametrize("row,field,value", [
    (0, "pid", 9002), (0, "kind", "control_key_up"), (0, "injected", False),
    (0, "vk_code", 0x23), (0, "pressed", True), (0, "sequence", 199),
    (0, "ignored_injected", None), (0, "scan_code", None),
    (1, "key_sequence", 199), (1, "sequence", 200), (1, "pid", 9002),
    (1, "vk_code", 0x41), (1, "extended", True), (1, "scan_code", 1),
    (1, "ignored_injected", True), (1, "script_running", True),
    (1, "scripts_waiting", True), (1, "modifiers", []),
    (1, "modifiers", [[0x10, False]]), (1, "modifiers", [[0xA2, True]]),
    (1, "modifiers", [[0xA2, False], [0x10, False]]),
])
def test_unsettled_foreign_or_incomplete_chord_cannot_release_held_ctrl(row, field, value):
    rows = held_rows()
    rows[row][field] = value
    assert not held(rows)


@pytest.mark.parametrize("field,value", [
    ("process_id", PID + 1), ("window_handle", HWND + 1),
    ("role", "DIALOG"), ("name", "Another edit"),
])
def test_held_chord_settlement_belongs_to_exact_focused_native_edit(field, value):
    rows = held_rows()
    rows[1]["focus"][field] = value
    assert not held(rows)


def test_stale_reordered_or_ignored_ctrl_down_cannot_admit_a_chord():
    raw, settled = held_rows()
    assert not held([settled, raw])
    assert not held([raw])
    assert not held([settled])
    assert not held(held_rows(0xA2, True, ignored=True), vk_code=0x11, pressed=True)
    assert not held(held_rows(), caption="")
    assert not held(held_rows(), observer_pid=True)


class HeldChordFixture:
    """Exercise the real generator while native delivery stays explicitly delayed."""
    def __init__(self):
        self.rows, self.actions, self.clock = [], [], 0.0
        self.value, self.complete, self.foreground = "exact source & Україна", False, HWND
        self.control = SimpleNamespace(GetValue=lambda: self.value, GetHandle=lambda: HWND)
        self.focus = self.control
        owner = SimpleNamespace(GetHandle=lambda: HWND)
        self.wx = SimpleNamespace(WXK_CONTROL=308, Window=SimpleNamespace(
            FindFocus=lambda: self.focus), GetTopLevelParent=lambda focus: owner)
        self.simulator = Mock()
        self.simulator.KeyDown.return_value = True
        self.simulator.Char.return_value = True
        self.simulator.KeyUp.return_value = True

    def wait(self, predicate, label, seconds):
        yield predicate, label, seconds

    def start(self):
        return held_control_chord(self.wx, self.simulator, lambda: self.foreground,
            self.control, self.actions, key=313, vk_code=0x24, observer_pid=9001,
            process_id=PID, caption="Verified original source context",
            read_rows=lambda: list(self.rows), wait=self.wait,
            native_complete=lambda: self.complete, label="native caret reaches source start",
            clock=lambda: self.clock)

    def accept_down(self):
        self.rows.extend(held_rows(0xA2, True))

    def accept_main(self):
        self.rows.extend(held_rows(sequence=300, ignored=True))

    def accept_release(self):
        raw, settled = release_rows()
        raw["sequence"], settled["sequence"], settled["key_up_sequence"] = 400, 401, 400
        self.rows.extend([raw, settled])


def test_native_chord_holds_ctrl_until_forwarded_key_and_nvda_both_complete():
    fixture = HeldChordFixture()
    driver = fixture.start()
    pending = next(driver)
    assert fixture.simulator.mock_calls == [call.KeyDown(308)]
    assert not pending[0]()
    fixture.accept_down()
    assert pending[0]()
    fixture.clock = 4
    pending = next(driver)
    assert pending[2] == 8
    assert fixture.simulator.mock_calls == [call.KeyDown(308), call.Char(313)]
    # An early native value alone cannot release Ctrl while NVDA is still
    # forwarding. Conversely, queue-idle alone cannot replace actual caret0.
    fixture.complete = True
    assert not pending[0]()
    fixture.accept_main()
    fixture.complete = False
    assert not pending[0]()
    fixture.complete = True
    assert pending[0]()
    fixture.clock = 7
    pending = next(driver)
    assert pending[2] == 5
    assert fixture.simulator.mock_calls == [call.KeyDown(308), call.Char(313), call.KeyUp(308)]
    assert not pending[0]()
    fixture.accept_release()
    assert pending[0]()
    with pytest.raises(StopIteration):
        next(driver)
    assert fixture.actions[-1] == {"key_up": 308, "owned_modifier_release": True}


def test_old_observer_rows_cannot_skip_new_ctrl_down_delivery():
    fixture = HeldChordFixture()
    fixture.accept_down()
    driver = fixture.start()
    pending = next(driver)
    assert not pending[0]()
    driver.close()
    assert fixture.simulator.mock_calls == [call.KeyDown(308), call.KeyUp(308)]


@pytest.mark.parametrize("changed", ["foreground", "focus", "value"])
def test_failed_owned_chord_releases_only_its_ctrl_without_sending_foreign_input(changed):
    fixture = HeldChordFixture()
    driver = fixture.start()
    pending = next(driver)
    if changed == "foreground":
        fixture.foreground = HWND + 1
    elif changed == "focus":
        fixture.focus = object()
    else:
        fixture.value += " changed"
    with pytest.raises((RuntimeError, AssertionError)):
        pending[0]()
    errors = []
    close_native_input_sequence(driver, errors)
    assert not errors
    assert fixture.simulator.mock_calls == [call.KeyDown(308), call.KeyUp(308)]
    assert fixture.actions[-1]["failure_cleanup"] is True


@pytest.mark.parametrize("stage", ["held-down", "main-sent"])
def test_closing_a_paused_sequence_releases_owned_ctrl_before_modal_unwind(stage):
    fixture = HeldChordFixture()
    driver = fixture.start()
    next(driver)
    if stage == "main-sent":
        fixture.accept_down()
        next(driver)
    errors = []
    close_native_input_sequence(driver, errors)
    assert not errors
    assert fixture.simulator.mock_calls[-1] == call.KeyUp(308)
    before = list(fixture.simulator.mock_calls)
    close_native_input_sequence(driver, errors)
    assert fixture.simulator.mock_calls == before
    with pytest.raises(StopIteration):
        next(driver)


def test_held_chord_timeout_preserves_original_error_and_reports_failed_release():
    fixture = HeldChordFixture()
    driver = fixture.start()
    next(driver)
    original = TimeoutError("original native caret timeout")
    fixture.simulator.KeyUp.side_effect = OSError("owned release failed")
    with pytest.raises(TimeoutError) as caught:
        driver.throw(original)
    assert caught.value is original
    assert any("owned release failed" in note for note in original.__notes__)
    assert fixture.simulator.mock_calls == [call.KeyDown(308), call.KeyUp(308)]


def test_failed_input_close_is_diagnostic_and_cannot_hide_original_probe_failure():
    fixture = HeldChordFixture()
    driver = fixture.start()
    next(driver)
    fixture.simulator.KeyUp.side_effect = OSError("owned release failed")
    errors = []
    close_native_input_sequence(driver, errors)
    assert errors == ["OSError: owned release failed"]
    assert fixture.simulator.mock_calls == [call.KeyDown(308), call.KeyUp(308)]


@pytest.mark.parametrize("method", ["KeyDown", "Char"])
def test_partial_delivery_failure_still_releases_the_owned_modifier(method):
    fixture = HeldChordFixture()
    getattr(fixture.simulator, method).return_value = False
    driver = fixture.start()
    with pytest.raises(RuntimeError):
        if method == "Char":
            next(driver)
            fixture.accept_down()
        next(driver)
    assert fixture.simulator.mock_calls[-1] == call.KeyUp(308)


def test_each_chord_retains_its_original_twelve_second_deadline():
    fixture = HeldChordFixture()
    driver = fixture.start()
    pending = next(driver)
    assert pending[2] == 12
    fixture.accept_down()
    fixture.clock = 12
    with pytest.raises(TimeoutError, match="native caret"):
        next(driver)
    assert fixture.simulator.mock_calls == [call.KeyDown(308), call.KeyUp(308)]


def pump_observation(fixture):
    _delay, callback, args = fixture.pending.pop(0)
    callback(*args)


def test_raw_ctrl_down_waits_for_real_handler_state_without_mutating_it(raw_control_observer):
    fixture = raw_control_observer
    fixture.keyboard.currentModifiers.clear()
    assert fixture.observer._raw_key(0xA2, 0, False, True, True) is True
    assert not fixture.focus_reads
    pump_observation(fixture)
    assert fixture.pending[0][0] == 25
    assert fixture.keyboard.currentModifiers == set()
    fixture.keyboard.currentModifiers.add((0xA2, False))
    pump_observation(fixture)
    assert held(fixture.rows(), vk_code=0x11, pressed=True, observer_pid=fixture.pid)
    assert fixture.keyboard.currentModifiers == {(0xA2, False)}


def test_raw_main_up_waits_through_forwarding_and_queued_or_running_scripts(raw_control_observer):
    fixture = raw_control_observer
    fixture.keyboard.ignoreInjected = True
    assert fixture.observer._raw_key(0x24, 0, False, False, True) is True
    assert fixture.rows()[0]["ignored_injected"] is True
    pump_observation(fixture)
    assert not fixture.focus_reads
    fixture.keyboard.ignoreInjected = False
    fixture.scripts.waiting = True
    pump_observation(fixture)
    fixture.scripts.waiting, fixture.scripts.running = False, object()
    pump_observation(fixture)
    assert not fixture.focus_reads
    fixture.scripts.running = None
    pump_observation(fixture)
    assert held(fixture.rows(), observer_pid=fixture.pid)
    assert fixture.keyboard.currentModifiers == {(0xA2, False)}
    assert not fixture.pending


def test_unmodified_main_key_does_not_start_a_chord_observation(raw_control_observer):
    fixture = raw_control_observer
    fixture.keyboard.currentModifiers.clear()
    assert fixture.observer._raw_key(0x24, 0, False, False, True) is True
    assert not fixture.pending and not fixture.rows()


@pytest.mark.parametrize("waiting", [False, True])
def test_observer_chord_poll_stops_at_original_deadline_without_input_or_focus(raw_control_observer, waiting):
    fixture = raw_control_observer
    fixture.scripts.waiting = waiting
    fixture.observer._raw_key(0x24, 0, False, False, True)
    fixture.clock[0] = 12
    pump_observation(fixture)
    assert not fixture.pending and not fixture.focus_reads
    assert fixture.rows()[-1]["kind"] == "observer_error"
    assert not held(fixture.rows(), observer_pid=fixture.pid)
    assert fixture.keyboard.currentModifiers == {(0xA2, False)}


def test_late_chord_observation_does_nothing_after_observer_termination(raw_control_observer):
    fixture = raw_control_observer
    fixture.scripts.waiting = True
    fixture.observer._raw_key(0x24, 0, False, False, True)
    pump_observation(fixture)
    before = fixture.observer._stream.getvalue()
    fixture.observer._terminated = True
    fixture.observer._stream.close()
    pump_observation(fixture)
    assert not fixture.pending and not fixture.focus_reads and before


def test_chord_state_observation_failure_never_fabricates_a_settled_record(raw_control_observer):
    fixture = raw_control_observer
    def fail():
        raise RuntimeError("native focus unavailable")
    fixture.observer._focus = fail
    fixture.observer._raw_key(0x24, 0, False, False, True)
    pump_observation(fixture)
    assert fixture.rows()[-1]["kind"] == "observer_error"
    assert not held(fixture.rows(), observer_pid=fixture.pid)
    assert fixture.keyboard.currentModifiers == {(0xA2, False)}

def test_late_final_release_acknowledgment_does_not_extend_the_chord_budget():
    fixture = HeldChordFixture()
    driver = fixture.start()
    next(driver)
    fixture.accept_down()
    next(driver)
    fixture.accept_main()
    fixture.complete = True
    next(driver)
    fixture.accept_release()
    fixture.clock = 12
    with pytest.raises(TimeoutError, match="native caret"):
        next(driver)
    assert fixture.simulator.mock_calls == [call.KeyDown(308), call.Char(313), call.KeyUp(308)]


def test_focus_observer_records_actual_call_locals_without_changing_result():
    sentinel, note = object(), object()
    seen = []

    def original(target):
        focus = target
        seen.append("original")
        return sentinel

    def snapshot(label, frame):
        return dict(focus_is_note=frame.f_locals.get("focus") is note,
                    target_is_note=frame.f_locals["target"] is note)

    observation = SearchFocusObservation({"open": original}, snapshot)
    observation.start()
    try:
        assert original(note) is sentinel
    finally:
        observation.stop()
    assert seen == ["original"]
    assert observation.rows == [
        dict(stage="open:call", focus_is_note=False, target_is_note=True),
        dict(stage="open:return", focus_is_note=True, target_is_note=True)]
    assert observation.report()["stopped"] and not observation.errors


def test_focus_observer_failure_preserves_actual_original_exception():
    error = ValueError("the original native action failed")

    def original():
        raise error

    def broken_snapshot(label, frame):
        raise RuntimeError("only diagnostic observation failed")

    observation = SearchFocusObservation({"close": original}, broken_snapshot)
    observation.start()
    try:
        with pytest.raises(ValueError) as caught:
            original()
        assert caught.value is error
    finally:
        observation.stop()
    assert observation.rows == []
    assert observation.errors
    assert all("only diagnostic observation failed" in item for item in observation.errors)


def test_focus_observer_ignores_unregistered_calls():
    def registered():
        return "registered"

    def unrelated():
        return "unrelated"

    observation = SearchFocusObservation({"open": registered},
                                          lambda label, frame: dict(observed=True))
    observation.start()
    try:
        assert unrelated() == "unrelated"
    finally:
        observation.stop()
    assert observation.rows == [] and not observation.errors


def test_focus_observer_bounds_actual_call_records():
    def original():
        return 7

    observation = SearchFocusObservation({"open": original},
                                          lambda label, frame: dict(observed=True),
                                          maximum=3)
    observation.start()
    try:
        for _ in range(10):
            assert original() == 7
    finally:
        observation.stop()
    assert len(observation.rows) == 3
    assert [row["stage"] for row in observation.rows] == [
        "open:call", "open:return", "open:call"]


def test_focus_observer_bounds_diagnostic_errors_without_masking_success():
    def original():
        return 11

    def broken(label, frame):
        raise RuntimeError("x" * 1000)

    observation = SearchFocusObservation({"open": original}, broken)
    observation.start()
    try:
        for _ in range(10):
            assert original() == 11
    finally:
        observation.stop()
    assert len(observation.errors) == 4
    assert all(len(item) == 512 for item in observation.errors)


def test_focus_observer_stopped_queued_sample_is_inert():
    observed = []
    observation = SearchFocusObservation({}, lambda *args: observed.append(args) or {})
    observation.start()
    observation.sample("before-stop")
    observation.stop()
    observation.sample("late-owned-destroy-callback")
    observation.start()
    observation.stop()
    assert len(observed) == 1
    assert observation.rows == [dict(stage="before-stop")]


def test_focus_observer_preserves_existing_profiler():
    import sys

    previous = sys.getprofile()
    calls = []
    def prior(frame, event, value):
        calls.append(event)

    observation = SearchFocusObservation({}, lambda *args: {})
    try:
        sys.setprofile(prior)
        observation.start()
        observation.stop()
        assert sys.getprofile() is prior
        assert not observation.started and observation.errors
        assert calls
    finally:
        sys.setprofile(previous)


def test_focus_observer_does_not_remove_a_later_profiler():
    import sys

    previous = sys.getprofile()
    def later(frame, event, value):
        pass

    observation = SearchFocusObservation({}, lambda *args: {})
    try:
        observation.start()
        sys.setprofile(later)
        observation.stop()
        assert sys.getprofile() is later
    finally:
        sys.setprofile(previous)


def test_focus_observer_setup_failure_is_diagnostic_only(monkeypatch):
    import sys

    def refused(hook):
        raise RuntimeError("observer setup unavailable")

    monkeypatch.setattr(sys, "setprofile", refused)
    observation = SearchFocusObservation({}, lambda *args: {})
    observation.start()
    observation.stop()
    assert not observation.started and observation.stopped
    assert observation.errors == ["RuntimeError: observer setup unavailable"]


@pytest.fixture
def actual_list_observation():
    """Run the actual nested choreography with a cancellable speech queue double."""
    import ast
    from pathlib import Path
    from tests.ui import native_nvda_research_smoke as probe
    tree = ast.parse(Path(probe.__file__).read_text(encoding="utf-8"))
    matches = [node for node in ast.walk(tree)
               if isinstance(node, ast.FunctionDef) and node.name == "observe_list"]
    assert len(matches) == 1
    compiled = compile(ast.fix_missing_locations(
        ast.Module(body=matches, type_ignores=[])), str(probe.__file__), "exec")

    def exercise(initial, index=0, *, corrupt_item=False):
        selected = [initial]
        keys, waits, spoken_checks, rows, pending = [], [], [], [], []
        names = [ITEM, "3. Third NVDA subtitle cue"]
        requested = names[index]
        control = SimpleNamespace(GetSelection=lambda: selected[0],
                                  GetString=lambda row: names[row],
                                  GetHandle=lambda: HWND)

        def item(row):
            value = record(kind="synth_speech")
            value["focus"]["name"] = names[row]
            value["text"] = names[row]
            if corrupt_item:
                value["focus"]["window_handle"] = HWND + 1
            return value

        def enter(actual, key):
            assert actual is control
            entry = record(kind="synth_speech")
            entry["focus"] = deepcopy(entry["focus"]["ancestors"][0])
            entry["text"] = CAPTION
            rows.append(entry)
            if selected[0] >= 0:
                pending.append(item(min(selected[0], 1)))
            yield from ()

        def press(key):
            keys.append(key)
            # Ordinary native Home cancels queued speech in pinned NVDA.
            # A real changed selection produces the replacement item event.
            pending.clear()
            next_row = 0 if key == "HOME" else selected[0] + 1
            if next_row != selected[0]:
                selected[0] = next_row
                pending.append(item(next_row))

        def wait(predicate, label, timeout=12):
            waits.append((label, timeout))
            yield predicate, label, timeout

        def speech(key, parts, label):
            assert parts == [CAPTION, requested]
            assert all(any(part in row["text"] for row in rows) for part in parts)
            spoken_checks.append(label)
            yield from ()

        namespace = dict(enter_observed_control=enter, press=press, wait=wait,
                         speech=speech, speech_since=lambda key: rows,
                         list_item_observed=list_item_observed,
                         wx=SimpleNamespace(WXK_HOME="HOME", WXK_DOWN="DOWN"),
                         os=SimpleNamespace(getpid=lambda: PID),
                         event_kind="synth_speech")
        exec(compiled, namespace)
        driver = namespace["observe_list"](control, "outputs", CAPTION,
                                           requested, index=index)
        for predicate, label, timeout in driver:
            assert timeout == 12
            if not predicate():
                rows.extend(pending)
                pending.clear()
            if not predicate():
                raise AssertionError(label)
        return keys, waits, spoken_checks, rows

    return exercise


@pytest.mark.parametrize("initial,index,expected", [
    (0, 0, []),
    (1, 0, ["HOME"]),
    (-1, 0, ["HOME"]),
    (0, 1, ["DOWN"]),
    (1, 1, ["HOME", "DOWN"]),
])
def test_actual_list_choreography_keeps_pending_selected_row_speech(
        actual_list_observation, initial, index, expected):
    keys, waits, spoken_checks, rows = actual_list_observation(initial, index)
    assert keys == expected
    assert spoken_checks == ["outputs list and selected row"]
    assert waits[-1] == (
        "outputs NVDA observes the actual list caption and focused item", 12)
    assert any(row["kind"] == "synth_speech"
               and row["focus"].get("role") == "LISTITEM" for row in rows)


def test_no_redundant_home_does_not_relax_the_scoped_item_speech_oracle(actual_list_observation):
    with pytest.raises(AssertionError, match="actual list caption and focused item"):
        actual_list_observation(0, corrupt_item=True)

# Initial-dialog focus reporting uses real keys and the original aggregate budget.
QUERY_CAPTION = "Пошуковий запит (Enter запускає пошук)"
DIALOG_CAPTION = "Центр наукового пошуку"
DIALOG_HWND = HWND + 50


def dialog_speech(kind="synth_speech", *, on_dialog=False):
    dialog = dict(role="DIALOG", name=DIALOG_CAPTION,
                  process_id=PID, window_handle=DIALOG_HWND)
    focus = dialog if on_dialog else dict(
        role="EDITABLETEXT", name=QUERY_CAPTION, process_id=PID,
        window_handle=HWND, ancestors=[dialog])
    return dict(kind=kind, sequence=200, text=DIALOG_CAPTION + " native description",
                focus=focus)


def observed_dialog(rows, kind="synth_speech"):
    return dialog_caption_speech_observed(rows, event_kind=kind, process_id=PID,
        window_handle=DIALOG_HWND, caption=DIALOG_CAPTION)


@pytest.mark.parametrize("kind", ["synth_speech", "generated_speech"])
@pytest.mark.parametrize("on_dialog", [False, True])
def test_initial_dialog_caption_is_actual_speech_from_its_native_lineage(kind, on_dialog):
    assert observed_dialog([dialog_speech(kind, on_dialog=on_dialog)], kind)


@pytest.mark.parametrize("target,field,value", [
    ("event", "kind", "generated_speech"),
    ("event", "text", QUERY_CAPTION),
    ("focus", "process_id", PID + 1),
    ("focus", "ancestors", []),
    ("ancestor", "role", "PANE"),
    ("ancestor", "name", "Another dialog"),
    ("ancestor", "process_id", PID + 1),
    ("ancestor", "window_handle", DIALOG_HWND + 1),
])
def test_queued_text_or_another_dialog_cannot_authorize_the_real_focus_command(target, field, value):
    row = dialog_speech()
    destination = row if target == "event" else (
        row["focus"] if target == "focus" else row["focus"]["ancestors"][0])
    destination[field] = value
    assert not observed_dialog([row])


def focus_keyboard_fixture():
    wx, simulator, state, actions, _ = keyboard_fixture()
    wx.WXK_TAB = 9
    control = state["focus"]
    invoke = lambda: press_nvda_current_focus(
        wx, simulator, lambda: state["foreground"], control, actions)
    return wx, simulator, state, actions, invoke


def test_current_focus_uses_real_nvda_tab_and_releases_only_its_insert():
    wx, simulator, _, actions, invoke = focus_keyboard_fixture()
    invoke()
    assert simulator.mock_calls == [call.KeyDown(wx.WXK_INSERT),
                                    call.Char(wx.WXK_TAB), call.KeyUp(wx.WXK_INSERT)]
    assert actions == [{"key": wx.WXK_TAB, "nvda_modifier": wx.WXK_INSERT,
                        "command": "report_current_focus"}]


@pytest.mark.parametrize("field,value", [("focus", None), ("focus", object()),
                                        ("foreground", HWND + 1)])
def test_current_focus_refuses_input_when_the_original_edit_does_not_own_foreground(field, value):
    _, simulator, state, actions, invoke = focus_keyboard_fixture()
    state[field] = value
    with pytest.raises(RuntimeError, match="foreground input"):
        invoke()
    assert simulator.mock_calls == [] and actions == []


@pytest.mark.parametrize("method", ["KeyDown", "Char"])
@pytest.mark.parametrize("raises", [False, True])
def test_current_focus_releases_owned_insert_after_native_delivery_failure(method, raises):
    wx, simulator, _, actions, invoke = focus_keyboard_fixture()
    if raises:
        getattr(simulator, method).side_effect = RuntimeError("native delivery failure")
    else:
        getattr(simulator, method).return_value = False
    with pytest.raises(RuntimeError):
        invoke()
    simulator.KeyUp.assert_called_once_with(wx.WXK_INSERT)
    assert actions == []


def test_current_focus_keeps_primary_delivery_failure_when_insert_release_also_fails():
    _, simulator, _, actions, invoke = focus_keyboard_fixture()
    original = RuntimeError("original native command failure")
    simulator.Char.side_effect = original
    simulator.KeyUp.return_value = False
    with pytest.raises(RuntimeError) as caught:
        invoke()
    assert caught.value is original and actions == []
    assert any("modifier release also failed" in note for note in original.__notes__)


def test_current_focus_releases_insert_if_the_real_command_changes_native_focus():
    wx, simulator, state, actions, invoke = focus_keyboard_fixture()
    def escaped(_):
        state["focus"] = object()
        return True
    simulator.Char.side_effect = escaped
    with pytest.raises(RuntimeError, match="foreground input"):
        invoke()
    simulator.KeyUp.assert_called_once_with(wx.WXK_INSERT)
    assert actions == []


class InitialQueryFixture:
    """Drive the actual generator; recorded speech and native input are explicit doubles."""
    def __init__(self):
        self.rows, self.actions, self.clock = [], [], 0.0
        self.value, self.foreground = "", DIALOG_HWND
        self.handle = HWND
        self.control = SimpleNamespace(GetHandle=lambda: self.handle,
                                       GetValue=lambda: self.value)
        self.dialog = SimpleNamespace(GetHandle=lambda: DIALOG_HWND)
        self.focus = self.control
        self.wx = SimpleNamespace(
            WXK_CONTROL=308, WXK_INSERT=322, WXK_TAB=9,
            Window=SimpleNamespace(FindFocus=lambda: self.focus),
            GetTopLevelParent=lambda control: self.dialog)
        self.simulator = Mock(spec=("KeyDown", "Char", "KeyUp"))
        self.simulator.KeyDown.return_value = True
        self.simulator.Char.return_value = True
        self.simulator.KeyUp.return_value = True

    def wait(self, predicate, label, seconds):
        yield predicate, label, seconds

    def start(self, mark=0):
        return initial_dialog_edit_speech(
            self.wx, self.simulator, lambda: self.foreground,
            self.control, self.dialog, self.actions,
            event_kind="synth_speech", process_id=PID, observer_pid=9001,
            caption=QUERY_CAPTION, dialog_caption=DIALOG_CAPTION,
            start=mark, read_rows=lambda: list(self.rows), wait=self.wait,
            clock=lambda: self.clock)

    def query(self, kind="synth_speech", hwnd=HWND):
        row = dialog_speech(kind)
        row["sequence"], row["text"] = len(self.rows) + 500, QUERY_CAPTION + " edit blank"
        row["focus"]["window_handle"] = hwnd
        self.rows.append(row)

    def release(self):
        raw, settled = release_rows()
        raw["sequence"] = len(self.rows) + 300
        settled["sequence"], settled["key_up_sequence"] = raw["sequence"] + 1, raw["sequence"]
        settled["focus"]["name"] = QUERY_CAPTION
        self.rows.extend([raw, settled])


def test_initial_query_already_spoken_path_sends_no_additional_native_keys():
    fixture = InitialQueryFixture()
    fixture.rows.append(dialog_speech())
    fixture.query()
    driver = fixture.start()
    pending = next(driver)
    assert pending[0]() and pending[2] == 12
    with pytest.raises(StopIteration) as stopped:
        next(driver)
    assert stopped.value.value == fixture.rows
    assert fixture.simulator.mock_calls == [] and fixture.actions == []


def test_initial_query_reports_real_focus_only_after_dialog_speech_and_fresh_empty_modifiers():
    fixture = InitialQueryFixture()
    fixture.rows.append(dialog_speech("generated_speech"))
    fixture.query("generated_speech")
    driver = fixture.start()
    caption = next(driver)
    assert not caption[0]() and fixture.simulator.mock_calls == []
    fixture.clock = 2.0
    fixture.rows.append(dialog_speech())
    assert caption[0]()
    release = next(driver)
    assert release[2] == 10 and not release[0]()
    assert fixture.simulator.mock_calls == [call.KeyUp(308)]
    fixture.release()
    assert release[0]()
    fixture.clock = 3.0
    spoken = next(driver)
    assert spoken[2] == 9
    assert fixture.simulator.mock_calls == [
        call.KeyUp(308), call.KeyDown(322), call.Char(9), call.KeyUp(322)]
    assert not spoken[0]()  # Generated query text cannot satisfy actual synthesis.
    fixture.query(hwnd=HWND + 1)
    assert not spoken[0]()
    fixture.clock = 4.0
    fixture.query()
    assert spoken[0]()
    with pytest.raises(StopIteration) as stopped:
        next(driver)
    assert observed_dialog(stopped.value.value)
    assert named_edit_speech_observed(stopped.value.value, event_kind="synth_speech",
        process_id=PID, window_handle=HWND, caption=QUERY_CAPTION)


def test_initial_query_cannot_reuse_speech_or_modifier_rows_from_before_the_new_mark():
    fixture = InitialQueryFixture()
    fixture.rows.append(dialog_speech())
    fixture.query()
    fixture.release()
    driver = fixture.start(mark=len(fixture.rows))
    caption = next(driver)
    assert not caption[0]()
    fixture.rows.append(dialog_speech())
    assert caption[0]()
    released = next(driver)
    assert not released[0]() and fixture.simulator.mock_calls == [call.KeyUp(308)]
    driver.close()


def test_initial_query_that_finishes_while_ctrl_release_is_observed_needs_no_report_command():
    fixture = InitialQueryFixture()
    fixture.rows.append(dialog_speech())
    driver = fixture.start()
    assert next(driver)[0]()
    released = next(driver)
    fixture.query()
    fixture.release()
    assert released[0]()
    with pytest.raises(StopIteration):
        next(driver)
    assert fixture.simulator.mock_calls == [call.KeyUp(308)]


@pytest.mark.parametrize("stage", ["dialog", "release", "reported"])
def test_initial_query_keeps_one_inclusive_twelve_second_budget_for_every_stage(stage):
    fixture = InitialQueryFixture()
    fixture.rows.append(dialog_speech())
    driver = fixture.start()
    assert next(driver)[0]()
    if stage != "dialog":
        pending = next(driver)
        fixture.release()
        assert pending[0]()
        if stage == "reported":
            pending = next(driver)
            fixture.query()
            assert pending[0]()
    fixture.clock = 12.0
    with pytest.raises(TimeoutError, match="dialog and search input"):
        next(driver)
    assert len([entry for entry in fixture.actions if entry.get("command")]) <= 1


@pytest.mark.parametrize("field,value", [
    ("focus", object()), ("foreground", DIALOG_HWND + 1),
    ("handle", HWND + 1), ("value", "changed actual query"),
])
def test_initial_query_rechecks_native_target_and_value_before_any_focus_reporting(field, value):
    fixture = InitialQueryFixture()
    fixture.rows.append(dialog_speech())
    driver = fixture.start()
    pending = next(driver)
    setattr(fixture, field, value)
    with pytest.raises((RuntimeError, AssertionError)):
        pending[0]()
    assert fixture.simulator.mock_calls == []
    driver.close()


def test_current_focus_release_failure_cannot_be_reported_as_a_delivered_command():
    _, simulator, _, actions, invoke = focus_keyboard_fixture()
    simulator.KeyUp.return_value = False
    with pytest.raises(RuntimeError, match="release the NVDA modifier"):
        invoke()
    assert actions == []


def test_initial_query_never_reports_focus_while_actual_nvda_modifiers_remain_held():
    fixture = InitialQueryFixture()
    fixture.rows.append(dialog_speech())
    driver = fixture.start()
    assert next(driver)[0]()
    pending = next(driver)
    fixture.release()
    fixture.rows[-1]["modifiers"] = [[0xA2, False]]
    assert not pending[0]()
    assert fixture.simulator.mock_calls == [call.KeyUp(308)]
    assert fixture.rows[-1]["modifiers"] == [[0xA2, False]]
    driver.close()
