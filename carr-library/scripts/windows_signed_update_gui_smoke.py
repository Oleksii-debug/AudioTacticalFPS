"""Real installed signed-update UI, synthetic local owner/TLS/TUF authority.

This gate uses the ordinary installed loader, worker, signed review, downloader
and new-folder preparation through actual native keyboard controls. It never
injects a controller, disables TLS validation, executes a candidate application,
or claims a live publisher, NVDA, listening or update activation.
"""
from __future__ import annotations

import argparse
import ast
from hashlib import sha1, sha256
import importlib.util
import json
import os
from pathlib import Path
import re
import runpy
import sys
import threading
import time
import traceback

UTILITY_BLOB = "2791de9b993ce9ac3f583e5312af509939dabfb9"
UNWIND_BLOB = "c88ce3e36a60f9de1ef16062d19a36fb3bb5ab82"
FIXTURE_BLOB = "ce885b4e18b40af051f1f2b21642021f1e31ac47"
TOTAL_SECONDS = 300
HARD_SECONDS = 330


def blob(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def trusted_source(path, expected):
    raw = Path(path).read_bytes()
    if len(raw) > 256 * 1024 or blob(raw) != expected:
        raise ValueError("The exact reviewed native helper changed.")
    return raw


def utilities(utility, unwind):
    trusted_source(utility, UTILITY_BLOB)
    namespace = runpy.run_path(str(utility))
    raw = trusted_source(unwind, UNWIND_BLOB)
    tree = ast.parse(raw, filename=str(unwind))
    nodes = [node for node in tree.body if isinstance(node, ast.ClassDef)
             and node.name == "NativeModalFailureUnwind"]
    if len(nodes) != 1:
        raise ValueError("The original bounded native unwind is missing.")
    cleanup = {}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(unwind), "exec"), cleanup)
    return namespace["NativeWindows"], namespace["installed_identity"], cleanup["NativeModalFailureUnwind"]


