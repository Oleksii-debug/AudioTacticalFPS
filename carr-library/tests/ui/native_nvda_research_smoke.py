"""Actual NVDA speech and native keyboard acceptance on disposable research data.

Run with Windows and the pinned portable NVDA created by the accompanying CI:
  python -I -B tests/ui/native_nvda_research_smoke.py --nvda-root DIR --output DIR

The default imports the installed application. --source is an explicit checkout
debugging mode, recorded separately. This starts its own temporary NVDA profile
and refuses to run while any NVDA instance is already active. The observer sees
the screen reader's own focus and pre-synthesizer speech events; no application
label is substituted for speech. No real user material or external API is used.
Automated speech output is distinct from human listening and physical devices.
The explicit text mode observes NVDA-generated text with its bundled No speech
output driver. It does not qualify audio synthesis or replace the eSpeak mode.
The opt-in owned contract requires signed CI prerequisites, genuine eSpeak and
actual loopback PCM. Source mode requires exact source origins and no installed
application. Explicit installed mode uses the admitted checkout only as a byte
reference and verifies actual installed origins without adding source paths.
"""
from argparse import ArgumentParser
from contextlib import ExitStack
from dataclasses import replace
import ctypes
import faulthandler
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import sysconfig
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import traceback


NVDA_VERSION = "2026.3.2"
QUOTE = "Railway libraries support academic research."
RAW_SOURCE = QUOTE + " Український оригінал залишається незмінним."
DRAFT = "Unsaved NVDA research note remains separate."
# Catalog source pages use edition identity order, not creation order. Keep the
# wanted source after every "nvda-archive-..." fixture so continuation is always
# exercised, instead of randomly assuming it falls in the first 500 segments.
SOURCE_EDITION = "nvda-source-edition"
FAVORITE_NAME = "NVDA synthetic motif"
FAVORITE_RIGHTS = "Synthetic original fixture; acceptance only."
FAVORITE_SOURCE = "Owned native test creates this PCM fixture."
FAVORITE_CONTROLS = dict(start=0, trim_start=.125, duration=.25,
                         gain_db=-12, pan=.25, fade_in=.03125, fade_out=.03125,
                         track="music", title="Synthetic motif")
FAVORITE_SPEECH = ("favorite save action", "favorite rights field", "favorite source field",
                   "favorite use action", "favorite rights review", "favorite explicit use",
                   "favorite remove action", "favorite remove choice")

SPAN_VOICE_SOURCE = "Before 🌿 selected after.\r\nUnchanged source stays exact.\r\n"
SPAN_VOICE_TEXT = "selected"
SPAN_VOICE_SPEECH = ("selected-span editable source", "selected-span assignment action",
                     "selected-span concrete local voice", "selected-span explicit language choice",
                     "selected-span manage action",
                     "selected-span reopened assignment", "selected-span removal survives reopen")
SPAN_VOICE_CHOICE_SPEECH = ("selected-span concrete local voice", "selected-span explicit language choice",
                           "selected-span reopened assignment")


def director_span_choice_speech(events, boundary, expected, *, control_handle, product_pid, nvda_pid):
    """Bind an exact native choice to its synth call, allowing only whitespace.

    NVDA inserts whitespace into alphanumeric voice identifiers. The original
    native/generated label remains byte-exact; no punctuation, case, character
    or ordering change is admitted in the linked synthesizer observation.
    """
    assert type(boundary) is int and 0 <= boundary <= len(events)
    assert type(expected) is str and expected and not expected.isspace()
    assert all(type(value) is int and value > 0 for value in (control_handle, product_pid, nvda_pid))
    previous = events[boundary - 1] if boundary else {"sequence": 0, "perf_counter_ns": 0}
    floor = dict(event_index=boundary, sequence=previous["sequence"],
                 perf_counter_ns=previous["perf_counter_ns"])
    assert all(type(value) is int and value >= 0 for value in floor.values())
    fresh = events[boundary:]
    sequences = [row.get("sequence") for row in fresh]
    if any(type(value) is not int for value in sequences) or len(set(sequences)) != len(sequences):
        return None

    def owned(row, kind):
        focus = row.get("focus", {})
        return (row.get("kind") == kind and row.get("pid") == nvda_pid
                and row.get("synth") == "espeak" and focus.get("process_id") == product_pid
                and focus.get("window_handle") == control_handle and focus.get("name") == expected
                and focus.get("role") == "LISTITEM"
                and {"FOCUSED", "SELECTED"}.issubset(focus.get("states", ()))
                and type(row.get("sequence")) is int and row["sequence"] > floor["sequence"]
                and type(row.get("perf_counter_ns")) is int and row["perf_counter_ns"] > floor["perf_counter_ns"]
                and type(row.get("text")) is str and bool(row["text"].strip()))

    generated = {row["sequence"]: (position, row) for position, row in enumerate(fresh)
                 if owned(row, "generated_speech") and row["text"] == expected
                 and row.get("commands") == ["FocusLossCancellableSpeechCommand"]}
    for position, row in enumerate(fresh):
        if not owned(row, "synth_speech"):
            continue
        link, indices, commands = row.get("speech_link"), row.get("speech_indices"), row.get("commands")
        if (type(link) is not dict or set(link) != {"schema", "generated_sequence", "utterance_index"}
                or link["schema"] != "nvda-generated-synth-link/1"
                or type(link["generated_sequence"]) is not int
                or type(link["utterance_index"]) is not int or not 1 <= link["utterance_index"] <= 9999
                or type(indices) is not list or not indices
                or any(type(index) is not int or not 1 <= index <= 9999 for index in indices)
                or len(set(indices)) != len(indices) or link["utterance_index"] not in indices
                or type(commands) is not list or commands.count("IndexCommand") != len(indices)):
            continue
        source = generated.get(link["generated_sequence"])
        if source is None:
            continue
        source_position, raw = source
        if (source_position >= position or raw["sequence"] >= row["sequence"]
                or raw["perf_counter_ns"] >= row["perf_counter_ns"] or raw["focus"] != row["focus"]
                or "".join(row["text"].split()) != "".join(expected.split())):
            continue
        return dict(schema="native-span-choice-speech/1", boundary=floor,
                    control_handle=control_handle, expected_native_label=expected,
                    generated_sequence=raw["sequence"], synth_sequence=row["sequence"],
                    utterance_index=link["utterance_index"])
    return None


def verify_director_span_choice_speech(events, assertion, expected, *, product_pid, nvda_pid):
    """Recompute the native/generated/synth binding from the retained transcript."""
    assert assertion["name"] in SPAN_VOICE_CHOICE_SPEECH
    assert assertion["required_text"] == [expected]
    receipt = assertion["native_choice_speech"]
    actual = director_span_choice_speech(events, receipt["boundary"]["event_index"], expected,
        control_handle=receipt["control_handle"], product_pid=product_pid, nvda_pid=nvda_pid)
    assert actual is not None and receipt == actual
    assert assertion["sequences"] == [actual["synth_sequence"]]
    row, = [row for row in events if row["sequence"] == actual["synth_sequence"]]
    assert assertion["actual_text"] == [row["text"]]
    return True


def director_span_voice_fixture(library):
    """Prepare a saved literal source without applying any voice annotation."""
    from carr_library.ui.audio_studio import StudioController
    studio = StudioController(private_root=library.root)
    studio.new(SPAN_VOICE_SOURCE, title="NVDA selected-span source", input_kind="narration")
    studio.save_in_library()
    assert studio.span_voices is None and not studio.dirty and not studio.draft.edits
    return studio


def verify_director_span_voices(directory, evidence):
    """Verify native saved postimages independently of favorable report flags."""
    from carr_library.audio.span_voices import SpanVoices
    from carr_library.audio.studio_document import document_output_settings
    from carr_library.reader.narration_text import NarrationDraft
    stages = ("baseline", "cancelled", "language-cancelled", "assigned", "reopened", "removed", "removed-reopened")
    expected = {"span-" + stage + ".json" for stage in stages}
    assert evidence["status"] == "PASS" and evidence["fixture"] == "owned literal source; no synthesis"
    assert evidence["routes"] == ["select", "cancel", "assign", "save", "reopen", "remove", "reopen"]
    assert evidence["language_routes"] == ["cancel", "choose_fixed", "save", "reopen", "remove"]
    assert evidence["source_preserved"] is True and evidence["reopened_by_keyboard"] is True
    assert evidence["production_synthesis"] == "NOT_RUN"
    assert set(evidence["artifacts"]) == expected
    voice = evidence["selected_voice"]
    assert type(voice) is str and voice.startswith("sapi5:") and voice != "sapi5:default"
    choice = evidence["voice_choice"]
    assert choice.endswith(" — " + voice)
    choices = evidence["voice_choices"]
    assert type(choices) is list and 0 < len(choices) <= 512 and choices.count(choice) == 1
    language = evidence["selected_language"]
    declared = list(dict.fromkeys(value.strip() for value in choice.rsplit(" — ", 2)[1].split(",") if value.strip()))
    assert type(language) is str and language in declared
    language_choices = evidence["language_choices"]
    assert type(language_choices) is list and language_choices[1:] == declared
    assert language_choices.count(language) == 1
    start = SPAN_VOICE_SOURCE.index(SPAN_VOICE_TEXT)
    end = start + len(SPAN_VOICE_TEXT)
    selection = evidence["selection"]
    assert selection["source_start"] == start and selection["source_end"] == end
    assert selection["text"] == SPAN_VOICE_TEXT
    assert (type(selection["native_start"]) is int and type(selection["native_end"]) is int
            and 0 <= selection["native_start"] < selection["native_end"])
    assert evidence["reopened_assignment"] == f"{start}–{end}: {SPAN_VOICE_TEXT} — {voice} — {language}"
    artifacts, projects = {}, {}
    for stage in stages:
        leaf = "span-" + stage + ".json"
        data = (Path(directory) / leaf).read_bytes()
        assert 0 < len(data) <= 1024 * 1024
        assert sha256(data).hexdigest() == evidence["artifacts"][leaf]
        project = json.loads(data)
        document_output_settings(project, invalid_message="Invalid native span voice artifact")
        assert project["project_id"] == evidence["project_id"]
        assert project["input_kind"] == "narration" and project["voice"] == "sapi5:default"
        draft = NarrationDraft.from_dict(project["draft"])
        assert draft.source_text == draft.text == SPAN_VOICE_SOURCE and not draft.edits
        assert draft.source_sha256 == evidence["source_sha256"]
        artifacts[stage], projects[stage] = data, project
    assert (artifacts["baseline"] == artifacts["cancelled"] == artifacts["language-cancelled"]
            == artifacts["removed"] == artifacts["removed-reopened"])
    assert artifacts["assigned"] == artifacts["reopened"]
    baseline, assigned = projects["baseline"], projects["assigned"]
    assert baseline["version"] == 2 and "span_voices" not in baseline
    draft = NarrationDraft.from_dict(baseline["draft"])
    record = SpanVoices.from_dict(assigned["span_voices"], draft)
    selected, = record.selections
    assert assigned["span_voices"]["version"] == 2 and selected.language == language
    assert (selected.start, selected.end, selected.source_start, selected.source_end,
            selected.voice) == (start, end, start, end, voice)
    assert assigned == dict(baseline, version=5, output_settings={}, asset_favorites=[],
                            span_voices=record.to_dict())
    return True


def director_favorite_fixture(library, root):
    """Prepare one owned PCM project, with no favorite or UI action pre-applied."""
    import struct
    import wave
    from carr_library.ui.audio_studio import StudioController
    source = root / "favorite-original.wav"
    with wave.open(str(source), "wb") as stream:
        stream.setparams((1, 2, 8000, 8000, "NONE", "not compressed"))
        stream.writeframes(struct.pack("<h", 1000) * 8000)
    digest = sha256(source.read_bytes()).hexdigest()
    recipe = root / "favorite-recipe.json"
    recipe.write_bytes((json.dumps(dict(schema_version=1, engine="procedural", sha256=digest,
        rights=FAVORITE_RIGHTS, description="Synthetic owned fixture; no engine was invoked"),
        indent=2) + "\r\n").encode("utf-8"))
    studio = StudioController(private_root=library.root)
    studio.new("# Favorite fixture\n[duration 1]\n", title="NVDA saved audio fixture", input_kind="script")
    studio.save_in_library()
    editor = studio.clip_editor(studio.clip_snapshot())
    result = studio.prepare_clip_edit(editor, dict(action="add", scene_id="scene-000001",
        source=source, values=FAVORITE_CONTROLS))
    studio.accept_clip_edit(result)
    studio.save()
    assert not studio.asset_favorites and len(studio.plan().scenes[0].clips) == 1
    return studio, source, recipe


def verify_director_favorites(directory, evidence):
    """Independently verify retained native artifacts; report flags alone cannot pass."""
    from dataclasses import asdict
    from carr_library.audio.production import parse_script
    from carr_library.audio.studio_document import document_output_settings
    from carr_library.reader.narration_text import NarrationDraft
    expected = {"favorite-original.wav", "favorite-retained.wav", "favorite-recipe.json",
                "favorite-baseline.json", "favorite-saved.json", "favorite-reused.json", "favorite-removed.json"}
    assert evidence["status"] == "PASS" and evidence["fixture"] == "owned synthetic PCM; no generation"
    assert evidence["routes"] == ["save", "reuse", "remove", "reopen"]
    assert evidence["source_preserved"] is True and evidence["reopened_by_keyboard"] is True
    assert set(evidence["artifacts"]) == expected
    artifacts = {}
    for leaf in expected:
        data = (Path(directory) / leaf).read_bytes()
        assert len(data) <= 1024 * 1024 and sha256(data).hexdigest() == evidence["artifacts"][leaf]
        artifacts[leaf] = data
    assert artifacts["favorite-original.wav"] == artifacts["favorite-retained.wav"]
    digest = sha256(artifacts["favorite-original.wav"]).hexdigest()
    recipe = artifacts["favorite-recipe.json"].decode("utf-8")
    assert json.loads(recipe)["sha256"] == digest and json.loads(recipe)["rights"] == FAVORITE_RIGHTS
    projects, scripts, clips = {}, {}, {}
    for stage in ("baseline", "saved", "reused", "removed"):
        project = json.loads(artifacts["favorite-" + stage + ".json"])
        document_output_settings(project, invalid_message="Invalid native favorite artifact")
        assert project["project_id"] == evidence["project_id"] and project["input_kind"] == "script"
        draft = NarrationDraft.from_dict(project["draft"])
        assert draft.source_text == "# Favorite fixture\n[duration 1]\n"
        projects[stage], scripts[stage] = project, draft.text
        plan = parse_script(draft.text)
        assert len(plan.scenes) == 1
        clips[stage] = [asdict(clip) for clip in plan.scenes[0].clips]
    assert projects["baseline"]["version"] == projects["removed"]["version"] == 2
    assert projects["saved"]["version"] == projects["reused"]["version"] == 4
    assert scripts["baseline"] == scripts["saved"] and scripts["reused"] == scripts["removed"]
    assert len(clips["baseline"]) == len(clips["saved"]) == 1
    assert len(clips["reused"]) == len(clips["removed"]) == 2
    original, = clips["baseline"]
    assert {key: original[key] for key in FAVORITE_CONTROLS} == FAVORITE_CONTROLS
    assert clips["saved"][0] == clips["reused"][0] == clips["removed"][0] == original
    favorite, = projects["saved"]["asset_favorites"]
    assert favorite["name"] == FAVORITE_NAME and favorite["rights"] == FAVORITE_RIGHTS
    assert favorite["provenance"] == FAVORITE_SOURCE and favorite["recipe"] == recipe
    assert favorite["sha256"] == digest
    assert favorite["clip"] == {**original, "start": 0, "title": FAVORITE_NAME}
    assert projects["reused"]["asset_favorites"] == [favorite]
    reused = clips["reused"][1]
    assert reused["id"] != original["id"]
    assert reused == {**favorite["clip"], "id": reused["id"], "start": .5}
    assert clips["removed"] == clips["reused"] and not projects["removed"].get("asset_favorites")
    return True


