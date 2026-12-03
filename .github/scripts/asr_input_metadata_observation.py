"""Observe the unchanged ZIP reader around real native file selections.

The only ZIP is a tiny newly created inert diagnostic fixture. The original
verified_reader executes unchanged, and every refusal remains recorded as a
refusal. Native metadata observations cannot qualify an ASR package or GUI.
"""
from __future__ import annotations

import argparse
import ast
import ctypes
from hashlib import sha1, sha256
import importlib
import io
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
from zipfile import ZIP_STORED, ZipFile, ZipInfo

PRODUCT_COMMIT = "f38e47e22c8c466191b6c65fb9b31af1aa31425d"
PRODUCT_TREE = "6c1cc2871ce7447670463861e2893daf3db810ca"
UTILITY_BLOB = "2791de9b993ce9ac3f583e5312af509939dabfb9"
SUPPORT_BLOB = "e960d5fa485096031842a6b0222f35ec4c9456fa"
SOURCE_PINS = {
    "src/carr_library/audio/jobs.py": "39899fe69875b473fdce823efc2bf52fd90692cd",
    "src/carr_library/native_file_metadata.py": "148a20112a70b0543d14782061c83a9426246a18",
    "src/carr_library/ui/transcription_dialog.py": "715e22afce948ae1331f65ff1c678ecd9cc42a21",
}
TITLE = "Choose the supplied recognition ZIP"
MAX_BYTES = 16 * 1024**2
CONSTRUCTOR = (
    "wx.FileDialog(self.dialog, self._t('Choose the supplied recognition ZIP'), "
    "wildcard=self._t('Recognition package (*.zip)|*.zip'), "
    "style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)"
)


def held_source(path, expected):
    raw = path.read_bytes()
    if len(raw) > 262144 or sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() != expected:
        raise ValueError("An exact observation source changed.")
    return raw


def checked_constructor(raw):
    tree = ast.parse(raw)
    classes = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "TranscriptionDialog"]
    if len(classes) != 1:
        raise ValueError("Original dialog class differs.")
    methods = [n for n in classes[0].body
               if isinstance(n, ast.FunctionDef) and n.name == "install_recognition_package"]
    if len(methods) != 1:
        raise ValueError("Original package action differs.")
    calls = [n for n in ast.walk(methods[0]) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute) and n.func.attr == "FileDialog"]
    if len(calls) != 1 or ast.dump(calls[0]) != ast.dump(ast.parse(CONSTRUCTOR, mode="eval").body):
        raise ValueError("The exact production file picker constructor changed.")


def fingerprint(stream):
    position, count, digest = stream.tell(), 0, sha256()
    try:
        stream.seek(0)
        while block := stream.read(65536):
            count += len(block)
            if count > MAX_BYTES:
                raise ValueError("The inert observation file exceeds its byte bound.")
            digest.update(block)
        return {"bytes": count, "sha256": digest.hexdigest()}
    finally:
        stream.seek(position)


def changed_fields(before, after):
    return {name: {"before": before.get(name), "after": after.get(name)}
            for name in sorted(set(before) | set(after)) if before.get(name) != after.get(name)}


def checked_selected(value, expected, identity):
    selected = Path(value).resolve(strict=True)
    info = expected.stat()
    if selected != expected or (info.st_dev, info.st_ino) != identity:
        raise AssertionError("The native picker selected another file or file identity.")
    return str(selected)


def stat_record(info):
    names = ("st_dev", "st_ino", "st_size", "st_nlink", "st_mtime_ns",
             "st_ctime_ns", "st_atime_ns", "st_birthtime_ns", "st_file_attributes")
    return {name: getattr(info, name, None) for name in names}


def snapshot(path, stream, jobs, metadata):
    import msvcrt
    basic = metadata._WindowsFileBasicInfo()
    _create, query, _close = metadata._windows_file_api()
    if not query(msvcrt.get_osfhandle(stream.fileno()), 0, ctypes.byref(basic), ctypes.sizeof(basic)):
        raise ctypes.WinError(ctypes.get_last_error())
    path_info, handle_info = jobs.regular_file(path), os.fstat(stream.fileno())
    return {"native_basic": {name: int(getattr(basic, name)) for name, _kind in basic._fields_},
            "path": stat_record(path_info), "handle": stat_record(handle_info),
            "path_identity": list(jobs.file_identity(path_info)),
            "handle_identity": list(jobs.file_identity(handle_info)),
            "stream_change_time": metadata.stream_change_time(stream)}


