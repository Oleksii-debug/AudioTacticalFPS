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
"""
from argparse import ArgumentParser
import ctypes
from ctypes import wintypes
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from types import SimpleNamespace
import traceback
import wave


NVDA_VERSION = "2026.3.2"
QUOTE = "Railway libraries support academic research."
RAW_SOURCE = QUOTE + " Український оригінал залишається незмінним."
DRAFT = "Unsaved NVDA research note remains separate."


def short_quotation_fixture_hit(library, workspace):
    """Retain the same explicit presentation selected by the native Search Center."""
    hit, = library.search(workspace, "Railway", mode="phrase", result_mode="short")
    if hit.quote != QUOTE:
        raise AssertionError("The native short-quotation fixture differs from its exact source sentence.")
    return hit


def read_events(path):
    if not path.is_file():
        return []
    raw = path.read_bytes()
    # A writer may have flushed a prefix while the last record is still being
    # written. Completed malformed records fail; an incomplete tail is retried.
    return [json.loads(line) for line in raw.split(b"\n")[:-1] if line]


def list_item_observed(rows, *, event_kind, process_id, window_handle,
                       caption, item_name, spoken_value):
    """Bind list speech to the real native list and selected item identities."""
    if not caption or not item_name or not spoken_value:
        return False
    scoped = []
    for row in rows:
        focus = row.get("focus", {})
        if (row.get("kind") != event_kind
                or focus.get("process_id") != process_id
                or focus.get("window_handle") != window_handle):
            continue
        lineage = [focus, *focus.get("ancestors", ())]
        if any(obj.get("role") == "LIST" and obj.get("name") == caption
               and obj.get("process_id") == process_id
               and obj.get("window_handle") == window_handle for obj in lineage):
            scoped.append(row)
    # Entering the list and moving to its item can produce separate utterances.
    # Both must belong to this same observed native list, never another window.
    return (any(caption.casefold() in row.get("text", "").casefold() for row in scoped)
            and any(row["focus"].get("role") == "LISTITEM"
                    and row["focus"].get("name") == item_name
                    and spoken_value.casefold() in row.get("text", "").casefold()
                    for row in scoped))


def edit_text_observed(rows, *, event_kind, process_id, window_handle,
                       caption, required):
    """Require the actual edit's captured utterance, not its accessible value."""
    if not caption or not required or any(not part for part in required):
        return False
    text = " ".join(row.get("text", "") for row in rows
                    if row.get("kind") == event_kind
                    and row.get("focus", {}).get("process_id") == process_id
                    and row["focus"].get("window_handle") == window_handle
                    and row["focus"].get("role") == "EDITABLETEXT"
                    and row["focus"].get("name") == caption)
    return all(part.casefold() in text.casefold() for part in required)



def named_edit_speech_observed(rows, *, event_kind, process_id, window_handle, caption):
    """A dialog title or focus event cannot stand in for this edit's own speech."""
    return bool(caption) and any(
        row.get("kind") == event_kind
        and row.get("focus", {}).get("process_id") == process_id
        and row["focus"].get("window_handle") == window_handle
        and row["focus"].get("role") == "EDITABLETEXT"
        and row["focus"].get("name") == caption
        and caption.casefold() in row.get("text", "").casefold()
        for row in rows)



def dialog_caption_speech_observed(rows, *, event_kind, process_id,
                                  window_handle, caption):
    """Require the owned native dialog's actual utterance before reporting focus."""
    if not caption:
        return False
    for row in rows:
        focus = row.get("focus", {})
        if (row.get("kind") != event_kind
                or focus.get("process_id") != process_id
                or caption.casefold() not in row.get("text", "").casefold()):
            continue
        if any(obj.get("role") == "DIALOG" and obj.get("name") == caption
               and obj.get("process_id") == process_id
               and obj.get("window_handle") == window_handle
               for obj in (focus, *focus.get("ancestors", ()))):
            return True
    return False


def native_window_belongs_to(window, owner):
    """Follow only this probe's native parent chain, without adopting a window."""
    if owner is None:
        return False
    for _ in range(32):
        if window == owner:
            return True
        if window is None:
            return False
        window = window.GetParent()
    return False


class NativeModalFailureUnwind:
    """Return from one active native loop per turn, then stop owned callbacks.

    wxMSW EndModal hides its dialog and calls Exit on that dialog's loop. An
    outer modal loop is inactive while a nested reader is open. SetReturnCode
    does not exit a loop; ScheduleExit is applied only to GetActive(), allowing
    each ShowModal stack frame to return before the next owned timer fires.
    """
    def __init__(self, wx, failures, owns, *, maximum_turns=32):
        if type(maximum_turns) is not int or not 1 <= maximum_turns <= 32:
            raise ValueError("Native cleanup requires a bounded turn allowance.")
        self.wx, self.failures, self.owns = wx, failures, owns
        self.timer = None
        self.closed = False
        self.info = dict(started=False, finished=False, main_loop_returned=False,
                         turns=0, maximum_turns=maximum_turns, scheduled_exits=0,
                         stopped_timers=0, attempt_limit_reached=False, errors=[])

    def _error(self, stage, error):
        if len(self.info["errors"]) < 16:
            self.info["errors"].append({"stage": stage,
                "error": (type(error).__name__ + ": " + str(error))[:4096]})

    def _owned_modals(self):
        found, complete = [], True
        try:
            windows = tuple(self.wx.GetTopLevelWindows())
        except BaseException as error:
            self._error("enumerate owned windows", error)
            return found, False
        for window in windows:
            try:
                if (isinstance(window, self.wx.Dialog) and self.owns(window)
                        and window.IsModal()):
                    found.append(window)
            except BaseException as error:
                self._error("identify owned modal", error)
                complete = False
        return found, complete

    def fail(self, reason):
        if self.closed:
            return
        if self.info["started"]:
            if not self.failures or reason != self.failures[0]:
                self._error("additional failure during unwind", reason)
            return
        self.failures.append(reason)
        self.info["started"] = True
        self._turn()

    def _turn(self):
        if self.closed or self.info["finished"]:
            return
        self.timer = None
        if self.info["turns"] >= self.info["maximum_turns"]:
            return
        self.info["turns"] += 1
        modals, complete = self._owned_modals()
        for window in modals:
            try:
                window.SetReturnCode(self.wx.ID_CANCEL)
            except BaseException as error:
                self._error("set owned modal cancellation", error)
        # A failed return-code setter must never prevent the active loop exit.
        observed_active = True
        try:
            active = self.wx.EventLoopBase.GetActive()
        except BaseException as error:
            self._error("observe active native loop", error)
            active, observed_active = None, False
        if active is None and observed_active and complete and not modals:
            self.info["finished"] = True
            return
        if active is not None:
            try:
                active.ScheduleExit(self.wx.ID_CANCEL)
                self.info["scheduled_exits"] += 1
            except BaseException as error:
                self._error("schedule active native loop exit", error)
        if self.info["turns"] >= self.info["maximum_turns"]:
            self.info["attempt_limit_reached"] = True
            self._error("native unwind bound", RuntimeError(
                "The owned native loop stack did not finish within its turn allowance."))
            return
        try:
            self.timer = self.wx.CallLater(25, self._turn)
        except BaseException as error:
            self._error("schedule next owned unwind turn", error)

    def stop(self, timers):
        """Call after MainLoop returns and before Destroy or Yield."""
        self.closed = True
        pending, self.timer = self.timer, None
        for timer in [*timers, *([pending] if pending is not None else [])]:
            try:
                timer.Stop()
                self.info["stopped_timers"] += 1
            except BaseException as error:
                self._error("stop owned timer", error)
        timers.clear()
        self.info["main_loop_returned"] = True
        if self.info["started"]:
            try:
                modals, complete = self._owned_modals()
                self.info["finished"] = (complete and not modals
                    and self.wx.EventLoopBase.GetActive() is None)
            except BaseException as error:
                self._error("verify native loop unwind", error)
            if not self.info["finished"]:
                self._error("verify native loop unwind", RuntimeError(
                    "The owned modal stack did not fully return before teardown."))

def native_caret_line(control):
    # Phoenix returns (success, column, line), not a two-value coordinate pair.
    success, _column, line = control.PositionToXY(control.GetInsertionPoint())
    return line if success else -1


def native_edit_line_actions(control, value):
    """Visit every actual MSW display line once without changing its text."""
    line_count = control.GetNumberOfLines()
    if not 0 < line_count <= 128:
        raise AssertionError("The native fixture has an unexpected line count.")

    def require_line(index):
        if (control.GetValue() != value or control.GetNumberOfLines() != line_count
                or native_caret_line(control) != index):
            raise AssertionError("Native caret reading skipped a line or changed its source.")

    for index in range(line_count):
        require_line(index)
        yield "report", index
        if index + 1 < line_count:
            yield "down", index + 1
    require_line(line_count - 1)



