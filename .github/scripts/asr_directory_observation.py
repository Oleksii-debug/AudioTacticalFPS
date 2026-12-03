"""Observe exact visible chooser readiness on three actual native openings.

Use the corrected shared chooser and exact hidden-address navigation condition,
with their original 20-second waits, before genuine native confirmation. The
previous focus-departure predicate is recorded only as a simultaneous observation;
it is not used to manufacture ASR or model acceptance. A fresh and two repeated
selections retain one diagnostic-owned Unicode directory and marker unchanged.
No package, profile, library, transcription session, worker or model is created.
"""
from __future__ import annotations

import argparse
import ast
from hashlib import sha1, sha256
import importlib
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import threading
import time
import traceback
import unittest

PRODUCT_COMMIT = "d3cabe5b0bdf7bf48de0be4d3d31bf2ad2efe502"
PRODUCT_TREE = "89a5c71ce4e95277da17927e56aa7485e9222e13"
UTILITY_BLOB = "2791de9b993ce9ac3f583e5312af509939dabfb9"
DIALOG_BLOB = "715e22afce948ae1331f65ff1c678ecd9cc42a21"
LABELS_BLOB = "6c8ff7df394486d4bba0242f63db42ffbaa0ed0b"
TITLE = "Choose the installed recognition folder"
MAX_DESCENDANTS = 128
MARKER = b"Original owned folder-selection marker.\n"


def held_source(path, expected):
    raw = path.read_bytes()
    if len(raw) > 262144:
        raise ValueError("The fixed diagnostic source exceeds its bound.")
    observed = sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
    if observed != expected:
        raise ValueError("The fixed production or native utility bytes changed.")
    return raw


def checked_constructor(source):
    """Confirm this diagnostic repeats the exact current production constructor."""
    tree = ast.parse(source)
    classes = [node for node in tree.body
               if isinstance(node, ast.ClassDef) and node.name == "TranscriptionDialog"]
    if len(classes) != 1:
        raise ValueError("The original transcription dialog class changed.")
    methods = [node for node in classes[0].body
               if isinstance(node, ast.FunctionDef) and node.name == "select_recognition_package"]
    if len(methods) != 1:
        raise ValueError("The original installed-package selection method changed.")
    calls = [node for node in ast.walk(methods[0]) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Attribute) and node.func.attr == "DirDialog"]
    expected = ast.parse(
        "wx.DirDialog(self.dialog, self._t('Choose the installed recognition folder'), "
        "style=wx.DD_DEFAULT_STYLE | wx.DD_DIR_MUST_EXIST)", mode="eval").body
    if len(calls) != 1 or ast.dump(calls[0]) != ast.dump(expected):
        raise ValueError("The native constructor no longer matches the fixed production call.")
    return True


def original_navigation_ready(foreground, focus, chooser, address):
    # Deliberately preserve the complete existing oracle, including its focus test.
    return foreground == chooser and focus != address


def wait_observation(predicate, label, *, seconds=20, soft=False, clock=time.monotonic):
    """Let queued native input run before testing its resulting state."""
    deadline = clock() + seconds
    yield  # The real GUI helper also yields one event-loop turn for every wait.
    while not predicate():
        if clock() >= deadline:
            if soft:
                return False
            raise TimeoutError(label)
        yield
    return True


def checked_selection(value, expected, identity):
    actual = Path(value).resolve(strict=True)
    if actual != expected:
        raise AssertionError("The real native GetPath returned a different directory.")
    observed = expected.stat()
    if (observed.st_dev, observed.st_ino) != identity:
        raise AssertionError("The original selected directory was replaced.")
    if (expected / "original-source.txt").read_bytes() != MARKER:
        raise AssertionError("The original selected directory content changed.")
    return str(actual)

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
            title=native.text(window)[:256],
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
        descendants=descendants,
        observation_errors=errors,
    )
    return root