def observe_reader(label, path, jobs, metadata, body, report, persist):
    row = {"phase": label, "original_guard": "NOT_RETURNED", "snapshots": [], "errors": []}
    report["readers"].append(row)
    guard = jobs.verified_reader(path, expected_identity=jobs.file_identity(jobs.regular_file(path)))
    stream = guard.__enter__()
    primary = None
    try:
        def capture(phase):
            row["snapshots"].append({"phase": phase, **snapshot(path, stream, jobs, metadata)})
            if len(row["snapshots"]) > 16:
                raise AssertionError("Too many bounded input snapshots.")
            persist()
        capture("held-on-enter")
        row["before_bytes"] = fingerprint(stream)
        capture("held-before-activity")
        body(capture)
        capture("held-after-activity")
        row["after_bytes"] = fingerprint(stream)
        capture("held-after-final-hash")
        if row["after_bytes"] != row["before_bytes"]:
            raise AssertionError("The original inert file bytes changed during observation.")
    except BaseException as error:
        primary = error
        row["errors"].append(traceback.format_exc()[-8192:])
    finally:
        try:
            guard.__exit__(None, None, None)
            row["original_guard"] = "ACCEPTED"
        except BaseException as error:
            row["original_guard"] = "REFUSED"
            row["guard_error"] = type(error).__name__ + ": " + str(error)[:2048]
        row["original_stream_closed"] = stream.closed
        if row["snapshots"]:
            row["observed_changes"] = changed_fields(row["snapshots"][0], row["snapshots"][-1])
        persist()
    if primary is not None:
        raise primary
    if not row["original_stream_closed"]:
        raise AssertionError("The original held reader did not close.")