def control_release_observed(rows, *, observer_pid, process_id, window_handle, caption):
    """Require a new real Ctrl-up and NVDA's cleared state at this exact edit."""
    if not caption or type(observer_pid) is not int or observer_pid <= 0:
        return False
    releases = {}
    for row in rows:
        if (row.get("kind") == "control_key_up"
                and row.get("pid") == observer_pid
                and type(row.get("extended")) is bool
                and type(row.get("scan_code")) is int
                and row.get("vk_code") in (0x11, 0xA2, 0xA3)
                and row.get("pressed") is False and row.get("injected") is True
                and row.get("ignored_injected") is False
                and type(row.get("sequence")) is int and row["sequence"] > 0):
            releases[row["sequence"]] = row
        elif row.get("kind") == "control_release":
            original = releases.get(row.get("key_up_sequence"))
            focus = row.get("focus", {})
            modifiers = row.get("modifiers")
            if (original is not None and row.get("pid") == observer_pid
                    and type(row.get("sequence")) is int
                    and row["sequence"] > original["sequence"]
                    and all(row.get(key) == original.get(key)
                            for key in ("pid", "vk_code", "scan_code", "extended"))
                    and modifiers == []
                    and focus.get("process_id") == process_id
                    and focus.get("window_handle") == window_handle
                    and focus.get("role") == "EDITABLETEXT"
                    and focus.get("name") == caption):
                return True
    return False



class SearchFocusObservation:
    """Bounded read-only call observation for one native focus-return failure.

    This is diagnostic evidence only. It does not select, focus, dismiss, delay,
    or substitute any production window or event.
    """
    def __init__(self, functions, snapshot, *, maximum=48):
        self.codes = {function.__code__: name for name, function in functions.items()}
        self.snapshot = snapshot
        self.maximum = maximum
        self.rows = []
        self.errors = []
        self.started = False
        self.stopped = False
        self._hook = self._observe

    def _error(self, error):
        if len(self.errors) < 4:
            self.errors.append((type(error).__name__ + ": " + str(error))[:512])

    def start(self):
        if self.started or self.stopped:
            return
        if sys.getprofile() is not None:
            self._error(RuntimeError("An existing Python call observer is retained."))
            return
        try:
            sys.setprofile(self._hook)
            self.started = True
        except Exception as error:
            self._error(error)

    def sample(self, label, python_frame=None):
        if not self.started or self.stopped or len(self.rows) >= self.maximum:
            return
        try:
            row = self.snapshot(label, python_frame)
            self.rows.append(dict(stage=label, **row))
        except Exception as error:
            self._error(error)

    def _observe(self, python_frame, event, value):
        if self.stopped or event not in ("call", "return"):
            return
        name = self.codes.get(python_frame.f_code)
        if name is not None:
            self.sample(name + ":" + event, python_frame)

    def stop(self):
        if self.stopped:
            return
        self.stopped = True
        # Never remove a different observer installed by another owner.
        try:
            if sys.getprofile() is self._hook:
                sys.setprofile(None)
        except Exception as error:
            self._error(error)

    def report(self):
        return dict(started=self.started, stopped=self.stopped,
                    observations=self.rows, errors=self.errors)


def release_owned_control(wx, simulator, foreground, control, actions):
    """Release only the Ctrl introduced by this probe's preceding chord."""
    focus = wx.Window.FindFocus()
    owner = wx.GetTopLevelParent(focus) if focus is not None else None
    if focus != control or owner is None or foreground() != owner.GetHandle():
        raise RuntimeError("The tested edit does not own native foreground input.")
    if not simulator.KeyUp(wx.WXK_CONTROL):
        raise RuntimeError("Windows did not release the probe's Ctrl modifier.")
    actions.append({"key_up": wx.WXK_CONTROL, "owned_modifier_release": True})



def held_control_observed(rows, *, observer_pid, process_id, window_handle,
                          caption, vk_code, pressed):
    """Link this real key transition to an idle NVDA observing the held Ctrl."""
    controls = (0x11, 0xA2, 0xA3)
    if (not caption or type(observer_pid) is not int or observer_pid <= 0
            or type(pressed) is not bool
            or (pressed and vk_code != 0x11)
            or (not pressed and vk_code not in (0x41, 0x24))):
        return False
    original = {}
    for row in rows:
        if row.get("kind") == "control_chord_key":
            key_matches = (row.get("vk_code") in controls if pressed
                           else row.get("vk_code") == vk_code)
            if (key_matches and row.get("pid") == observer_pid
                    and row.get("pressed") is pressed and row.get("injected") is True
                    and type(row.get("ignored_injected")) is bool
                    and (not pressed or row["ignored_injected"] is False)
                    and type(row.get("scan_code")) is int
                    and type(row.get("extended")) is bool
                    and type(row.get("sequence")) is int and row["sequence"] > 0):
                original[row["sequence"]] = row
        elif row.get("kind") == "control_chord_settled":
            key = original.get(row.get("key_sequence"))
            focus = row.get("focus", {})
            modifiers = row.get("modifiers")
            if (key is not None and row.get("pid") == observer_pid
                    and type(row.get("sequence")) is int
                    and row["sequence"] > key["sequence"]
                    and all(row.get(field) == key.get(field)
                            for field in ("vk_code", "scan_code", "extended", "pressed"))
                    and row.get("ignored_injected") is False
                    and row.get("script_running") is False
                    and row.get("scripts_waiting") is False
                    and isinstance(modifiers, list) and len(modifiers) == 1
                    and isinstance(modifiers[0], list) and len(modifiers[0]) == 2
                    and modifiers[0][0] in controls and modifiers[0][1] is False
                    and focus.get("process_id") == process_id
                    and focus.get("window_handle") == window_handle
                    and focus.get("role") == "EDITABLETEXT"
                    and focus.get("name") == caption):
                return True
    return False


def held_control_chord(wx, simulator, foreground, control, actions, *,
                       key, vk_code, observer_pid, process_id, caption,
                       read_rows, wait, native_complete, label, clock=monotonic):
    """Keep the probe's Ctrl down until the forwarded gesture actually settles."""
    deadline = clock() + 12
    value = control.GetValue()
    attempted, release_attempted, primary = False, False, None

    def require_owner():
        focus = wx.Window.FindFocus()
        owner = wx.GetTopLevelParent(focus) if focus is not None else None
        if focus != control or owner is None or foreground() != owner.GetHandle():
            raise RuntimeError("The tested edit does not own native foreground input.")
        if control.GetValue() != value:
            raise AssertionError("The held native chord changed the exact source value.")

    def remaining():
        seconds = deadline - clock()
        if seconds <= 0:
            raise TimeoutError(label)
        return seconds

    def observed(start, code, pressed, *, complete=False):
        require_owner()
        return ((not complete or native_complete())
                and held_control_observed(read_rows()[start:],
                    observer_pid=observer_pid, process_id=process_id,
                    window_handle=control.GetHandle(), caption=caption,
                    vk_code=code, pressed=pressed))

    try:
        require_owner()
        start = len(read_rows())
        remaining()
        attempted = True
        if not simulator.KeyDown(wx.WXK_CONTROL):
            raise RuntimeError("Windows did not accept the probe's held Ctrl modifier.")
        actions.append({"key_down": wx.WXK_CONTROL, "owned_held_modifier": True})
        yield from wait(lambda: observed(start, 0x11, True),
                        label + " actual NVDA held Ctrl", remaining())
        require_owner()
        start = len(read_rows())
        # Char receives no modifier argument: the owned Ctrl remains physically
        # down throughout NVDA's deferred gesture.send(), including reinjection.
        remaining()
        if not simulator.Char(key):
            raise RuntimeError("Windows did not accept the held native chord.")
        actions.append({"key": key, "held_modifier": wx.WXK_CONTROL})
        yield from wait(lambda: observed(start, vk_code, False, complete=True),
                        label, remaining())
        require_owner()
        if not native_complete():
            raise AssertionError("The forwarded native chord lost its accepted state.")
        start = len(read_rows())
        release_owned_control(wx, simulator, foreground, control, actions)
        release_attempted = True
        yield from wait(lambda: control_release_observed(read_rows()[start:],
                            observer_pid=observer_pid, process_id=process_id,
                            window_handle=control.GetHandle(), caption=caption),
                        label + " actual NVDA Ctrl release", remaining())
        remaining()
        require_owner()
        if not native_complete():
            raise AssertionError("Ctrl release changed the accepted native edit state.")
    except BaseException as error:
        primary = error
        raise
    finally:
        if attempted and not release_attempted:
            # On a failed or closed sequence, release only the modifier that
            # this generator introduced, even if foreground ownership changed.
            try:
                if not simulator.KeyUp(wx.WXK_CONTROL):
                    raise RuntimeError("Windows did not release the probe's owned Ctrl.")
                actions.append({"key_up": wx.WXK_CONTROL,
                                "owned_modifier_release": True, "failure_cleanup": True})
            except BaseException as error:
                if primary is None or isinstance(primary, GeneratorExit):
                    raise
                primary.add_note("Owned Ctrl cleanup failed: " + repr(error))


def close_native_input_sequence(driver, errors):
    """Release any paused owned chord before the existing modal unwind."""
    if driver is None:
        return
    try:
        driver.close()
    except BaseException as error:
        errors.append(type(error).__name__ + ": " + str(error))

def press_nvda_current_line(wx, simulator, foreground, control, actions):
    """Send the pinned desktop NVDA command to this foreground edit only."""
    def require_owner():
        focus = wx.Window.FindFocus()
        owner = wx.GetTopLevelParent(focus) if focus is not None else None
        if focus != control or owner is None or foreground() != owner.GetHandle():
            raise RuntimeError("The tested edit does not own native foreground input.")

    require_owner()
    try:
        if not simulator.KeyDown(wx.WXK_INSERT):
            raise RuntimeError("Windows did not accept the NVDA modifier key.")
        require_owner()
        if not simulator.Char(wx.WXK_UP):
            raise RuntimeError("Windows did not accept the NVDA current-line command.")
    finally:
        # Release the owned modifier even after delivery fails or focus changes.
        if not simulator.KeyUp(wx.WXK_INSERT):
            raise RuntimeError("Windows did not release the NVDA modifier key.")
    actions.append({"key": wx.WXK_UP, "nvda_modifier": wx.WXK_INSERT})