def run(arguments, report, persist):
    if (sys.platform != "win32" or sys.version_info[:3] != (3, 11, 9)
            or struct.calcsize("P") != 8 or not sys.flags.isolated or not sys.flags.ignore_environment):
        raise RuntimeError("Use isolated 64-bit hosted Windows CPython 3.11.9.")
    product = arguments.product.resolve(strict=True)
    dialog_source = held_source(product / "src/carr_library/ui/transcription_dialog.py", DIALOG_BLOB)
    checked_constructor(dialog_source)
    held_source(product / "src/carr_library/ui/transcription_labels.py", LABELS_BLOB)
    utility_source = held_source(arguments.utility, UTILITY_BLOB)
    utility = {"__name__": "resonance_directory_observation_support", "__file__": str(arguments.utility)}
    exec(compile(utility_source, str(arguments.utility), "exec"), utility)
    sys.path.insert(0, str(product / "src"))
    labels = importlib.import_module("carr_library.ui.transcription_labels")
    if Path(labels.__file__).resolve() != (product / "src/carr_library/ui/transcription_labels.py").resolve():
        raise AssertionError("The original native caption import escaped the fixed checkout.")
    import wx
    if tuple(wx.VERSION[:3]) != (4, 2, 4):
        raise AssertionError("Use the same wxPython 4.2.4 as the installed application.")

    work = arguments.work.resolve(strict=True)
    expected = work / "Папка розпізнавання 🧪"
    expected.mkdir()
    with (expected / "original-source.txt").open("xb") as stream:
        stream.write(MARKER)
    expected = expected.resolve(strict=True)
    st = expected.stat()
    identity = st.st_dev, st.st_ino
    report.update(source_commit=PRODUCT_COMMIT, source_tree=PRODUCT_TREE,
                  utility_git_blob=UTILITY_BLOB, production_dialog_git_blob=DIALOG_BLOB,
                  python=sys.version, wx=wx.version(), locale="en",
                  expected_path=str(expected), marker_sha256=sha256(MARKER).hexdigest(),
                  original_wait_seconds=20, diagnostic_confirmation_seconds=5)
    native, app, simulator = utility["NativeWindows"](), wx.App(False), wx.UIActionSimulator()
    app.SetExitOnFrameDelete(False)
    native.user.IsWindow.argtypes, native.user.IsWindow.restype = [native.w.HWND], native.w.BOOL
    native.user.PostMessageW.argtypes = [native.w.HWND, native.w.UINT, native.w.WPARAM, native.w.LPARAM]
    native.user.PostMessageW.restype = native.w.BOOL
    frame = wx.Frame(None, title="Resonance")
    frame.ui_language = "en"
    translate = labels.transcription_translator(frame)
    parent = wx.Dialog(frame, title=translate("Local speech transcription"), size=(680, 220))
    title = translate(TITLE)
    handles = [int(frame.GetHandle()), int(parent.GetHandle())]
    done, timers = threading.Event(), []
    started = time.monotonic()
    report["passes"] = []

    def watchdog():
        if not done.wait(135):
            report.setdefault("errors", []).append("The separate repeated-picker observation exceeded 135 seconds.")
            report["status"], report["owned_cleanup"] = "FAIL", "NOT_CONFIRMED"
            persist()
            os._exit(4)

    threading.Thread(target=watchdog, daemon=True, name="directory-observation-watchdog").start()

    def key(code, owner, row, modifiers=wx.MOD_NONE):
        native.require_foreground(owner)
        if not simulator.Char(code, modifiers):
            raise RuntimeError("Windows refused the actual native key.")
        row["keys"].append({"key": int(code), "modifiers": int(modifiers), "hwnd": int(owner)})

    wait = wait_observation

    def invoke(index):
        row = {"index": index + 1, "status": "FAIL", "snapshots": [], "keys": [], "errors": [],
               "original_focus_oracle": "NOT_REACHED", "native_result": "NOT_RETURNED"}
        report["passes"].append(row)
        state = {"handle": 0, "returned": False, "cancel_posted": False, "driver_complete": False}
        picker = wx.DirDialog(parent, title, style=wx.DD_DEFAULT_STYLE | wx.DD_DIR_MUST_EXIST)

        def snapshot(phase):
            item = native_snapshot(native, state["handle"])
            item["phase"] = phase
            item["elapsed_seconds"] = round(time.monotonic() - started, 3)
            if len(row["snapshots"]) >= 4:
                row["snapshots"][-1] = item
            else:
                row["snapshots"].append(item)
            persist()

        def driver():
            def present():
                found = native.chooser(parent.GetHandle(), title)
                if found:
                    state["handle"] = int(found)
                    if int(found) not in handles:
                        handles.append(int(found))
                    return True
                return False
            yield from wait(present, "The original owned folder chooser did not appear.")
            handle = state["handle"]
            snapshot("chooser_ready")
            row["chooser_ready"] = (bool(native.user.IsWindowVisible(handle))
                                    and bool(native.user.IsWindowEnabled(handle)))
            if not row["chooser_ready"]:
                raise AssertionError("The shared chooser returned before visible enabled readiness.")
            key(ord("D"), handle, row, wx.MOD_ALT)
            yield from wait(lambda: native.address(handle) is not None, "The native address field did not receive focus.")
            address = native.address(handle)
            row["address_hwnd"] = int(address)
            native.require_foreground(handle)
            native.user.SetFocus(address)
            yield from wait(lambda: native.focus() == address, "The exact native address field lost focus.")
            if not wx.TheClipboard.Open():
                raise RuntimeError("The real Windows clipboard is unavailable.")
            try:
                if not wx.TheClipboard.SetData(wx.TextDataObject(str(expected))):
                    raise RuntimeError("The original Unicode directory could not be placed on the clipboard.")
            finally:
                wx.TheClipboard.Close()
            key(ord("A"), handle, row, wx.MOD_CONTROL)
            key(ord("V"), handle, row, wx.MOD_CONTROL)
            yield from wait(lambda: native.text(address) == str(expected), "The exact native directory address differs.")
            snapshot("exact_address_before_Enter")
            key(wx.WXK_RETURN, handle, row)
            before = time.monotonic()
            yield from wait(lambda: native.directory_ready(handle, address, expected),
                            "native directory navigation finished", seconds=20)
            row["navigation_gate"] = "PASS"
            row["navigation_elapsed_seconds"] = round(time.monotonic() - before, 3)
            row["original_focus_oracle"] = (
                "OBSERVED_TRUE" if original_navigation_ready(native.user.GetForegroundWindow(), native.focus(),
                                                            handle, address) else "OBSERVED_FALSE")
            snapshot("exact_shared_navigation_ready")
            # GetPath after genuine native confirmation remains independent
            # of both readiness observations and must equal the retained directory.
            native.require_foreground(handle)
            button = native.confirmation(handle)
            native.user.SetFocus(button)
            yield from wait(lambda: native.focus() == button, "The separate native confirmation did not receive focus.",
                            seconds=5)
            snapshot("separate_diagnostic_confirmation")
            key(wx.WXK_SPACE, handle, row)
            state["driver_complete"] = True
            row["diagnostic_confirmation_sent"] = True
            persist()

        steps = driver()

        def cancel_owned():
            handle = state["handle"]
            if (handle and native.user.IsWindow(handle) and native.process_id(handle) == os.getpid()
                    and native.text(handle, class_name=True) == "#32770"
                    and native.text(handle) == title):
                # Only the exact remembered same-PID owned picker; no worker exists.
                ancestor = native.user.GetWindow(handle, 4)
                seen = set()
                while ancestor and ancestor not in seen and len(seen) < 8:
                    if native.process_id(ancestor) != os.getpid():
                        raise AssertionError("The remembered picker ownership changed during cleanup.")
                    if ancestor == parent.GetHandle():
                        if not native.user.PostMessageW(handle, 0x0010, 0, 0):  # WM_CLOSE: native cancel.
                            raise OSError("The owned picker did not accept its normal close request.")
                        state["cancel_posted"] = True
                        return
                    seen.add(ancestor)
                    ancestor = native.user.GetWindow(ancestor, 4)
                raise AssertionError("The remembered picker is no longer owned by the diagnostic parent.")

        def tick():
            if state["returned"]:
                return
            try:
                next(steps)
            except StopIteration:
                return
            except BaseException:
                row["errors"].append(traceback.format_exc()[-8192:])
                try:
                    if state["handle"] and native.user.IsWindow(state["handle"]):
                        snapshot("first_failure_before_cleanup")
                except BaseException:
                    row["errors"].append(traceback.format_exc()[-8192:])
                try:
                    cancel_owned()
                except BaseException:
                    row["errors"].append(traceback.format_exc()[-8192:])
                persist()
                return
            timers.append(wx.CallLater(25, tick))

        timers.append(wx.CallLater(25, tick))
        try:
            result = picker.ShowModal()
            state["returned"] = True
            row["native_result"] = int(result)
            if result != wx.ID_OK or not state["driver_complete"] or row["errors"]:
                raise AssertionError("The real picker did not return after the separate native confirmation.")
            row["returned_path"] = checked_selection(picker.GetPath(), expected, identity)
            row["status"] = "EXACT_DIRECTORY_CONFIRMED"
        except BaseException:
            row["errors"].append(traceback.format_exc()[-8192:])
        finally:
            state["returned"] = True
            steps.close()
            picker.Destroy()
            row["normal_cancel_posted"] = state["cancel_posted"]
            persist()

        deadline = time.monotonic() + 3
        def after_picker():
            remaining = bool(state["handle"] and native.user.IsWindow(state["handle"]))
            if remaining and time.monotonic() < deadline:
                timers.append(wx.CallLater(25, after_picker))
                return
            row["picker_destroyed"] = not remaining
            if remaining:
                row["errors"].append("The exact diagnostic picker survived normal destruction.")
                row["status"] = "FAIL"
            persist()
            if index < 2 and row["status"] == "EXACT_DIRECTORY_CONFIRMED":
                wx.CallAfter(invoke, index + 1)
            elif parent.IsModal():
                parent.EndModal(wx.ID_CANCEL)
        timers.append(wx.CallLater(25, after_picker))

    def show_parent():
        wx.CallAfter(invoke, 0)
        try:
            parent.ShowModal()
        finally:
            parent.Destroy()
            frame.Destroy()
        deadline = time.monotonic() + 3
        def after_destroy():
            live = [handle for handle in handles if native.user.IsWindow(handle)]
            report["remaining_owned_windows"] = live
            if live and time.monotonic() < deadline:
                timers.append(wx.CallLater(25, after_destroy))
                return
            report["owned_cleanup"] = "PASS" if not live else "FAIL"
            persist()
            app.ExitMainLoop()
        timers.append(wx.CallLater(25, after_destroy))

    frame.Show()
    wx.CallAfter(show_parent)
    try:
        app.MainLoop()
        for timer in timers:
            timer.Stop()
        if (len(report["passes"]) != 3
                or any(row["status"] != "EXACT_DIRECTORY_CONFIRMED" or row["errors"]
                       or row.get("chooser_ready") is not True or row.get("navigation_gate") != "PASS"
                       or not row.get("picker_destroyed") for row in report["passes"])
                or report["owned_cleanup"] != "PASS"):
            raise AssertionError("All three fresh/repeated selections and owned cleanup must complete.")
        checked_selection(str(expected), expected, identity)
        report["navigation_gate"] = "PASS"
        report["original_focus_oracle"] = "SIMULTANEOUS_OBSERVATION_ONLY"
        report["status"] = "OBSERVATION_COMPLETE"
    finally:
        for timer in timers:
            timer.Stop()
        done.set()
        persist()