def director_modal_to_close(modals, stack, foreground_handle):
    """Select one modal only; the innermost known dialog precedes its owner."""
    for window in modals:
        if window.GetHandle() == foreground_handle and window not in stack:
            return window
    for window in reversed(stack):
        if window in modals:
            return window
    for window in modals:
        if window.GetHandle() == foreground_handle:
            return window
    return modals[-1] if modals else None


def director_plan_speech(rows, handle, label):
    """Require the actual focused native edit name, not words in its value."""
    def normalized(value):
        return " ".join(value.split()).casefold() if isinstance(value, str) else ""

    expected = normalized(label)
    prefix = normalized(label.split(";")[0])
    return [row for row in rows
            if row.get("focus", {}).get("window_handle") == handle
            and normalized(row.get("focus", {}).get("name")) == expected
            and "READONLY" in row.get("focus", {}).get("states", ())
            and normalized(row.get("text")).startswith(prefix)]


def director_native_prompt_owned(handle, owner, pid, title, *, expected_owner, expected_pid, expected_title):
    """Only direct input to the expected native child of the owned Studio."""
    return (type(handle) is int and handle > 0 and handle != expected_owner
            and owner == expected_owner and pid == expected_pid and title == expected_title)


def director_choice_button(children, choice, language, toolkit_ids):
    """Match exact localized semantics; wx native buttons may have control ID 0."""
    labels = {"en": {"save": "Save changes", "discard": "Discard changes", "cancel": "Cancel"},
              "uk": {"save": "Зберегти зміни", "discard": "Відхилити зміни", "cancel": "Скасувати"}}
    expected = labels[language][choice]
    native_ids = {"cancel": 2, "save": 6, "discard": 7}
    matches = [(handle, caption) for handle, cid, caption in children
               if type(handle) is int and handle > 0
               and caption.replace("&", "").strip() == expected
               and cid in {0, native_ids[choice], toolkit_ids[choice]}]
    return matches[0] if len(matches) == 1 else None


def director_unwind_step(previous, handle, limit=40):
    """Never re-enter EndModal on a child whose modal loop has not returned."""
    previous_handle, polls = previous
    if previous_handle != handle:
        return (handle, 0), "close"
    if polls >= limit:
        return previous, "stop"
    return (handle, polls + 1), "wait"


def director_voice_discovery_snapshot(windows, *, waiting_control=None):
    """Read bounded failure evidence without values, locals or thread control."""
    import threading

    result = {"threads": [], "controls": [],
              "limits": {"threads": 16, "frames_per_thread": 24, "controls": 96}}
    frames = sys._current_frames()
    threads = sorted(threading.enumerate(),
                     key=lambda thread: (not thread.name.startswith("audio-studio"),
                                         thread is not threading.main_thread(), thread.name))
    try:
        for thread in threads[:16]:
            stack, frame = [], frames.get(thread.ident)
            while frame is not None and len(stack) < 24:
                stack.append({"file": "/".join(Path(frame.f_code.co_filename).parts[-3:]),
                              "function": frame.f_code.co_name, "line": frame.f_lineno})
                frame = frame.f_back
            result["threads"].append({"name": thread.name[:80], "ident": thread.ident,
                                      "stack": stack, "stack_truncated": frame is not None})
    finally:
        frame = None
        frames.clear()
    result["threads_truncated"] = len(threads) > 16

    # Start with the waiting control and innermost known modal. Read state only;
    # user text, status contents and selection values are deliberately absent.
    pending = ([waiting_control] if waiting_control is not None else []) + list(reversed(windows[-4:]))
    seen = set()
    while pending and len(result["controls"]) < 96:
        window = pending.pop(0)
        if id(window) in seen:
            continue
        seen.add(id(window))
        row = {"type": type(window).__name__}
        try:
            parent = window.GetParent()
            row.update(handle=window.GetHandle(), name=window.GetName()[:160],
                       parent_handle=parent.GetHandle() if parent is not None else None,
                       shown=window.IsShown(), enabled=window.IsEnabled(),
                       this_enabled=window.IsThisEnabled())
            children = window.GetChildren()
            available = 95 - len(result["controls"]) - len(pending)
            if len(children) > max(0, available):
                result["controls_truncated"] = True
            pending.extend(children[:max(0, available)])
        except Exception as exc:
            # A destroyed native control is still useful evidence. Do not copy
            # its exception message, which might contain application contents.
            row["unavailable"] = type(exc).__name__
        result["controls"].append(row)
    result["controls_truncated"] = result.get("controls_truncated", False) or bool(pending)
    return result


def fresh_copy_status(before, current, language, library):
    """Require this action's exact localized publication status for its library."""
    if language == "en":
        success = f"Quote copied from {library}."
        suffix = " Keep the application open while pasting."
    elif language == "uk":
        success = f"Цитату скопійовано з бібліотеки {library}."
        suffix = " Не закривайте застосунок, доки не вставите текст."
    else:
        raise ValueError("Unsupported copy acceptance language.")
    accepted = (success, success + suffix)
    return type(before) is str and type(current) is str and before not in accepted and current in accepted


def focus_initial_library(wx, libraries, mark, press, wait, speech):
    """Wait for native focus speech before sending any redundant navigation."""
    mark("libraries")
    press(wx.WXK_TAB, wx.MOD_SHIFT)
    yield from wait(lambda: wx.Window.FindFocus() == libraries, "Shift+Tab to libraries")
    # A native report list already focuses its initial row on entry. Home in
    # that state is redundant and may interrupt the pending eSpeak utterance
    # without causing another focus announcement. Retain Home when needed for
    # a different row or the legacy control.
    focused_item = getattr(libraries, "GetFocusedItem", None)
    if focused_item is None or focused_item() != 0:
        press(wx.WXK_HOME)
    yield from speech("libraries", ["NVDA synthetic library"], "selected source library")


def focus_source_continuation(wx, button, press, wait, remaining):
    """Reach the visible continuation with native keys inside the search budget."""
    if not button.IsEnabled() or not button.IsShownOnScreen():
        raise AssertionError("An empty source page requires an accessible continuation.")
    for _ in range(24):
        remaining()
        if wx.Window.FindFocus() == button:
            return
        press(wx.WXK_TAB, wx.MOD_SHIFT)
        yield from wait(lambda: True, "native Shift+Tab to source-page continuation",
                        min(2, remaining()))
    remaining()
    if wx.Window.FindFocus() == button:
        return
    raise AssertionError("Native keyboard navigation did not reach the source-page continuation.")


def search_source_pages(wx, frame, results, next_page, status, press, wait, report,
                        *, restored=False, mark=None, before_continuation=None,
                        timeout=20, clock=monotonic):
    """Use native continuation when the source lies beyond the first window.

    The restored fixture has 520 editions, while each literal
    request inspects at most 500 segments. An empty intermediate page is valid.
    All native requests and final result focus share the original time limit.
    A fresh progress token distinguishes a fast completed request from an input
    event that has not yet reached the application's actual handler.
    """
    deadline = clock() + timeout
    label = "source search and result focus"
    pages = report["source_search_pages"] = []
    receipt = report["native_source_search"] = {}

    def token():
        event = frame.operation_progress.event
        return event.token if event is not None else None

    def remaining():
        seconds = deadline - clock()
        if seconds <= 0:
            raise TimeoutError(label)
        return seconds

    def completed(previous):
        focus = wx.Window.FindFocus()
        report["source_search_observation"] = {
            "previous_operation": previous, "operation": token(),
            "working": bool(frame.working), "results": results.GetCount(),
            "next_enabled": bool(next_page.IsEnabled()),
            "focus_name": focus.GetName() if focus is not None else None,
            "status": status.GetValue(),
        }
        return (clock() < deadline and token() is not None
                and token() != previous and not frame.working)

    previous = token()
    press(wx.WXK_RETURN)
    while True:
        page_label = ("empty source page exposes native continuation"
                      if restored and not pages else label)
        yield from wait(lambda: completed(previous), page_label, remaining())
        remaining()
        count = results.GetCount()
        if restored and not pages and (count != 0 or not next_page.IsEnabled()):
            raise AssertionError("Restored source must follow an empty first page with continuation.")
        pages.append(dict(report["source_search_observation"]))
        if count:
            if count != 1:
                raise AssertionError("Expected exactly one immutable source search result.")
            yield from wait(lambda: completed(previous) and results.GetCount() == 1
                            and wx.Window.FindFocus() == results, label, remaining())
            remaining()
            receipt["result_count"] = results.GetCount()
            receipt["result_focus"] = wx.Window.FindFocus() == results
            receipt["shared_deadline_seconds"] = timeout
            return
        if not next_page.IsEnabled():
            raise AssertionError("Source search exhausted every page without its exact result.")
        if len(pages) == 1:
            receipt["empty_first_page"] = True
            receipt["first_page_results"] = count
        remaining()
        if before_continuation is not None:
            yield from before_continuation(remaining)
        remaining()
        previous = token()
        if mark is not None:
            mark("results")
        remaining()
        # Both supported UI locales expose the native &P mnemonic on this
        # named, enabled button. No result, focus, or handler is synthesized.
        press(ord("P"), wx.MOD_ALT)
        receipt["native_next_page_key"] = "Alt+P"


def read_events(path):
    if not path.is_file():
        return []
    raw = path.read_bytes()
    # A writer may have flushed a prefix while the last record is still being
    # written. Completed malformed records fail; an incomplete tail is retried.
    return [json.loads(line) for line in raw.split(b"\n")[:-1] if line]