def press_nvda_current_focus(wx, simulator, foreground, control, actions):
    """Ask pinned NVDA to report this actual focused edit through real keys."""
    def require_owner():
        focus = wx.Window.FindFocus()
        owner = wx.GetTopLevelParent(focus) if focus is not None else None
        if focus != control or owner is None or foreground() != owner.GetHandle():
            raise RuntimeError("The tested edit does not own native foreground input.")

    require_owner()
    primary = None
    try:
        if not simulator.KeyDown(wx.WXK_INSERT):
            raise RuntimeError("Windows did not accept the NVDA modifier key.")
        require_owner()
        if not simulator.Char(wx.WXK_TAB):
            raise RuntimeError("Windows did not accept the NVDA report-focus command.")
        require_owner()
    except BaseException as error:
        primary = error
        raise
    finally:
        try:
            if not simulator.KeyUp(wx.WXK_INSERT):
                raise RuntimeError("Windows did not release the NVDA modifier key.")
        except BaseException as error:
            if primary is None:
                raise
            primary.add_note("NVDA modifier release also failed: " +
                             type(error).__name__ + ": " + str(error))
    actions.append({"key": wx.WXK_TAB, "nvda_modifier": wx.WXK_INSERT,
                    "command": "report_current_focus"})


def initial_dialog_edit_speech(wx, simulator, foreground, control, dialog, actions, *,
                               event_kind, process_id, observer_pid, caption,
                               dialog_caption, start, read_rows, wait, clock=monotonic):
    """Keep dialog speech, real focus reporting and edit speech in one 12s budget.

    A long native dialog description can still be in eSpeak's queue when the
    generated edit name has appeared. The normal already-spoken path is retained.
    Otherwise, after the dialog's actual utterance and our opener's cleared Ctrl
    are observed, desktop NVDA+Tab requests the current real focused object's
    speech. It neither changes the synthesizer nor substitutes accessible text.
    """
    deadline = clock() + 12
    window_handle, dialog_handle = control.GetHandle(), dialog.GetHandle()
    value = control.GetValue()

    def remaining():
        seconds = deadline - clock()
        if seconds <= 0:
            raise TimeoutError("NVDA speech: dialog and search input")
        return seconds

    def require_owner():
        focus = wx.Window.FindFocus()
        if (focus != control or wx.GetTopLevelParent(focus) != dialog
                or control.GetHandle() != window_handle
                or dialog.GetHandle() != dialog_handle
                or foreground() != dialog_handle):
            raise RuntimeError("The tested query does not own native foreground input.")
        if control.GetValue() != value:
            raise AssertionError("The focus-report command changed the exact query value.")

    def edit_observed(first):
        require_owner()
        return named_edit_speech_observed(read_rows()[first:], event_kind=event_kind,
            process_id=process_id, window_handle=window_handle, caption=caption)

    def dialog_observed():
        require_owner()
        return dialog_caption_speech_observed(read_rows()[start:], event_kind=event_kind,
            process_id=process_id, window_handle=dialog_handle, caption=dialog_caption)

    yield from wait(dialog_observed, "NVDA speech: actual Search Center dialog", remaining())
    remaining()
    if not edit_observed(start):
        # Ctrl came from this probe's Ctrl+Alt+F opener. Read-only NVDA evidence
        # must acknowledge its real key-up and empty modifier set at this edit.
        released_at = len(read_rows())
        release_owned_control(wx, simulator, foreground, control, actions)
        def released():
            require_owner()
            return control_release_observed(read_rows()[released_at:],
                observer_pid=observer_pid, process_id=process_id,
                window_handle=window_handle, caption=caption)
        yield from wait(released, "NVDA speech: query opener modifiers released", remaining())
        remaining()
        if not edit_observed(start):
            reported_at = len(read_rows())
            press_nvda_current_focus(wx, simulator, foreground, control, actions)
            yield from wait(lambda: edit_observed(reported_at),
                            "NVDA speech: reported actual query focus", remaining())
    remaining()
    require_owner()
    if not dialog_observed() or not edit_observed(start):
        raise AssertionError("The exact dialog and query speech were not retained.")
    return [row for row in read_rows()[start:] if row.get("kind") == event_kind
            and row.get("focus", {}).get("process_id") == process_id]


def start_nvda(root, profile, log, requested_synth):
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
    (profile / "nvda.ini").write_text(
        "[general]\n"
        "language = en\n"
        "showWelcomeDialogAtStartup = False\n"
        "saveConfigurationOnExit = False\n"
        "[update]\n"
        "autoCheck = False\n"
        "startupNotification = False\n"
        "[development]\n"
        "enableScratchpadDir = True\n"
        "[speech]\n"
        f"synth = {requested_synth}\n"
        "[[espeak]]\n"
        "rate = 100\n"
        "volume = 100\n"
        "[keyboard]\n"
        "speakTypedCharacters = False\n"
        "speakTypedWords = False\n",
        encoding="utf-8")
    process = subprocess.Popen([str(executable), "--minimal", "--no-sr-flag",
                                "--config-path=" + str(profile),
                                "--log-file=" + str(log), "--log-level=12"])
    events_path = profile / "resonance-speech.jsonl"
    deadline = monotonic() + 40
    try:
        while monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(f"Owned NVDA exited during startup: {process.returncode}.")
            ready = [row for row in read_events(events_path) if row["kind"] == "ready"]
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
                return process, events_path, ready[0]
            sleep(0.1)
        raise TimeoutError("NVDA did not start its speech observer within 40 seconds.")
    except BaseException:
        # Startup ownership was not established. Stop this process handle only,
        # without sending NVDA's global quit command to any unrelated process.
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=15)
        raise


