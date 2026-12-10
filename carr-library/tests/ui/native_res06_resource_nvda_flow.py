"""Owned resource-policy NVDA journey; no saving, inference or GPU observation.

The host provides its existing real eSpeak observer, native keyboard driver and
owned shutdown. This module never requests speech or writes a product widget.
Only the disposable fixture's existing broker policy is prepared before entry.
"""
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import re


GPU_UUID = "GPU-01234567-89ab-cdef-0123-456789abcdef"
VALUES = {"deadline": "3600", "uuid": GPU_UUID, "thermal": "78"}
LABELS = {
    "en": {
        "dialog": "Tasks and resources",
        "menu": "Tasks and resources...",
        "page": "Resource allowances",
        "deadline": "Whole audio production time limit in seconds (0 disables)",
        "uuid": "Thermal sensor NVIDIA GPU UUID (nvidia-smi -L); blank with 0 disables",
        "thermal": "Selected GPU thermal limit in Celsius (0 disables with blank UUID)",
    },
    "uk": {
        "dialog": "Завдання й ресурси",
        "menu": "Завдання й ресурси...",
        "page": "Ліміти ресурсів",
        "deadline": "Часовий ліміт усієї аудіопостановки в секундах (0 вимикає)",
        "uuid": "UUID датчика NVIDIA GPU (nvidia-smi -L); порожнє поле та 0 вимикають контроль",
        "thermal": "Температурний ліміт вибраного GPU у градусах Цельсія (0 та порожній UUID вимикають контроль)",
    },
}
FIELD_SPEECH = (
    ("resource deadline forward", "deadline"),
    ("resource UUID forward", "uuid"),
    ("resource thermal forward", "thermal"),
    ("resource UUID backward", "uuid"),
    ("resource deadline backward", "deadline"),
)
REQUIRED_SPEECH = ("resource dialog",) + tuple(name for name, _ in FIELD_SPEECH)


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def native_field_handles(control, native, *, spin=False):
    """Admit only handles owned by the exact focused native field."""
    pending, result = [control], set()
    while pending:
        current = pending.pop()
        result.add(int(current.GetHandle()))
        pending.extend(current.GetChildren())
    if spin:
        # wxMSW 3.2.8 creates its edit as a sibling of the up-down HWND,
        # associates it with UDM_SETBUDDY, and maps its focus back to SpinCtrl.
        # IsChild cannot establish that relationship. Ask only this exact
        # up-down control for its buddy; never admit an arbitrary sibling.
        buddy = int(native.SendMessageW(control.GetHandle(), 0x046A, 0, 0) or 0)  # UDM_GETBUDDY
        require(buddy > 0 and buddy != control.GetHandle(),
                "Resource SpinCtrl has no distinct native edit buddy.")
        result.add(buddy)
    current = int(native.GetFocus() or 0)
    require(current > 0 and (current in result or native.IsChild(control.GetHandle(), current)),
            "Focused resource window does not belong to the exact field.")
    result.add(current)
    return result


def contains_words(text, required):
    """Keep whole words/numbers; punctuation alone may differ at the synth."""
    if type(text) is not str:
        return False
    normalize = lambda value: " ".join(re.findall(r"\w+", value.casefold()))
    haystack = " " + normalize(text) + " "
    return all(" " + normalize(part) + " " in haystack for part in required)


def field_speech(rows, *, after, nvda_pid, product_pid, handles, name, value):
    """Return only fresh owned synth evidence for this exact native field.

    NVDA may speak punctuation in the UUID as words. The existing observer can
    then bind the exact generated text to its actual synth utterance through
    the unchanged SpeechManager command identity and utterance index. Merely
    finding similar generated text, or the right text on another field, fails.
    """
    prefix = name.split("(", 1)[0].strip()
    required = (prefix, value)
    by_sequence = {row.get("sequence"): row for row in rows}
    if len(by_sequence) != len(rows):
        return None
    for row in rows:
        focus = row.get("focus", {})
        if (row.get("kind") != "synth_speech" or row.get("synth") != "espeak"
                or row.get("pid") != nvda_pid or type(row.get("sequence")) is not int
                or row["sequence"] <= after or focus.get("process_id") != product_pid
                or focus.get("window_handle") not in handles or focus.get("name") != name
                or type(row.get("text")) is not str or not row["text"].strip()):
            continue
        generated = None
        if not contains_words(row["text"], required):
            link = row.get("speech_link", {})
            generated = by_sequence.get(link.get("generated_sequence"))
            if (link.get("schema") != "nvda-generated-synth-link/1"
                    or type(link.get("utterance_index")) is not int
                    or link["utterance_index"] not in row.get("speech_indices", [])
                    or not generated or generated.get("kind") != "generated_speech"
                    or generated.get("pid") != nvda_pid or generated.get("synth") != "espeak"
                    or not after < generated["sequence"] < row["sequence"]
                    or generated.get("focus") != focus
                    or not contains_words(generated.get("text"), required)):
                continue
        return {
            "required_text": list(required), "sequences": [row["sequence"]],
            "actual_text": [row["text"]], "marked_sequence": after,
            "focus_name": name, "focus_handles": sorted(handles),
            "expected_value": value,
            "generated_sequence": generated["sequence"] if generated else None,
            "text_evidence": "linked_generated_and_synth" if generated else "synth",
        }
    return None


