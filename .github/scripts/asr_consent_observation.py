"""Observe the real production Yes/No consent before package or model acquisition.

This diagnostic calls the unchanged TranscriptionDialog._package_consent on
native wx parents, using the same production translation helpers. It never
installs/selects a package, creates a transcription session, or invokes a model.
The only permitted input is Enter while the actual focused, owned default No
button is visible/enabled. That must return False from the original production method.
"""
from __future__ import annotations

import argparse
from hashlib import sha1
import importlib
import json
import os
from pathlib import Path
import struct
import sys
import threading
import time
import traceback
import unittest

PRODUCT_COMMIT = "07f1712f026d988db9acd3caed99e48546377743"
PRODUCT_TREE = "c2f84aaa3fe827dcdca22d765f7210260ad31315"
UTILITY_BLOB = "d711d12033fe9950f001c1239fd858828ed44fee"
ASR_HELPER_BLOB = "0522bdee5a35cda282ff79e4d0d707c3e8d33ed7"
SOURCE_BLOBS = {
    "ui/transcription_dialog.py": "715e22afce948ae1331f65ff1c678ecd9cc42a21",
    "ui/transcription_labels.py": "6c8ff7df394486d4bba0242f63db42ffbaa0ed0b",
    "ui/research_actions.py": "3da9fefe70ee7c872a0f7c659ddbc388e56305d7",
    "ui/studio_dialog_language.py": "7b36b90dd7da4b5cae2bda8e794068ec53f5e066",
}
MESSAGE = ("Install and register this local recognition package for this library? "
           "Start recognition separately after reviewing a prepared job.")
MAX_DESCENDANTS = 128


def held_source(path, expected):
    raw = path.read_bytes()
    if len(raw) > 262144:
        raise ValueError("Diagnostic source exceeds its fixed bound.")
    canonical = raw.replace(b"\r\n", b"\n")
    observed = sha1(b"blob " + str(len(canonical)).encode("ascii") + b"\0" + canonical).hexdigest()
    if observed != expected:
        raise ValueError("The fixed production or native utility source changed.")
    return canonical


def loaded_snapshot(path, expected):
    source = held_source(path, expected)
    namespace = {"__name__": "resonance_consent_observation_support", "__file__": str(path)}
    exec(compile(source, str(path), "exec"), namespace)
    return namespace


def default_no(snapshot, expected_pid):
    """Admit only the actual focused default No in the owned production dialog."""
    if (snapshot.get("pid") != expected_pid or snapshot.get("class_name") != "#32770"
            or snapshot.get("foreground") != snapshot.get("hwnd")
            or snapshot.get("visible") is not True or snapshot.get("enabled") is not True
            or snapshot.get("observation_errors")
            or any(row.get("foreign_process") for row in snapshot.get("descendants", []))):
        return None
    buttons = [row for row in snapshot.get("descendants", [])
               if row.get("class_name") == "Button"
               and row.get("pid") == expected_pid
               and row.get("root") == snapshot.get("hwnd")
               and row.get("visible") is True and row.get("enabled") is True]
    # The actual wx TaskDialog observed on Windows2022 has nested native
    # Buttons with control ID zero: outer GetDlgItem(IDYES/IDNO) returns zero.
    # Keep the ordinary IDNO path, and admit that observed shape only when
    # its two exact original Yes/No captions and native default style agree.
    matches = [row for row in buttons if row.get("control_id") == 7]
    if not matches and len(buttons) == 2 and all(row.get("control_id") == 0 for row in buttons):
        yes = [row for row in buttons if row.get("title") in ("&Yes", "Yes")]
        no = [row for row in buttons if row.get("title") in ("&No", "No")]
        if len(yes) == len(no) == 1 and yes[0]["hwnd"] != no[0]["hwnd"]:
            matches = no
    if (len(matches) != 1 or matches[0].get("hwnd") != snapshot.get("focus")
            or type(matches[0].get("style")) is not int
            or matches[0]["style"] & 0xF != 1):  # BS_DEFPUSHBUTTON
        return None
    return matches[0]["hwnd"]


