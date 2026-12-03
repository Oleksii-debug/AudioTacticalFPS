"""Reject misleading screen-reader records without claiming native NVDA execution."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from tests.ui.native_nvda_research_smoke import (
    QUOTE, RAW_SOURCE, edit_text_observed, list_item_observed, native_caret_line,
    short_quotation_fixture_hit,
    native_edit_line_actions, press_nvda_current_line,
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