def stop_owned_nvda(process):
    """Use NVDA's normal WM_QUIT route only for this process's actual window."""
    if process.poll() is not None:
        raise RuntimeError(f"Owned NVDA exited before normal shutdown: {process.returncode}.")
    user32 = ctypes.windll.user32
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL
    try:
        handle = user32.FindWindowW("wxWindowClassNR", "NVDA")
        owner = wintypes.DWORD()
        if (not handle or not user32.GetWindowThreadProcessId(handle, ctypes.byref(owner))
                or owner.value != process.pid):
            raise RuntimeError("The live NVDA window is not owned by this acceptance process.")
        # This is the same normal shutdown message used by the pinned NVDA
        # --quit command, with the target PID checked before dispatch.
        if not user32.PostMessageW(handle, 0x0012, 0, 0):
            raise RuntimeError("Owned NVDA did not accept its normal shutdown message.")
        process.wait(timeout=15)
        if process.returncode != 0:
            raise RuntimeError(f"Owned NVDA shutdown returned {process.returncode}.")
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=15)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--nvda-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ui-language", choices=("en", "uk"), default="en")
    parser.add_argument("--source", type=Path)
    parser.add_argument("--speech-output", choices=("espeak", "text"), default="espeak",
                        help="text observes actual NVDA-generated text with its bundled No speech driver; it does not qualify audio")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    requested_synth = "espeak" if args.speech_output == "espeak" else "silence"
    event_kind = "synth_speech" if args.speech_output == "espeak" else "generated_speech"
    report = {"status": "FAIL", "ui_language": args.ui_language,
              "nvda_ui_language": "en", "manual_listening": "NOT_RUN",
              "physical_audio": "NOT_RUN", "physical_keyboard": "NOT_RUN",
              "asr_inference": "NOT_RUN", "asr_timing_quality": "NOT_RUN",
              "private_asr_engines": "NOT_RUN",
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
    focus_observer = None
    try:
        if sys.platform != "win32":
            raise RuntimeError("This acceptance requires actual Windows.")
        if args.source is not None:
            args.source = args.source.resolve()
            sys.path[:0] = [str(args.source / "src"), str(args.source)]
        import wx
        import carr_library.application as app_module
        import carr_library.ui.desktop_app as desktop_module
        import carr_library.ui.federated_search as federated_module
        import carr_library.ui.checked_list_accessibility as checked_module
        import carr_library.ui.academic_library_dialog as academic_module
        import carr_library.ui.word_citations_dialog as word_module
        import carr_library.ui.ocr_model_manager as ocr_module
        import carr_library.ui.search_panel as search_module
        import carr_library.ui.evidence_panel as evidence_module
        import carr_library.ui.workspace_shell as shell_module
        import carr_library.ui.topic_panel as topic_module
        import carr_library.ui.research_actions as actions_module
        import carr_library.ui.transcription_dialog as transcription_module
        import carr_library.ui.transcription_labels as transcription_labels_module
        import carr_library.ui.transcription_subtitle_editor as subtitle_module
        import carr_library.transcription_subtitles as subtitle_model
        import carr_library.ui.reading_desk as reading_module
        import carr_library.reader.reading_desk as reading_model
        import carr_library.reader.reading_state as reading_state_module
        import carr_library.ui.reading_shortcuts as reading_shortcuts_module
        from carr_library.citations.bibliography_workbench import BibliographyWorkbench, StylePreview
        from carr_library.extract.ocr_model_store import OcrModelStore
        from carr_library.application import LibraryApp
        from carr_library.ui.desktop_app import DesktopFrame

        checkout = Path(__file__).resolve().parents[2]
        modules = (app_module, desktop_module, federated_module, checked_module,
                   academic_module, word_module, ocr_module, search_module,
                   evidence_module, shell_module, topic_module, actions_module,
                   transcription_module, transcription_labels_module, subtitle_module, subtitle_model,
                   reading_module, reading_model, reading_state_module, reading_shortcuts_module)
        origins = {m.__name__: {"path": str(Path(m.__file__).resolve()),
                   "sha256": sha256(Path(m.__file__).read_bytes()).hexdigest()} for m in modules}
        if args.source is None and any(Path(v["path"]).is_relative_to(checkout) for v in origins.values()):
            raise AssertionError("Installed acceptance imported application code from the checkout.")
        for name, origin in origins.items():
            expected = (args.source or checkout) / "src" / Path(*name.split(".")).with_suffix(".py")
            if sha256(expected.read_bytes()).hexdigest() != origin["sha256"]:
                raise AssertionError("Executed application module differs from the candidate: " + name)
        report.update(python=sys.version, windows=platform.platform(), wx=wx.version(),
                      source_override=str(args.source) if args.source else None, origins=origins,
                      source_bound_modules=len(origins))
        process, events_path, identity = start_nvda(args.nvda_root.resolve(), output / "profile",
                                                  output / "nvda.log", requested_synth)
        report["nvda"] = identity
        report["nvda_profile_sha256"] = sha256((output / "profile" / "nvda.ini").read_bytes()).hexdigest()
        report["observer_sha256"] = sha256(Path(identity["observer_path"]).read_bytes()).hexdigest()
        failures = report["failures"]
        timers = []
        marks = {}
        actions = []
        state = {}

        unwind = NativeModalFailureUnwind(wx, failures,
            lambda window: native_window_belongs_to(window, frame))
        report["failure_cleanup"] = unwind.info

        driver = None

        def fail(reason):
            if focus_observer is not None:
                focus_observer.sample("failure-before-owned-unwind")
            # A timeout occurs outside the paused generator. Close it before
            # unwinding dialogs so its owned modifier is released immediately.
            close_native_input_sequence(driver, report.setdefault("input_cleanup_errors", []))
            unwind.fail(reason)

        class ProbeApp(wx.App):
            def OnExceptionInMainLoop(self):
                fail(traceback.format_exc())
                return False

        gui = ProbeApp(False)
        simulator = wx.UIActionSimulator()
        foreground = ctypes.windll.user32.GetForegroundWindow
        foreground.restype = ctypes.c_void_p


        get_native_focus = ctypes.windll.user32.GetFocus
        get_native_focus.restype = wintypes.HWND

        def focus_window(window):
            if window is None:
                return None
            try:
                return dict(handle=int(window.GetHandle() or 0),
                            name=str(window.GetName())[:256],
                            class_name=type(window).__name__,
                            shown=bool(window.IsShown()),
                            enabled=bool(window.IsEnabled()),
                            deleting=bool(window.IsBeingDeleted()),
                            is_note=window is frame.evidence.note,
                            is_frame=window is frame)
            except (AttributeError, RuntimeError) as error:
                return dict(unavailable=(type(error).__name__ + ": " + str(error))[:256])

        def focus_snapshot(label, python_frame):
            # Read only the explicitly observed production call's local scope.
            slots = {}
            if python_frame is not None:
                if python_frame.f_code is federated_module.FederatedSearchActions.open.__code__:
                    slots = python_frame.f_locals
                elif (python_frame.f_back is not None
                      and python_frame.f_back.f_code is federated_module.FederatedSearchActions.open.__code__):
                    slots = python_frame.f_back.f_locals
            window = state.get("center")
            row = dict(monotonic=monotonic(), process_id=os.getpid(),
                       native_focus=int(get_native_focus() or 0),
                       foreground=int(foreground() or 0),
                       actual_focus=focus_window(wx.Window.FindFocus()),
                       expected_note=focus_window(frame.evidence.note),
                       captured_focus=focus_window(slots.get("focus")),
                       captured_focus_available="focus" in slots,
                       captured_library_is_current=(slots.get("library") is frame.library
                                                    if "library" in slots else None),
                       captured_scope_is_current=(slots.get("active") == frame.active
                                                  if "active" in slots else None),
                       working=bool(frame.working), busy=bool(frame.busy),
                       closing=bool(getattr(frame, "_closing", False)),
                       center=focus_window(window))
            if label == "destroy:return":
                # Observe the following native turn without changing focus or
                # adding a wait. stop() makes this queued callback inert.
                wx.CallAfter(lambda: focus_observer.sample("after-owned-destroy-queue"))
            return row

        focus_observer = SearchFocusObservation({
            "open": federated_module.FederatedSearchActions.open,
            "show": federated_module.NativeSearchCenter.show,
            "close": federated_module.NativeSearchCenter._close,
            "destroy": federated_module.NativeSearchCenter._destroyed,
        }, focus_snapshot)

        def check(name, condition):
            if not condition:
                raise AssertionError(name)
            report["checks"].append(name)
            print("PASS: " + name, flush=True)

        def speech_since(mark):
            return [row for row in read_events(events_path)[marks[mark]:]
                    if row["kind"] == event_kind
                    and row.get("focus", {}).get("process_id") == os.getpid()]

        def mark(name):
            marks[name] = len(read_events(events_path))

        def spoken(mark_name, required):
            text = " ".join(row["text"] for row in speech_since(mark_name))
            return all(part.casefold() in text.casefold() for part in required)

        def affirmative_checked(mark_name):
            # A "not checked" utterance must never satisfy the checked oracle.
            return any(re.search(r"\bchecked\b",
                                 re.sub(r"\bnot\s+checked\b", "", row["text"].casefold()))
                       for row in speech_since(mark_name))

        def named_edit_observed(control, expected, mark_name=None):
            rows = speech_since(mark_name) if mark_name is not None else read_events(events_path)
            return named_edit_speech_observed(rows, event_kind=event_kind,
                process_id=os.getpid(), window_handle=control.GetHandle(), caption=expected)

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
            "help_button": "Search help (F1)" if en else "Довідка про пошук (F1)",
            "help": "Search help" if en else "Довідка про пошук",
            "help_text": (
                "Check the libraries to search. Space checks or unchecks a focused library. "
                "Results retain their source library; quotations can be saved only to its topics."
                if en else
                "Позначте бібліотеки для пошуку. Пробіл вмикає або вимикає позначку вибраної бібліотеки. "
                "Результати зберігають зв’язок із джерельною бібліотекою; цитати можна зберігати лише в її темах."),
            "results": "Search results with library and verification status" if en else "Результати пошуку з бібліотекою та станом перевірки",
            "details": "Selected source details, excerpt and verification status" if en else "Відомості про джерело, уривок і стан перевірки",
            "context": "Verified original source context" if en else "Перевірений контекст оригінального джерела",
            "quote": "Copy quotation" if en else "Копіювати цитату",
            "operation_status": "Library operation status" if en else "Стан операцій бібліотеки",
            # The evidence editor currently uses these same English labels in both locales.
            "note": "Research note (editable)",
            "transcription_sources": ("Selected sources; prepared jobs show retained relative input names" if en else
                                      "Вибрані джерела; підготовлені завдання показують збережені відносні назви файлів"),
            "transcription_jobs": "Saved local transcription jobs" if en else "Збережені завдання локального розпізнавання",
            "transcription_outputs": ("Outputs accepted after receipt and byte verification" if en else
                                      "Результати, підтверджені перевіркою квитанції та байтів"),
            "transcription_status": ("Transcription operation status and measured progress" if en else
                                     "Стан розпізнавання та фактичний перебіг обробки"),
            "subtitle_cues": "Timed subtitle cues" if en else "Сегменти субтитрів із часовими мітками",
            "subtitle_text": "Subtitle text" if en else "Текст сегмента субтитрів",
            "subtitle_status": "Subtitle editor status" if en else "Стан редактора субтитрів",
            "reader_location": ("Current source location and verification status" if en else
                                "Поточне місце в джерелі та стан перевірки"),
            "reader_source": ("Full source page or text segment" if en else
                              "Повна сторінка або фрагмент тексту джерела"),
            "reader_status": "Reading operation status" if en else "Стан операції читання",
        }

        # Each yielded condition is bounded independently; modal windows run
        # their real native event loops while wx timers drive subsequent keys.
        def wait(predicate, label, timeout=12):
            yield (predicate, label, timeout)

        def speech(mark_name, parts, label, *, observed=None):
            yield from wait(lambda: spoken(mark_name, parts)
                            and (observed is None or observed()), "NVDA speech: " + label)
            rows = speech_since(mark_name)
            report.setdefault("speech_assertions", []).append({
                "name": label, "required_text": parts,
                "sequences": [r["sequence"] for r in rows],
                "actual_text": [r["text"] for r in rows],
            })

        with TemporaryDirectory(prefix="resonance-nvda-fixture-") as temporary:
            root = Path(temporary)
            library = LibraryApp(root / "library")
            workspace = library.create_workspace("NVDA synthetic library")
            topic = library.create_topic(workspace, "NVDA synthetic topic")
            imported = library.add_text(workspace, "NVDA source title", RAW_SOURCE,
                                        authors=("NVDA synthetic author",), language="en")
            hit = short_quotation_fixture_hit(library, workspace)
            evidence_id = library.save_hit(workspace, topic, hit.ref, hit.revision, "Saved note.")
            before_evidence = library.evidence(workspace, topic)
            before_source = library.assets.resolve(imported["asset"]).read_bytes()
            academic = academic_module.AcademicController(library, workspace)
            reference = academic.create({"title": "NVDA bibliography source", "authors": ("Олена",)})
            reference_snapshot = academic.export(identity=reference.id, format="csl-json", include_notes=False)
            style_preview = StylePreview(workspace, reference.id,
                sha256(reference_snapshot.encode("utf-8")).hexdigest(),
                "apa", "en-US", "literal", (reference.title,), None)
            workbench = BibliographyWorkbench(academic)
            class TranscriptionFixtureService:
                """Read-only presentation fixtures; no ASR worker or runtime exists here."""
                def __init__(self):
                    self.library_root, self.calls = library.root, []
                    self.identity = "f" * 32
                    self.job = self.library_root / subtitle_model.DIRECTORY / self.identity
                    (self.job / "logs").mkdir(parents=True)
                    (self.job / "inputs").mkdir()
                    (self.job / "results").mkdir()
                    self.input = self.job / "inputs" / "NVDA retained source.wav"
                    with wave.open(str(self.input), "wb") as audio:
                        audio.setnchannels(1)
                        audio.setsampwidth(2)
                        audio.setframerate(16000)
                        audio.writeframes(bytes(64000))
                    self.input_bytes = self.input.read_bytes()
                    self.output = self.job / "results" / "NVDA transcript.json"
                    # These cues are authored fixture text, not recognition of the silence.
                    transcript = dict(duration=2, text="First NVDA subtitle cue Second NVDA subtitle cue",
                        segments=[dict(start=0, end=1, text="First NVDA subtitle cue"),
                                  dict(start=1, end=2, text="Second NVDA subtitle cue")])
                    self.output_bytes = json.dumps(transcript, ensure_ascii=False).encode("utf-8")
                    self.output.write_bytes(self.output_bytes)
                    self.value = dict(id=self.identity, title="NVDA transcription fixture",
                        settings=transcription_module.validate_settings(dict(language="en",
                            output_json=True, output_txt=False, output_srt=False, output_vtt=False)),
                        runtime_manifest_sha256=sha256(b"UI fixture: no runtime").hexdigest(),
                        inputs=[dict(relative=self.input.name, path="inputs/" + self.input.name,
                            bytes=len(self.input_bytes), sha256=sha256(self.input_bytes).hexdigest())])
                    self.summary = dict(run_id="e" * 32, results_root=str(self.output.parent),
                        completion_sha256=sha256(b"UI fixture: no ASR receipt claim").hexdigest(),
                        input_count=1, output_count=1,
                        outputs=[dict(path=self.output.name, format="json", source_indexes=[0],
                            bytes=len(self.output_bytes), sha256=sha256(self.output_bytes).hexdigest())])

                def _check(self, identity, cancelled):
                    if identity != self.identity or cancelled():
                        raise RuntimeError("Synthetic transcription fixture scope changed.")

                def _job(self, identity):
                    self._check(identity, lambda: False)
                    return self.job

                def jobs(self, *, cancelled):
                    self._check(self.identity, cancelled)
                    self.calls.append("jobs")
                    return (dict(id=self.identity, title=self.value["title"], inputs=1),)

                def definition(self, identity, *, verify_inputs, cancelled):
                    self._check(identity, cancelled)
                    if verify_inputs is not False:
                        raise AssertionError("UI observation must not start input or engine admission.")
                    self.calls.append("definition")
                    return deepcopy(self.value)

                def completed(self, identity, *, cancelled):
                    self._check(identity, cancelled)
                    if (self.input.read_bytes() != self.input_bytes
                            or self.output.read_bytes() != self.output_bytes):
                        raise AssertionError("The synthetic observation fixture changed.")
                    self.calls.append("completed")
                    return deepcopy(self.summary)

            transcription_service = TranscriptionFixtureService()
            subtitle_project = subtitle_model.from_verified(transcription_service,
                transcription_service.identity, transcription_service.output.name)
            subtitle_path = root / "nvda-saved-subtitles.json"
            subtitle_path.write_bytes(subtitle_model._bytes(subtitle_project))
            subtitle_saved = subtitle_model.load_project(subtitle_path)
            fixture_files = (transcription_service.input, transcription_service.output, subtitle_path)
            fixture_hashes = {path: sha256(path.read_bytes()).hexdigest() for path in fixture_files}
            transcription_service.calls.clear()
            frame = DesktopFrame(library, ui_language=args.ui_language)
            frame._open_workspace(workspace, topic)
            frame.SetSize((1180, 980))
            gui.SetTopWindow(frame)
            frame.Show()
            frame.Raise()


            def secondary_scope():
                if frame.library is not library or frame.active != (workspace, topic):
                    raise RuntimeError("The live research scope changed before opening a native checklist.")

            def dialog_action(key, factory):
                def show():
                    secondary_scope()
                    dialog = factory()
                    state[key + "_dialog"] = dialog
                    try:
                        return dialog.ShowModal()
                    finally:
                        dialog.Destroy()
                return show

            def check_dialog(key, show, find_dialog, get_control, *, cancel_result):
                # These are actual production dialogs over isolated fixture
                # metadata. We only change local selections and then cancel;
                # no Word operation, import, approval or model install is run.
                state[key + "_closed"] = False
                def present():
                    if unwind.closed or unwind.info["started"]:
                        return
                    try:
                        state[key + "_return"] = show()
                    except BaseException:
                        fail(traceback.format_exc())
                    finally:
                        state[key + "_closed"] = True
                wx.CallAfter(present)
                yield from wait(lambda: find_dialog() is not None
                                and find_dialog().IsShown(), key + " native dialog")
                dialog = find_dialog()
                control = get_control(dialog)
                check(key + " uses its actual checked-state provider",
                      isinstance(control, wx.CheckListBox)
                      and bool(getattr(control, "_research_checked_accessible", None)))
                for _ in range(24):
                    if wx.Window.FindFocus() == control:
                        break
                    previous = wx.Window.FindFocus()
                    press(wx.WXK_TAB)
                    yield from wait(lambda: wx.Window.FindFocus() != previous,
                                    key + " native Tab focus delivery", 3)
                check(key + " checklist is reachable by Tab", wx.Window.FindFocus() == control)
                press(wx.WXK_HOME)
                yield from wait(lambda: control.GetSelection() == 0, key + " first native item")
                check(key + " has no automatic first-item approval", not control.IsChecked(0))
                item_name = control.GetString(0)
                for checked in (True, False):
                    phase = key + ("_checked" if checked else "_unchecked")
                    mark(phase)
                    press(wx.WXK_SPACE)
                    yield from wait(lambda: control.IsChecked(0) == checked,
                                    key + " Space updates the owned native value")
                    yield from speech(phase, ["checked" if checked else "not checked"],
                                      key + (" checked" if checked else " unchecked"))
                    if checked:
                        yield from wait(lambda: affirmative_checked(phase),
                                        key + " affirmative checked announcement")
                    check(key + " NVDA sees the exact item and checked state " + str(checked),
                          any(row["focus"]["role"] == "CHECKBOX"
                              and row["focus"]["name"] == item_name
                              and ("CHECKED" in row["focus"]["states"]) == checked
                              for row in speech_since(phase)))
                check(key + " selection returns to its original unchecked state",
                      tuple(control.GetCheckedItems()) == ())
                press(wx.WXK_ESCAPE)
                yield from wait(lambda: state[key + "_closed"], key + " native Escape")
                check(key + " closes without an operation or approval",
                      state[key + "_return"] == cancel_result)
                report.setdefault("checklist_dialogs", []).append(key)

            def present_observed_dialog(key, show):
                state[key + "_closed"] = False
                def present():
                    if unwind.closed or unwind.info["started"]:
                        return
                    try:
                        state[key + "_return"] = show()
                    except BaseException:
                        fail(traceback.format_exc())
                    finally:
                        state[key + "_closed"] = True
                wx.CallAfter(present)

            def tab_to(control, key):
                check(key + " target is enabled", control.IsEnabled())
                for _ in range(64):
                    if wx.Window.FindFocus() == control:
                        break
                    previous = wx.Window.FindFocus()
                    press(wx.WXK_TAB)
                    yield from wait(lambda: wx.Window.FindFocus() != previous,
                                    key + " native Tab delivery", 3)
                check(key + " target is reachable by Tab", wx.Window.FindFocus() == control)

            def enter_observed_control(control, key):
                mark(key)
                if wx.Window.FindFocus() == control:
                    press(wx.WXK_TAB, wx.MOD_SHIFT)
                    yield from wait(lambda: wx.Window.FindFocus() != control,
                                    key + " leaves the control with Shift+Tab", 3)
                yield from tab_to(control, key)

            def observe_list(control, key, caption, spoken_value, *, index=0):
                yield from enter_observed_control(control, key)
                # Home cancels NVDA's pending speech. If the native first row is
                # already selected, it creates no new selection event to read.
                if control.GetSelection() != 0:
                    press(wx.WXK_HOME)
                yield from wait(lambda: control.GetSelection() == 0, key + " first native item")
                for target in range(1, index + 1):
                    press(wx.WXK_DOWN)
                    yield from wait(lambda target=target: control.GetSelection() == target,
                                    key + " native item selection")
                item_name = control.GetString(index)
                yield from wait(lambda: list_item_observed(speech_since(key), event_kind=event_kind,
                    process_id=os.getpid(), window_handle=control.GetHandle(), caption=caption,
                    item_name=item_name, spoken_value=spoken_value),
                    key + " NVDA observes the actual list caption and focused item")
                yield from speech(key, [caption, spoken_value], key + " list and selected row")

            def read_edit_text(control, key, caption, parts, label):
                # release-2026.3.2 caps both selection announcements at 512
                # characters. Its No speech driver also has no Say All index
                # callbacks. NVDA+Up reads the first native caret line. Each
                # following real Down invokes NVDA's caret_moveByLine script,
                # which reads that new line without repeating the NVDA command.
                # https://github.com/nvaccess/nvda/blob/release-2026.3.2/source/globalCommands.py
                check(key + " reading starts on the intended edit",
                      wx.Window.FindFocus() == control)
                before = control.GetValue()
                chord = dict(observer_pid=process.pid, process_id=os.getpid(),
                             caption=caption, read_rows=lambda: read_events(events_path), wait=wait)
                yield from held_control_chord(wx, simulator, foreground, control, actions,
                    key=ord("A"), vk_code=0x41, **chord,
                    native_complete=lambda: control.GetStringSelection() == before
                        and control.GetSelection()[0] == 0,
                    label=key + " full native selection")
                check(key + " caret reading keeps the intended edit focused",
                      wx.Window.FindFocus() == control)
                yield from held_control_chord(wx, simulator, foreground, control, actions,
                    key=wx.WXK_HOME, vk_code=0x24, **chord,
                    native_complete=lambda: control.GetSelection() == (0, 0),
                    label=key + " native caret returns to source start")
                check(key + " native selection and caret keep the exact field value",
                      control.GetValue() == before)
                deadline = monotonic() + 12

                def remaining():
                    seconds = deadline - monotonic()
                    if seconds <= 0:
                        raise TimeoutError("NVDA speech: " + label)
                    return seconds

                check(key + " modifier release preserves the exact field and caret",
                      wx.Window.FindFocus() == control and control.GetValue() == before
                      and control.GetSelection() == (0, 0))
                mark(key)

                def scoped_rows(mark_name):
                    return [row for row in speech_since(mark_name)
                            if row.get("focus", {}).get("window_handle") == control.GetHandle()
                            and row["focus"].get("role") == "EDITABLETEXT"
                            and row["focus"].get("name") == caption
                            and row.get("text", "").strip()]

                for action, index in native_edit_line_actions(control, before):
                    check(key + " caret traversal keeps the intended edit focused",
                          wx.Window.FindFocus() == control)
                    if action == "report":
                        line_key = key + f"_line_{index}"
                        if index == 0:
                            mark(line_key)
                            press_nvda_current_line(wx, simulator, foreground, control, actions)
                        yield from wait(lambda: bool(scoped_rows(line_key)),
                                        key + f" NVDA reports native line {index}", remaining())
                    else:
                        check(key + " native Down keeps the exact field value",
                              control.GetValue() == before)
                        previous = control.GetInsertionPoint()
                        mark(key + f"_line_{index}")
                        press(wx.WXK_DOWN)
                        yield from wait(lambda: wx.Window.FindFocus() == control
                            and control.GetInsertionPoint() > previous
                            and native_caret_line(control) == index,
                            key + " Down advances exactly one native caret line", remaining())
                yield from wait(lambda: edit_text_observed(speech_since(key),
                    event_kind=event_kind, process_id=os.getpid(),
                    window_handle=control.GetHandle(), caption=caption, required=parts),
                    "NVDA speech from the intended edit: " + label, remaining())
                yield from speech(key, parts, label)
                check(key + " native reading stops on the last line with the exact field value",
                      wx.Window.FindFocus() == control and control.GetValue() == before
                      and native_caret_line(control) == control.GetNumberOfLines() - 1)

            def observe_edit(control, key, caption, *, value=None):
                yield from enter_observed_control(control, key)
                yield from speech(key, [caption], key + " editable-text control name")
                check(key + " NVDA names the actual focused edit",
                      named_edit_observed(control, caption, key))
                if value is not None:
                    check(key + " retains the expected content", control.GetValue() == value)
                    yield from read_edit_text(control, key + "_text", caption, [value],
                                              key + " native text")

            def show_transcription_fixture():
                secondary_scope()
                return transcription_module.show_transcription(frame, service=transcription_service,
                    on_ready=lambda view: state.__setitem__("transcription_view", view))

            def show_saved_subtitles():
                secondary_scope()
                view = subtitle_module.SubtitleDialog(frame, subtitle_saved[0], frame=frame,
                    private_root=library.root, guard=secondary_scope)
                state["subtitles_view"] = view
                view.controller.accept_open(subtitle_path, subtitle_saved)
                return view.show()

            def sequence():
                yield from wait(lambda: not frame.working and frame.evidence is not None
                                and frame.evidence.displayed is not None
                                and frame.evidence.displayed.evidence_id == evidence_id,
                                "initial evidence load")
                # The real load operation already focuses its native status edit.
                # Inspect the reader's captured name and spoken text, not SetName.
                yield from wait(lambda: named_edit_observed(frame.status, captions["operation_status"]),
                                "NVDA names the actual library operation status")
                mark("initial_note")
                frame._restore_note_focus()
                frame.evidence.note.SetValue(DRAFT)
                # Set one initial focus anchor. Every later navigation and
                # activation is an OS keyboard event, not a handler invocation.
                frame.evidence.note.SetFocus()
                yield from wait(lambda: wx.Window.FindFocus() == frame.evidence.note,
                                "initial unsaved research note")
                yield from speech("initial_note", [captions["note"]], "editable research note name")
                check("NVDA names the actual editable evidence field",
                      named_edit_observed(frame.evidence.note, captions["note"], "initial_note"))
                focus_observer.start()
                focus_observer.sample("before-search-accelerator")
                mark("open")
                press(ord("F"), wx.MOD_CONTROL | wx.MOD_ALT)
                yield from wait(lambda: modal(captions["center"]), "Search Center accelerator")
                center = state["center"] = modal(captions["center"])
                query = named(center, captions["query"])
                libraries = named(center, captions["libraries"])
                results = named(center, captions["results"])
                details = named(center, captions["details"])
                check("native accelerator opens the production Search Center", center.IsModal())
                yield from wait(lambda: wx.Window.FindFocus() == query, "initial query focus")
                rows = yield from initial_dialog_edit_speech(
                    wx, simulator, foreground, query, center, actions,
                    event_kind=event_kind, process_id=os.getpid(), observer_pid=process.pid,
                    caption=captions["query"], dialog_caption=captions["center"],
                    start=marks["open"], read_rows=lambda: read_events(events_path), wait=wait)
                report.setdefault("speech_assertions", []).append({
                    "name": "dialog and search input",
                    "required_text": [captions["center"], captions["query"]],
                    "sequences": [r["sequence"] for r in rows],
                    "actual_text": [r["text"] for r in rows],
                })
                check("NVDA names the actual Search Center query field",
                      named_edit_observed(query, captions["query"], "open"))
                # The long guidance is explicitly opened, rather than repeated
                # automatically before each returned result announcement.
                help_button = named(center, captions["help_button"])
                mark("search_help_button")
                press(wx.WXK_TAB, wx.MOD_SHIFT)
                yield from wait(lambda: wx.Window.FindFocus() == libraries,
                                "help navigation passes the original library control")
                press(wx.WXK_TAB, wx.MOD_SHIFT)
                yield from wait(lambda: wx.Window.FindFocus() == help_button,
                                "Shift+Tab reaches the appended native Help button")
                yield from speech("search_help_button", [captions["help"]],
                                  "native Search Center Help button", observed=lambda: any(
                    row.get("focus", {}).get("role") == "BUTTON"
                    and row["focus"].get("window_handle") == help_button.GetHandle()
                    and row["focus"].get("name") == captions["help_button"]
                    for row in speech_since("search_help_button")))
                press(wx.WXK_TAB)
                yield from wait(lambda: wx.Window.FindFocus() == libraries,
                                "Help Tab preserves the original first control")
                press(wx.WXK_TAB)
                yield from wait(lambda: wx.Window.FindFocus() == query,
                                "Help navigation returns to the original query")
                mark("search_help")
                press(wx.WXK_F1)
                yield from wait(lambda: modal(captions["help"]) is not None,
                                "F1 opens the actual native search guidance")
                help_dialog = modal(captions["help"])
                help_reader = named(help_dialog, captions["help"])
                yield from wait(lambda: wx.Window.FindFocus() == help_reader,
                                "search guidance starts in its labelled native reader")
                yield from speech("search_help", [captions["help"]], "native search guidance reader",
                    observed=lambda: named_edit_observed(help_reader, captions["help"], "search_help"))
                check("native search guidance retains every original instruction",
                      not help_reader.IsEditable() and help_reader.GetValue() == captions["help_text"])
                mark("search_help_return")
                press(wx.WXK_ESCAPE)
                yield from wait(lambda: modal(captions["help"]) is None
                                and wx.Window.FindFocus() == query,
                                "Escape from search guidance restores its exact query")
                # This is automatic focus speech: no report-focus fallback is
                # used for either help dismissal or the later result return.
                yield from speech("search_help_return", [captions["query"]],
                                  "automatic query speech after search help",
                    observed=lambda: named_edit_observed(query, captions["query"], "search_help_return"))
                mark("libraries")
                press(wx.WXK_TAB, wx.MOD_SHIFT)
                yield from wait(lambda: wx.Window.FindFocus() == libraries, "Shift+Tab to libraries")
                press(wx.WXK_HOME)
                yield from speech("libraries", ["NVDA synthetic library"], "selected source library")
                check("the current library alone starts checked", list(libraries.GetCheckedItems()) == [0])
                mark("unchecked")
                press(wx.WXK_SPACE)
                yield from wait(lambda: not libraries.IsChecked(0), "Space unchecks source")
                yield from speech("unchecked", ["not checked"], "unchecked source state")
                check("NVDA observes an actual unchecked checkbox item",
                      any(row["focus"]["role"] == "CHECKBOX"
                          and "CHECKED" not in row["focus"]["states"]
                          for row in speech_since("unchecked")))
                mark("checked")
                press(wx.WXK_SPACE)
                yield from wait(lambda: libraries.IsChecked(0), "Space checks source")
                yield from speech("checked", ["checked"], "checked source state")
                yield from wait(lambda: affirmative_checked("checked"),
                                "NVDA explicitly announces the checked state")
                check("NVDA observes the actual checked checkbox state",
                      any(row["focus"]["role"] == "CHECKBOX"
                          and "CHECKED" in row["focus"]["states"]
                          for row in speech_since("checked")))
                press(wx.WXK_TAB)
                yield from wait(lambda: wx.Window.FindFocus() == query, "Tab returns to query")
                type_query("Railway")
                yield from wait(lambda: query.GetValue() == "Railway", "typed query")
                mark("results")
                press(wx.WXK_RETURN)
                yield from wait(lambda: not frame.working and results.GetCount() == 1
                                and wx.Window.FindFocus() == results, "source search and result focus", 20)
                yield from speech("results", ["NVDA source title", "NVDA synthetic author"], "source result identity")
                mark("details")
                press(wx.WXK_TAB)
                yield from wait(lambda: wx.Window.FindFocus() == details, "Tab to source details")
                yield from speech("details", [captions["details"]], "read-only details name")
                check("NVDA names the actual read-only source details field",
                      named_edit_observed(details, captions["details"], "details"))
                check("details contain the exact immutable quotation", hit.quote in details.GetValue())
                check("source details are native read-only text", not details.IsEditable())
                yield from read_edit_text(details, "excerpt", captions["details"], [QUOTE],
                                          "exact quotation in native details")
                press(wx.WXK_TAB)
                yield from wait(lambda: isinstance(wx.Window.FindFocus(), wx.Button), "Tab to source context")
                mark("context")
                press(wx.WXK_SPACE)
                yield from wait(lambda: modal(captions["context"]), "fresh original context", 20)
                context = modal(captions["context"])
                reader = next(child for child in context.GetChildren() if isinstance(child, wx.TextCtrl))
                yield from wait(lambda: wx.Window.FindFocus() == reader, "context reading focus")
                yield from speech("context", [captions["context"]], "original context window",
                    observed=lambda: named_edit_observed(reader, captions["context"], "context"))
                check("NVDA names the actual original-context reader",
                      named_edit_observed(reader, captions["context"], "context"))
                check("original context is unmodified and read-only", RAW_SOURCE in reader.GetValue() and not reader.IsEditable())
                yield from read_edit_text(reader, "context_text", captions["context"],
                                          [QUOTE, "Український оригінал"],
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
                press(wx.WXK_SPACE)
                yield from wait(lambda: not frame.working and wx.Window.FindFocus() == results,
                                "verified copy completes and restores selected result", 20)
                if not wx.TheClipboard.Open():
                    raise RuntimeError("Native clipboard could not be opened for verification.")
                try:
                    clipboard = wx.TextDataObject()
                    copied = wx.TheClipboard.GetData(clipboard)
                    actual = clipboard.GetText() if copied else ""
                    report["clipboard_verification"] = {
                        "available": bool(copied), "expected_length": len(hit.quote),
                        "actual_length": len(actual),
                        "expected_sha256": sha256(hit.quote.encode("utf-8")).hexdigest(),
                        "actual_sha256": sha256(actual.encode("utf-8")).hexdigest(),
                    }
                    check("native copy publishes the exact source quotation",
                          copied and actual == hit.quote == QUOTE)
                finally:
                    wx.TheClipboard.Close()
                yield from speech("copy", ["NVDA source title"], "result after copying source")
                focus_observer.sample("before-owned-search-escape")
                mark("close")
                press(wx.WXK_ESCAPE)
                yield from wait(lambda: modal(captions["center"]) is None
                                and wx.Window.FindFocus() == frame.evidence.note,
                                "Escape restores the original unsaved editor")
                focus_observer.sample("original-note-returned")
                focus_observer.stop()
                check("unsaved note and active source scope are preserved",
                      frame.evidence.note.GetValue() == DRAFT and frame._dirty()
                      and frame.active == (workspace, topic))
                check("source bytes and saved evidence remain exact",
                      library.assets.resolve(imported["asset"]).read_bytes() == before_source
                      and library.evidence(workspace, topic) == before_evidence)
                yield from speech("close", [DRAFT], "original unsaved research note")
                _, _, import_dialog, _, _, _ = academic_module._native_types()
                import_preview = academic.preview(json.dumps([{
                    "type": "document", "title": "NVDA import preview source",
                    "author": [{"literal": "Олена"}]
                }], ensure_ascii=False).encode("utf-8"), "csl-json")
                yield from check_dialog("bibliography_import",
                    dialog_action("bibliography_import",
                        lambda: import_dialog(frame, academic, import_preview)),
                    lambda: state.get("bibliography_import_dialog"),
                    lambda dialog: dialog.entries, cancel_result=wx.ID_CANCEL)
                yield from check_dialog("word_references",
                    dialog_action("word_references",
                        lambda: word_module.create_word_citation_dialog(
                            frame, workbench, style_preview,
                            executor=frame.executor, guard=secondary_scope)),
                    lambda: state.get("word_references_dialog"),
                    lambda dialog: dialog.references, cancel_result=wx.ID_CANCEL)
                pinpoint_title = word_module.dialog_translator(frame, word_module.WORD_UK)(
                    "Recheck changed Word pinpoints")
                pinpoint_review = SimpleNamespace(
                    labels=("NVDA individual pinpoint source",),
                    explanation="Synthetic source occurrence for native checkbox acceptance.")
                yield from check_dialog("word_pinpoints",
                    lambda: word_module._review_pinpoint_rows(wx, frame, pinpoint_review),
                    lambda: modal(pinpoint_title), lambda dialog: dialog.pinpoints,
                    cancel_result=False)
                yield from check_dialog("ocr_models",
                    dialog_action("ocr_models",
                        lambda: ocr_module.create_ocr_model_manager(
                            frame, OcrModelStore(root / "empty-ocr-packs"), executor=frame.executor)),
                    lambda: state.get("ocr_models_dialog"),
                    lambda dialog: dialog.entries, cancel_result=wx.ID_CANCEL)
                check("cancelled checklist dialogs preserve the original draft and source evidence",
                      frame.evidence.note.GetValue() == DRAFT
                      and library.evidence(workspace, topic) == before_evidence
                      and library.assets.resolve(imported["asset"]).read_bytes() == before_source
                      and tuple(academic.list()) == (reference,))
                # Only the existing read-only service seam is synthetic. Both
                # dialogs, GUI job scheduling, keyboard actions and NVDA observations are real.
                present_observed_dialog("transcription", show_transcription_fixture)
                yield from wait(lambda: state.get("transcription_view") is not None
                    and state["transcription_view"].dialog.IsShown()
                    and not state["transcription_view"].session.busy and not frame.working
                    and len(state["transcription_view"].rows) == 1,
                    "transcription fixture jobs reach the actual production dialog")
                transcription = state["transcription_view"]
                check("transcription is the owned production modal",
                      transcription.dialog.IsModal() and transcription.dialog.GetParent() is frame)
                yield from observe_list(transcription.jobs_list, "transcription_jobs",
                    captions["transcription_jobs"], "NVDA transcription fixture")
                yield from tab_to(transcription.buttons["load"], "transcription_review")
                press(wx.WXK_SPACE)
                yield from wait(lambda: not transcription.session.busy and not frame.working
                    and transcription.current_job == transcription_service.identity,
                    "native Review settles the immutable synthetic definition")
                yield from observe_list(transcription.source_list, "transcription_sources",
                    captions["transcription_sources"], "NVDA retained source")
                check("reviewed source settings stay frozen and Start has no runtime",
                      all(not field.IsEnabled() for field in transcription.fields.values())
                      and not transcription.buttons["start"].IsEnabled()
                      and not hasattr(transcription_service, "run"))
                yield from tab_to(transcription.buttons["verify"], "transcription_verify")
                press(wx.WXK_SPACE)
                yield from wait(lambda: not transcription.session.busy and not frame.working
                    and transcription.summary == transcription_service.summary,
                    "native Verify presents only the synthetic service result")
                yield from observe_list(transcription.outputs, "transcription_outputs",
                    captions["transcription_outputs"], "NVDA transcript")
                yield from observe_edit(transcription.status, "transcription_status",
                    captions["transcription_status"])
                check("transcription status remains a real read-only edit",
                      not transcription.status.IsEditable() and bool(transcription.status.GetValue()))
                press(wx.WXK_ESCAPE)
                yield from wait(lambda: state["transcription_closed"] and not frame.working,
                                "normal Escape closes the settled transcription modal")
                check("transcription observation performed only list, review and verify",
                      state["transcription_return"] == wx.ID_CLOSE
                      and transcription_service.calls == ["jobs", "definition", "completed"])

                present_observed_dialog("subtitles", show_saved_subtitles)
                yield from wait(lambda: state.get("subtitles_view") is not None
                    and state["subtitles_view"].dialog.IsShown(), "actual saved-subtitle modal")
                subtitles = state["subtitles_view"]
                check("saved subtitle fixture opens clean in the production editor",
                      subtitles.dialog.IsModal() and subtitles.dialog.GetParent() is frame
                      and not subtitles.controller.dirty and subtitles.cues.GetCount() == 2)
                yield from observe_list(subtitles.cues, "subtitle_cues",
                    captions["subtitle_cues"], "Second NVDA subtitle cue", index=1)
                check("native cue selection updates actual editor fields and last-cue actions",
                      subtitles.index == 1 and not subtitles.buttons["merge"].IsEnabled()
                      and subtitles.fields["text"].GetValue() == subtitle_saved[0]["cues"][1]["text"])
                yield from observe_edit(subtitles.fields["text"], "subtitle_text",
                    captions["subtitle_text"], value="Second NVDA subtitle cue")
                yield from observe_edit(subtitles.status, "subtitle_status",
                    captions["subtitle_status"], value="Cue 2 of 2." if en else "Сегмент 2 із 2.")
                check("subtitle status remains native read-only and selection leaves no draft",
                      not subtitles.status.IsEditable() and not subtitles._pending_fields()
                      and not subtitles.controller.dirty)
                press(wx.WXK_ESCAPE)
                yield from wait(lambda: state["subtitles_closed"] and not frame.working,
                                "normal Escape closes the clean saved-subtitle modal")
                check("subtitle observation returns normally without discarding or saving",
                      state["subtitles_return"] == wx.ID_CLOSE
                      and not subtitles.controller.dirty
                      and subtitles.controller.project == subtitle_saved[0])
                check("transcription observations preserve fixture bytes and research evidence",
                      all(sha256(path.read_bytes()).hexdigest() == digest
                          for path, digest in fixture_hashes.items())
                      and frame.evidence.note.GetValue() == DRAFT and frame._dirty()
                      and frame.active == (workspace, topic)
                      and library.evidence(workspace, topic) == before_evidence
                      and library.assets.resolve(imported["asset"]).read_bytes() == before_source)
                report["transcription_observation"] = (
                    "production dialog accessibility over manually authored local service fixtures; "
                    "no recognition, inference, receipt qualification or timing-quality claim")

                # Open the standalone production Reading Desk through its actual
                # main-window accelerator. Its optional native chooser is driven
                # with keys; no reader factory, job or handler is replaced.
                def main_owns_native_focus():
                    focus = wx.Window.FindFocus()
                    return (focus is not None and wx.GetTopLevelParent(focus) is frame
                            and foreground() == frame.GetHandle())
                yield from wait(main_owns_native_focus,
                                "normal subtitle close restores main-window keyboard focus")
                yield from wait(lambda: not frame.working and frame.book.GetPage(1).ready
                    and frame.book.GetPage(1).workspace == workspace,
                    "Books and Collections is ready for the source reader")
                reader_title = "Read book — NVDA source title"
                mark("reader_open")
                press(ord("R"), wx.MOD_CONTROL)
                yield from wait(lambda: modal(reader_title) is not None
                    or modal("Read a book") is not None, "Ctrl+R opens the actual source-reading route")
                chooser = modal("Read a book")
                if chooser is not None:
                    pending_windows, lists = [chooser], []
                    while pending_windows:
                        current = pending_windows.pop()
                        if isinstance(current, wx.ListBox):
                            lists.append(current)
                        pending_windows.extend(current.GetChildren())
                    check("source chooser contains one actual native list", len(lists) == 1)
                    source_list = lists[0]
                    check("source chooser retains the single exact fixture book",
                          source_list.GetCount() == 1 and "NVDA source title" in source_list.GetString(0))
                    yield from tab_to(source_list, "reader_source_choice")
                    press(wx.WXK_HOME)
                    yield from wait(lambda: source_list.GetSelection() == 0,
                                    "native keys select the retained source book")
                    press(wx.WXK_RETURN)
                yield from wait(lambda: modal(reader_title) is not None,
                                "the selected source opens in Reading Desk")
                reader = modal(reader_title)
                check("Reading Desk is the owned production modal",
                      reader.IsModal() and reader.GetParent() is frame)
                source_text = named(reader, captions["reader_source"])
                source_location = named(reader, captions["reader_location"])
                reader_status = named(reader, captions["reader_status"])
                yield from wait(lambda: source_text.GetValue() == RAW_SOURCE
                    and wx.Window.FindFocus() == source_text and not frame.working,
                    "Reading Desk displays and focuses the exact original source")
                yield from speech("reader_open", [captions["reader_source"], QUOTE],
                                  "standalone reader source caption and original text")
                check("NVDA names the actual standalone source edit",
                      named_edit_observed(source_text, captions["reader_source"], "reader_open"))
                check("all Reading Desk text controls remain read-only",
                      all(not control.IsEditable() for control in
                          (source_location, source_text, reader_status)))
                yield from observe_edit(source_location, "reader_location", captions["reader_location"])
                check("reading location retains the selected title and author",
                      "NVDA source title" in source_location.GetValue()
                      and "NVDA synthetic author" in source_location.GetValue())
                yield from read_edit_text(source_location, "reader_location_text", captions["reader_location"],
                                          ["source title", "synthetic author"],
                                          "standalone reader location metadata")
                yield from observe_edit(source_text, "reader_source_return", captions["reader_source"])
                yield from read_edit_text(source_text, "reader_exact_text", captions["reader_source"],
                                          [QUOTE, "Український оригінал"],
                                          "standalone reader original English and Ukrainian text")
                check("reader text selection leaves the original native value exact",
                      source_text.GetValue() == RAW_SOURCE)
                yield from observe_edit(reader_status, "reader_status", captions["reader_status"])
                yield from read_edit_text(reader_status, "reader_status_text", captions["reader_status"],
                                          ["Source location loaded", "resume saved"],
                                          "standalone reader completed operation status")
                press(wx.WXK_ESCAPE)
                yield from wait(lambda: modal(reader_title) is None and not frame.working,
                                "normal Escape closes Reading Desk")
                resume = reading_state_module.ReadingState(library.root).resume(workspace, imported["edition"])
                check("source reading preserves the unsaved note, source scope and exact evidence",
                      resume is not None and resume.edition == imported["edition"] and resume.index == 1
                      and frame.evidence.note.GetValue() == DRAFT and frame._dirty()
                      and frame.active == (workspace, topic)
                      and library.evidence(workspace, topic) == before_evidence
                      and library.assets.resolve(imported["asset"]).read_bytes() == before_source)
                report["reading_desk_observation"] = (
                    "actual Ctrl+R source reading, native location/source/status names and captured NVDA text; "
                    "original source and unsaved research note retained")
                report["word_automation"] = "NOT_RUN"
                report["checklist_approvals_and_installs"] = "NOT_RUN"
                captured = read_events(events_path)
                check("observed text came from the owned NVDA and the requested bundled driver",
                      all(row["pid"] == identity["pid"] and row["synth"] == requested_synth
                          for row in captured if row["kind"] == event_kind))
                check("NVDA observed the application's actual native focus objects",
                      any(row["kind"] == "focus" and row.get("process_id") == os.getpid()
                          for row in captured))
                report["status"] = "PASS"
                gui.ExitMainLoop()
                yield from ()

            driver = sequence()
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
                            raise TimeoutError(label)
                    if pending[0] is None:
                        predicate, label, seconds = next(driver)
                        pending[0] = predicate, label, monotonic() + seconds
                    timers.append(wx.CallLater(120, step))
                except StopIteration:
                    if report["status"] != "PASS":
                        fail("Native sequence ended without its acceptance verdict.")
                except BaseException:
                    fail(traceback.format_exc())

            timers.append(wx.CallLater(300, step))
            timers.append(wx.CallLater(180000, fail, "NVDA keyboard acceptance exceeded 180 seconds."))
            try:
                gui.MainLoop()
            finally:
                focus_observer.sample("main-loop-returned")
                focus_observer.stop()
                report["search_focus_return"] = focus_observer.report()
                close_native_input_sequence(driver, report.setdefault("input_cleanup_errors", []))
                unwind.stop(timers)
                if unwind.info["errors"] and not failures:
                    failures.append("Owned native cleanup failed; see failure_cleanup.")
            report["keyboard_events"] = actions
            report["speech_event_count"] = len([r for r in read_events(events_path)
                                                if r["kind"] == event_kind])
            if frame is not None:
                frame.cancel_event.set()
                frame.executor.shutdown(wait=True, cancel_futures=True)
                frame.Destroy()
                frame = None
                gui.Yield()
    except BaseException:
        report["failures"].append(traceback.format_exc())
    finally:
        if process is not None:
            try:
                stop_owned_nvda(process)
            except BaseException:
                report["failures"].append(traceback.format_exc())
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