def native_snapshot(native, dialog):
    """Read only same-PID descendants. Every title/class is bounded."""
    c, w, user = native.c, native.w, native.user
    user.GetParent.argtypes, user.GetParent.restype = [w.HWND], w.HWND
    user.GetDlgCtrlID.argtypes, user.GetDlgCtrlID.restype = [w.HWND], c.c_int
    user.GetWindowLongPtrW.argtypes, user.GetWindowLongPtrW.restype = [w.HWND, c.c_int], c.c_ssize_t
    callback_type = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    user.EnumChildWindows.argtypes, user.EnumChildWindows.restype = [w.HWND, callback_type, w.LPARAM], w.BOOL

    def one(window):
        pid = native.process_id(window)
        row = {"hwnd": int(window), "pid": pid}
        if pid != os.getpid():
            row["foreign_process"] = True
            return row
        row.update(
            class_name=native.text(window, class_name=True)[:128],
            title=native.text(window)[:512],
            control_id=int(user.GetDlgCtrlID(window)),
            parent=int(user.GetParent(window) or 0),
            owner=int(user.GetWindow(window, 4) or 0),
            root=int(user.GetAncestor(window, 2) or 0),
            root_owner=int(user.GetAncestor(window, 3) or 0),
            visible=bool(user.IsWindowVisible(window)),
            enabled=bool(user.IsWindowEnabled(window)),
            style=int(user.GetWindowLongPtrW(window, -16)),
        )
        return row

    root = one(dialog)
    if root["pid"] != os.getpid():
        raise AssertionError("Do not inspect a foreign dialog.")
    descendants, errors = [], []

    @callback_type
    def observe(window, _):
        try:
            if len(descendants) >= MAX_DESCENDANTS:
                errors.append("descendant_limit")
                return False
            descendants.append(one(window))
            return True
        except BaseException as error:
            errors.append(type(error).__name__ + ": " + str(error)[:500])
            return False

    user.EnumChildWindows(dialog, observe, 0)
    root.update(
        foreground=int(user.GetForegroundWindow() or 0),
        focus=int(native.focus() or 0),
        direct_yes=int(user.GetDlgItem(dialog, 6) or 0),
        direct_no=int(user.GetDlgItem(dialog, 7) or 0),
        descendants=descendants,
        observation_errors=errors,
    )
    return root