def run(args, report, persist):
    if (sys.platform != "win32" or sys.version_info[:3] != (3, 11, 9)
            or struct.calcsize("P") != 8 or not sys.flags.isolated or not sys.flags.ignore_environment):
        raise RuntimeError("Use the exact isolated x64 Windows control Python 3.11.9.")
    product = args.product.resolve(strict=True)
    sources = {name: held_source(product / name, pin) for name, pin in SOURCE_PINS.items()}
    checked_constructor(sources["src/carr_library/ui/transcription_dialog.py"])
    utility = {"__name__": "input_metadata_native_support", "__file__": str(args.utility)}
    exec(compile(held_source(args.utility, UTILITY_BLOB), str(args.utility), "exec"), utility)
    support_path = Path(__file__).with_name("asr_directory_observation.py")
    support = {"__name__": "input_metadata_wait_support", "__file__": str(support_path)}
    exec(compile(held_source(support_path, SUPPORT_BLOB), str(support_path), "exec"), support)
    sys.path.insert(0, str(product / "src"))
    jobs = importlib.import_module("carr_library.audio.jobs")
    metadata = importlib.import_module("carr_library.native_file_metadata")
    for module, relative in ((jobs, "src/carr_library/audio/jobs.py"),
                             (metadata, "src/carr_library/native_file_metadata.py")):
        if Path(module.__file__).resolve() != (product / relative).resolve():
            raise AssertionError("The original input guard escaped its fixed checkout.")
    import wx
    if tuple(wx.VERSION[:3]) != (4, 2, 4):
        raise AssertionError("Use the actual application wxPython version.")
    work = args.work.resolve(strict=True)
    package = work / "Проба пакета 🧪.zip"
    with ZipFile(package, "x", compression=ZIP_STORED) as archive:
        row = ZipInfo("original-inert.txt", date_time=(1980, 1, 1, 0, 0, 0))
        archive.writestr(row, b"Original inert native file-selection observation.\n" * 32)
    package = package.resolve(strict=True)
    original = package.read_bytes()
    identity = package.stat().st_dev, package.stat().st_ino
    report.update(source_commit=PRODUCT_COMMIT, source_tree=PRODUCT_TREE,
                  source_pins=SOURCE_PINS, utility_git_blob=UTILITY_BLOB,
                  original_gui_run=47159688675, original_gui_job=144443388812,
                  python=sys.version, wx=wx.version(), fixture_bytes=len(original),
                  fixture_sha256=sha256(original).hexdigest(), path=str(package))
    def ordinary_reads(capture):
        for index in range(3):
            if package.read_bytes() != original:
                raise AssertionError("The inert fixture changed during ordinary reads.")
            capture("ordinary-read-" + str(index + 1))
    observe_reader("ordinary-reads-without-native-dialog", package, jobs, metadata,
                   ordinary_reads, report, persist)
    native, app, simulator = utility["NativeWindows"](), wx.App(False), wx.UIActionSimulator()
    app.SetExitOnFrameDelete(False)
    native.user.IsWindow.argtypes, native.user.IsWindow.restype = [native.w.HWND], native.w.BOOL
    native.user.PostMessageW.argtypes = [native.w.HWND, native.w.UINT, native.w.WPARAM, native.w.LPARAM]
    native.user.PostMessageW.restype = native.w.BOOL
    frame = wx.Frame(None, title="Resonance")
    parent = wx.Dialog(frame, title="Local speech transcription", size=(680, 220))
    handles, timers, done = [int(frame.GetHandle()), int(parent.GetHandle())], [], threading.Event()
    report["selections"] = []
    def watchdog():
        if not done.wait(150):
            report["errors"].append("The independent metadata observation exceeded 150 seconds.")
            report["status"], report["owned_cleanup"] = "FAIL", "NOT_CONFIRMED"
            persist()
            os._exit(4)
    threading.Thread(target=watchdog, daemon=True, name="input-metadata-watchdog").start()

    def select_once(index, capture):
        row = {"index": index, "status": "FAIL", "keys": [], "errors": []}
        report["selections"].append(row)
        state = {"handle": 0, "returned": False, "complete": False}
        picker = wx.FileDialog(parent, TITLE, wildcard="Recognition package (*.zip)|*.zip",
                               style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        def key(code, modifiers=wx.MOD_NONE):
            native.require_foreground(state["handle"])
            if not simulator.Char(code, modifiers):
                raise RuntimeError("The actual native keyboard input failed.")
            row["keys"].append({"key": int(code), "modifiers": int(modifiers),
                                "hwnd": state["handle"]})
        def steps():
            def present():
                state["handle"] = int(native.chooser(parent.GetHandle(), TITLE) or 0)
                if state["handle"] and state["handle"] not in handles:
                    handles.append(state["handle"])
                return bool(state["handle"])
            yield from support["wait_observation"](present, "The actual visible owned file chooser did not appear.")
            row["ready"] = support["native_snapshot"](native, state["handle"])
            key(ord("N"), wx.MOD_ALT)
            yield from support["wait_observation"](
                lambda: native.focus() and native.process_id(native.focus()) == os.getpid()
                and native.text(native.focus(), class_name=True) == "Edit"
                and native.user.GetAncestor(native.focus(), 2) == state["handle"],
                "The actual filename field did not receive focus.")
            edit = native.focus()
            if not wx.TheClipboard.Open():
                raise RuntimeError("The real native clipboard is unavailable.")
            try:
                if not wx.TheClipboard.SetData(wx.TextDataObject(str(package))):
                    raise RuntimeError("The exact fixture path could not be placed on the clipboard.")
            finally:
                wx.TheClipboard.Close()
            key(ord("A"), wx.MOD_CONTROL)
            key(ord("V"), wx.MOD_CONTROL)
            yield from support["wait_observation"](
                lambda: native.text(edit) == str(package), "The original filename entry differs.")
            button = native.confirmation(state["handle"])
            native.user.SetFocus(button)
            yield from support["wait_observation"](
                lambda: native.focus() == button, "The genuine native Open button did not receive focus.")
            capture("file-dialog-" + str(index) + "-before-open")
            state["complete"] = True
            key(wx.WXK_SPACE)
        script = steps()
        def tick():
            if state["returned"]:
                return
            try:
                next(script)
            except StopIteration:
                return
            except BaseException:
                row["errors"].append(traceback.format_exc()[-8192:])
                handle = state["handle"]
                if (handle and native.user.IsWindow(handle) and native.process_id(handle) == os.getpid()
                        and native.text(handle, class_name=True) == "#32770"
                        and native.text(handle) == TITLE
                        and native.user.GetWindow(handle, 4) == parent.GetHandle()):
                    native.user.PostMessageW(handle, 0x0010, 0, 0)
                persist()
                return
            timers.append(wx.CallLater(25, tick))
        timers.append(wx.CallLater(25, tick))
        try:
            result = picker.ShowModal()
            state["returned"] = True
            row["result"] = int(result)
            if result != wx.ID_OK or not state["complete"] or row["errors"]:
                raise AssertionError("The genuine file picker did not confirm the original fixture.")
            row["path"] = checked_selected(picker.GetPath(), package, identity)
            capture("file-dialog-" + str(index) + "-returned")
            row["status"] = "EXACT_FILE_CONFIRMED"
        finally:
            state["returned"] = True
            script.close()
            picker.Destroy()
            persist()

    def native_activity(capture):
        errors = []
        def selections():
            try:
                for index in range(1, 5):
                    select_once(index, capture)
            except BaseException:
                errors.append(traceback.format_exc()[-8192:])
            finally:
                if parent.IsModal():
                    parent.EndModal(wx.ID_CANCEL)
        def show_parent():
            wx.CallAfter(selections)
            try:
                parent.ShowModal()
            finally:
                parent.Destroy()
                frame.Destroy()
            limit = time.monotonic() + 3
            def settled():
                remaining = [handle for handle in handles if native.user.IsWindow(handle)]
                report["remaining_owned_windows"] = remaining
                if remaining and time.monotonic() < limit:
                    timers.append(wx.CallLater(25, settled))
                    return
                report["owned_cleanup"] = "PASS" if not remaining else "FAIL"
                persist()
                app.ExitMainLoop()
            timers.append(wx.CallLater(25, settled))
        frame.Show()
        wx.CallAfter(show_parent)
        try:
            app.MainLoop()
        finally:
            for timer in timers:
                timer.Stop()
        if errors or report.get("owned_cleanup") != "PASS" or len(report["selections"]) != 4:
            report["errors"].extend(errors)
            raise AssertionError("The native metadata observation did not complete safe owned selection.")
    try:
        observe_reader("four-original-native-file-selections", package, jobs, metadata,
                       native_activity, report, persist)
    finally:
        done.set()
    if package.read_bytes() != original:
        raise AssertionError("The original inert fixture changed after reader closure.")
    report.update(status="OBSERVED", scope="READ_ONLY_NATIVE_METADATA_ONLY",
                  asr_qualification="NOT_ATTESTED", original_reader_guard="UNCHANGED",
                  recognition_jobs=0, models="NOT_ACQUIRED")


class Contracts(unittest.TestCase):
    def source(self, call=CONSTRUCTOR, copies=1):
        return "class TranscriptionDialog:\n def install_recognition_package(self):\n" + (
            "  value = " + call + "\n") * copies
    def test_exact_original_constructor(self):
        checked_constructor(self.source())
    def test_changed_native_constructor_is_refused(self):
        for old, new in (("FD_OPEN", "FD_SAVE"), ("supplied recognition", "another"),
                         ("*.zip", "*.txt")):
            with self.subTest(old=old), self.assertRaises(ValueError):
                checked_constructor(self.source(CONSTRUCTOR.replace(old, new)))
    def test_duplicate_native_constructor_is_refused(self):
        with self.assertRaises(ValueError):
            checked_constructor(self.source(copies=2))
    def test_real_file_hash_preserves_held_cursor(self):
        with tempfile.TemporaryFile() as stream:
            stream.write(b"original\n")
            stream.seek(3)
            self.assertEqual(fingerprint(stream), {"bytes": 9, "sha256": sha256(b"original\n").hexdigest()})
            self.assertEqual(stream.tell(), 3)
    def test_changed_real_file_is_not_reported_as_original(self):
        with tempfile.TemporaryFile() as stream:
            stream.write(b"original")
            before = fingerprint(stream)
            stream.seek(0)
            stream.write(b"mutated!")
            self.assertNotEqual(fingerprint(stream), before)
    def test_observation_byte_limit_is_enforced(self):
        class Oversized(io.BytesIO):
            def read(self, _size=-1):
                return b"x" * (MAX_BYTES + 1)
        with self.assertRaises(ValueError):
            fingerprint(Oversized(b""))
    def test_metadata_delta_keeps_native_refusal_fields(self):
        before = {"stream_change_time": 1, "path_identity": [2, 3], "handle_identity": [2, 3]}
        after = {"stream_change_time": 4, "path_identity": [2, 3], "handle_identity": [2, 3]}
        self.assertEqual(changed_fields(before, after), {"stream_change_time": {"before": 1, "after": 4}})
        self.assertEqual(before["stream_change_time"], 1)
    def test_native_path_and_file_identity_remain_required(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(strict=True)
            a, b = root / "original.zip", root / "other.zip"
            a.write_bytes(b"a")
            b.write_bytes(b"a")
            info = a.stat()
            identity = info.st_dev, info.st_ino
            self.assertEqual(checked_selected(str(a), a, identity), str(a))
            with self.assertRaises(AssertionError):
                checked_selected(str(b), a, identity)
            with self.assertRaises(AssertionError):
                checked_selected(str(a), a, (info.st_dev, info.st_ino + 1))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selftest", action="store_true")
    for name in ("product", "utility", "work", "output"):
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args()
    if args.selftest:
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(Contracts)
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        return 0 if result.wasSuccessful() and result.testsRun == 8 and not result.skipped else 1
    if any(getattr(args, name) is None for name in ("product", "utility", "work", "output")):
        parser.error("All fixed source and observation paths are required.")
    report = {"schema": "resonance-native-input-metadata-observation/1", "status": "FAIL",
              "readers": [], "errors": [], "owned_cleanup": "NOT_CONFIRMED"}
    def persist():
        raw = json.dumps(report, ensure_ascii=True, sort_keys=True, indent=2) + "\n"
        if len(raw.encode("ascii")) > 262144:
            raise RuntimeError("Native metadata evidence exceeds its bound.")
        args.output.write_text(raw, encoding="ascii")
    try:
        run(args, report, persist)
    except BaseException:
        report["errors"].append(traceback.format_exc()[-8192:])
    finally:
        persist()
    print(json.dumps(report, ensure_ascii=True, sort_keys=True), flush=True)
    return 0 if report["status"] == "OBSERVED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