def verify_resource_evidence(directory, report, rows):
    """Re-read original transcript and policy bytes; reject summary-only PASS."""
    language = report["ui_language"]
    labels = LABELS[language]
    observations = report["speech_assertions"]
    require([row["name"] for row in observations] == list(REQUIRED_SPEECH),
            "Every resource speech checkpoint must appear exactly once in order.")
    policy = report["resource_policy"]
    before = (directory / "resource-policy-before.json").read_bytes()
    after = (directory / "resource-policy-after.json").read_bytes()
    require(before == after and sha256(before).hexdigest() == policy["sha256_before"]
            and sha256(after).hexdigest() == policy["sha256_after"],
            "The read-only native journey changed its durable policy.")
    limits = json.loads(before)["limits"]
    require(limits["production_seconds"] == 3600
            and limits["thermal"] == {"gpu_uuid": GPU_UUID, "maximum_celsius": 78},
            "The original native policy fixture differs.")
    require(policy["saved_by_native_flow"] is False
            and policy["active_leases_before"] == policy["active_leases_after"] == 0
            and policy["actual_gpu"] == "NOT_RUN"
            and policy["native_values"] == VALUES,
            "Resource policy acceptance must retain the declared read-only scope.")
    previous = 0
    for observation, (expected, key) in zip(observations[1:], FIELD_SPEECH, strict=True):
        require(observation["name"] == expected
                and observation["focus_name"] == labels[key]
                and observation["expected_value"] == VALUES[key]
                and observation["marked_sequence"] >= previous,
                "A resource speech checkpoint has the wrong field, value or order.")
        handles = observation["focus_handles"]
        require(handles and len(handles) == len(set(handles))
                and all(type(handle) is int and handle > 0 for handle in handles),
                "Resource speech requires actual owned native control handles.")
        actual = field_speech(rows, after=observation["marked_sequence"],
            nvda_pid=report["nvda"]["pid"], product_pid=report["product_pid"],
            handles=set(handles), name=labels[key], value=VALUES[key])
        require(actual is not None and dict(actual, name=expected) == observation,
                "Original transcript cannot reproduce the resource speech receipt.")
        previous = max(actual["sequences"])
    require(any(row.get("modifiers") == policy["shift_modifier"]
                and row.get("key") == policy["tab_key"] for row in report["keyboard_events"]),
            "Reverse traversal requires actual Shift+Tab events.")
    return True


