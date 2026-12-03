"""Reject misleading screen-reader records without claiming native NVDA execution."""
from copy import deepcopy

import pytest

from tests.ui.native_nvda_research_smoke import list_item_observed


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
