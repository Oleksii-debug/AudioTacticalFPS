"""Observe real current translation consent on a model-free native Windows host.

The actual production dialog and saved inert local profile remain unchanged.
Only default No is pressed; no language discovery, model, endpoint or inference
is approved. Original Win32 Static-only observation is retained alongside a
bounded read-only UI Automation view on a separate COM MTA thread.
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
import threading
import time
import traceback
import unittest

PRODUCT_COMMIT = "0dab62dbcd73103b04c9b05b3a68d73dfe362671"
PRODUCT_TREE = "0acb9b9420288beb23d8e813ef3054552396c1f6"
UTILITY_BLOB = "2791de9b993ce9ac3f583e5312af509939dabfb9"
ASR_BLOB = "d51461be8f08d4a849903c9e96e50b3f93a90131"
SOURCE_BLOBS = {
    "ui/translation_dialog.py": "fa4102e5165a111d5df48e854c28e3f967678a25",
    "ui/translation_labels.py": "02c1dd7acbe9a2dc0958169ee635d87f077d2a76",
}
ENDPOINT = "http://127.0.0.1:18089"
MODEL = "qwen2.5-7b-instruct-q4_k_m"
MAX_DESCENDANTS = 128
MAX_UNITS = 32768


def source(path, expected):
    raw = path.read_bytes()
    if len(raw) > 262144 or sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() != expected:
        raise ValueError("Use the exact fixed LF source bytes.")
    return raw


def loaded(path, expected):
    raw = source(path, expected)
    namespace = {"__name__": "qwen_consent_observation_support", "__file__": str(path)}
    exec(compile(raw, str(path), "exec"), namespace)
    return namespace


# Byte-identical native observation/default-No predicates from the independently
# exercised 1919e08ba1aaee550c49a9523c3902c13bf488b1 ASR consent diagnostic.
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



def original_message_observer(path, native):
    nodes = [node for node in ast.walk(ast.parse(source(path, UTILITY_BLOB)))
             if isinstance(node, ast.FunctionDef) and node.name == "native_message_text"]
    if len(nodes) != 1:
        raise ValueError("Require the exact single original native text observer.")
    namespace = {"native": native, "os": os}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), namespace)
    return namespace["native_message_text"]


def uia_scope(rows, root, pid):
    if type(rows) is not list or not 1 <= len(rows) <= MAX_DESCENDANTS:
        raise ValueError("The owned UIA subtree is empty or exceeds its bound.")
    total = 0
    texts = []
    for index, row in enumerate(rows):
        if (type(row) is not dict or row.get("pid") != pid
                or type(row.get("hwnd")) is not int or type(row.get("role")) is not int
                or type(row.get("name")) is not str):
            raise ValueError("A UIA row escaped its fixed native process or shape.")
        if index == 0 and row["hwnd"] != root:
            raise ValueError("The UIA root is not the exact owned approval HWND.")
        units = len(row["name"].encode("utf-16-le", errors="surrogatepass")) // 2
        total += units
        if units > 16384 or total > MAX_UNITS:
            raise ValueError("Actual native provider text exceeded its observation bound.")
        if row["role"] == 50020:  # Actual UIA Text; never substitute the window title.
            texts.append(row["name"])
    return "\n".join(texts)


def observe_uia(native, handle, pid, result, done):
    """Read only this exact subtree; no COM object crosses the MTA boundary.

    https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-threading
    """
    import comtypes
    import comtypes.client
    automation = walker = root = element = child = None
    stack, children = [], []
    initialized = False
    try:
        comtypes.CoInitializeEx(0)  # COINIT_MULTITHREADED; not the wx window thread.
        initialized = True
        library = comtypes.client.GetModule("UIAutomationCore.dll")
        automation = comtypes.client.CreateObject(
            comtypes.GUID("{ff48dba4-60ef-4201-aa87-54103eef594e}"), interface=library.IUIAutomation)
        root = automation.ElementFromHandle(handle)
        walker = automation.RawViewWalker
        stack = [(root, 0)]
        rows, seen = [], set()
        deadline = time.monotonic() + 10
        while stack:
            if time.monotonic() >= deadline:
                raise TimeoutError("Owned UIA observation exceeded ten seconds.")
            element, depth = stack.pop()
            identity = tuple(element.GetRuntimeId())
            if identity in seen or len(seen) >= MAX_DESCENDANTS or depth > 8:
                raise ValueError("Owned UIA subtree is repeated or exceeds its bounds.")
            seen.add(identity)
            observed_pid = int(element.CurrentProcessId)
            if observed_pid != pid:
                raise ValueError("Do not read provider text from a foreign process.")
            hwnd = int(element.CurrentNativeWindowHandle or 0)
            if hwnd and (native.process_id(hwnd) != pid
                         or int(native.user.GetAncestor(hwnd, 2) or 0) != handle):
                raise ValueError("A provider HWND escaped the owned approval root.")
            row = {"pid": observed_pid, "hwnd": hwnd, "role": int(element.CurrentControlType),
                   "name": str(element.CurrentName), "class_name": str(element.CurrentClassName),
                   "enabled": bool(element.CurrentIsEnabled), "offscreen": bool(element.CurrentIsOffscreen),
                   "has_focus": bool(element.CurrentHasKeyboardFocus), "depth": depth}
            rows.append(row)
            uia_scope(rows, handle, pid)
            children = []
            child = walker.GetFirstChildElement(element)
            while child:
                if len(children) + len(seen) > MAX_DESCENDANTS:
                    raise ValueError("Owned UIA sibling list exceeded its bound.")
                children.append(child)
                child = walker.GetNextSiblingElement(child)
            stack.extend((item, depth + 1) for item in reversed(children))
        result.update(status="OBSERVED", rows=rows, text=uia_scope(rows, handle, pid),
                      thread=threading.get_ident(), window_thread=False)
    except BaseException:
        result.update(status="ERROR", error=traceback.format_exc()[-8192:])
    finally:
        stack.clear()
        children.clear()
        automation = walker = root = element = child = None
        if initialized:
            comtypes.CoUninitialize()
        done.set()


def run(arguments, report, persist):
    if (sys.platform != "win32" or sys.version_info[:3] != (3, 11, 9)
            or struct.calcsize("P") != 8 or not sys.flags.isolated or not sys.flags.ignore_environment):
        raise RuntimeError("Use the isolated 64-bit hosted Windows CPython 3.11.9.")
    product = arguments.product.resolve(strict=True)
    for relative, expected in SOURCE_BLOBS.items():
        source(product / "src/carr_library" / relative, expected)
    utility_path = product / "scripts/windows_local_companion_gui_smoke.py"
    utility = loaded(utility_path, UTILITY_BLOB)
    asr = loaded(product / "scripts/windows_transcription_package_gui_smoke.py", ASR_BLOB)
    sys.path[:0] = [str(product / "src"), str(product)]
    from carr_library.application import LibraryApp
    from carr_library.providers import ProfileStore, ProviderProfile, QWEN_TRANSLATION_PROVIDER, BudgetLedger
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui.studio_dialog_language import dialog_translator, accessible_caption
    from carr_library.ui import translation_dialog, translation_labels
    from carr_library.assistant.translation_state import TranslationStore
    import wx
    import comtypes  # Initialize this GUI thread before the observer imports the cached module.
    if tuple(wx.VERSION[:3]) != (4, 2, 4):
        raise AssertionError("Use the actual installed product's pinned wxPython 4.2.4.")
    for relative in SOURCE_BLOBS:
        module = importlib.import_module("carr_library." + relative[:-3].replace("/", "."))
        if Path(module.__file__).resolve() != (product / "src/carr_library" / relative).resolve():
            raise AssertionError("Production source imports escaped the fixed checkout.")
    native, gui, simulator = utility["NativeWindows"](), wx.App(False), wx.UIActionSimulator()
    native.user.IsWindow.argtypes, native.user.IsWindow.restype = [native.w.HWND], native.w.BOOL
    gui.SetExitOnFrameDelete(False)
    old_scope = original_message_observer(utility_path, native)
    report.update(python=sys.version, wx=wx.version(), product=PRODUCT_COMMIT, product_tree=PRODUCT_TREE,
                  utility_blob=UTILITY_BLOB, asr_blob=ASR_BLOB, locales={})
    done, timers, threads = threading.Event(), [], []
    overall = time.monotonic() + 90

    def watchdog():
        if not done.wait(95):
            report["errors"].append("The diagnostic exceeded its original bounded native process window.")
            report["owned_cleanup"] = "NOT_CONFIRMED"
            try:
                persist()
            finally:
                os._exit(4)

    threading.Thread(target=watchdog, daemon=True, name="qwen-consent-watchdog").start()

    def locale(index):
        language = ("en", "uk")[index]
        output = arguments.output.parent / ("fixture-" + language)
        library = LibraryApp(output)
        store = ProfileStore(library.root / "api-connections.json")
        profile = store.save(ProviderProfile("consent-only-qwen", "Local Qwen translation",
            QWEN_TRANSLATION_PROVIDER, ENDPOINT, MODEL, ("translation",), local=True))
        ledger = BudgetLedger(library.root / "api-operations.sqlite")
        expected_profile = store.profiles()
        jobs = TranslationStore(library.root)
        frame = DesktopFrame(library, ui_language=language)
        frame.SetSize((1180, 1020))
        frame.Show()
        frame.Raise()
        translate = dialog_translator(frame, translation_labels.UK)
        row = {"status": "FAIL", "snapshots": [], "keys": [], "errors": [],
               "owned_cleanup": "NOT_CONFIRMED", "profile_endpoint": ENDPOINT,
               "model_start": "NOT_RUN", "inference": "NOT_RUN"}
        report["locales"][language] = row
        state = {"dialog": None, "button_sent": False, "no_sent": False,
                 "returned": False, "last": None, "deadline": min(overall, time.monotonic() + 20),
                 "uia": {}, "uia_done": threading.Event(), "uia_thread": None,
                 "handles": [int(frame.GetHandle())], "approval": None, "close_requested": False}

        def unchanged():
            if (utility["read_ledger"](ledger.path) != {"approval": 0, "operation": 0}
                    or jobs.identities() != () or store.profiles() != expected_profile):
                raise AssertionError("The actual default No must leave approval, work and profiles unchanged.")

        def poll():
            if state["returned"]:
                return
            try:
                if time.monotonic() >= state["deadline"]:
                    raise TimeoutError("The actual consent exceeded its unchanged twenty-second bound.")
                if state["dialog"] is None:
                    dialogs = [window for window in wx.GetTopLevelWindows()
                               if isinstance(window, wx.Dialog) and window.GetParent() is frame
                               and window.IsModal()
                               and window.GetTitle() == translate("Translation — selected text derivatives")]
                    if len(dialogs) > 1:
                        raise AssertionError("Unexpected additional production translation dialog.")
                    if not dialogs:
                        timers.append(wx.CallLater(25, poll))
                        return
                    state["dialog"] = dialogs[0]
                    state["handles"].append(int(dialogs[0].GetHandle()))
                dialog = state["dialog"]
                if not state["button_sent"]:
                    if native.user.GetForegroundWindow() != dialog.GetHandle():
                        timers.append(wx.CallLater(25, poll))
                        return
                    matches = [control for control in dialog.GetChildren() if isinstance(control, wx.Button)
                               and control.GetName() == accessible_caption(translate("&Fetch languages"))]
                    if len(matches) != 1 or not matches[0].IsEnabled():
                        raise AssertionError("The actual Fetch languages button is unavailable.")
                    native.require_foreground(dialog.GetHandle())
                    matches[0].SetFocus()
                    if native.focus() != matches[0].GetHandle():
                        timers.append(wx.CallLater(25, poll))
                        return
                    state["button_sent"] = True
                    row["keys"].append({"key": "SPACE", "action": "actual_Fetch_languages",
                                        "hwnd": int(dialog.GetHandle()), "focus": int(native.focus())})
                    if not simulator.Char(wx.WXK_SPACE):
                        raise RuntimeError("Windows refused the real translation button.")
                handle = native.chooser(dialog.GetHandle(), translate("Approve supported-language discovery"))
                if handle:
                    state["approval"] = int(handle)
                    if int(handle) not in state["handles"]:
                        state["handles"].append(int(handle))
                    snapshot = native_snapshot(native, handle)
                    snapshot["original_static_text"] = old_scope(handle)
                    snapshot["original_scope_matched"] = ENDPOINT in snapshot["original_static_text"]
                    buttons = asr["native_consent_buttons"](native, handle)
                    snapshot["asr_buttons"] = list(map(int, buttons)) if buttons else None
                    comparable = json.dumps(snapshot, sort_keys=True, ensure_ascii=True)
                    if comparable != state["last"]:
                        if len(row["snapshots"]) < 8:
                            row["snapshots"].append(snapshot)
                        else:
                            row["snapshots"][-1] = snapshot
                        state["last"] = comparable
                        persist()
                    no = default_no(snapshot, os.getpid())
                    if no and state["uia_thread"] is None:
                        thread = threading.Thread(target=observe_uia,
                            args=(native, int(handle), os.getpid(), state["uia"], state["uia_done"]),
                            daemon=True, name="owned-translation-consent-uia")
                        state["uia_thread"] = thread
                        threads.append(thread)
                        thread.start()
                    if no and state["uia_done"].is_set() and not state["no_sent"]:
                        state["uia_thread"].join(timeout=0)
                        if state["uia_thread"].is_alive():
                            raise AssertionError("UIA observation has not actually settled.")
                        row["uia"] = state["uia"]
                        native.require_foreground(handle)
                        if native.focus() != no:
                            raise AssertionError("The exact default No lost native focus.")
                        state["no_sent"] = True
                        row["keys"].append({"key": "ENTER", "action": "actual_default_No_only",
                                            "hwnd": int(handle), "focus": int(no)})
                        if not simulator.Char(wx.WXK_RETURN):
                            raise RuntimeError("Windows refused actual default No.")
                        persist()
                elif state["no_sent"] and native.user.GetForegroundWindow() == dialog.GetHandle():
                    if native.user.IsWindow(state["approval"]):
                        raise AssertionError("The native approval has not actually returned.")
                    unchanged()
                    if state["uia"].get("status") != "OBSERVED" or ENDPOINT not in state["uia"].get("text", ""):
                        raise AssertionError("The actual read-only UIA Text did not expose the exact selected endpoint.")
                    row["consent_returned"] = True
                    row["status"] = "PASS"
                    if not state["close_requested"]:
                        state["close_requested"] = True
                        dialog.Close()  # Original idle production close after the prompt actually returned.
                timers.append(wx.CallLater(25, poll))
            except BaseException:
                if not row["errors"]:
                    row["errors"].append(traceback.format_exc()[-8192:])
                persist()
                # Never send Escape to a YES_NO-only task dialog or close a parent
                # while its child remains active. Default No above is the sole input.
                if state["no_sent"] and state["dialog"] is not None:
                    prompt = state["approval"]
                    if (not prompt or not native.user.IsWindow(prompt)) and not state["close_requested"]:
                        state["close_requested"] = True
                        state["dialog"].Close()
                # A failed native boundary stays alive for the independent hard guard.

        def invoke():
            timers.append(wx.CallLater(25, poll))
            try:
                translation_dialog.show_translation(frame, initial_profile_id=profile.id,
                    initial_text="Synthetic source remains unchanged.", title="Consent only")
                state["returned"] = True
                unchanged()
                if row["errors"] or not row.get("consent_returned"):
                    raise AssertionError("The production consent flow did not return through actual No.")
            except BaseException:
                row["errors"].append(traceback.format_exc()[-8192:])
                row["status"] = "FAIL"
            finally:
                state["returned"] = True
                frame.Close()
                persist()
            close_deadline = min(overall, time.monotonic() + 3)
            def closed():
                live = [handle for handle in state["handles"] if native.user.IsWindow(handle)]
                row["remaining_owned_windows"] = live
                if live and time.monotonic() < close_deadline:
                    timers.append(wx.CallLater(25, closed))
                    return
                if live or any(thread.is_alive() for thread in threads):
                    row["errors"].append("An owned diagnostic window or observation thread remains active.")
                    row["status"] = "FAIL"
                else:
                    row["owned_cleanup"] = "PASS"
                persist()
                if row["status"] == "PASS" and index == 0:
                    wx.CallAfter(locale, 1)
                else:
                    gui.ExitMainLoop()
            timers.append(wx.CallLater(25, closed))
        wx.CallAfter(invoke)

    locale(0)
    try:
        gui.MainLoop()
        if set(report["locales"]) != {"en", "uk"} or any(
                row["status"] != "PASS" or row["owned_cleanup"] != "PASS" or row["errors"]
                for row in report["locales"].values()):
            raise AssertionError("Both production consent observations and normal closes are required.")
        report["status"], report["owned_cleanup"] = "OBSERVED", "PASS"
    finally:
        for timer in timers:
            timer.Stop()
        done.set()
        persist()


class Contracts(unittest.TestCase):
    product = None
    def static_observer(self, pid):
        from types import SimpleNamespace
        native = SimpleNamespace(
            user=SimpleNamespace(GetWindow=lambda handle, action: 21 if handle == 20 and action == 5 else 0),
            process_id=lambda handle: pid,
            text=lambda handle, class_name=False: "Static" if class_name else ENDPOINT)
        return original_message_observer(self.product / "scripts/windows_local_companion_gui_smoke.py", native)
    def test_exact_original_static_observer_has_its_real_globals(self):
        self.assertEqual(self.static_observer(os.getpid())(20), ENDPOINT)
    def test_exact_original_static_observer_refuses_a_foreign_child(self):
        with self.assertRaises(AssertionError):
            self.static_observer(os.getpid() + 1)(20)
    def rows(self):
        return [{"pid": 10, "hwnd": 20, "role": 50032, "name": "Approval"},
                {"pid": 10, "hwnd": 0, "role": 50020, "name": "At " + ENDPOINT}]
    def test_actual_text_scope(self):
        self.assertIn(ENDPOINT, uia_scope(self.rows(), 20, 10))
    def test_window_title_is_not_body_authority(self):
        rows = self.rows()
        rows[0]["name"], rows[1]["name"] = ENDPOINT, ""
        self.assertNotIn(ENDPOINT, uia_scope(rows, 20, 10))
    def test_foreign_provider_process_is_refused(self):
        rows = self.rows()
        rows[1]["pid"] = 11
        with self.assertRaises(ValueError): uia_scope(rows, 20, 10)
    def test_different_native_root_is_refused(self):
        with self.assertRaises(ValueError): uia_scope(self.rows(), 21, 10)
    def test_empty_and_excess_graphs_are_refused(self):
        for rows in ([], self.rows() * 65):
            with self.assertRaises(ValueError): uia_scope(rows, 20, 10)
    def test_truncated_or_unbounded_names_cannot_pass(self):
        rows = self.rows()
        rows[1]["name"] = "x" * 16385
        with self.assertRaises(ValueError): uia_scope(rows, 20, 10)
    def test_total_native_text_is_bounded(self):
        rows = self.rows() + [dict(self.rows()[1], name="x" * 16000) for _ in range(3)]
        with self.assertRaises(ValueError): uia_scope(rows, 20, 10)
    def test_non_text_provider_name_is_not_scope(self):
        rows = self.rows()
        rows[1]["role"] = 50000
        self.assertNotIn(ENDPOINT, uia_scope(rows, 20, 10))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()
    if args.selftest:
        if args.product is None:
            parser.error("--selftest requires the fixed --product source")
        Contracts.product = args.product.resolve(strict=True)
        result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Contracts))
        if (result.testsRun != 10 or result.errors or result.failures or result.skipped
                or result.expectedFailures or result.unexpectedSuccesses or not result.wasSuccessful()):
            return 1
        print(json.dumps({"status": "PASS", "cases": 10, "native": "NOT_RUN"}))
        return 0
    if args.product is None or args.output is None:
        parser.error("--product and --output are required for actual native observation")
    args.output = args.output.absolute()
    if args.output.exists():
        raise ValueError("Use a new exact diagnostic report path.")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    report = {"schema": "resonance-qwen-native-consent-observation/1", "status": "FAIL",
              "scope": "PRODUCTION_DIALOG_SOURCE_ONLY", "inference": "NOT_RUN",
              "model_assets": "NONE", "errors": [], "owned_cleanup": "NOT_CONFIRMED"}
    def persist():
        raw = (json.dumps(report, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode("ascii")
        if len(raw) > 524288:
            raise ValueError("The fixed native consent report exceeded its bound.")
        temporary = args.output.with_suffix(".next")
        with temporary.open("xb") as stream:
            stream.write(raw)
        os.replace(temporary, args.output)
    try:
        run(args, report, persist)
    except BaseException:
        report["errors"].append(traceback.format_exc()[-8192:])
        persist()
        raise
    print(json.dumps({"status": report["status"], "locales": list(report["locales"]),
                      "owned_cleanup": report["owned_cleanup"], "inference": "NOT_RUN"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