def resource_sequence(*, wx, frame, library, output, report, state, native, foreground,
                      event_reader, events_path, identity, wait, press, check, named,
                      modal, mark, speech, retire, gui):
    """Drive only the real resource modal from the actual localized menu."""
    from carr_library.operations import ResourceBroker
    from carr_library.operations.thermal import ThermalPolicy
    from ctypes import c_ssize_t, wintypes

    labels = LABELS[report["ui_language"]]
    native.GetFocus.restype = wintypes.HWND
    native.IsChild.argtypes = [wintypes.HWND, wintypes.HWND]
    native.IsChild.restype = wintypes.BOOL
    native.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    native.SendMessageW.restype = c_ssize_t
    yield from wait(lambda: not frame.working and frame.evidence is not None,
                    "initial resource frame ready")
    # One initial anchor only. Every later navigation/activation is a key event.
    frame.evidence.note.SetFocus()
    yield from wait(lambda: wx.Window.FindFocus() == frame.evidence.note
                    and foreground() == frame.GetHandle(), "initial owned resource keyboard anchor")
    broker = ResourceBroker.for_app(library.root)
    broker.configure(replace(broker.limits, production_seconds=3600,
        thermal=ThermalPolicy(GPU_UUID, 78)))
    before = broker.policy_path.read_bytes()
    (output / "resource-policy-before.json").write_bytes(before)
    check("resource fixture has no active reservation", broker.snapshot()["leases"] == [])

    route = []
    for menu_index in range(frame.menu_bar.GetMenuCount()):
        items = [item for item in frame.menu_bar.GetMenu(menu_index).GetMenuItems()
                 if not item.IsSeparator() and item.IsEnabled()]
        for item_index, item in enumerate(items):
            if item.GetItemLabelText() == labels["menu"]:
                route.append((menu_index, item_index))
    check("unique actual resource menu route", len(route) == 1)
    menu_index, item_index = route[0]
    press(wx.WXK_F10)
    yield from wait(lambda: True, "enter native menu bar")
    press(wx.WXK_HOME)
    for _ in range(menu_index):
        press(wx.WXK_RIGHT)
        yield from wait(lambda: True, "navigate native resource menu")
    press(wx.WXK_DOWN)
    yield from wait(lambda: True, "open native resource menu")
    press(wx.WXK_HOME)
    for _ in range(item_index):
        press(wx.WXK_DOWN)
        yield from wait(lambda: True, "navigate native resource command")
    mark("resource-dialog")
    press(wx.WXK_RETURN)
    yield from wait(lambda: modal(labels["dialog"]), "keyboard opens production resource modal")
    dialog = modal(labels["dialog"])
    state["director_modal_stack"] = [dialog]
    check("resource modal belongs to actual frame", dialog.IsModal() and dialog.GetParent() == frame)
    yield from speech("resource-dialog", [labels["dialog"]], "resource dialog")
    yield from wait(lambda: not dialog.controller.busy and not frame.working
                    and dialog.buttons["save"].IsEnabled(), "loaded existing resource policy")
    check("resource notebook starts on saved operations", dialog.pages.GetSelection() == 0)
    press(wx.WXK_TAB, wx.MOD_CONTROL)
    yield from wait(lambda: dialog.pages.GetSelection() == 1, "Ctrl+Tab reaches resource allowances")
    check("localized resource page", dialog.pages.GetPageText(1) == labels["page"])
    controls = {key: named(dialog, labels[key]) for key in VALUES}
    check("whole-production native spin range", isinstance(controls["deadline"], wx.SpinCtrl)
          and (controls["deadline"].GetMin(), controls["deadline"].GetMax()) == (0, 86400))
    check("thermal native spin range", isinstance(controls["thermal"], wx.SpinCtrl)
          and (controls["thermal"].GetMin(), controls["thermal"].GetMax()) == (0, 120))
    check("exact policy values loaded into native controls",
          {key: str(control.GetValue()) for key, control in controls.items()} == VALUES)

    def focused(control):
        focus = wx.Window.FindFocus()
        while focus is not None:
            if focus == control:
                return True
            focus = focus.GetParent()
        return False

    for label, key in FIELD_SPEECH:
        control = controls[key]
        after = max(row["sequence"] for row in event_reader(events_path))
        backwards = label.endswith("backward")
        for _ in range(32):
            if focused(control):
                break
            previous = native.GetFocus()
            press(wx.WXK_TAB, wx.MOD_SHIFT if backwards else wx.MOD_NONE)
            yield from wait(lambda: native.GetFocus() != previous,
                            "native Shift+Tab" if backwards else "native Tab", 3)
        check("keyboard reaches " + label, focused(control))
        owned_handles = native_field_handles(control, native, spin=isinstance(control, wx.SpinCtrl))
        check("focused resource window belongs to exact field", bool(owned_handles))
        observed = []

        def heard():
            value = field_speech(event_reader(events_path), after=after,
                nvda_pid=identity["pid"], product_pid=os.getpid(), handles=owned_handles,
                name=labels[key], value=VALUES[key])
            if value is not None:
                observed.append(value)
                return True
            return False

        yield from wait(heard, "actual NVDA named field and value: " + label)
        report["speech_assertions"].append(dict(observed[-1], name=label))
        check("native value unchanged after " + label, str(control.GetValue()) == VALUES[key])
    press(wx.WXK_ESCAPE)
    yield from wait(lambda: modal(labels["dialog"]) is None
                    and foreground() == frame.GetHandle(), "ordinary resource close restores frame")
    state["director_modal_stack"] = []
    after = broker.policy_path.read_bytes()
    (output / "resource-policy-after.json").write_bytes(after)
    check("read-only navigation preserves exact policy bytes", after == before)
    check("no resource or hardware operation started", broker.snapshot()["leases"] == [])
    report["resource_policy"] = {
        "sha256_before": sha256(before).hexdigest(), "sha256_after": sha256(after).hexdigest(),
        "native_values": dict(VALUES), "saved_by_native_flow": False,
        "active_leases_before": 0, "active_leases_after": 0,
        "tab_key": wx.WXK_TAB, "shift_modifier": wx.MOD_SHIFT,
        "actual_gpu": "NOT_RUN", "fixture": "existing broker policy before native entry",
    }
    report["resource_flow_sha256"] = sha256(Path(__file__).read_bytes()).hexdigest()
    report["keyboard_events"] = state["resource_keyboard_events"]
    check("original resource transcript and policy evidence",
          verify_resource_evidence(output, report, event_reader(events_path)))
    yield from retire()
    report.update(status="PASS", model_inference="NOT_RUN", production_synthesis="NOT_RUN",
                  resource_policy_only=True)
    gui.ExitMainLoop()