class DirectoryObservationContracts(unittest.TestCase):
    def source(self, expression=None):
        call = expression or ("wx.DirDialog(self.dialog, self._t('Choose the installed recognition folder'), "
                              "style=wx.DD_DEFAULT_STYLE | wx.DD_DIR_MUST_EXIST)")
        return "class TranscriptionDialog:\n def select_recognition_package(self):\n  picker = " + call + "\n"

    def test_wait_yields_before_inspecting_a_queued_native_result(self):
        calls = []
        steps = wait_observation(lambda: calls.append("observed") or True, "native input")
        self.assertIsNone(next(steps))
        self.assertEqual(calls, [])
        with self.assertRaises(StopIteration) as finished:
            next(steps)
        self.assertIs(finished.exception.value, True)
        self.assertEqual(calls, ["observed"])

    def test_initial_event_turn_does_not_extend_the_original_soft_deadline(self):
        clock = [0.0]
        steps = wait_observation(lambda: False, "native directory navigation finished",
                                 soft=True, clock=lambda: clock[0])
        next(steps)
        clock[0] = 20.0
        with self.assertRaises(StopIteration) as finished:
            next(steps)
        self.assertIs(finished.exception.value, False)

    def test_initial_event_turn_does_not_hide_a_required_wait_failure(self):
        clock = [0.0]
        steps = wait_observation(lambda: False, "exact native directory address",
                                 clock=lambda: clock[0])
        next(steps)
        clock[0] = 20.0
        with self.assertRaisesRegex(TimeoutError, "exact native directory address"):
            next(steps)

    def test_original_oracle_retains_same_address_focus_failure(self):
        self.assertFalse(original_navigation_ready(10, 20, 10, 20))

    def test_original_oracle_retains_departed_focus_success(self):
        self.assertTrue(original_navigation_ready(10, 21, 10, 20))

    def test_original_oracle_refuses_other_foreground(self):
        self.assertFalse(original_navigation_ready(11, 21, 10, 20))

    def test_exact_original_constructor_is_admitted(self):
        self.assertTrue(checked_constructor(self.source()))

    def test_changed_native_flags_refused(self):
        with self.assertRaises(ValueError):
            checked_constructor(self.source().replace("wx.DD_DIR_MUST_EXIST", "wx.DD_NEW_DIR_BUTTON"))

    def test_changed_native_title_refused(self):
        with self.assertRaises(ValueError):
            checked_constructor(self.source().replace("installed recognition folder", "other folder"))

    def test_changed_parent_refused(self):
        with self.assertRaises(ValueError):
            checked_constructor(self.source().replace("self.dialog", "None"))

    def test_second_native_constructor_refused(self):
        with self.assertRaises(ValueError):
            checked_constructor(self.source() + "  extra = wx.DirDialog(self.dialog)\n")

    def fixture(self, root):
        target = (root / "Папка 🧪")
        target.mkdir()
        (target / "original-source.txt").write_bytes(MARKER)
        target = target.resolve(strict=True)
        st = target.stat()
        return target, (st.st_dev, st.st_ino)

    def test_real_unicode_selected_folder_and_marker(self):
        with tempfile.TemporaryDirectory() as temporary:
            target, identity = self.fixture(Path(temporary).resolve(strict=True))
            self.assertEqual(checked_selection(str(target), target, identity), str(target))

    def test_different_real_selected_folder_refused(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(strict=True)
            target, identity = self.fixture(root)
            other = root / "other"
            other.mkdir()
            with self.assertRaises(AssertionError):
                checked_selection(str(other), target, identity)

    def test_changed_real_marker_refused(self):
        with tempfile.TemporaryDirectory() as temporary:
            target, identity = self.fixture(Path(temporary).resolve(strict=True))
            (target / "original-source.txt").write_bytes(b"changed")
            with self.assertRaises(AssertionError):
                checked_selection(str(target), target, identity)

    def test_replaced_real_selected_folder_refused(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(strict=True)
            target, identity = self.fixture(root)
            target.rename(root / "retained-original")
            target.mkdir()
            (target / "original-source.txt").write_bytes(MARKER)
            with self.assertRaises(AssertionError):
                checked_selection(str(target), target, identity)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--product", type=Path)
    parser.add_argument("--utility", type=Path)
    parser.add_argument("--work", type=Path)
    parser.add_argument("--output", type=Path)
    arguments = parser.parse_args()
    if arguments.selftest:
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(DirectoryObservationContracts)
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        if result.testsRun != 15 or not result.wasSuccessful() or result.skipped:
            raise SystemExit(1)
        return
    if any(value is None for value in (arguments.product, arguments.utility, arguments.work, arguments.output)):
        parser.error("Supply the fixed product, held native utility, fresh owned work directory and text report.")
    report = {"schema": "resonance-asr-repeated-native-directory-observation/1", "status": "FAIL",
              "scope": "native_picker_only_no_package_or_model", "new_inference": "NOT_RUN",
              "asr_workflow": "NOT_RUN", "installed_product_qualification": "NOT_RUN",
              "original_focus_oracle": "NOT_REACHED", "owned_cleanup": "NOT_CONFIRMED"}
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