def run(arguments, report, persist):
    if (sys.platform != "win32" or sys.version_info[:3] != (3, 11, 9)
            or struct.calcsize("P") != 8 or not sys.flags.isolated or not sys.flags.ignore_environment):
        raise RuntimeError("Use the isolated 64-bit hosted Windows CPython 3.11.9.")
    source = arguments.product.resolve(strict=True) / "src"
    package = source / "carr_library"
    for relative, expected in SOURCE_BLOBS.items():
        held_source(package / relative, expected)
    utility = loaded_snapshot(arguments.utility, UTILITY_BLOB)
    helper = loaded_snapshot(arguments.asr_helper, ASR_HELPER_BLOB)
    sys.path.insert(0, str(source))
    module = importlib.import_module("carr_library.ui.transcription_dialog")
    labels = importlib.import_module("carr_library.ui.transcription_labels")
    for relative in SOURCE_BLOBS:
        imported = importlib.import_module("carr_library." + relative[:-3].replace("/", "."))
        if Path(imported.__file__).resolve() != (package / relative).resolve():
            raise AssertionError("The real consent/localization import escaped the fixed product checkout.")
    import wx
    if tuple(wx.VERSION[:3]) != (4, 2, 4):
        raise AssertionError("Use the same pinned wxPython 4.2.4 as the installed GUI.")
    report.update(python=sys.version, wx=wx.version(), source_commit=PRODUCT_COMMIT,
                  source_tree=PRODUCT_TREE, utility_git_blob=UTILITY_BLOB,
                  asr_helper_git_blob=ASR_HELPER_BLOB, production_blobs=SOURCE_BLOBS)
    native, gui, simulator = utility["NativeWindows"](), wx.App(False), wx.UIActionSimulator()
    gui.SetExitOnFrameDelete(False)
    native.user.IsWindow.argtypes, native.user.IsWindow.restype = [native.w.HWND], native.w.BOOL
    done = threading.Event()
    timers = []
    owned = []
    started = time.monotonic()
    report["locales"] = {}

    def watchdog():
        if not done.wait(55):
            report.setdefault("errors", []).append("Consent observation exceeded its bounded process deadline.")
            report["status"], report["owned_cleanup"] = "FAIL", "NOT_CONFIRMED"
            persist()
            os._exit(4)  # Failure only; never substitutes a successful modal return.

    threading.Thread(target=watchdog, daemon=True, name="consent-observation-watchdog").start()

    def locale(index):
        language = ("en", "uk")[index]
        row = {"status": "FAIL", "snapshots": [], "errors": [], "keys": [],
               "consent_returned": False, "owned_cleanup": "NOT_CONFIRMED"}
        report["locales"][language] = row
        frame = wx.Frame(None, title="Resonance")
        frame.ui_language = language
        tr = labels.transcription_translator(frame)
        parent = wx.Dialog(frame, title=tr("Local speech transcription"), size=(680, 220))
        owned.extend((frame, parent))
        view = module.TranscriptionDialog.__new__(module.TranscriptionDialog)
        view.wx, view.frame, view.dialog, view._t = wx, frame, parent, tr
        frame.Show()
        title = tr("Local recognition package")
        deadline = time.monotonic() + 20
        state = {"returned": False, "input_sent": False, "last": None, "timed_out": False,
                 "handles": [int(frame.GetHandle()), int(parent.GetHandle())]}

        def poll():
            if state["returned"]:
                return
            try:
                handle = native.chooser(parent.GetHandle(), title)
                if handle:
                    if int(handle) not in state["handles"]:
                        state["handles"].append(int(handle))
                    snapshot = native_snapshot(native, handle)
                    snapshot["elapsed_seconds"] = round(time.monotonic() - started, 3)
                    try:
                        buttons = helper["native_consent_buttons"](native, handle)
                        snapshot["original_helper_readiness"] = bool(buttons)
                        snapshot["original_helper_buttons"] = None if buttons is None else list(map(int, buttons))
                    except BaseException as error:
                        snapshot["original_helper_error"] = type(error).__name__ + ": " + str(error)[:500]
                    comparable = {key: value for key, value in snapshot.items() if key != "elapsed_seconds"}
                    if comparable != state["last"]:
                        if len(row["snapshots"]) < 8:
                            row["snapshots"].append(snapshot)
                        else:
                            row["snapshots"][-1] = snapshot
                            row["intermediate_snapshots_omitted"] = row.get("intermediate_snapshots_omitted", 0) + 1
                        state["last"] = comparable
                        persist()
                    no = default_no(snapshot, os.getpid())
                    if no and not state["input_sent"]:
                        # Recheck the exact live focus/foreground just before the one permitted key.
                        native.require_foreground(handle)
                        if native.focus() != no:
                            raise AssertionError("The default No control lost native focus.")
                        if not simulator.Char(wx.WXK_RETURN):
                            raise RuntimeError("Windows refused the actual default-No Enter key.")
                        state["input_sent"] = True
                        row["keys"].append({"key": "ENTER", "hwnd": int(handle),
                                            "focus": int(no), "action": "actual_default_No_only"})
                        persist()
                if time.monotonic() >= deadline and not state["timed_out"]:
                    state["timed_out"] = True
                    row["errors"].append("The original 20-second consent observation deadline expired.")
                    persist()
                if not state["timed_out"]:
                    timers.append(wx.CallLater(25, poll))
            except BaseException:
                row["errors"].append(traceback.format_exc()[-8192:])
                persist()

        def invoke():
            timers.append(wx.CallLater(25, poll))
            try:
                result = module.TranscriptionDialog._package_consent(view, MESSAGE)
                state["returned"], row["consent_returned"], row["result"] = True, True, result
                if result is not False or not state["input_sent"]:
                    raise AssertionError("The unchanged production consent did not return the actual selected No.")
                if row["errors"]:
                    raise AssertionError("Native observation errors cannot produce PASS.")
                row["status"] = "PASS"
            except BaseException:
                row["errors"].append(traceback.format_exc()[-8192:])
            finally:
                state["returned"] = True
                if parent.IsModal():
                    parent.EndModal(wx.ID_CANCEL)
                persist()

        def show_parent():
            wx.CallAfter(invoke)
            try:
                parent.ShowModal()
            finally:
                parent.Destroy()
                frame.Destroy()
            cleanup_deadline = time.monotonic() + 3
            def after_destroy():
                live = [handle for handle in state["handles"] if native.user.IsWindow(handle)]
                row["remaining_owned_windows"] = live
                if live and time.monotonic() < cleanup_deadline:
                    timers.append(wx.CallLater(25, after_destroy))
                    return
                if live:
                    row["status"] = "FAIL"
                    row["errors"].append("The exact diagnostic-owned windows did not finish destruction.")
                else:
                    row["owned_cleanup"] = "PASS"
                persist()
                if row["status"] == "PASS" and index == 0:
                    wx.CallAfter(locale, 1)
                else:
                    wx.CallAfter(gui.ExitMainLoop)
            timers.append(wx.CallLater(25, after_destroy))

        wx.CallAfter(show_parent)

    locale(0)
    try:
        gui.MainLoop()
        for timer in timers:
            timer.Stop()
        if any(row["status"] != "PASS" or row.get("result") is not False
               for row in report["locales"].values()) or set(report["locales"]) != {"en", "uk"}:
            raise AssertionError("Both original EN/UK consent calls must decline and return normally.")
        report["status"], report["owned_cleanup"] = "PASS", "PASS"
    finally:
        for timer in timers:
            timer.Stop()
        done.set()
        persist()