def fixture_module():
    path = Path(__file__).with_name("signed_update_native_fixture.py")
    trusted_source(path, FIXTURE_BLOB)
    spec = importlib.util.spec_from_file_location("_signed_update_native_fixture", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_probe(args, report, persist):
    fixture = fixture_module()
    NativeWindows, installed_identity, NativeModalFailureUnwind = utilities(args.utility, args.unwind)
    identity = installed_identity(args.checkout, args.source_commit, args.source_tree)
    from carr_library.native_runtime import activate_bundled_runtime
    native_runtime = activate_bundled_runtime()
    from carr_library.installation_lease import application_lease
    from carr_library.native_checks import _manifest
    from carr_library.application import LibraryApp
    from carr_library.security.installed_updates import InstalledUpdateController
    from carr_library.security.updates import require_verified_package
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui.trust_labels import translator
    from carr_library.ui.signed_update_flow import SETUP_EXPLANATION, CANCEL_EXPLANATION
    import wx

    if wx.Platform != "__WXMSW__":
        raise RuntimeError("Use actual native wxMSW controls.")
    state = fixture.read_state(args.fixture)
    target = json.loads(fixture.read_small(args.fixture / "target.json"))
    if ((state["source_commit"], state["source_tree"]) != (args.source_commit, args.source_tree)
            or (target["source_commit"], target["source_tree"]) != (args.source_commit, args.source_tree)):
        raise ValueError("The synthetic fixture belongs to different application bytes.")
    installed_root = Path(identity["installation_root"]).resolve(strict=True)
    environment = Path(identity["environment"]).resolve(strict=True)
    for external in (args.work, args.output):
        for retained in (installed_root, args.checkout, args.fixture, args.utility.parent, args.unwind.parent):
            if external.is_relative_to(retained) or retained.is_relative_to(external):
                raise ValueError("Keep native work and text evidence outside all retained source and fixture inputs.")
    manifest_before = (installed_root / "bundle-manifest.json").read_bytes()
    manifest = _manifest(installed_root)
    if (sha256(manifest_before).hexdigest() != target["manifest_sha256"]
            or manifest["files"].get("updates/owner-source.json") != state["profile_sha256"]
            or sha256((installed_root / "updates/owner-source.json").read_bytes()).hexdigest()
               != state["profile_sha256"]):
        raise ValueError("The actual installed owner profile differs from the complete fixture target.")
    report["installed_before"] = identity
    report["fixture"] = {**state, "target": target}
    native = NativeWindows()
    runtime_handles, timers = [], []
    events = {"failed": False, "done": False, "waiting": None, "deadline": None,
              "phase": "initializing", "first_failure": None, "close_requested": False}
    failure_reasons = []
    started = time.monotonic()
    frame = None
    sequence = None

    def phase(value):
        events["phase"] = value
        report["phase"] = value
        persist()

    def checked(name, condition):
        if not condition:
            raise AssertionError(name)
        report["checks"].append(name)
        persist()

    def observe(label):
        if len(report["observations"]) >= 48:
            return
        row = {"label": label, "phase": events["phase"]}
        for name, read in {
            "foreground": lambda: int(native.user.GetForegroundWindow() or 0),
            "focus": lambda: int(native.focus() or 0),
            "frame_working": lambda: bool(frame.working),
            "frame_status": lambda: frame.status.GetValue()[:4096],
        }.items():
            try:
                row[name] = read()
            except Exception as error:
                row[name] = {"error": type(error).__name__}
        for name in ("foreground", "focus"):
            handle = row.get(name)
            if not isinstance(handle, int) or not handle:
                continue
            try:
                row[name + "_pid"] = native.process_id(handle)
                if row[name + "_pid"] == os.getpid():
                    row[name + "_class"] = native.text(handle, class_name=True)
                    row[name + "_text"] = native.text(handle)[:2048]
                    row[name + "_visible"] = bool(native.user.IsWindowVisible(handle))
                    row[name + "_enabled"] = bool(native.user.IsWindowEnabled(handle))
                    row[name + "_owner"] = int(native.user.GetWindow(handle, 4) or 0)
            except Exception as error:
                row[name + "_observation_error"] = type(error).__name__ + ": " + str(error)[:512]
        report["observations"].append(row)

    def fail(error):
        if events["failed"]:
            if len(report["cleanup_errors"]) < 4:
                report["cleanup_errors"].append(str(error)[:2048])
            return
        events["failed"] = True
        events["first_failure"] = str(error)
        report["errors"].append(str(error)[:16384])
        observe("first failure before cleanup")
        phase("waiting for ordinary worker cancellation")
        if sequence is not None:
            try:
                sequence.close()
            except BaseException:
                report["cleanup_errors"].append(traceback.format_exc()[:2048])
        if frame is not None and bool(frame):
            frame.cancel_event.set()  # Failure cleanup only, never an accepted UI action.

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            fail(traceback.format_exc())
            return True

    gui = ProbeApp(False)
    gui.SetExitOnFrameDelete(False)
    simulator = wx.UIActionSimulator()
    library = LibraryApp(args.work / "Бібліотека оновлень — Ω")
    workspace = library.create_workspace("Synthetic signed-update source preservation")
    topic = library.create_topic(workspace, "Retained original research")
    book = library.add_text(workspace, "Незмінене джерело — Ω",
        "Original research is retained. Український текст не змінено.",
        authors=("Synthetic qualifier",), language="uk")
    source_path = library.assets.resolve(book["asset"])
    source_bytes = source_path.read_bytes()
    parent = args.work / "Нова програма — Ω"
    parent.mkdir()
    parent_identity = parent.stat()
    prepared = parent / ("Resonance-native-" + args.language)
    frame = DesktopFrame(library, ui_language=args.language)
    frame._open_workspace(workspace, topic)
    original_scope = frame.active
    if original_scope != (workspace, topic):
        raise AssertionError("The real research scope was not opened.")
    frame.SetSize((1180, 940))
    gui.SetTopWindow(frame)
    frame.Show()
    frame.Raise()
    tr = translator(frame)

    def owns(window):
        try:
            handle = int(window.GetHandle() or 0)
            if not handle or native.process_id(handle) != os.getpid():
                return False
            current = window
            for _ in range(16):
                if current == frame:
                    return True
                current = current.GetParent()
                if current is None:
                    return False
        except (RuntimeError, OSError):
            return False
        return False

    unwind = NativeModalFailureUnwind(wx, failure_reasons, owns)

    def wait(predicate, label, seconds=15):
        yield predicate, label, seconds

    def key(code, owner, modifiers=0):
        native.require_foreground(owner)
        if len(report["keys"]) >= 512:
            raise RuntimeError("The native keyboard evidence exceeds its bound.")
        report["keys"].append({"code": int(code), "modifiers": int(modifiers),
                               "owner": int(owner), "phase": events["phase"]})
        if not simulator.Char(code, modifiers):
            raise RuntimeError("Windows refused the actual owned keyboard input.")

    def children(window):
        pending, result = [window], []
        while pending:
            current = pending.pop(0)
            result.append(current)
            pending.extend(current.GetChildren())
            if len(result) + len(pending) > 512:
                raise RuntimeError("The native control tree exceeds its bound.")
        return result

    def dialog(title):
        matches = []
        for window in wx.GetTopLevelWindows():
            if isinstance(window, wx.Dialog) and owns(window) and window.IsShown():
                handle = int(window.GetHandle() or 0)
                if (window.GetTitle() == tr(title) and window.IsModal()
                        and native.user.IsWindowVisible(handle)
                        and native.user.IsWindowEnabled(handle)
                        and native.user.GetForegroundWindow() == handle):
                    matches.append(window)
        if len(matches) > 1:
            raise AssertionError("More than one exact owned native dialog is active.")
        return matches[0] if matches else None

    def control(window, label, kind):
        result = [item for item in children(window) if isinstance(item, kind)
                  and item.GetName() == tr(label) and item.IsShown() and item.IsEnabled()]
        if len(result) != 1:
            raise AssertionError("Expected one enabled native control: " + label)
        return result[0]

    def reader(window, caption):
        item = control(window, caption, wx.TextCtrl)
        handle = int(item.GetHandle())
        preceding = native.user.GetWindow(handle, 3)
        checked("native readonly reader and preceding caption: " + caption,
            not item.IsEditable() and native.process_id(handle) == os.getpid()
            and preceding and native.process_id(preceding) == os.getpid()
            and native.text(preceding, class_name=True).casefold() == "static"
            and native.text(preceding) == tr(caption))
        return item

    def default_cancel(window):
        cancel = window.FindWindow(wx.ID_CANCEL)
        if cancel is None:
            raise AssertionError("The actual review has no cancellation control.")
        get_style = native.user.GetWindowLongW
        get_style.argtypes = [native.w.HWND, native.c.c_int]
        get_style.restype = native.w.LONG
        checked("native review retains default Cancel",
            native.process_id(cancel.GetHandle()) == os.getpid()
            and get_style(cancel.GetHandle(), -16) & 0xF == 1)
        return cancel

    def tab_to(item, window):
        owner = int(window.GetHandle())
        for _ in range(96):
            if native.focus() == int(item.GetHandle()):
                return
            key(wx.WXK_TAB, owner)
            yield from wait(lambda: True, "native Tab event turn")
        raise AssertionError("The actual native Tab order did not reach the requested control.")

    def activate(window, label):
        item = control(window, label, wx.Button)
        yield from tab_to(item, window)
        checked("actual focused native button: " + label,
                native.focus() == int(item.GetHandle()))
        key(wx.WXK_SPACE, int(window.GetHandle()))

    def idle():
        return not frame.working and native.user.GetForegroundWindow() == frame.GetHandle()

    def open_status():
        phase("open actual signed-update menu")
        yield from wait(idle, "main frame idle before the actual menu")
        menus = frame.menu_bar
        candidates = []
        for index in range(menus.GetMenuCount()):
            enabled = [item for item in menus.GetMenu(index).GetMenuItems()
                       if not item.IsSeparator() and item.IsEnabled()]
            for position, item in enumerate(enabled):
                if item.GetItemLabelText() in ("License and signed updates", tr("License and signed updates")):
                    candidates.append((index, position))
        if len(candidates) != 1:
            raise AssertionError("The real menu has no unique signed-update action.")
        index, position = candidates[0]
        handle = int(frame.GetHandle())
        key(wx.WXK_F10, handle)
        yield from wait(lambda: True, "native menu activation event turn")
        key(wx.WXK_HOME, handle)
        for _ in range(index):
            key(wx.WXK_RIGHT, handle)
        key(wx.WXK_DOWN, handle)
        key(wx.WXK_HOME, handle)
        for _ in range(position):
            key(wx.WXK_DOWN, handle)
        key(wx.WXK_RETURN, handle)
        yield from wait(lambda: dialog("License and signed updates"),
                        "actual owner-profile status dialog", 30)
        return dialog("License and signed updates")

    def reviewed_release():
        yield from wait(lambda: dialog("Review signed update"),
                        "real TUF-authenticated update review", 45)
        window = dialog("Review signed update")
        default_cancel(window)
        text = reader(window, "Verified update details").GetValue()
        checked("actual signed review binds source, build and complete target",
                args.source_commit in text and target["sha256"] in text
                and target["version"] in text and str(target["bytes"]) in text
                and "SYNTHETIC" in text.upper())
        return window

    def check_online():
        window = yield from open_status()
        yield from activate(window, "Check configured online source")
        return (yield from reviewed_release())

    def choose_directory(title, selected):
        selected = selected.resolve(strict=True)
        previous = selected.stat()
        found = {}
        def visible_chooser():
            handle = native.chooser(frame.GetHandle(), tr(title))
            if not handle or not native.user.IsWindowVisible(handle) or not native.user.IsWindowEnabled(handle):
                return False
            found["handle"] = handle
            return True
        yield from wait(visible_chooser, "visible owned native folder chooser")
        handle = found["handle"]
        key(ord("D"), handle, wx.MOD_ALT)
        yield from wait(lambda: native.address(handle), "actual native address edit")
        address = native.address(handle)
        if not wx.TheClipboard.Open():
            raise RuntimeError("The native clipboard is unavailable.")
        try:
            if not wx.TheClipboard.SetData(wx.TextDataObject(str(selected))):
                raise RuntimeError("The exact native folder path could not be placed on the clipboard.")
        finally:
            wx.TheClipboard.Close()
        key(ord("A"), handle, wx.MOD_CONTROL)
        key(ord("V"), handle, wx.MOD_CONTROL)
        yield from wait(lambda: native.text(address) == str(selected), "exact pasted folder path")
        key(wx.WXK_RETURN, handle)
        yield from wait(lambda: native.directory_ready(handle, address, selected),
                        "actual completed folder navigation")
        checked("selected directory identity retained before confirmation",
                os.path.samestat(previous, selected.stat()))
        confirmation = native.confirmation(handle)
        for _ in range(64):
            if native.focus() == confirmation:
                break
            key(wx.WXK_TAB, handle)
            yield from wait(lambda: True, "native folder confirmation Tab event")
        checked("actual focused native folder confirmation", native.focus() == confirmation)
        key(wx.WXK_SPACE, handle)

    def choose_name():
        yield from wait(lambda: dialog("Prepare new application folder"), "native new-folder name dialog")
        window = dialog("Prepare new application folder")
        entries = [item for item in children(window) if isinstance(item, wx.TextCtrl)
                   and item.IsEditable() and item.IsShown() and item.IsEnabled()]
        if len(entries) != 1:
            raise AssertionError("The actual new-folder name dialog has no unique editable name.")
        entry = entries[0]
        yield from tab_to(entry, window)
        if not wx.TheClipboard.Open():
            raise RuntimeError("Native clipboard unavailable for the new folder name.")
        try:
            if not wx.TheClipboard.SetData(wx.TextDataObject(prepared.name)):
                raise RuntimeError("Native folder-name clipboard write failed.")
        finally:
            wx.TheClipboard.Close()
        key(ord("A"), window.GetHandle(), wx.MOD_CONTROL)
        key(ord("V"), window.GetHandle(), wx.MOD_CONTROL)
        yield from wait(lambda: entry.GetValue() == prepared.name, "exact native new-folder name")
        affirmative = window.FindWindow(wx.ID_OK)
        yield from tab_to(affirmative, window)
        key(wx.WXK_SPACE, window.GetHandle())

    def controller():
        value = frame.trust_controller
        if type(value) is not InstalledUpdateController or value.source.profile_sha256 != state["profile_sha256"]:
            raise AssertionError("The ordinary installed menu did not admit its sealed owner controller.")
        if value.updates.ca_pem is not None:
            raise AssertionError("The production TLS client was replaced by custom test authority.")
        return value

    def target_requests(server):
        return [row for row in server.snapshot() if row["path"].startswith("/updates/targets/")]

    def retained_prefix():
        paths = list(controller().updates.partials.rglob("response.part"))
        return [(path, path.stat().st_size) for path in paths if path.is_file()]

    def scenarios(server):
        yield from wait(lambda: frame.IsActive() and native.user.GetForegroundWindow() == frame.GetHandle(),
                        "actual installed main frame is foreground")
        checked("application startup creates no owner controller or network request",
                frame.trust_controller is None and server.snapshot() == [])
        window = yield from open_status()
        owner = controller()
        status = reader(window, "License and update status").GetValue()
        checked("actual installed profile status shows the fixed synthetic endpoint",
                state["endpoint"] in status and owner.source.source_commit == args.source_commit)
        checked("reading the installed source profile does not contact the server", server.snapshot() == [])
        yield from activate(window, "Update setup information")
        yield from wait(lambda: dialog("Signed update setup"), "native signed-update setup explanation")
        explanation = dialog("Signed update setup")
        text = reader(explanation, "License and update status").GetValue()
        checked("native setup retains explicit trust and cancellation guidance",
                tr(SETUP_EXPLANATION) in text and tr(CANCEL_EXPLANATION) in text)
        key(wx.WXK_ESCAPE, explanation.GetHandle())
        yield from wait(lambda: dialog("License and signed updates"), "return from native setup help")
        yield from activate(dialog("License and signed updates"), "Check configured online source")
        review = yield from reviewed_release()
        checked("metadata checking and review do not download the target", target_requests(server) == [])
        key(wx.WXK_ESCAPE, review.GetHandle())
        yield from wait(idle, "native review cancellation returns to the current program")
        checked("declined review retains no package or prepared application",
                controller()._reviewed_package is None and not prepared.exists()
                and target_requests(server) == [])
        report["review_cancellation"] = "PASS"

        phase("cancel an actual owned HTTPS target transfer")
        review = yield from check_online()
        server.pause_next.set()
        yield from activate(review, "Download verified package")
        yield from wait(lambda: frame.working and server.paused.is_set()
                        and any(0 < size < target["bytes"] for _path, size in retained_prefix()),
                        "actual target bytes arrive before native cancellation", 30)
        parents = native.parents()
        pids = [pid for pid, parent_pid in parents.items() if parent_pid == os.getpid()]
        checked("real download has an owned native Python child", len(pids) == 1)
        handle = native.hold_process(pids[0], sys.executable)
        runtime_handles.append(handle)
        report["cancelled_worker_pid"] = pids[0]
        progress = getattr(frame, "operation_progress", None)
        checked("the actual desktop operation exposes cancellation and progress",
                progress is not None and frame.cancel_button.IsEnabled())
        yield from tab_to(frame.cancel_button, frame)
        key(wx.WXK_SPACE, frame.GetHandle())
        yield from wait(lambda: not frame.working and native.exited(handle),
                        "actual cancellation settles its native child", 30)
        server.release.set()
        prefix = retained_prefix()
        checked("cancelled transfer retains only an unverified bounded prefix",
                controller()._reviewed_package is None
                and any(0 < size < target["bytes"] for _path, size in prefix)
                and not list(controller().updates.downloads.glob("*.zip"))
                and not prepared.exists())
        report["download_cancellation"] = {"status": "PASS", "pid": pids[0],
            "owned_child_exited": True, "prefix_bytes": [size for _path, size in prefix]}

        phase("resume and authenticate the complete target")
        review = yield from check_online()
        yield from activate(review, "Download verified package")
        yield from wait(lambda: dialog("Verified package ready"), "actual complete signed package", 90)
        package_window = dialog("Verified package ready")
        default_cancel(package_window)
        package = controller()._reviewed_package
        require_verified_package(package)
        checked("ordinary production package is authenticated against the exact reviewed target",
                package.release.sha256 == target["sha256"]
                and fixture.digest_file(package.path) == (target["sha256"], target["bytes"]))
        resumed = [row for row in target_requests(server) if row["status"] == 206]
        checked("the actual retry resumes a retained prefix with a native HTTPS range request",
                resumed and all(row["range"] and row["bytes"] > 0 for row in resumed))
        report["download_resume"] = {"status": "PASS", "requests": resumed,
                                    "package_sha256": target["sha256"]}
        next_step = reader(package_window, "Verified package and next step").GetValue()
        checked("native package review states the separate Install.cmd handoff",
                "Install.cmd" in next_step and str(package.path) in next_step)
        yield from activate(package_window, "Prepare new application folder")
        yield from choose_directory("Choose the parent folder for the new application", parent)
        yield from choose_name()
        phase("prepare a genuinely verified new application folder")
        yield from wait(lambda: dialog("New application folder ready"),
                        "real full-bundle verification and no-replace publication", 90)
        complete = dialog("New application folder ready")
        default_cancel(complete)
        text = reader(complete, "Verified package and next step").GetValue()
        checked("native final review identifies the new folder and explicit installer",
                str(prepared) in text and "Install.cmd" in text)
        raw = (prepared / "bundle-manifest.json").read_bytes()
        checked("prepared folder has the exact complete sealed bundle and no activated environment",
                sha256(raw).hexdigest() == target["manifest_sha256"]
                and not (prepared / ".venv").exists()
                and os.path.samestat(parent_identity, parent.stat()))
        fixture.bundle_inventory(prepared, json.loads(raw))
        report["prepared"] = {"status": "PASS", "path": str(prepared),
            "manifest_sha256": sha256(raw).hexdigest(), "activation": "NOT_RUN",
            "candidate_code_execution": "NOT_RUN", "sealed_files": target["sealed_files"]}
        key(wx.WXK_ESCAPE, complete.GetHandle())
        yield from wait(idle, "close final handoff without launching or switching application")

        phase("use the unchanged offline mirror and shared trust history")
        request_count = len(server.snapshot())
        window = yield from open_status()
        yield from activate(window, "Check offline update repository")
        yield from choose_directory("Choose the signed offline repository folder",
                                    args.fixture / "repository")
        review = yield from reviewed_release()
        checked("offline checking shares rollback history without an online request",
                controller().offline_updates.metadata == controller().updates.metadata
                and len(server.snapshot()) == request_count)
        key(wx.WXK_ESCAPE, review.GetHandle())
        yield from wait(idle, "offline review declines without another operation")
        report["offline_review"] = "PASS"
        checked("original source and selected research scope remain unchanged",
                source_path.read_bytes() == source_bytes and frame.library is library
                and frame.active == original_scope)
        checked("original installed manifest and owner source remain unchanged",
                (installed_root / "bundle-manifest.json").read_bytes() == manifest_before
                and sha256((installed_root / "updates/owner-source.json").read_bytes()).hexdigest()
                    == state["profile_sha256"])
        checked("no native child remains after the completed update flow",
                not [pid for pid, parent_pid in native.parents().items() if parent_pid == os.getpid()]
                and all(native.exited(value) for value in runtime_handles))
        report["installed_after"] = installed_identity(args.checkout, args.source_commit, args.source_tree)
        checked("full installed Python origins stay exact", report["installed_after"] == identity)
        phase("normal main-frame close")
        key(wx.WXK_F4, frame.GetHandle(), wx.MOD_ALT)
        yield from wait(lambda: not bool(frame) or frame.IsBeingDeleted(), "ordinary desktop close")
        events["done"] = True

    with application_lease(prefix=environment), fixture.LocalHttpsSource(args.fixture) as server:
        sequence = scenarios(server)
        def schedule():
            timer = wx.CallLater(25, tick)
            timers[:] = [timer]

        def tick():
            timers.clear()
            if events["done"]:
                gui.ExitMainLoop()
                return
            if events["failed"]:
                try:
                    if (not frame or not frame.working) and not [
                            pid for pid, parent_pid in native.parents().items() if parent_pid == os.getpid()]:
                        if not unwind.info["started"]:
                            unwind.fail(events["first_failure"])
                    else:
                        schedule()
                except BaseException:
                    if len(report["cleanup_errors"]) < 4:
                        report["cleanup_errors"].append(traceback.format_exc()[:2048])
                    schedule()
                return
            try:
                if time.monotonic() - started >= TOTAL_SECONDS:
                    raise TimeoutError("The native signed-update flow exceeded its original aggregate limit.")
                if events["waiting"] is None:
                    try:
                        events["waiting"] = next(sequence)
                    except StopIteration:
                        if not events["done"]:
                            raise RuntimeError("The native sequence ended without its normal close.")
                        gui.ExitMainLoop()
                        return
                    events["deadline"] = time.monotonic() + events["waiting"][2]
                    schedule()
                    return
                predicate, label, _seconds = events["waiting"]
                if time.monotonic() >= events["deadline"]:
                    raise TimeoutError("Timed out: " + label)
                if predicate():
                    report["checks"].append(label)
                    events["waiting"] = None
                    persist()
                schedule()
            except BaseException:
                fail(traceback.format_exc())
                schedule()

        try:
            schedule()
            gui.MainLoop()
        finally:
            unwind.stop(timers)
            report["failure_cleanup"] = dict(unwind.info)
            report["network_requests"] = server.snapshot()
            report["server_errors"] = list(server.errors)
            if frame and not frame.IsBeingDeleted():
                frame.Destroy()
            for handle in runtime_handles:
                native.kernel.CloseHandle(handle)
            persist()
    report["network_requests"] = server.snapshot()
    report["server_errors"] = list(server.errors)
    persist()
    if events["failed"]:
        raise RuntimeError(events["first_failure"])
    if not events["done"] or report["server_errors"]:
        raise RuntimeError("The ordinary native flow or owned HTTPS server did not finish.")
    report["owned_cleanup"] = "PASS"
    report["source_sha256"] = sha256(source_bytes).hexdigest()
    report["wx"] = wx.version()
    report["native_runtime"] = "ORIGINAL_FULL_F317_AND_REVIEWED_SUPPLEMENT"
    phase("complete")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("checkout", "fixture", "utility", "unwind", "work", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--source-tree", required=True)
    parser.add_argument("--language", choices=("en", "uk"), required=True)
    args = parser.parse_args(argv)
    for value in (args.source_commit, args.source_tree):
        if not re.fullmatch("[0-9a-f]{40}", value):
            parser.error("Use complete exact source identities.")
    for name in ("checkout", "fixture", "utility", "unwind"):
        setattr(args, name, getattr(args, name).resolve(strict=True))
    args.work = args.work.absolute()
    args.output = args.output.absolute()
    if args.work == args.output or args.work.is_relative_to(args.output) or args.output.is_relative_to(args.work):
        parser.error("Keep the actual fixture data and bounded text evidence separate.")
    args.work.mkdir(parents=False, exist_ok=False)
    args.output.mkdir(parents=False, exist_ok=False)
    report = {
        "schema": "resonance-installed-signed-update-native/1", "status": "FAIL",
        "source_commit": args.source_commit, "source_tree": args.source_tree,
        "language": args.language, "phase": "preflight", "checks": [], "errors": [],
        "cleanup_errors": [], "keys": [], "observations": [],
        "owner_authority": "EXPLICIT_SYNTHETIC_PROFILE",
        "live_publisher": "NOT_QUALIFIED", "production_update_activation": "NOT_RUN",
        "nvda": "NOT_RUN", "physical_keyboard": "NOT_RUN",
    }
    lock = threading.RLock()
    def persist():
        with lock:
            raw = json.dumps(report, sort_keys=True, ensure_ascii=True, indent=2) + "\n"
            if len(raw.encode("utf-8")) > 256 * 1024:
                raise RuntimeError("The actual native report exceeded its bound.")
            (args.output / "qualification.json").write_text(raw, encoding="utf-8")
    def watchdog():
        try:
            (args.output / "watchdog.json").write_text(json.dumps({
                "status": "FAIL", "reason": "native aggregate watchdog",
                "seconds": HARD_SECONDS, "phase": report.get("phase"),
                "source_commit": args.source_commit}, ensure_ascii=True) + "\n", encoding="utf-8")
        finally:
            os._exit(86)
    timer = threading.Timer(HARD_SECONDS, watchdog)
    timer.daemon = True
    persist()
    timer.start()
    try:
        run_probe(args, report, persist)
        report["status"] = "PASS"
    except BaseException:
        report["errors"].append(traceback.format_exc()[:16384])
    finally:
        timer.cancel()
        persist()
    print(json.dumps(report, sort_keys=True, ensure_ascii=True), flush=True)
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