def start_nvda(root, profile, log, requested_synth, *, event_reader=read_events,
                output_device=None, ui_language="en"):
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process
    voice, _language = owned_source_support().espeak_voice(ui_language)
    executable = root / "nvda.exe"
    if not executable.is_file():
        raise FileNotFoundError("Portable NVDA executable is absent.")
    running = subprocess.run([str(executable), "--check-running"], timeout=15,
                             check=False, capture_output=True)
    if running.returncode == 0:
        raise RuntimeError("Another NVDA instance is active; it will not be stopped or reconfigured.")
    if running.returncode != 1:
        raise RuntimeError(f"NVDA running-state check failed: {running.returncode}.")
    profile.mkdir()
    plugin_dir = profile / "scratchpad" / "globalPlugins"
    plugin_dir.mkdir(parents=True)
    shutil.copyfile(Path(__file__).with_name("nvda_capture_plugin.py"),
                    plugin_dir / "resonanceAcceptance.py")
    if requested_synth == 'espeak':
        shutil.copyfile(Path(__file__).resolve().parents[2] / 'scripts/nvda_pcm_observer.py',
                       profile / 'scratchpad/nvda_pcm_observer.py')
    (profile / "nvda.ini").write_text(
        "[general]\n"
        "language = en\n"
        "showWelcomeDialogAtStartup = False\n"
        "saveConfigurationOnExit = False\n"
        "askToExit = False\n"
        "[update]\n"
        "askedAllowUsageStats = True\n"
        "allowUsageStats = False\n"
        "autoCheck = False\n"
        "startupNotification = False\n"
        "[development]\n"
        "enableScratchpadDir = True\n"
        "[speech]\n"
        f"synth = {requested_synth}\n"
        "[[espeak]]\n"
        f"voice = {voice}\n"
        "rate = 100\n"
        "volume = 100\n"
        "[keyboard]\n"
        "keyboardLayout = desktop\n"
        "NVDAModifierKeys = 6\n"
        "speakTypedCharacters = False\n"
        "speakTypedWords = False\n" + (owned_source_support().render_capture_support()
            .profile_audio_section(output_device) if output_device is not None else ""),
        encoding="utf-8")
    process = start_owned_process([str(executable), "--minimal", "--ease-of-access", "--no-sr-flag",
                                "--config-path=" + str(profile),
                                "--log-file=" + str(log), "--log-level=12"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    events_path = profile / "resonance-speech.jsonl"
    deadline = monotonic() + 40
    try:
        while monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(f"Owned NVDA exited during startup: {process.returncode}.")
            ready = [row for row in event_reader(events_path) if row["kind"] == "ready"]
            if ready:
                if (len(ready) != 1 or ready[0]["nvda_version"] != NVDA_VERSION
                        or ready[0]["pid"] != process.pid
                        or Path(ready[0]["executable_path"]).resolve() != executable.resolve()
                        or Path(ready[0]["config_path"]).resolve() != profile.resolve()
                        or Path(ready[0]["observer_path"]).resolve() !=
                        (plugin_dir / "resonanceAcceptance.py").resolve()):
                    raise RuntimeError("Unexpected or duplicated owned NVDA identity: " + repr(ready))
                if ready[0]["synth"] != requested_synth:
                    raise RuntimeError("Requested bundled NVDA driver was not selected: " + repr(ready))
                if requested_synth == "espeak":
                    owned_source_support().validate_voice(ready[0], ui_language)
                if output_device is not None and ready[0].get("configured_output_device") != output_device:
                    raise RuntimeError("The actual NVDA configuration did not retain the literal endpoint ID.")
                return process, events_path, ready[0]
            sleep(0.1)
        raise TimeoutError("NVDA did not start its speech observer within 40 seconds.")
    except BaseException as error:
        # A launcher may already have exited while its owned descendants live.
        try:
            stop_owned_process(process)
        except BaseException as cleanup:
            error.add_note('NVDA startup cleanup also failed: ' + str(cleanup))
        raise



def owned_source_options(args):
    """An incomplete owned request cannot silently become legacy acceptance."""
    mode = getattr(args, "mode", None)
    if mode not in (None, "source", "installed"):
        raise ValueError("Unknown owned application import mode.")
    owned = args.owned_source_receipt is not None
    if not owned:
        if args.source_commit is not None or mode is not None:
            raise ValueError("An exact source commit requires the owned runtime receipt.")
        return False
    if args.source is None or args.source_commit is None:
        raise ValueError("Owned source acceptance requires its checkout and exact commit.")
    if type(args.source_commit) is not str or re.fullmatch(r"[0-9a-f]{40}", args.source_commit) is None:
        raise ValueError("Owned acceptance requires an exact product source commit.")
    if args.speech_output != "espeak":
        raise ValueError("Owned source acceptance requires genuine eSpeak output.")
    return True


def bind_owned_imports(support, mode):
    """Keep source injection exclusive to source mode; attest installed roots."""
    support.require(mode in ("source", "installed"), "Unknown owned application import mode.")
    support.application_identity(mode, require_uninstalled=mode == "source")
    checkout = support.CHECKOUT.resolve(strict=True)
    sources = {"bootstrap": checkout / "bootstrap", "carr_library": checkout / "src/carr_library"}
    if mode == "source":
        sys.path[:0] = [str(checkout / "src"), str(checkout)]
        expected = sources
    else:
        installed = Path(sysconfig.get_paths()["purelib"]).resolve(strict=True)
        support.require(installed.is_relative_to(Path(sys.prefix).resolve(strict=True))
                        and not installed.is_relative_to(checkout),
                        "Owned installed imports must come from the selected interpreter environment.")
        expected = {name: installed / name for name in sources}
    # Inspect both regular package specifications before executing either root.
    for name, directory in expected.items():
        spec = importlib.util.find_spec(name)
        support.require(spec is not None and type(spec.origin) is str
                        and Path(spec.origin).resolve(strict=True) == directory / "__init__.py"
                        and spec.submodule_search_locations is not None
                        and [Path(path).resolve(strict=True) for path in spec.submodule_search_locations]
                            == [directory],
                        "Owned application package origin differs: " + name)
        support.require(sha256(Path(spec.origin).read_bytes()).digest()
                        == sha256((sources[name] / "__init__.py").read_bytes()).digest(),
                        "Owned application package bytes differ: " + name)
    for name in expected:
        importlib.import_module(name)
    return support.module_origins(mode, required_modules=("bootstrap", "carr_library"))


def owned_source_support():
    script = Path(__file__).resolve().parents[2] / "scripts/windows_nvda_reader_smoke.py"
    spec = importlib.util.spec_from_file_location("research_owned_nvda_contract", script)
    support = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(support)
    return support


# Both native probes use the same guarded key-edge implementation.
NativeReadAll = owned_source_support().NativeReadAll


def import_synthetic_scan(library, workspace, root, output):
    """Actual PDF OCR; independent synthetic oracle, not human acceptance."""
    from PIL import Image, ImageDraw, ImageFont
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen.canvas import Canvas
    from carr_library.extract.ocr_runtime import verify_ocr_bundle
    from carr_library.extract.page_ocr import Config
    from carr_library.ingest.worker import load_request

    runtime = verify_ocr_bundle(Path(os.environ["CARR_OCR_DIR"]))
    runtime.require_languages("eng+ukr")
    runtime.assert_unchanged()
    font_path = Path(os.environ["WINDIR"]) / "Fonts/arial.ttf"
    font = ImageFont.truetype(str(font_path), 56)
    width = int(font.getlength(RAW_SOURCE)) + 200
    height = 250
    image = Image.new("RGB", (width, height), "white")
    ImageDraw.Draw(image).text((100, 65), RAW_SOURCE, font=font, fill="black")
    source = root / "Український synthetic scanned document.pdf"
    pdf = Canvas(str(source), pagesize=(width * 72 / 200, height * 72 / 200))
    pdf.drawImage(ImageReader(image), 0, 0, width * 72 / 200, height * 72 / 200)
    pdf.save()
    original = source.read_bytes()
    asset = sha256(original).hexdigest()
    (output / "synthetic-ocr-input.pdf").write_bytes(original)
    config = Config(languages="eng+ukr", dpi=200, timeout=90)
    candidate = library.import_file(
        workspace, source, title="NVDA source title",
        authors=("NVDA synthetic author",), language="en", config=config,
        edition_id=SOURCE_EDITION)
    request_id = candidate["request_id"]
    assert candidate["state"] == "quarantined" and not candidate["verified"], candidate
    assert library.browse(workspace) == () and library.search(workspace, "Railway") == ()
    pending = library.pending_review(workspace, request_id)
    (output / "synthetic-ocr-candidate.json").write_text(
        json.dumps(pending, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    assert pending["method"] == "ocr_candidate" and pending["physical"] == 1
    assert pending["asset_sha256"] == asset
    raw = pending["raw_text"]
    assert raw.rstrip("\r\n") == RAW_SOURCE, repr(raw)
    assert sha256(raw.encode("utf-8")).hexdigest() == pending["raw_sha256"]
    library.confirm_import_review(
        workspace, request_id, "Automated independent synthetic ground truth",
        confirmed=True, expected_checksum=pending["checksum"])
    imported = library.resume_import(workspace, request_id)
    assert imported["state"] == "complete" and imported["id"] == candidate["id"]
    assert imported["asset"] == asset and not imported["verified"]
    assert library.pending_review(workspace, request_id) is None
    assert library.assets.resolve(asset).read_bytes() == original
    assert source.read_bytes() == original
    source.unlink()
    assert not source.exists()
    runtime.assert_unchanged()
    receipt = dict(
        status="PASS", input_sha256=asset, font_sha256=sha256(font_path.read_bytes()).hexdigest(),
        expected_text=RAW_SOURCE, raw_sha256=pending["raw_sha256"], raw_text=raw,
        review_checksum=pending["checksum"], render_sha256=pending["render_sha256"],
        checkpoint_sha256=pending["checkpoint_sha256"], physical=pending["physical"],
        method=pending["method"], request_id=request_id, job=imported["id"],
        external_source_removed=True, verified_runtime=runtime.fingerprint(),
        review="AUTOMATED_SYNTHETIC_ORACLE", human_quality="NOT_RUN")
    (output / "synthetic-ocr-receipt.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    assert load_request(library.root, request_id)["state"] == "complete"
    return imported, receipt


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--nvda-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ui-language", choices=("en", "uk"), default="en")
    parser.add_argument("--source", type=Path)
    parser.add_argument("--mode", choices=("source", "installed"),
                        help="Owned application import mode; source is the default. Requires the owned runtime receipt.")
    parser.add_argument("--owned-source-receipt", type=Path,
                        help="Require an exact product checkout and its owned signed CI runtime.")
    parser.add_argument("--source-commit",
                        help="Exact checkout SHA; requires --owned-source-receipt and --source.")
    parser.add_argument("--speech-output", choices=("espeak", "text"), default="espeak",
                        help="text observes actual NVDA-generated text with its bundled No speech driver; it does not qualify audio")
    parser.add_argument("--journey", choices=("research", "director"), default="research",
                        help="Opt-in director acceptance on owned uninstalled source and real eSpeak.")
    parser.add_argument("--span-voices", action="store_true",
                        help="Add native literal selected-span voice assignment/removal to the director journey.")
    parser.add_argument("--restored-library", action="store_true",
                        help="Use a physically restored 520-edition synthetic library in the owned native journey.")
    parser.add_argument("--ocr-restored-library", action="store_true",
                        help="Use a real scanned PDF as the searched/restored source instead of the TXT fixture.")
    args = parser.parse_args()
    if args.span_voices and args.journey != "director":
        parser.error("--span-voices requires the owned director journey")
    if args.journey == "director" and args.restored_library:
        parser.error("Director acceptance uses its own independent public fixture.")
    if args.ocr_restored_library and not args.restored_library:
        parser.error("--ocr-restored-library requires --restored-library")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    requested_synth = "espeak" if args.speech_output == "espeak" else "silence"
    event_kind = "synth_speech" if args.speech_output == "espeak" else "generated_speech"
    report = {"status": "FAIL", "journey": args.journey, "ui_language": args.ui_language,
              "nvda_ui_language": "en", "manual_listening": "NOT_RUN",
              "physical_audio": "NOT_RUN", "physical_keyboard": "NOT_RUN",
              "speech_output": args.speech_output, "requested_synth": requested_synth,
              "acceptance_scope": ("native keyboard and NVDA synthesizer input"
                                   if args.speech_output == "espeak" else
                                   "native keyboard and NVDA generated text; audio synthesis excluded"),
              "speech_observation": ("NVDA pre_synthSpeak with unchanged eSpeak driver"
                                     if args.speech_output == "espeak" else
                                     "NVDA pre_speech with unchanged bundled No speech driver"),
              "checks": [], "failures": []}
    process = None
    gui = frame = None
    support = native = capture = events_path = sampler = None
    endpoint = None
    capture_started = False
    retirement = {}
    resources = ExitStack()
    event_reader = read_events
    director_watchdog = args.journey == "director"
    if director_watchdog:
        # Windows accessibility COM can raise handled exceptions on native
        # threads with no Python state. Their exception handler must not walk
        # concurrently changing Python stacks on other threads. Keep diagnostics
        # for the faulting Python thread and the separate timed hang watchdog.
        faulthandler.enable(all_threads=False)
        faulthandler.dump_traceback_later(120, repeat=True)
    try:
        if sys.platform != "win32":
            raise RuntimeError("This acceptance requires actual Windows.")
        owned = owned_source_options(args)
        if args.journey == "director" and (not owned or args.mode == "installed" or args.speech_output != "espeak"):
            raise ValueError("Director acceptance requires an owned uninstalled source and actual eSpeak.")
        if args.restored_library and (not owned or args.mode == "installed"):
            raise ValueError("Restored-library acceptance requires the exact owned source runtime.")
        if owned:
            mode = args.mode or "source"
            support = owned_source_support()
            event_reader = support.read_events
            receipt, runner_temp, executable = support.admit_owned_runtime(
                args.owned_source_receipt, args.source_commit)
            endpoint = support.selected_render_endpoint(receipt)
            checkout = support.CHECKOUT.resolve(strict=True)
            support.require(args.source.resolve(strict=True) == checkout,
                            "The research probe must use the admitted exact checkout.")
            support.require(args.nvda_root.resolve(strict=True) == executable.parent,
                            "The research probe must use the admitted official portable NVDA.")
            identity = support.application_identity(mode, require_uninstalled=mode == "source")
            private = Path(resources.enter_context(
                TemporaryDirectory(prefix="resonance-nvda-research-", dir=runner_temp)))
            resources.enter_context(support.isolated_product_locations(private))
            native = support.native_functions()
            support.require_no_nvda(native)
            report.update(identity, mode=mode, source_commit=args.source_commit,
                          owned_source_runtime=receipt, application_build="NOT_RUN",
                          selected_render_endpoint=endpoint,
                          application_install="NOT_RUN", owned_source_contract=mode == "source",
                          owned_installed_contract=mode == "installed",
                          product_pid=os.getpid(),
                          probe_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                          owned_support_sha256=sha256(Path(support.__file__).read_bytes()).hexdigest(),
                          profile_isolation={key: os.environ[key] for key in ("APPDATA", "LOCALAPPDATA")})
        if support is not None:
            report["initial_product_module_sha256"] = bind_owned_imports(support, mode)
        elif args.source is not None:
            args.source = args.source.resolve()
            sys.path[:0] = [str(args.source / "src"), str(args.source)]
        import wx
        import carr_library.application as app_module
        import carr_library.ui.desktop_app as desktop_module
        import carr_library.ui.federated_search as federated_module
        from carr_library.application import LibraryApp
        from carr_library.ui.desktop_app import DesktopFrame

        checkout = Path(__file__).resolve().parents[2]
        modules = (app_module, desktop_module, federated_module)
        origins = {m.__name__: {"path": str(Path(m.__file__).resolve()),
                   "sha256": sha256(Path(m.__file__).read_bytes()).hexdigest()} for m in modules}
        if (args.source is None or (support is not None and mode == "installed")) and any(
                Path(v["path"]).is_relative_to(checkout) for v in origins.values()):
            raise AssertionError("Installed acceptance imported application code from the checkout.")
        report.update(python=sys.version, windows=platform.platform(), wx=wx.version(),
                      source_override=(str(args.source) if args.source is not None
                                       and (support is None or mode == "source") else None),
                      source_reference=str(args.source) if args.source is not None else None,
                      origins=origins)
        failures = report["failures"]
        timers = []
        marks = {}
        actions = []
        state = {}

        def unwind_director():
            try:
                native = state.get("director_native_prompt")
                if native and foreground() == native:
                    pending, action = director_unwind_step(
                        state.get("director_native_unwind_pending", (None, 0)), native)
                    state["director_native_unwind_pending"] = pending
                    if action == "stop":
                        failures.append("Native save prompt did not return after bounded cleanup.")
                        return
                    if action == "close":
                        simulator.Char(wx.WXK_ESCAPE)
                    wx.CallLater(100, unwind_director)
                    return
                modals = [w for w in wx.GetTopLevelWindows()
                          if isinstance(w, wx.Dialog) and w.IsModal()]
                window = director_modal_to_close(
                    modals, state.get("director_modal_stack", ()), foreground())
                if window is not None:
                    pending, action = director_unwind_step(
                        state.get("director_unwind_pending", (None, 0)),
                        window.GetHandle())
                    state["director_unwind_pending"] = pending
                    if action == "stop":
                        failures.append("Director modal did not return after bounded cleanup.")
                        print(ascii(failures[-1]), flush=True)
                        return
                    if action == "close":
                        print("CLEANUP: ending one director modal "
                              + ascii(window.GetTitle()), flush=True)
                        window.EndModal(wx.ID_CANCEL)
                    # Avoid a hot CallAfter loop inside ShowModal; poll for
                    # actual return without sending another EndModal.
                    wx.CallLater(100, unwind_director)
                    return
                outer = gui.GetMainLoop()
                if outer is not None:
                    outer.ScheduleExit()
                gui.ExitMainLoop()
            except BaseException:
                failures.append("Director modal cleanup failed: " + traceback.format_exc())
                print(ascii(failures[-1]), flush=True)

        def fail(reason):
            if state.get("failed"):
                return
            state["failed"] = True
            failures.append(reason)
            print("FAIL: " + ascii(reason), flush=True)
            reader = state.get("native_reader")
            if reader is not None:
                try:
                    reader.close()
                except BaseException:
                    failures.append("Native key cleanup also failed: " + traceback.format_exc())
            for timer in timers:
                try:
                    timer.Stop()
                except BaseException:
                    failures.append("Scenario timer cleanup also failed: " + traceback.format_exc())
            if args.journey == "director":
                wx.CallAfter(unwind_director)
                return
            # ExitMainLoop does nothing while a modal loop is active in the
            # pinned wxWidgets 3.2.8. Schedule the actual outer loop explicitly.
            try:
                outer = gui.GetMainLoop()
                if outer is not None:
                    outer.ScheduleExit()
            except BaseException:
                failures.append("Outer event-loop cleanup also failed: " + traceback.format_exc())
            for window in list(wx.GetTopLevelWindows()):
                try:
                    if isinstance(window, wx.Dialog) and window.IsModal():
                        window.EndModal(wx.ID_CANCEL)
                except BaseException:
                    failures.append("Native modal cleanup also failed: " + traceback.format_exc())

        class ProbeApp(wx.App):
            def OnExceptionInMainLoop(self):
                fail(traceback.format_exc())
                return args.journey == "director"

        gui = ProbeApp(False)
        if args.journey == "director":
            gui.SetAssertMode(wx.APP_ASSERT_EXCEPTION)
        simulator = wx.UIActionSimulator()
        foreground = ctypes.windll.user32.GetForegroundWindow
        foreground.restype = ctypes.c_void_p

        def check(name, condition):
            if not condition:
                raise AssertionError(name)
            report["checks"].append(name)
            print("PASS: " + name, flush=True)

        def speech_since(mark):
            return [row for row in event_reader(events_path)[marks[mark]:]
                    if row["kind"] == event_kind
                    and row.get("focus", {}).get("process_id") == os.getpid()]

        def mark(name):
            marks[name] = len(event_reader(events_path))

        def spoken(mark_name, required):
            text = " ".join(row["text"] for row in speech_since(mark_name))
            return all(part.casefold() in text.casefold() for part in required)

        def press(code, modifiers=wx.MOD_NONE):
            focus = wx.Window.FindFocus()
            owner = wx.GetTopLevelParent(focus) if focus is not None else None
            if owner is None or foreground() != owner.GetHandle():
                raise RuntimeError("The tested window does not own native foreground input.")
            if not simulator.Char(code, modifiers):
                raise RuntimeError("Windows did not accept the requested keyboard event.")
            actions.append({"key": code, "modifiers": modifiers})

        def type_query(text):
            if not simulator.Text(text.encode("ascii")):
                raise RuntimeError("Windows did not accept typed synthetic query text.")
            actions.append({"typed_ascii": text})

        def named(window, name):
            pending = [window]
            found = []
            while pending:
                current = pending.pop()
                if current.GetName() == name:
                    found.append(current)
                pending.extend(current.GetChildren())
            if len(found) != 1:
                raise AssertionError(f"Expected exactly one native control named {name!r}, got {len(found)}.")
            return found[0]

        def modal(title):
            return next((w for w in wx.GetTopLevelWindows()
                         if isinstance(w, wx.Dialog) and w.IsShown() and w.GetTitle() == title), None)

        en = args.ui_language == "en"
        captions = {
            "center": "Research Search Center" if en else "Центр наукового пошуку",
            "query": "Search query (Enter starts search)" if en else "Пошуковий запит (Enter запускає пошук)",
            "libraries": "Libraries to search (Space selects)" if en else "Бібліотеки для пошуку (пробіл позначає)",
            "results": "Search results with library and verification status" if en else "Результати пошуку з бібліотекою та станом перевірки",
            "details": "Selected source details, excerpt and verification status" if en else "Відомості про джерело, уривок і стан перевірки",
            "context": "Verified original source context" if en else "Перевірений контекст оригінального джерела",
            "quote": "Copy quotation" if en else "Копіювати цитату",
            "status": "Search Center status" if en else "Стан центру пошуку",
            "next_page": "Next source search page" if en else "Наступна сторінка пошуку джерел",
            # MSAA exposes the visible button caption, not its wx.GetName().
            "next_speech": "Next source page" if en else "Наступна сторінка джерел",
        }

        # Each yielded condition is bounded independently; modal windows run
        # their real native event loops while wx timers drive subsequent keys.
        def wait(predicate, label, timeout=12):
            yield (predicate, label, timeout)

        def retire_director_nvda():
            # Reuse the owned connections journey's shutdown ordering: NVDA
            # may still call this GUI's accessibility server while exiting.
            support.require(gui.IsMainLoopRunning(),
                            "Reader shutdown requires the live native GUI dispatcher.")
            report.setdefault("audio_session_diagnostics", {})["before_shutdown"] = (
                support.observe_owned_audio(endpoint['endpoint_id'] if endpoint else None, process))
            report["nvda_shutdown"] = {}
            future = frame.executor.submit(support.shutdown_owned_nvda,
                process, native, report["nvda_shutdown"])
            retirement["future"] = future
            # The existing helper retains its 15-second graceful wait and
            # 10-second owned failure cleanup, as in the connections host.
            yield from wait(future.done, "owned NVDA shutdown with native GUI dispatch", 27)
            future.result()
            support.require(gui.IsMainLoopRunning()
                            and report["nvda_shutdown"]["status"] == "PASS"
                            and not report["nvda_shutdown"]["forced_termination"]
                            and process.returncode == 0,
                            "Owned NVDA must exit normally before native GUI retirement.")
            report["nvda_shutdown_dispatch"] = "native_main_loop"

        def speech(mark_name, parts, label, *, timeout=12):
            yield from wait(lambda: spoken(mark_name, parts), "NVDA speech: " + label, timeout)
            record_speech(mark_name, parts, label)

        def record_speech(mark_name, parts, label):
            rows = speech_since(mark_name)
            report.setdefault("speech_assertions", []).append({
                "name": label, "required_text": parts,
                "sequences": [r["sequence"] for r in rows],
                "actual_text": [r["text"] for r in rows],
            })

        def read_source(control, target, mark_name, parts, label):
            mark(mark_name)
            reader = NativeReadAll(wx, simulator, foreground, actions, control, target, True)
            state["native_reader"] = reader
            completed = False
            try:
                # The gesture and its genuine synth observation share the
                # original 12-second checkpoint; neither gets a fresh budget.
                yield from wait(lambda: reader() and spoken(mark_name, parts), "NVDA speech: " + label)
                record_speech(mark_name, parts, label)
                completed = True
            finally:
                state.pop("native_reader", None)
                reader.close(suppress_errors=not completed)

        with TemporaryDirectory(prefix="resonance-nvda-fixture-") as temporary:
            root = Path(temporary)
            library = LibraryApp(root / "library")
            library_name = "NVDA synthetic library"
            workspace = library.create_workspace(library_name)
            topic = library.create_topic(workspace, "NVDA synthetic topic")
            if args.ocr_restored_library:
                imported, report["ocr_source"] = import_synthetic_scan(library, workspace, root, output)
            else:
                imported = library.add_text(workspace, "NVDA source title", RAW_SOURCE,
                                            authors=("NVDA synthetic author",), language="en",
                                            edition_id=SOURCE_EDITION)
            hit, = library.search(workspace, "Railway")
            if args.ocr_restored_library:
                assert hit.verified, "OCR publication did not grant reviewed quotation authority."
            evidence_id = library.save_hit(workspace, topic, hit.ref, hit.revision, "Saved note.")
            before_evidence = library.evidence(workspace, topic)
            before_source = library.assets.resolve(imported["asset"]).read_bytes()
            if args.restored_library:
                # The earlier mixed-format source route proves bulk import and
                # notebook exports. Here the actual native search must use a
                # restored catalog above the old 500-edition literal ceiling.
                from carr_library.library_backup import restore_backup, verify_backup
                before_context = library.context(workspace, hit.ref, hit.revision)
                before_copy = library.copy(workspace, hit.ref, hit.revision)
                if ((before_context.page(0).raw_text.rstrip("\r\n") if args.ocr_restored_library
                     else before_context.page(0).raw_text) != RAW_SOURCE
                        or before_context.page(0).quote != hit.quote
                        or hit.quote not in QUOTE
                        or before_copy != hit.quote + '\n\nCitation: ' + hit.citation):
                    raise AssertionError("Original context or copy does not match the independent source.")
                originals = {imported["asset"]: sha256(before_source).hexdigest()}
                # Put the TXT or OCR quotation after the first 500-source window so
                # every restored native run exercises real page continuation.
                # Random UUID ordering previously made this coverage intermittent.
                for index in range(519):
                    other = library.add_text(
                        workspace, f"Independent synthetic edition {index:04d}",
                        f"Restored independent archive document {index:04d}.",
                        language="en", edition_id=f"nvda-archive-{index:04d}")
                    asset = other["asset"]
                    originals[asset] = sha256(library.assets.resolve(asset).read_bytes()).hexdigest()
                if len(originals) != 520:
                    raise AssertionError("Native restored fixture must contain 520 distinct original assets.")
                archive = root / "checked-backup"
                manifest_sha = library.backup(archive)
                manifest = verify_backup(archive, manifest_sha)
                if len(manifest["assets"]) != 520:
                    raise AssertionError("Backup did not contain every original asset.")
                def archive_inventory():
                    return {str(p.relative_to(archive)): sha256(p.read_bytes()).hexdigest()
                            for p in archive.rglob("*") if p.is_file()}
                before_archive = archive_inventory()
                deleted = library.root
                shutil.rmtree(deleted)
                if deleted.exists():
                    raise AssertionError("The original live library was not removed.")
                library = LibraryApp(restore_backup(archive, root / "restored-library", manifest_sha))
                restored_assets = {asset: sha256(library.assets.resolve(asset).read_bytes()).hexdigest()
                                   for asset in originals}
                with library.read(workspace) as db:
                    count = db.execute("SELECT count(*) FROM catalog_edition").fetchone()[0]
                    integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
                if (restored_assets != originals or count != 520 or integrity != "ok"
                        or library.evidence(workspace, topic) != before_evidence
                        or archive_inventory() != before_archive):
                    raise AssertionError("Restored source, edition, evidence or archive identity differs.")
                restored_hit, = library.search(workspace, "Railway")
                if restored_hit.ref == hit.ref or replace(restored_hit, ref=hit.ref) != hit:
                    raise AssertionError("Restored stable result differs or reused an ephemeral handle.")
                if (library.context(workspace, restored_hit.ref, restored_hit.revision) != before_context
                        or library.copy(workspace, restored_hit.ref, restored_hit.revision) != before_copy):
                    raise AssertionError("Restored original context or exact citation copy differs.")
                if args.ocr_restored_library:
                    replay = library.resume_import(workspace, imported["request_id"])
                    assert replay["state"] == "complete" and replay["id"] == imported["id"]
                    assert replay["asset"] == imported["asset"]
                    assert library.pending_review(workspace, imported["request_id"]) is None
                    with library.read(workspace) as db:
                        assert db.execute("SELECT count(*) FROM catalog_edition").fetchone()[0] == 520
                    assert library.evidence(workspace, topic) == before_evidence
                    report["ocr_source"]["restored_replay"] = "PASS"
                report["restored_library"] = {
                    "status": "PASS", "editions": count, "originals": len(originals),
                    "original_root_removed": True, "source_hashes_equal": True,
                    "archive_unchanged": True, "evidence_equal": True,
                    "result_equal": True, "distinct_ephemeral_refs": True,
                    "context_equal": True, "copy_equal": True, "manifest_sha256": manifest_sha,
                    "sqlite_integrity": integrity,
                    "corpus": ("one scanned PDF and 519 TXT originals" if args.ocr_restored_library
                               else "520 distinct synthetic TXT originals"),
                }
            # Bulk fixture preparation is not part of the bounded audio journey.
            # Start the owned NVDA and capture only after the actual restore checks.
            process, events_path, identity = start_nvda(args.nvda_root.resolve(), output / "profile",
                                                      output / "nvda.log", requested_synth,
                                                      event_reader=event_reader,
                                                       output_device=endpoint['endpoint_id'] if endpoint else None,
                                                       ui_language=args.ui_language)
            report["nvda"] = identity
            report.setdefault("audio_session_diagnostics", {})["after_ready"] = (
                owned_source_support().observe_owned_audio(endpoint['endpoint_id'] if endpoint else None, process))
            report["nvda_profile_sha256"] = sha256((output / "profile" / "nvda.ini").read_bytes()).hexdigest()
            report["observer_sha256"] = sha256(Path(identity["observer_path"]).read_bytes()).hexdigest()
            if support is not None:
                capture = support.create_render_capture(receipt, output / "synthetic-research-output.wav")
                capture.__enter__()
                capture_started = True
                support.record_capture_boundary(report, 'start')
                sampler = support.start_audio_sampler(process, endpoint["endpoint_id"] if endpoint else None,
                                                      private, output, report)
            frame = DesktopFrame(library, ui_language=args.ui_language)
            frame._open_workspace(workspace, topic)
            frame.SetSize((1180, 980))
            gui.SetTopWindow(frame)
            frame.Show()
            frame.Raise()

            def sequence():
                yield from wait(lambda: not frame.working and frame.evidence is not None
                                and frame.evidence.displayed is not None
                                and frame.evidence.displayed.evidence_id == evidence_id,
                                "initial evidence load")
                frame._restore_note_focus()
                frame.evidence.note.SetValue(DRAFT)
                # Set one initial focus anchor. Every later navigation and
                # activation is an OS keyboard event, not a handler invocation.
                frame.evidence.note.SetFocus()
                yield from wait(lambda: wx.Window.FindFocus() == frame.evidence.note,
                                "initial unsaved research note")
                mark("open")
                press(ord("F"), wx.MOD_CONTROL | wx.MOD_ALT)
                yield from wait(lambda: modal(captions["center"]), "Search Center accelerator")
                center = state["center"] = modal(captions["center"])
                query = named(center, captions["query"])
                libraries = named(center, captions["libraries"])
                results = named(center, captions["results"])
                details = named(center, captions["details"])
                status_control = named(center, captions["status"])
                next_page = named(center, captions["next_page"])
                check("native accelerator opens the production Search Center", center.IsModal())
                yield from wait(lambda: wx.Window.FindFocus() == query, "initial query focus")
                yield from speech("open", [captions["center"], captions["query"]], "dialog and search input")
                yield from focus_initial_library(wx, libraries, mark, press, wait, speech)
                check("the current library alone starts checked", list(libraries.GetCheckedItems()) == [0])
                mark("unchecked")
                press(wx.WXK_SPACE)
                yield from wait(lambda: not libraries.IsChecked(0), "Space unchecks source")
                yield from speech("unchecked", ["not checked"], "unchecked source state")
                mark("checked")
                press(wx.WXK_SPACE)
                yield from wait(lambda: libraries.IsChecked(0), "Space checks source")
                yield from speech("checked", ["checked"], "checked source state")
                press(wx.WXK_TAB)
                yield from wait(lambda: wx.Window.FindFocus() == query, "Tab returns to query")
                type_query("Railway")
                yield from wait(lambda: query.GetValue() == "Railway", "typed query")
                def observe_continuation(remaining):
                    mark("continuation")
                    yield from focus_source_continuation(wx, next_page, press, wait, remaining)
                    check("native keyboard reaches the enabled next source page",
                          wx.Window.FindFocus() == next_page and next_page.IsEnabled())
                    yield from speech("continuation", [captions["next_speech"]],
                                      "source-page continuation", timeout=min(12, remaining()))
                    remaining()
                mark("results")
                yield from search_source_pages(wx, frame, results, next_page, status_control,
                    press, wait, report, restored=args.restored_library, mark=mark,
                    before_continuation=observe_continuation)
                yield from speech("results", ["NVDA source title", "NVDA synthetic author"], "source result identity")
                mark("details")
                press(wx.WXK_TAB)
                yield from wait(lambda: wx.Window.FindFocus() == details, "Tab to source details")
                yield from speech("details", [captions["details"]], "read-only details name")
                check("details contain the exact immutable quotation", QUOTE in details.GetValue())
                check("source details are native read-only text", not details.IsEditable())
                # Reach the exact excerpt using native cursor keys. Reading
                # from that caret avoids spending the fixed speech checkpoint
                # on preceding metadata; the native provider remains unchanged.
                yield from read_source(details, QUOTE, "excerpt", [QUOTE], "exact quotation in native details")
                press(wx.WXK_TAB)
                yield from wait(lambda: isinstance(wx.Window.FindFocus(), wx.Button), "Tab to source context")
                mark("context")
                press(wx.WXK_SPACE)
                yield from wait(lambda: modal(captions["context"]), "fresh original context", 20)
                context = modal(captions["context"])
                reader = next(child for child in context.GetChildren() if isinstance(child, wx.TextCtrl))
                yield from wait(lambda: wx.Window.FindFocus() == reader, "context reading focus")
                yield from speech("context", [captions["context"]], "original context window")
                check("original context is unmodified and read-only", RAW_SOURCE in reader.GetValue() and not reader.IsEditable())
                yield from read_source(reader, RAW_SOURCE, "context_text", [QUOTE, "Український оригінал"],
                                       "original English and Ukrainian source text")
                mark("return")
                press(wx.WXK_ESCAPE)
                yield from wait(lambda: modal(captions["context"]) is None and not frame.working
                                and wx.Window.FindFocus() == results, "context closes to exact result")
                yield from speech("return", ["NVDA source title"], "result after context dismissal")
                # Tab passes through details and context to the quote command.
                for _ in range(3):
                    press(wx.WXK_TAB)
                    yield from wait(lambda: True, "native Tab delivery", 2)
                quote_button = wx.Window.FindFocus()
                check("three Tab keys reach the verified quotation action",
                      isinstance(quote_button, wx.Button) and quote_button.GetName() == captions["quote"]
                      and quote_button.IsEnabled())
                mark("copy")
                copy_status_before = status_control.GetValue()
                press(wx.WXK_SPACE)
                yield from wait(lambda: not frame.working and wx.Window.FindFocus() == results
                                and fresh_copy_status(copy_status_before, status_control.GetValue(),
                                                      args.ui_language, library_name),
                                "verified copy completes and restores selected result", 20)
                report['copy_completion'] = dict(before=copy_status_before,
                    after=status_control.GetValue(), library=library_name, workspace=workspace)
                if not wx.TheClipboard.Open():
                    raise RuntimeError("Native clipboard could not be opened for verification.")
                try:
                    clipboard = wx.TextDataObject()
                    loaded = wx.TheClipboard.GetData(clipboard)
                    actual_quote = clipboard.GetText()
                    report['clipboard'] = dict(expected_text=QUOTE, actual_text=actual_quote,
                                               data_loaded=bool(loaded))
                    # The UI's Short quotations mode selects the complete
                    # authored sentence. The saved-note fixture's default
                    # search hit is only the matched word "Railway".
                    check("native copy publishes the exact source quotation",
                          loaded and actual_quote == QUOTE)
                finally:
                    wx.TheClipboard.Close()
                yield from speech("copy", ["NVDA source title"], "result after copying source")
                # Retain actual owner/child state before the final native Escape.
                report["modal_owner_state"] = {
                    "owner_enabled": frame.IsEnabled(),
                    "book_intrinsic": frame.book.IsThisEnabled(),
                    "book_effective": frame.book.IsEnabled(),
                    "note_intrinsic": frame.evidence.note.IsThisEnabled(),
                    "note_effective": frame.evidence.note.IsEnabled(),
                }
                print("MODAL_OWNER_STATE: " + json.dumps(report["modal_owner_state"]), flush=True)
                mark("close")
                press(wx.WXK_ESCAPE)
                yield from wait(lambda: modal(captions["center"]) is None
                                and wx.Window.FindFocus() == frame.evidence.note,
                                "Escape restores the original unsaved editor")
                check("unsaved note and active source scope are preserved",
                      frame.evidence.note.GetValue() == DRAFT and frame._dirty()
                      and frame.active == (workspace, topic))
                check("source bytes and saved evidence remain exact",
                      library.assets.resolve(imported["asset"]).read_bytes() == before_source
                      and library.evidence(workspace, topic) == before_evidence)
                yield from speech("close", [DRAFT], "original unsaved research note")
                if args.restored_library:
                    check("restored archive remains byte-identical after native research",
                          archive_inventory() == before_archive and not deleted.exists())
                    check("all 520 restored original bytes remain exact after native research",
                          {asset: sha256(library.assets.resolve(asset).read_bytes()).hexdigest()
                           for asset in originals} == originals)
                    report["restored_library"]["native_postcheck"] = "PASS"
                captured = event_reader(events_path)
                check("observed text came from the owned NVDA and the requested bundled driver",
                      all(row["pid"] == identity["pid"] and row["synth"] == requested_synth
                          for row in captured if row["kind"] == event_kind))
                check("NVDA observed the application's actual native focus objects",
                      any(row["kind"] == "focus" and row.get("process_id") == os.getpid()
                          for row in captured))
                report["status"] = "PASS"
                gui.ExitMainLoop()
                yield from ()

            def director_sequence():
                from carr_library.assistant.service import AssistantService
                from carr_library.audio.managed import ManagedProjects
                from carr_library.ui.audio_studio import StudioController
                store = AssistantService(library).store
                managed = ManagedProjects(library.root)
                initial_projects = managed.projects()
                destination = root / "director-output"
                destination.mkdir()
                original = "NVDA synthetic narration."
                edited = "NVDA synthetic edited narration."
                retained_edit = "NVDA synthetic retained narration."
                draft = json.dumps({"steps": [{"tool": "audio.plan",
                    "arguments": {"text": original, "language": "en"}}]})
                labels = {
                    "assistant": ("Local assistant — review and run a bounded plan",
                                  "Локальний асистент — перегляд і виконання обмеженого плану"),
                    "output": ("Chosen output folder (required for audio, extraction or backup)",
                               "Вибрана вихідна папка (обов’язково для аудіо, вилучення даних або резервування)"),
                    "goal": ("Goal — guided English/Ukrainian commands or typed JSON plan",
                             "Мета — команди англійською чи українською або типізований план JSON"),
                    "preview": ("Preview plan", "Переглянути план"),
                    "model": ("Propose with local model", "Запропонувати план локальною моделлю"),
                    "run": ("Run / resume", "Запустити / продовжити"),
                    "review": ("Plan preview and actual results", "Перегляд плану та фактичні результати"),
                    "studio_open": ("Open result in Audio Studio...", "Відкрити результат в аудіостудії..."),
                    "studio": ("Audio Studio — Local only", "Аудіостудія — лише локально"),
                    "script": ("Editable narration or dialogue script", "Редагований текст начитки або діалогів"),
                    "plan": ("Production plan; exact roles, directions and local output",
                             "План виробництва; точні ролі, вказівки й локальний результат"),
                    "close": ("Close", "Закрити"),
                    "studio_close": ("Close Audio Studio", "Закрити аудіостудію"),
                    "studio_cancel": ("Cancel studio operation", "Скасувати операцію студії"),
                    "unsaved_title": ("Unsaved Audio Studio changes", "Незбережені зміни аудіостудії"),
                    "unsaved_question": ("Save this project before continuing", "Зберегти цей проєкт перед продовженням"),
                }
                def label(key):
                    return labels[key][0 if en else 1]

                def walk(target, stage):
                    # Only the initial desktop anchor may be set directly.
                    # All subsequent focus transitions use actual OS keys.
                    mark(stage)
                    if wx.Window.FindFocus() == target:
                        press(wx.WXK_TAB, wx.MOD_SHIFT)
                        yield from wait(lambda: wx.Window.FindFocus() != target, stage + " fresh focus")
                    for _ in range(64):
                        if wx.Window.FindFocus() == target:
                            break
                        previous = wx.Window.FindFocus()
                        press(wx.WXK_TAB)
                        yield from wait(lambda: wx.Window.FindFocus() is not None
                                        and wx.Window.FindFocus() != previous, stage + " Tab", 3)
                    check(stage + " native focus", wx.Window.FindFocus() == target)

                def paste(target, value):
                    print("DIRECTOR: clipboard open", flush=True)
                    check("synthetic paste has exact native focus", wx.Window.FindFocus() == target)
                    if not wx.TheClipboard.Open():
                        raise RuntimeError("Cannot open isolated synthetic clipboard.")
                    try:
                        print("DIRECTOR: clipboard set", flush=True)
                        if not wx.TheClipboard.SetData(wx.TextDataObject(value)):
                            raise RuntimeError("Cannot publish synthetic clipboard text.")
                    finally:
                        wx.TheClipboard.Close()
                    print("DIRECTOR: clipboard closed; sending Ctrl+A", flush=True)
                    press(ord("A"), wx.MOD_CONTROL)
                    print("DIRECTOR: sending Ctrl+V", flush=True)
                    press(ord("V"), wx.MOD_CONTROL)
                    print("DIRECTOR: Ctrl+V returned", flush=True)
                    yield from wait(lambda: target.GetValue() == value, "exact synthetic keyboard paste")

                def studio_window():
                    return next((w for w in wx.GetTopLevelWindows()
                                 if isinstance(w, wx.Dialog) and w.IsShown()
                                 and w.GetTitle().startswith(label("studio"))), None)

                # A native Windows MessageDialog need not have a wx child
                # object. Identify it by its foreground HWND, process, owner
                # and exact localized caption; never send keys to an unrelated
                # window or invoke the application's save handler directly.
                user32 = ctypes.windll.user32
                user32.GetWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint]
                user32.GetWindow.restype = ctypes.c_void_p
                user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
                user32.GetWindowThreadProcessId.restype = ctypes.c_ulong
                user32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
                user32.GetWindowTextW.restype = ctypes.c_int
                user32.GetDlgCtrlID.argtypes = [ctypes.c_void_p]
                user32.GetDlgCtrlID.restype = ctypes.c_int
                user32.GetClassNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
                user32.GetClassNameW.restype = ctypes.c_int
                enum_child_callback = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_ssize_t)
                user32.EnumChildWindows.argtypes = [ctypes.c_void_p, enum_child_callback, ctypes.c_ssize_t]
                user32.EnumChildWindows.restype = ctypes.c_int
                user32.GetFocus.restype = ctypes.c_void_p
                user32.IsWindow.argtypes = [ctypes.c_void_p]
                user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
                user32.IsWindowEnabled.argtypes = [ctypes.c_void_p]

                def native_caption(handle):
                    buffer = ctypes.create_unicode_buffer(512)
                    user32.GetWindowTextW(handle, buffer, len(buffer))
                    return buffer.value

                def prompt_handle(studio_handle):
                    if not user32.IsWindow(studio_handle):
                        raise AssertionError("Studio closed without the required unsaved-changes decision.")
                    handle = foreground()
                    if not handle:
                        return None
                    pid = ctypes.c_ulong()
                    user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
                    if director_native_prompt_owned(handle, user32.GetWindow(handle, 4), pid.value,
                            native_caption(handle), expected_owner=studio_handle,
                            expected_pid=os.getpid(), expected_title=label("unsaved_title")):
                        return handle
                    return None

                def close_choice(studio, choice):
                    # Standard Win32 dialog IDs: IDCANCEL=2, IDYES=6, IDNO=7.
                    stage = "director_unsaved_" + choice
                    close = named(studio, label("studio_close"))
                    yield from walk(close, stage + "_open")
                    studio_handle = studio.GetHandle()
                    mark(stage + "_question")
                    press(wx.WXK_SPACE)
                    yield from wait(lambda: prompt_handle(studio_handle), "owned native save prompt " + choice)
                    handle = prompt_handle(studio_handle)
                    state["director_native_prompt"] = handle
                    yield from speech(stage + "_question", [label("unsaved_question")],
                                      "Studio save question " + choice)
                    # wx may implement MessageDialog with nested/native children
                    # and toolkit IDs instead of the standard Win32 direct IDs.
                    # Enumerate only descendants of the verified owned HWND.
                    # Resolve the unique exact localized caption, checking semantic
                    # IDs when present. Actual wx buttons on both runners had ID 0.
                    # Never infer choice from position or accept a foreign caption.
                    toolkit_ids = {"cancel": wx.ID_CANCEL, "save": wx.ID_YES, "discard": wx.ID_NO}
                    children = []

                    @enum_child_callback
                    def collect(child, _):
                        class_buffer = ctypes.create_unicode_buffer(256)
                        user32.GetClassNameW(child, class_buffer, len(class_buffer))
                        if class_buffer.value.casefold() == "button" and user32.IsWindowVisible(child):
                            children.append((child, user32.GetDlgCtrlID(child), native_caption(child)))
                        return 1

                    user32.EnumChildWindows(handle, collect, 0)
                    print("DIRECTOR: owned native buttons", [(cid, caption) for _, cid, caption in children], flush=True)
                    selected = director_choice_button(
                        [row for row in children if user32.IsWindowEnabled(row[0])],
                        choice, "en" if en else "uk", toolkit_ids)
                    check("unique localized owned native choice exists " + choice, selected is not None)
                    target, caption = selected
                    button_label = caption.replace("&", "").strip()
                    check("native choice caption remains exact " + choice, native_caption(target) == caption)

                    def prompt_key(key):
                        check("foreground remains the owned save prompt", prompt_handle(studio_handle) == handle)
                        if not simulator.Char(key):
                            raise RuntimeError("Windows rejected the native save dialog key.")
                        actions.append({"key": key, "modifiers": wx.MOD_NONE, "native_prompt": handle})

                    mark(stage + "_button")
                    # Always obtain fresh focus speech for this choice, even
                    # when Cancel was already focused by the safe default.
                    if user32.GetFocus() == target:
                        prompt_key(wx.WXK_TAB)
                        yield from wait(lambda: user32.GetFocus() != target, "leave initial choice")
                    for _ in range(8):
                        if user32.GetFocus() == target:
                            break
                        previous = user32.GetFocus()
                        prompt_key(wx.WXK_TAB)
                        yield from wait(lambda: user32.GetFocus() != previous, "native prompt Tab", 3)
                    check("keyboard reached exact native choice " + choice, user32.GetFocus() == target)
                    yield from speech(stage + "_button", [button_label], "Studio save button " + choice)
                    check("exact native choice still focused " + choice, user32.GetFocus() == target)
                    prompt_key(wx.WXK_SPACE)
                    yield from wait(lambda: foreground() != handle, "native choice returned " + choice, 30)
                    state.pop("director_native_prompt", None)
                    report.setdefault("studio_close_choices", []).append({
                        "choice": choice, "dialog_handle": handle, "button_handle": target,
                        "button_caption": button_label,
                    })

                def no_render():
                    check("no audio artifact published by planning", not list(destination.iterdir()))

                def favorite_sequence():
                    # The fixture contains one retained clip, no favorite. Every
                    # favorite mutation below uses the ordinary native controls.
                    fixture, source, recipe = director_favorite_fixture(library, root)
                    original_pcm, original_recipe = source.read_bytes(), recipe.read_bytes()
                    artifacts = {}

                    def retain(leaf, data):
                        (output / leaf).write_bytes(data)
                        artifacts[leaf] = sha256(data).hexdigest()

                    retain("favorite-baseline.json", fixture.project_path.read_bytes())
                    translations = {
                        "Saved library projects": "Збережені проєкти бібліотеки",
                        "Library audio projects": "Аудіопроєкти бібліотеки",
                        "Audio Studio pages: Script, Preparation, Production, Playback":
                            "Сторінки аудіостудії: сценарій, підготовка, виробництво, відтворення",
                        "Audio Studio status and render progress": "Стан аудіостудії та перебіг рендерингу",
                        "Cancel studio operation": "Скасувати операцію студії",
                        "Edit chapter clips": "Редагувати кліпи глави",
                        "Chapter audio clips": "Аудіокліпи глави",
                        "Clip": "Кліп",
                        "Start in chapter, seconds": "Початок у главі, секунди",
                        "Save as favorite": "Зберегти в обраному",
                        "Save audio favorite": "Зберегти аудіо в обраному",
                        "Favorite name": "Назва обраного фрагмента",
                        "Rights and license notice": "Права та ліцензійні умови",
                        "Audio source and credit": "Джерело аудіо та авторство",
                        "Generated recipe JSON path; optional": "Шлях до JSON-рецепта генерації; необов’язково",
                        "Use saved audio": "Використати збережене аудіо",
                        "Saved music and sound effects": "Збережена музика та звукові ефекти",
                        "Review saved audio and rights": "Перегляд збереженого аудіо та прав",
                        "Use this saved audio": "Використати це збережене аудіо",
                        "Remove favorite": "Вилучити з обраного",
                        "Remove saved favorite": "Вилучити з обраного",
                        "Audio favorites updated in this draft. Save the project to update the library; original audio is retained.":
                            "Обране аудіо оновлено в цій чернетці. Збережіть проєкт, щоб оновити бібліотеку; оригінальне аудіо збережено.",
                    }
                    text = lambda value: value if en else translations[value]

                    def descendants(window):
                        pending = list(window.GetChildren())
                        while pending:
                            child = pending.pop()
                            yield child
                            pending.extend(child.GetChildren())

                    def activate(window, caption, stage, assertion=None):
                        button = named(window, text(caption))
                        check(stage + " native action enabled", button.IsEnabled())
                        yield from walk(button, stage)
                        if assertion:
                            yield from speech(stage, [text(caption)], assertion)
                        press(wx.WXK_SPACE)

                    def choice(caption, matches, stage, assertion=None):
                        yield from wait(lambda: modal(text(caption)), stage + " actual chooser")
                        chooser = modal(text(caption))
                        lists = [child for child in descendants(chooser) if isinstance(child, wx.ListBox)]
                        check(stage + " one bounded native list", len(lists) == 1 and 0 < lists[0].GetCount() <= 8)
                        control = lists[0]
                        matches_at = [i for i in range(control.GetCount()) if matches(control.GetString(i))]
                        check(stage + " exact unique fixture choice", len(matches_at) == 1)
                        index, = matches_at
                        yield from walk(control, stage)
                        # Home on an already selected first item cancels NVDA's
                        # queued focus utterance without emitting a new selection
                        # announcement. Keep that real utterance intact and send
                        # selection keys only when the target differs.
                        if control.GetSelection() != index:
                            press(wx.WXK_HOME)
                            for _ in range(index):
                                press(wx.WXK_DOWN)
                        yield from wait(lambda: control.GetSelection() == index, stage + " selected by keyboard")
                        if assertion:
                            yield from speech(stage, [control.GetString(index)], assertion)
                        press(wx.WXK_RETURN)
                        yield from wait(lambda: not chooser or not chooser.IsShown(), stage + " chooser returned")

                    # Enter through the actual menu accelerator after the
                    # assistant has closed, then choose the prepared project.
                    press(ord("A"), wx.MOD_CONTROL | wx.MOD_ALT)
                    yield from wait(studio_window, "favorite Studio opened by native accelerator", 30)
                    studio = studio_window()
                    state["director_modal_stack"] = [studio]
                    script = named(studio, label("script"))
                    discovery_cancel = named(studio, text("Cancel studio operation"))
                    state["director_voice_discovery_control"] = discovery_cancel
                    yield from wait(lambda: script.IsEnabled() and not discovery_cancel.IsEnabled(),
                                    "Studio voice discovery settled", 30)
                    state.pop("director_voice_discovery_control", None)
                    status = named(studio, text("Audio Studio status and render progress"))
                    notebook = named(studio, text("Audio Studio pages: Script, Preparation, Production, Playback"))

                    def open_fixture(stage, expected_script):
                        yield from activate(studio, "Saved library projects", stage)
                        yield from choice("Library audio projects",
                            lambda value: value.startswith(fixture.title + " — "), stage + "_choose")
                        yield from wait(lambda: script.GetValue() == expected_script and script.IsEnabled(),
                                        stage + " exact saved script opened")

                    def clips(stage):
                        press(wx.WXK_F6)
                        yield from wait(lambda: notebook.GetSelection() == 2, stage + " Production page")
                        yield from activate(studio, "Edit chapter clips", stage)
                        yield from wait(lambda: modal(text("Chapter audio clips")), stage + " actual clip editor")
                        return modal(text("Chapter audio clips"))

                    def settled(stage):
                        expected = text("Audio favorites updated in this draft. Save the project to update the library; original audio is retained.")
                        yield from wait(lambda: modal(text("Chapter audio clips")) is None
                                        and script.IsEnabled() and status.GetValue() == expected,
                                        stage + " draft favorite worker completed", 30)

                    def save_stage(stage):
                        before = fixture.project_path.read_bytes()
                        press(ord("S"), wx.MOD_CONTROL)
                        yield from wait(lambda: fixture.project_path.read_bytes() != before,
                                        stage + " ordinary Save project committed", 30)
                        data = fixture.project_path.read_bytes()
                        retain("favorite-" + stage + ".json", data)
                        return StudioController(private_root=library.root).open(fixture.project_path)

                    yield from open_fixture("favorite_open", fixture.script)
                    editor = yield from clips("favorite_save_editor")
                    selection = named(editor, text("Clip"))
                    yield from walk(selection, "favorite_clip_selection")
                    press(wx.WXK_HOME)
                    yield from wait(lambda: selection.GetSelection() == 0, "original retained clip selected")
                    yield from activate(editor, "Save as favorite", "favorite_save", "favorite save action")
                    yield from wait(lambda: modal(text("Save audio favorite")), "actual favorite metadata form")
                    form = modal(text("Save audio favorite"))
                    fields = (("Favorite name", FAVORITE_NAME, None),
                              ("Rights and license notice", FAVORITE_RIGHTS, "favorite rights field"),
                              ("Audio source and credit", FAVORITE_SOURCE, "favorite source field"),
                              ("Generated recipe JSON path; optional", str(recipe), None))
                    for index, (caption, value, assertion) in enumerate(fields):
                        control = named(form, text(caption))
                        stage = "favorite_field_" + str(index)
                        yield from walk(control, stage)
                        if assertion:
                            yield from speech(stage, [text(caption)], assertion)
                        yield from paste(control, value)
                    yield from walk(form.FindWindow(wx.ID_OK), "favorite_form_accept")
                    press(wx.WXK_SPACE)
                    yield from settled("favorite_saved")
                    saved_favorite = yield from save_stage("saved")
                    check("favorite visible only after ordinary saved document commit",
                          len(managed.audio_favorites()) == 1 and len(saved_favorite.asset_favorites) == 1)

                    editor = yield from clips("favorite_use_editor")
                    position = named(editor, text("Start in chapter, seconds"))
                    yield from walk(position, "favorite_position")
                    yield from paste(position, "0.5")
                    yield from activate(editor, "Use saved audio", "favorite_use", "favorite use action")
                    yield from choice("Saved music and sound effects",
                        lambda value: value == FAVORITE_NAME + " — " + fixture.title, "favorite_catalog")
                    yield from wait(lambda: modal(text("Review saved audio and rights")), "actual favorite rights reader")
                    notice = modal(text("Review saved audio and rights"))
                    reader = named(notice, text("Review saved audio and rights"))
                    favorite, = saved_favorite.asset_favorites
                    check("native read-only notice contains exact rights source recipe and PCM checksum",
                          not reader.IsEditable() and all(value in reader.GetValue().replace("\r\n", "\n") for value in
                          (FAVORITE_RIGHTS, FAVORITE_SOURCE, favorite["sha256"],
                           original_recipe.decode("utf-8").replace("\r\n", "\n"))))
                    yield from walk(reader, "favorite_notice_focus")
                    yield from read_source(reader, text("Rights and license notice") + ": " + FAVORITE_RIGHTS,
                        "favorite_notice", [FAVORITE_RIGHTS, FAVORITE_SOURCE], "favorite rights review")
                    report["speech_assertions"][-1].update(focus_handle=reader.GetHandle(),
                        focus_name=text("Review saved audio and rights"))
                    press(wx.WXK_ESCAPE)
                    yield from choice("Saved music and sound effects",
                        lambda value: value == text("Use this saved audio"), "favorite_consent", "favorite explicit use")
                    yield from settled("favorite_reused")
                    reused = yield from save_stage("reused")
                    check("native reuse added a second independent clip at the requested start",
                          len(reused.plan().scenes[0].clips) == 2 and reused.plan().scenes[0].clips[1].start == .5)

                    editor = yield from clips("favorite_remove_editor")
                    yield from activate(editor, "Remove favorite", "favorite_remove", "favorite remove action")
                    yield from choice("Remove saved favorite", lambda value: value == FAVORITE_NAME,
                                      "favorite_remove_choice", "favorite remove choice")
                    yield from settled("favorite_removed")
                    removed = yield from save_stage("removed")
                    check("native favorite removal preserves clips and clears the saved collection",
                          not removed.asset_favorites and not managed.audio_favorites() and removed.script == reused.script)
                    yield from open_fixture("favorite_reopen", removed.script)
                    editor = yield from clips("favorite_reopen_editor")
                    check("reopened actual controls disable removal after metadata was saved",
                          not named(editor, text("Remove favorite")).IsEnabled())
                    press(wx.WXK_ESCAPE)
                    yield from wait(lambda: modal(text("Chapter audio clips")) is None, "reopened clip editor closed")
                    yield from walk(named(studio, label("studio_close")), "favorite_close")
                    press(wx.WXK_SPACE)
                    yield from wait(lambda: studio_window() is None, "clean favorite project closes without discarding changes")
                    state["director_modal_stack"] = []
                    check("owned original PCM and recipe remain byte-exact",
                          source.read_bytes() == original_pcm and recipe.read_bytes() == original_recipe)
                    retain("favorite-original.wav", source.read_bytes())
                    retain("favorite-recipe.json", recipe.read_bytes())
                    retain("favorite-retained.wav", (removed.output_dir / "assets" / favorite["clip"]["asset"]).read_bytes())
                    report["studio_favorites"] = dict(status="PASS", fixture="owned synthetic PCM; no generation",
                        routes=["save", "reuse", "remove", "reopen"], project_id=fixture.project_id,
                        artifacts=artifacts, source_preserved=True, reopened_by_keyboard=True)
                    check("retained native favorite artifacts independently prove exact save reuse removal and source notices",
                          verify_director_favorites(output, report["studio_favorites"]))

                def span_voice_sequence():
                    # The saved fixture has no annotation. All selection,
                    # assignment, cancellation, save, reopen and removal actions
                    # below are ordinary native controls driven by owned keys.
                    from carr_library.ui.live_reading import selected_source_offsets
                    fixture = director_span_voice_fixture(library)
                    artifacts = {}
                    evidence = report["studio_span_voices"] = dict(status="IN_PROGRESS",
                        fixture="owned literal source; no synthesis", project_id=fixture.project_id,
                        source_sha256=fixture.draft.source_sha256, artifacts=artifacts,
                        production_synthesis="NOT_RUN")

                    def retain(stage):
                        data = fixture.project_path.read_bytes()
                        leaf = "span-" + stage + ".json"
                        (output / leaf).write_bytes(data)
                        artifacts[leaf] = sha256(data).hexdigest()
                        return data

                    baseline = retain("baseline")
                    translations = {
                        "Saved library projects": "Збережені проєкти бібліотеки",
                        "Library audio projects": "Аудіопроєкти бібліотеки",
                        "Audio Studio status and render progress": "Стан аудіостудії та перебіг рендерингу",
                        "Voice for selected text...": "Голос для виділеного тексту...",
                        "Voice for selected text": "Голос для виділеного тексту",
                        "Language for selected text": "Мова виділеного тексту",
                        "Project language ({code})": "Мова проєкту ({code})",
                        "Manage selected-text voices...": "Керувати голосами виділеного тексту...",
                        "Manage selected-text voices": "Керування голосами виділеного тексту",
                        "Selected-text voice and language assigned. Save the project to retain them.":
                            "Голос і мову виділеного тексту призначено. Збережіть проєкт, щоб зберегти призначення.",
                        "Selected-text voice assignment removed. Save the project.":
                            "Призначення голосу виділеного тексту видалено. Збережіть проєкт.",
                        "No selected-text voice overrides are saved.":
                            "Окремі голоси для виділеного тексту не призначено.",
                        "Library audio project opened. Its output stays with this library.":
                            "Аудіопроєкт бібліотеки відкрито. Його результати залишаються в цій бібліотеці.",
                        "Project saved, including the original and current reading copy.":
                            "Проєкт збережено разом з оригіналом і поточною копією для читання.",
                    }
                    text = lambda value: value if en else translations[value]
                    visible = lambda value: value.replace("\r\n", "\n").replace("\r", "\n")

                    def descendants(window):
                        pending = list(window.GetChildren())
                        while pending:
                            child = pending.pop()
                            yield child
                            pending.extend(child.GetChildren())

                    def activate(caption, stage, assertion=None):
                        button = named(studio, text(caption))
                        check(stage + " native action enabled", button.IsEnabled())
                        yield from walk(button, stage)
                        if assertion:
                            yield from speech(stage, [text(caption)], assertion)
                        press(wx.WXK_SPACE)

                    def chooser(caption, stage):
                        yield from wait(lambda: modal(text(caption)), stage + " actual chooser")
                        dialog = modal(text(caption))
                        lists = [child for child in descendants(dialog) if isinstance(child, wx.ListBox)]
                        check(stage + " actual bounded native choices",
                              len(lists) == 1 and 0 < lists[0].GetCount() <= 512)
                        return dialog, lists[0]

                    def accept_choice(dialog, control, index, stage, assertion=None, cancel=False):
                        yield from walk(control, stage)
                        if control.GetSelection() != index:
                            press(wx.WXK_HOME)
                            for _ in range(index):
                                press(wx.WXK_DOWN)
                        yield from wait(lambda: control.GetSelection() == index, stage + " native selection")
                        value = control.GetString(index)
                        if assertion:
                            observed = {}

                            def actual_choice_speech():
                                receipt = director_span_choice_speech(event_reader(events_path), marks[stage], value,
                                    control_handle=control.GetHandle(), product_pid=os.getpid(), nvda_pid=identity["pid"])
                                if receipt is not None:
                                    observed["receipt"] = receipt
                                return receipt

                            yield from wait(actual_choice_speech, "NVDA speech: " + assertion, 12)
                            receipt = observed["receipt"]
                            events = event_reader(events_path)
                            actual, = [row for row in events if row["sequence"] == receipt["synth_sequence"]]
                            entry = dict(name=assertion, required_text=[value],
                                sequences=[actual["sequence"]], actual_text=[actual["text"]],
                                native_choice_speech=receipt)
                            check(assertion + " exact native/generated/synth binding",
                                  verify_director_span_choice_speech(events, entry, value,
                                      product_pid=os.getpid(), nvda_pid=identity["pid"]))
                            report["speech_assertions"].append(entry)
                        press(wx.WXK_ESCAPE if cancel else wx.WXK_RETURN)
                        yield from wait(lambda: not dialog or not dialog.IsShown(), stage + " chooser returned")
                        return value

                    def open_saved(stage):
                        yield from activate("Saved library projects", stage)
                        dialog, control = yield from chooser("Library audio projects", stage)
                        matches = [i for i in range(control.GetCount())
                                   if control.GetString(i).startswith(fixture.title + " — ")]
                        check(stage + " exact saved fixture", len(matches) == 1)
                        yield from accept_choice(dialog, control, matches[0], stage + "_choice")
                        yield from wait(lambda: visible(script.GetValue()) == visible(SPAN_VOICE_SOURCE)
                                        and script.IsEnabled() and status.GetValue() == text(
                                            "Library audio project opened. Its output stays with this library."),
                                        stage + " source reopened by native controls", 30)

                    def select_text(stage, assertion=None):
                        yield from walk(script, stage)
                        if assertion:
                            yield from speech(stage, [label("script")], assertion)
                        press(wx.WXK_HOME, wx.MOD_CONTROL)
                        start = SPAN_VOICE_SOURCE.index(SPAN_VOICE_TEXT)
                        # The prefix deliberately contains a supplementary
                        # character. Native keys select characters; the product
                        # then maps native UTF-16 offsets back to the source.
                        for _ in range(start):
                            press(wx.WXK_RIGHT)
                        for _ in SPAN_VOICE_TEXT:
                            press(wx.WXK_RIGHT, wx.MOD_SHIFT)
                        yield from wait(lambda: script.GetStringSelection() == SPAN_VOICE_TEXT,
                                        stage + " exact word selected by native keys")
                        offsets = selected_source_offsets(script, SPAN_VOICE_SOURCE)
                        check(stage + " source offsets follow emoji exactly",
                              offsets == (start, start + len(SPAN_VOICE_TEXT)))
                        first, last = script.GetSelection()
                        evidence["selection"] = dict(source_start=offsets[0], source_end=offsets[1],
                            native_start=first, native_end=last, text=script.GetStringSelection())

                    def save(stage, before):
                        press(ord("S"), wx.MOD_CONTROL)
                        yield from wait(lambda: fixture.project_path.read_bytes() != before,
                                        stage + " ordinary Ctrl+S committed", 30)
                        return retain(stage)

                    def choose_language(stage, *, cancel=False, assertion=None):
                        dialog, control = yield from chooser("Language for selected text", stage)
                        choices = [control.GetString(index) for index in range(control.GetCount())]
                        inherited = text("Project language ({code})").format(code=fixture.language)
                        check(stage + " native languages exactly match the actual selected voice",
                              choices == [inherited, *declared_languages])
                        language = declared_languages[0]
                        evidence.update(selected_language=language, language_choices=choices)
                        yield from accept_choice(dialog, control, choices.index(language), stage + "_choice",
                                                 assertion, cancel=cancel)

                    press(ord("A"), wx.MOD_CONTROL | wx.MOD_ALT)
                    yield from wait(studio_window, "selected-span Studio opened by native accelerator", 30)
                    studio = studio_window()
                    state["director_modal_stack"] = [studio]
                    script = named(studio, label("script"))
                    discovery_cancel = named(studio, label("studio_cancel"))
                    state["director_voice_discovery_control"] = discovery_cancel
                    yield from wait(lambda: script.IsEnabled() and not discovery_cancel.IsEnabled(),
                                    "Studio voice discovery settled", 30)
                    state.pop("director_voice_discovery_control", None)
                    status = named(studio, text("Audio Studio status and render progress"))
                    yield from open_saved("span_open")
                    yield from select_text("span_source", "selected-span editable source")
                    yield from activate("Voice for selected text...", "span_assign",
                                        "selected-span assignment action")
                    dialog, control = yield from chooser("Voice for selected text", "span_cancel")
                    choices = [control.GetString(i) for i in range(control.GetCount())]
                    eligible = [i for i, value in enumerate(choices)
                                if " — sapi5:" in value and not value.endswith(" — sapi5:default")]
                    check("selected-span chooser exposes a concrete installed SAPI5 voice", bool(eligible))
                    selected_index = eligible[0]
                    selected_label = choices[selected_index]
                    voice = selected_label.rsplit(" — ", 1)[1]
                    declared_languages = list(dict.fromkeys(value.strip()
                        for value in selected_label.rsplit(" — ", 2)[1].split(",") if value.strip()))
                    check("selected concrete voice declares an explicit local language", bool(declared_languages))
                    evidence.update(selected_voice=voice, voice_choice=selected_label, voice_choices=choices)
                    yield from accept_choice(dialog, control, selected_index, "span_cancel_voice", cancel=True)
                    saved_message = text("Project saved, including the original and current reading copy.")
                    check("cancelled selected-span save awaits a fresh completion status",
                          status.GetValue() != saved_message)
                    press(ord("S"), wx.MOD_CONTROL)
                    yield from wait(lambda: script.IsEnabled() and status.GetValue() == saved_message,
                                    "cancelled selected-span ordinary Ctrl+S completed", 30)
                    check("cancelled selected-span choice preserves saved bytes", retain("cancelled") == baseline)
                    # Reopening supplies a fresh ordinary status before the
                    # second cancellation's Save, avoiding reuse of the first
                    # Save-completed status as proof of another save.
                    yield from open_saved("span_after_voice_cancel")
                    yield from select_text("span_language_cancel_source")
                    yield from activate("Voice for selected text...", "span_language_cancel_voice")
                    dialog, control = yield from chooser("Voice for selected text", "span_language_cancel_voice")
                    matches = [i for i in range(control.GetCount()) if control.GetString(i) == selected_label]
                    check("language cancellation begins with the exact selected voice", len(matches) == 1)
                    yield from accept_choice(dialog, control, matches[0], "span_language_cancel_voice_choice")
                    yield from choose_language("span_language_cancel", cancel=True)
                    check("cancelled language save awaits a fresh completion status", status.GetValue() != saved_message)
                    press(ord("S"), wx.MOD_CONTROL)
                    yield from wait(lambda: script.IsEnabled() and status.GetValue() == saved_message,
                                    "cancelled language ordinary Ctrl+S completed", 30)
                    check("cancelled language choice creates no partial annotation",
                          retain("language-cancelled") == baseline)
                    yield from select_text("span_source_again")
                    yield from activate("Voice for selected text...", "span_assign_again")
                    dialog, control = yield from chooser("Voice for selected text", "span_voice")
                    matches = [i for i in range(control.GetCount()) if control.GetString(i) == selected_label]
                    check("same exact local voice remains available for approval", len(matches) == 1)
                    yield from accept_choice(dialog, control, matches[0], "span_voice_choice",
                                             "selected-span concrete local voice")
                    yield from choose_language("span_language", assertion="selected-span explicit language choice")
                    yield from wait(lambda: status.GetValue() == text(
                        "Selected-text voice and language assigned. Save the project to retain them."), "span assignment accepted")
                    assigned = yield from save("assigned", baseline)
                    reopened = StudioController(private_root=library.root).open(fixture.project_path)
                    selected, = reopened.span_voices.selections
                    check("native assignment persists exact source and concrete voice",
                          reopened.draft.source_text == reopened.script == SPAN_VOICE_SOURCE
                          and reopened.voice == "sapi5:default" and reopened.language == fixture.language
                          and selected.voice == voice and selected.language == evidence["selected_language"]
                          and selected.start == SPAN_VOICE_SOURCE.index(SPAN_VOICE_TEXT)
                          and selected.end - selected.start == len(SPAN_VOICE_TEXT))
                    yield from open_saved("span_reopen")
                    check("native reopen retains assigned project bytes", retain("reopened") == assigned)
                    yield from activate("Manage selected-text voices...", "span_manage",
                                        "selected-span manage action")
                    dialog, control = yield from chooser("Manage selected-text voices", "span_remove")
                    expected = f"{selected.start}–{selected.end}: {SPAN_VOICE_TEXT} — {voice} — {selected.language}"
                    matches = [i for i in range(control.GetCount()) if control.GetString(i) == expected]
                    check("reopened native manager exposes exactly the approved source span", len(matches) == 1)
                    evidence["reopened_assignment"] = expected
                    yield from accept_choice(dialog, control, matches[0], "span_remove_choice",
                                             "selected-span reopened assignment")
                    yield from wait(lambda: status.GetValue() == text(
                        "Selected-text voice assignment removed. Save the project."), "span removal accepted")
                    removed = yield from save("removed", assigned)
                    check("native removal preserves every baseline source byte", removed == baseline)
                    yield from open_saved("span_removed_reopen")
                    yield from activate("Manage selected-text voices...", "span_empty")
                    message = text("No selected-text voice overrides are saved.")
                    yield from wait(lambda: modal(text("Manage selected-text voices")) is None
                                    and status.GetValue() == message and wx.Window.FindFocus() == status,
                                    "removed assignment absent after native reopen")
                    mark("span_empty_read")
                    yield from read_source(status, message, "span_empty_read", [message],
                                           "selected-span removal survives reopen")
                    check("reopened removal retains exact baseline bytes", retain("removed-reopened") == baseline)
                    yield from walk(named(studio, label("studio_close")), "span_close")
                    press(wx.WXK_SPACE)
                    yield from wait(lambda: studio_window() is None, "clean span project closes without discard")
                    state["director_modal_stack"] = []
                    evidence.update(status="PASS", source_preserved=True, reopened_by_keyboard=True,
                        routes=["select", "cancel", "assign", "save", "reopen", "remove", "reopen"],
                        language_routes=["cancel", "choose_fixed", "save", "reopen", "remove"])
                    check("native span project artifacts independently prove exact approval and removal",
                          verify_director_span_voices(output, evidence))

                yield from wait(lambda: not frame.working and frame.evidence is not None
                                and frame.evidence.displayed is not None
                                and frame.evidence.displayed.evidence_id == evidence_id, "director initial desktop")
                frame.evidence.note.SetFocus()
                yield from wait(lambda: wx.Window.FindFocus() == frame.evidence.note, "director initial focus")
                check("no initial assistant jobs", not store.identities())
                mark("director_open")
                press(ord("J"), wx.MOD_CONTROL | wx.MOD_ALT)
                yield from wait(lambda: modal(label("assistant")), "native assistant accelerator")
                assistant = modal(label("assistant"))
                state["director_modal_stack"] = [assistant]
                check("actual assistant modal", assistant.IsModal())
                output_field, goal, preview_button, model_button, run_button, review, open_button, close_button = (
                    named(assistant, label(key)) for key in
                    ("output", "goal", "preview", "model", "run", "review", "studio_open", "close"))
                check("review and explicit run boundaries", not review.IsEditable()
                      and not run_button.IsEnabled() and not open_button.IsEnabled())
                yield from walk(output_field, "director_output")
                yield from speech("director_output", [label("output").split(" (")[0]], "assistant output folder")
                yield from paste(output_field, str(destination))
                yield from walk(goal, "director_goal")
                yield from speech("director_goal", [label("goal").split(" — ")[0]], "assistant goal")
                yield from paste(goal, draft)
                yield from walk(preview_button, "director_preview")
                yield from speech("director_preview", [label("preview")], "assistant preview action")
                mark("director_model")
                press(wx.WXK_TAB)
                yield from wait(lambda: wx.Window.FindFocus() == model_button, "Tab reaches optional local model")
                yield from speech("director_model", [label("model")], "optional local model action")
                press(wx.WXK_TAB, wx.MOD_SHIFT)
                yield from wait(lambda: wx.Window.FindFocus() == preview_button, "Shift+Tab returns to preview")
                mark("director_review")
                press(wx.WXK_SPACE)
                yield from wait(lambda: run_button.IsEnabled() and wx.Window.FindFocus() == review,
                                "typed plan reviewed without submission", 30)
                yield from speech("director_review", [label("review")], "assistant review")
                check("preview contains typed planning operation", "audio.plan" in review.GetValue())
                check("review does not submit", not store.identities() and not open_button.IsEnabled())
                no_render()
                yield from walk(run_button, "director_run")
                yield from speech("director_run", [label("run").split(" /")[0]], "explicit run action")
                press(wx.WXK_SPACE)
                yield from wait(lambda: open_button.IsEnabled() and wx.Window.FindFocus() == review
                                and len(store.identities()) == 1, "approved planning job", 30)
                job_id, = store.identities()
                saved = store.load(job_id)
                check("one completed planning-only job", saved["status"] == "complete"
                      and saved["plan"]["steps"][0]["tool"] == "audio.plan"
                      and saved["plan"]["steps"][0]["arguments"]["text"] == original)
                no_render()
                baselines = []
                for index in (1, 2):
                    before_projects = managed.projects()
                    yield from walk(open_button, "director_studio_open_" + str(index))
                    yield from speech("director_studio_open_" + str(index),
                                      [label("studio_open").rstrip(".")], "open Studio " + str(index))
                    press(wx.WXK_SPACE)
                    yield from wait(studio_window, "actual Studio modal " + str(index), 30)
                    studio = studio_window()
                    state["director_modal_stack"].append(studio)
                    script = named(studio, label("script"))
                    plan = named(studio, label("plan"))
                    check("actual editable detached script", studio.IsModal() and script.IsEditable() and script.IsEnabled()
                          and script.GetValue() == original and not plan.IsEditable())
                    discovery_cancel = named(studio, label("studio_cancel"))
                    state["director_voice_discovery_control"] = discovery_cancel
                    yield from wait(lambda: script.IsEnabled() and not discovery_cancel.IsEnabled(),
                                    "Studio voice discovery settled", 30)
                    state.pop("director_voice_discovery_control", None)
                    yield from walk(script, "director_script_" + str(index))
                    yield from speech("director_script_" + str(index), [label("script")],
                                      "Studio editable script " + str(index))
                    # Existing Studio autosave creates the first managed
                    # document after five seconds. Establish a durable clean
                    # baseline explicitly before editing; subsequent autosave
                    # writes recovery, not the primary saved project.
                    press(ord("S"), wx.MOD_CONTROL)
                    yield from wait(lambda: len(managed.projects()) == len(before_projects) + 1,
                                    "one independently saved Studio baseline", 30)
                    projects = managed.projects()
                    additions = [row for row in projects if row not in before_projects]
                    check("independent managed baseline exists", len(additions) == 1
                          and all(row in projects for row in before_projects))
                    _, project_path = additions[0]
                    baseline = StudioController(private_root=library.root).open(project_path)
                    check("baseline preserves original before new edits",
                          baseline.draft.source_text == baseline.script == original and not baseline.dirty)
                    baseline_bytes = project_path.read_bytes()
                    baselines.append((project_path, baseline_bytes))
                    yield from walk(script, "director_edit_" + str(index))
                    expected = edited if index == 1 else retained_edit
                    yield from paste(script, expected)
                    mark("director_plan_" + str(index))
                    press(wx.WXK_RETURN, wx.MOD_CONTROL)
                    yield from wait(lambda: wx.Window.FindFocus() == plan and expected in plan.GetValue(),
                                    "Ctrl+Enter previews the exact detached text")
                    plan_mark = "director_plan_" + str(index)
                    plan_handle = plan.GetHandle()
                    def matched_plan_speech():
                        return director_plan_speech(speech_since(plan_mark), plan_handle, label("plan"))
                    yield from wait(matched_plan_speech, "NVDA speech: Studio read-only plan " + str(index))
                    rows = matched_plan_speech()
                    report.setdefault("speech_assertions", []).append({
                        "name": "Studio read-only plan " + str(index),
                        "required_text": [label("plan").split(";")[0]],
                        "sequences": [r["sequence"] for r in rows],
                        "actual_text": [r["text"] for r in rows],
                        "focus_handle": plan_handle,
                        "focus_name": label("plan"),
                    })
                    no_render()
                    if index == 1:
                        yield from close_choice(studio, "cancel")
                        yield from wait(lambda: studio_window() == studio and script.IsEnabled(),
                                        "Cancel leaves the detached Studio open")
                        check("Cancel preserves the edited script", script.GetValue() == edited)
                        check("Cancel leaves the saved baseline unchanged",
                              project_path.read_bytes() == baseline_bytes and managed.projects() == projects)
                        check("Cancel leaves approved job unchanged", store.load(job_id) == saved)
                        yield from close_choice(studio, "discard")
                    else:
                        yield from close_choice(studio, "save")
                    yield from wait(lambda: studio_window() is None and wx.Window.FindFocus() == review,
                                    "Studio modal returned before next assistant action")
                    state["director_modal_stack"].pop()
                    check("approved job unchanged by detached Studio editing", store.load(job_id) == saved)
                    check("closing does not publish an additional project", managed.projects() == projects)
                    reopened = StudioController(private_root=library.root).open(project_path)
                    check("no production audio in the managed output",
                          reopened.output_dir is not None
                          and not any(path.is_file() for path in reopened.output_dir.rglob("*")))
                    data = project_path.read_bytes()
                    if index == 1:
                        check("Discard leaves committed baseline byte-exact", data == baseline_bytes)
                        check("Discard reopens original rather than uncommitted edit",
                              reopened.draft.source_text == reopened.script == original and not reopened.dirty)
                        evidence = output / "director-discarded-project.json"
                        evidence.write_bytes(data)
                        report["studio_discarded_copy"] = {"artifact": evidence.name,
                            "sha256": sha256(data).hexdigest(), "project_id": reopened.project_id,
                            "baseline_sha256": sha256(baseline_bytes).hexdigest(),
                            "recovery_sidecar_present": project_path.with_name(project_path.name + ".recovery.json").is_file()}
                    else:
                        check("Save commits changed bytes to the second independent baseline",
                              data != baseline_bytes and baselines[0][0] != project_path
                              and baselines[0][0].read_bytes() == baselines[0][1])
                        check("reopened saved copy retains original and separate edit",
                              reopened.draft.source_text == original and reopened.script == retained_edit
                              and not reopened.dirty)
                        evidence = output / "director-saved-project.json"
                        evidence.write_bytes(data)
                        report["studio_saved_copy"] = {"artifact": evidence.name,
                            "sha256": sha256(data).hexdigest(), "project_id": reopened.project_id,
                            "source_preserved": True, "edited_copy_reopened": True}
                check("exactly two independent managed copies", len(managed.projects()) == len(initial_projects) + 2
                      and all(row in managed.projects() for row in initial_projects))
                yield from walk(close_button, "director_close")
                yield from speech("director_close", [label("close")], "assistant close action")
                press(wx.WXK_SPACE)
                yield from wait(lambda: modal(label("assistant")) is None, "assistant closes by keyboard")
                state["director_modal_stack"] = []
                yield from favorite_sequence()
                if args.span_voices:
                    yield from span_voice_sequence()
                check("original research source and evidence unchanged",
                      library.assets.resolve(imported["asset"]).read_bytes() == before_source
                      and library.evidence(workspace, topic) == before_evidence)
                check("final durable planning job unchanged", store.load(job_id) == saved)
                no_render()
                captured = event_reader(events_path)
                check("actual requested NVDA synthesizer identity",
                      any(row["kind"] == event_kind for row in captured)
                      and all(row["pid"] == identity["pid"] and row["synth"] == requested_synth
                              for row in captured if row["kind"] == event_kind))
                check("actual native focus observed",
                      any(row["kind"] == "focus" and row.get("process_id") == os.getpid()
                          for row in captured))
                yield from retire_director_nvda()
                report.update(status="PASS", director_plan_only=True, model_inference="NOT_RUN",
                              production_synthesis="NOT_RUN", studio_close_method="native_save_discard_cancel",
                              studio_save_prompt="PASS")
                gui.ExitMainLoop()
                yield from ()

            driver = director_sequence() if args.journey == "director" else sequence()
            pending = [None]

            def step():
                if failures or report["status"] == "PASS":
                    return
                try:
                    if pending[0] is not None:
                        predicate, label, deadline = pending[0]
                        if predicate():
                            report["checks"].append(label)
                            pending[0] = None
                        elif monotonic() >= deadline:
                            if args.journey == "director" and label == "Studio voice discovery settled":
                                try:
                                    report["voice_discovery_timeout"] = director_voice_discovery_snapshot(
                                        state["director_modal_stack"], waiting_control=state.get(
                                            "director_voice_discovery_control", getattr(predicate, "__self__", None)))
                                except Exception as exc:
                                    report["voice_discovery_timeout"] = {"unavailable": type(exc).__name__}
                            raise TimeoutError(label)
                    if pending[0] is None:
                        predicate, label, seconds = next(driver)
                        pending[0] = predicate, label, monotonic() + seconds
                        if args.journey == "director":
                            print("WAIT: " + ascii(label), flush=True)
                    timers.append(wx.CallLater(120, step))
                except StopIteration:
                    if report["status"] != "PASS":
                        fail("Native sequence ended without its acceptance verdict.")
                except BaseException:
                    fail(traceback.format_exc())

            timers.append(wx.CallLater(300, step))
            limit = 300 if args.journey == "director" else 180
            timers.append(wx.CallLater(limit * 1000, fail, f"NVDA keyboard acceptance exceeded {limit} seconds."))
            try:
                gui.MainLoop()
            finally:
                try:
                    driver.close()
                except BaseException:
                    failures.append("Native scenario cleanup also failed: " + traceback.format_exc())
                for timer in timers:
                    try:
                        timer.Stop()
                    except BaseException:
                        failures.append("Scenario timer cleanup also failed: " + traceback.format_exc())
            report["keyboard_events"] = actions
            report["speech_event_count"] = len([r for r in event_reader(events_path)
                                                if r["kind"] == event_kind])
            if frame is not None:
                frame.cancel_event.set()
                frame.executor.shutdown(wait=True, cancel_futures=True)
                frame.Destroy()
                frame = None
                gui.Yield()
            if support is not None:
                required_modules = ("bootstrap", "carr_library.application",
                                    "carr_library.ui.desktop_app", "carr_library.ui.federated_search")
                if args.journey == "director":
                    required_modules += ("carr_library.ui.assistant_dialog", "carr_library.ui.audio_studio",
                                         "carr_library.assistant.service", "carr_library.assistant.production",
                                         "carr_library.audio.asset_favorites", "carr_library.audio.clips",
                                         "carr_library.audio.managed", "carr_library.audio.studio_document",
                                         "carr_library.ui.audio_clips", "carr_library.ui.clip_labels")
                report["product_module_sha256"] = support.module_origins(mode, required_modules=required_modules)
    except BaseException:
        report["failures"].append(traceback.format_exc())
    finally:
        if support is not None and frame is not None:
            try:
                frame.cancel_event.set()
                frame.executor.shutdown(wait=True, cancel_futures=True)
                frame.Destroy()
                frame = None
                if gui is not None:
                    gui.Yield()
            except BaseException:
                report["failures"].append(traceback.format_exc())
        if capture is not None:
            try:
                if capture_started:
                    support.record_capture_boundary(report, 'end')
                    capture.__exit__(None, None, None)
            except BaseException:
                report["failures"].append(traceback.format_exc())
            try:
                report["loopback_render_audio"] = capture.evidence()
                support.require(capture_started and capture.error is None
                                and capture.packet_count >= 10 and capture.nonzero_packets >= 10
                                and capture.path.is_file(),
                                "The actual research/NVDA flow did not produce non-silent loopback PCM.")
            except BaseException:
                report["failures"].append(traceback.format_exc())
        if sampler is not None:
            try:
                sampler.collect()
            except BaseException:
                report["failures"].append(traceback.format_exc())
        if process is not None:
            try:
                if "before_shutdown" not in report.get("audio_session_diagnostics", {}):
                    report.setdefault("audio_session_diagnostics", {})["before_shutdown"] = (
                        owned_source_support().observe_owned_audio(
                            endpoint['endpoint_id'] if endpoint else None, process))
            except BaseException:
                report["failures"].append(traceback.format_exc())
            try:
                shutdown_support = support if support is not None else owned_source_support()
                shutdown_native = native if support is not None else shutdown_support.native_functions()
                future = retirement.get("future")
                if future is None:
                    report["nvda_shutdown"] = {}
                    shutdown_support.shutdown_owned_nvda(process, shutdown_native, report["nvda_shutdown"])
                else:
                    # Preserve the original live-dispatch receipt and never
                    # send a second quit to an already retired owned process.
                    future.result(timeout=0)
            except BaseException:
                report["failures"].append(traceback.format_exc())
            finally:
                try:
                    from carr_library.audio.capture_process import stop_owned_process
                    stop_owned_process(process)
                except BaseException:
                    report["failures"].append(traceback.format_exc())
        if support is not None and events_path is not None:
            try:
                captured = support.read_events(events_path, complete=True)
                support.require(captured and captured[-1].get("kind") == "observer_stopped"
                                and all(row.get("pid") == process.pid for row in captured),
                                "The owned research observer did not close its exact transcript.")
                support.require(endpoint is None
                    or captured[-1].get("configured_output_device") == endpoint['endpoint_id'],
                    "The actual NVDA configuration changed the selected render endpoint.")
                support.validate_voice(captured[-1], args.ui_language)
                report.update(transcript_sha256=sha256(events_path.read_bytes()).hexdigest(),
                              transcript_records=len(captured))
                support.application_identity(mode, require_uninstalled=mode == "source")
            except BaseException:
                report["failures"].append(traceback.format_exc())
        try:
            resources.close()
        except BaseException:
            report["failures"].append(traceback.format_exc())
        if director_watchdog:
            faulthandler.cancel_dump_traceback_later()
        if report["failures"]:
            report["status"] = "FAIL"
        (output / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                            encoding="utf-8")
        print(json.dumps({"status": report["status"], "checks": len(report["checks"]),
                          "failures": report["failures"], "report": str(output / "result.json")},
                         ensure_ascii=False), flush=True)
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