class ConsentObservationContracts(unittest.TestCase):
    def snapshot(self):
        return {"pid": 123, "class_name": "#32770", "foreground": 10, "hwnd": 10,
                "visible": True, "enabled": True, "focus": 17,
                "descendants": [{"hwnd": 17, "pid": 123, "control_id": 7,
                                 "class_name": "Button", "title": "&No", "style": 1342177281,
                                 "root": 10, "parent": 12, "visible": True, "enabled": True}]}

    def test_nested_default_no_is_observed_without_rewriting_original_readiness(self):
        self.assertEqual(default_no(self.snapshot(), 123), 17)

    def test_foreign_dialog_is_not_input_authority(self):
        self.assertIsNone(default_no(self.snapshot(), 999))

    def test_unknown_foreground_is_not_input_authority(self):
        row = self.snapshot()
        row["foreground"] = 99
        self.assertIsNone(default_no(row, 123))

    def test_focused_yes_is_never_activated(self):
        row = self.snapshot()
        row["focus"] = 16
        self.assertIsNone(default_no(row, 123))

    def test_duplicate_no_identity_is_refused(self):
        row = self.snapshot()
        row["descendants"].append(dict(row["descendants"][0]))
        self.assertIsNone(default_no(row, 123))

    def test_foreign_or_wrong_root_no_is_refused(self):
        for name, value in (("pid", 999), ("root", 999)):
            with self.subTest(name=name):
                row = self.snapshot()
                row["descendants"][0][name] = value
                self.assertIsNone(default_no(row, 123))

    def test_invisible_disabled_dialog_or_control_is_refused(self):
        for target in ("dialog", "control"):
            for key in ("visible", "enabled"):
                with self.subTest(target=target, key=key):
                    row = self.snapshot()
                    (row if target == "dialog" else row["descendants"][0])[key] = False
                    self.assertIsNone(default_no(row, 123))

    def test_title_alone_cannot_admit_a_different_native_class(self):
        row = self.snapshot()
        row["class_name"] = "Other"
        self.assertIsNone(default_no(row, 123))

    def task_dialog(self):
        row = self.snapshot()
        row["direct_yes"], row["direct_no"] = 0, 0
        row["descendants"][0]["control_id"] = 0
        row["descendants"].append(dict(row["descendants"][0],
                                      hwnd=16, title="&Yes", style=1342177280))
        return row

    def test_actual_nested_zero_id_taskdialog_default_no_is_identified(self):
        row = self.task_dialog()
        self.assertEqual(default_no(row, 123), 17)
        self.assertEqual(row["direct_no"], 0)
        self.assertEqual([item["control_id"] for item in row["descendants"]], [0, 0])

    def test_taskdialog_requires_the_original_yes_and_no_pair(self):
        row = self.task_dialog()
        row["descendants"].pop()
        self.assertIsNone(default_no(row, 123))

    def test_taskdialog_duplicate_caption_is_refused(self):
        row = self.task_dialog()
        row["descendants"][1]["title"] = "&No"
        self.assertIsNone(default_no(row, 123))

    def test_taskdialog_unknown_caption_is_not_guessed_from_position(self):
        row = self.task_dialog()
        row["descendants"][0]["title"] = "&Continue"
        self.assertIsNone(default_no(row, 123))

    def test_taskdialog_never_activates_focused_yes(self):
        row = self.task_dialog()
        row["focus"] = 16
        self.assertIsNone(default_no(row, 123))

    def test_no_caption_and_focus_without_native_default_style_are_insufficient(self):
        row = self.task_dialog()
        row["descendants"][0]["style"] = 1342177280
        self.assertIsNone(default_no(row, 123))

    def test_native_button_class_is_required_even_with_correct_no_id(self):
        row = self.snapshot()
        row["descendants"][0]["class_name"] = "Static"
        self.assertIsNone(default_no(row, 123))

    def test_taskdialog_foreign_or_wrong_root_yes_cannot_complete_the_pair(self):
        for key, value in (("pid", 999), ("root", 999)):
            with self.subTest(key=key):
                row = self.task_dialog()
                row["descendants"][1][key] = value
                self.assertIsNone(default_no(row, 123))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--product", type=Path)
    parser.add_argument("--utility", type=Path)
    parser.add_argument("--asr-helper", type=Path)
    parser.add_argument("--output", type=Path)
    arguments = parser.parse_args()
    if arguments.selftest:
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(ConsentObservationContracts)
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        if result.testsRun != 16 or not result.wasSuccessful() or result.skipped:
            raise SystemExit(1)
        return
    if any(value is None for value in (arguments.product, arguments.utility, arguments.asr_helper, arguments.output)):
        parser.error("Supply fixed product, both held helpers, and a new text report.")
    report = {"schema": "resonance-asr-native-consent-observation/1", "status": "FAIL",
              "scope": "production_consent_only_no_package_or_model", "new_inference": "NOT_RUN",
              "installed_product_qualification": "NOT_RUN", "owned_cleanup": "NOT_CONFIRMED"}
    lock = threading.RLock()
    with arguments.output.open("x", encoding="utf-8", newline="\n") as stream:
        def persist():
            with lock:
                stream.seek(0)
                json.dump(report, stream, ensure_ascii=True, indent=2)
                stream.write("\n")
                stream.truncate()
                stream.flush()
        try:
            persist()
            run(arguments, report, persist)
        except BaseException:
            report.setdefault("errors", []).append(traceback.format_exc()[-8192:])
            persist()
            raise
        finally:
            print(json.dumps(report, ensure_ascii=True), flush=True)


if __name__ == "__main__":
    main()
