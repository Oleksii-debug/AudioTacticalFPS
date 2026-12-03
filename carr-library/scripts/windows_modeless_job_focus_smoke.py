"""Model-free native job-focus regression on the full installed f317 desktop.

Use the actual installed .venv/Scripts/python.exe -I -B -X utf8. The
production DesktopFrame, planner window, PlannerPanelSession, executor,
report method and completion dispatch are unchanged. A bounded harmless
worker exercises the same background-job path without acquiring, admitting,
loading or requesting a model. The actual translation dialog is also opened
from its default frame and explicit planner owner, then closed by a native
button key. No native focus is repaired after job submission or modal close.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import re
import runpy
import sys
import threading
import time
import traceback

POLICY_BLOB = "23cb8be8e56e5500c5041ca88226249f08737878"
PYTHON_SHA256 = "f31751f4a8483f5ac7cd77ad83f8dfb80d9f2a7245bff1585e27516c777fb46f"
SECONDS = 90


def git_blob(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def run_probe(arguments, report, persist):
    from carr_library.audio.jobs import file_identity, verified_reader
    from carr_library.installation_lease import application_lease, plain
    from carr_library.native_checks import _manifest
    from carr_library.native_runtime import activate_bundled_runtime

    runtime_handle = activate_bundled_runtime()
    with ExitStack() as held:
        for path, expected in (
                (arguments.utility, arguments.utility_git_blob),
                (arguments.checkout / "scripts/ci_check.py", POLICY_BLOB)):
            info = plain(path)
            if not 0 < info.st_size <= 1024 * 1024:
                raise ValueError("The fixed qualification source exceeds its bound.")
            stream = held.enter_context(verified_reader(path, expected_identity=file_identity(info)))
            if git_blob(stream.read(info.st_size + 1)) != expected:
                raise ValueError("The reviewed native utility or installed-source policy changed.")
        utility = runpy.run_path(str(arguments.utility))
        identity = utility["installed_identity"](
            arguments.checkout, arguments.source_commit, arguments.source_tree)
        installation = Path(identity["installation_root"])
        manifest = _manifest(installation)
        path = installation / "python-provenance.json"
        info = plain(path)
        if not 0 < info.st_size <= 65536:
            raise ValueError("The installed Python provenance exceeds its bound.")
        stream = held.enter_context(verified_reader(path, expected_identity=file_identity(info)))
        raw = stream.read(info.st_size + 1)
        provenance = json.loads(raw)
        if (sha256(raw).hexdigest() != manifest["files"].get("python-provenance.json")
                or provenance.get("target") != "cpython-3.11.18-windows-x86_64-none"
                or provenance.get("download", {}).get("sha256") != PYTHON_SHA256):
            raise AssertionError("The running full installation is not the original f317 host.")
        for retained in (installation, arguments.checkout):
            if arguments.output.is_relative_to(retained) or retained.is_relative_to(arguments.output):
                raise ValueError("The synthetic probe output must be outside the installed/source payload.")
        report["installed_identity"] = identity
        report["python_archive_sha256"] = PYTHON_SHA256
        report["utility_git_blob"] = arguments.utility_git_blob
        persist()

        import wx
        from carr_library.application import LibraryApp
        from carr_library.local_companion_settings import selected_companion
        from carr_library.ui.desktop_app import DesktopFrame
        from carr_library.ui.local_planner import show_local_planner
        from carr_library.ui.translation_dialog import show_translation, UK as TRANSLATION_UK
        from carr_library.ui.studio_dialog_language import dialog_translator, accessible_caption

        if wx.Platform != "__WXMSW__" or not sys.flags.utf8_mode or not sys.dont_write_bytecode:
            raise RuntimeError("Use the real wxMSW desktop with explicit -I -B -X utf8.")
        if selected_companion("planner") is not None:
            raise RuntimeError("Use a fresh account with no remembered planner.")
        native = utility["NativeWindows"]()
        native.user.IsWindow.argtypes = [native.w.HWND]
        native.user.IsWindow.restype = native.w.BOOL
        release, entered, exited, done = (threading.Event() for _ in range(4))
        main_thread = threading.get_ident()
        state = {"panel": None, "finished": False, "failed": False,
                 "closing": False, "pending": None, "deadline": None,
                 "translation": None, "translation_handle": None,
                 "translation_pending": False, "translation_open": False,
                 "translation_returned": True, "translation_close_requested": False,
                 "translation_old_handles": set()}
        timers, received = [], []
        global_deadline = time.monotonic() + SECONDS

        def check(label, condition):
            if not condition:
                raise AssertionError(label)
            report["checks"].append(label)
            persist()

        def phase(label):
            report["phase"] = label
            persist()

        def fail(error):
            if not state["failed"]:
                try:
                    snapshot("before-failure-cleanup")
                except Exception as observation:
                    report["observation_error"] = type(observation).__name__
            message = str(error)
            if not state["failed"]:
                report["errors"].append(message[:16384])
            elif len(report["errors"]) < 4 and message[:2048] not in report["errors"]:
                report["errors"].append(message[:2048])
            state["failed"] = True
            release.set()
            persist()

        class ProbeApp(wx.App):
            def OnExceptionInMainLoop(self):
                fail(traceback.format_exc())
                return True

        gui = ProbeApp(False)
        report["wx"] = wx.version()
        library = LibraryApp(arguments.output / "Synthetic model-free library — Ω")
        workspace = library.create_workspace("Native job focus")
        frame = DesktopFrame(library, ui_language=arguments.language)
        gui.SetTopWindow(frame)
        gui.SetExitOnFrameDelete(False)
        frame.Show()
        frame.Raise()
        frame_handle = frame.GetHandle()

        def snapshot(label):
            panel = state["panel"]
            panel_alive = panel is not None and bool(panel) and not panel.IsBeingDeleted()
            foreground = int(native.user.GetForegroundWindow() or 0)
            focus = int(native.focus() or 0)
            row = {
                "label": label, "foreground_hwnd": foreground, "focus_hwnd": focus,
                "foreground_pid": native.process_id(foreground) if foreground else None,
                "frame_hwnd": frame_handle, "frame_active": bool(frame.IsActive()),
                "frame_working": bool(frame.working),
                "frame_status": frame.status.GetValue()[:2048],
                "panel_hwnd": int(panel.GetHandle()) if panel_alive else None,
                "panel_active": bool(panel.IsActive()) if panel_alive else None,
                "panel_busy": bool(panel.session.busy) if panel_alive else None,
                "panel_status": panel.status.GetValue()[:2048] if panel_alive else None,
                "worker_entered": entered.is_set(), "worker_exited": exited.is_set(),
            }
            report["observations"].append(row)
            persist()
            return row

        def worker():
            report["worker_thread_id"] = threading.get_ident()
            entered.set()
            try:
                if not release.wait(15):
                    raise TimeoutError("The harmless focus worker was not released.")
                return {"status": "VERIFIED", "outcome": "MODEL_FREE_NATIVE_FOCUS"}
            finally:
                exited.set()

        def wait(predicate, label, seconds=10):
            yield predicate, label, seconds

        translator = dialog_translator(frame, TRANSLATION_UK)
        translation_title = translator("Translation — selected text derivatives")
        translation_name = translator("Translation workspace")
        simulator = wx.UIActionSimulator()

        def find_translation():
            matches = []
            for window in wx.GetTopLevelWindows():
                if (not isinstance(window, wx.Dialog) or not bool(window)
                        or window.IsBeingDeleted()):
                    continue
                handle = int(window.GetHandle())
                if (handle in state["translation_old_handles"]
                        or window.GetTitle() != translation_title
                        or window.GetName() != translation_name):
                    continue
                if native.process_id(handle) != os.getpid():
                    raise AssertionError("The newly opened translation window has a foreign native PID.")
                matches.append(window)
            if len(matches) > 1:
                raise AssertionError("The actual new translation dialog is ambiguous.")
            if matches:
                state["translation"] = matches[0]
                state["translation_handle"] = int(matches[0].GetHandle())
                return matches[0]
            return None

        def translation_ready():
            dialog = find_translation()
            if dialog is None:
                return False
            handle = int(dialog.GetHandle())
            return bool(dialog.IsShown() and dialog.IsModal()
                        and native.user.IsWindowVisible(handle)
                        and native.user.IsWindowEnabled(handle)
                        and native.user.GetForegroundWindow() == handle)

        def open_translation(mode, owner):
            state["translation_pending"] = False
            if state["failed"] or state["finished"]:
                return
            state["translation_open"] = True
            try:
                if mode == "default_frame":
                    show_translation(frame)
                elif mode == "planner_dialog":
                    show_translation(frame, dialog_parent=owner)
                else:
                    raise ValueError("Use only the two fixed native translation owner modes.")
            except BaseException:
                fail(traceback.format_exc())
            finally:
                state["translation_open"] = False
                state["translation_returned"] = True

        def translation_cycle(mode, owner):
            owner_handle = int(owner.GetHandle())
            yield from wait(lambda: native.user.GetForegroundWindow() == owner_handle
                            and owner.IsActive(), "the initiating " + mode + " owns native foreground")
            state.update(translation=None, translation_handle=None, translation_pending=True,
                         translation_open=False, translation_returned=False,
                         translation_close_requested=False,
                         translation_old_handles={int(window.GetHandle()) for window
                            in wx.GetTopLevelWindows() if bool(window) and not window.IsBeingDeleted()})
            cycle = {"mode": mode, "status": "FAIL", "hwnd": None,
                     "expected_owner_hwnd": owner_handle, "wx_parent_hwnd": None,
                     "native_owner_hwnd": None, "modal_returned": False,
                     "dialog_destroyed": False, "foreground_after": None,
                     "owner_active_after": False, "close_key": "SPACE"}
            report["translation_owner_cycles"].append(cycle)
            persist()
            wx.CallAfter(open_translation, mode, owner)
            yield from wait(translation_ready, "the actual translation modal is ready for " + mode)
            dialog = state["translation"]
            handle = int(dialog.GetHandle())
            parent = dialog.GetParent()
            cycle.update(hwnd=handle, wx_parent_hwnd=int(parent.GetHandle()) if parent else None,
                         native_owner_hwnd=int(native.user.GetWindow(handle, 4) or 0),
                         dialog_pid=native.process_id(handle), owner_pid=native.process_id(owner_handle))
            persist()
            check("translation " + mode + " has its exact wx and native modal owner",
                  parent is owner and cycle["wx_parent_hwnd"] == owner_handle
                  and cycle["native_owner_hwnd"] == owner_handle
                  and cycle["dialog_pid"] == cycle["owner_pid"] == os.getpid())
            button = wx.Window.FindWindowById(wx.ID_CLOSE, dialog)
            if (button is None or not button.IsShown() or not button.IsEnabled()
                    or button.GetParent() is not dialog
                    or button.GetName() != accessible_caption(translator("Cl&ose"))):
                raise AssertionError("The actual translation Close control is not ready.")
            close_handle = int(button.GetHandle())
            if (native.process_id(close_handle) != os.getpid()
                    or native.user.GetAncestor(close_handle, 2) != handle):
                raise AssertionError("The actual Close key target escaped the translation dialog.")
            cycle["close_button_hwnd"] = close_handle
            # This is preparation for the real Close key, not focus repair after close.
            button.SetFocus()
            yield from wait(lambda: native.focus() == close_handle
                            and native.user.GetForegroundWindow() == handle,
                            "the exact translation Close control holds native focus")
            native.require_foreground(handle)
            key_error = None
            try:
                if not simulator.KeyDown(wx.WXK_SPACE):
                    raise AssertionError("The real native translation Close key-down failed.")
                native.require_foreground(handle)
            except BaseException as error:
                key_error = error
            finally:
                # Release only the Space introduced above, even if foreground
                # changed. A cleanup failure must not replace the first error.
                try:
                    if not simulator.KeyUp(wx.WXK_SPACE):
                        raise AssertionError("The real native translation Close key-up failed.")
                except BaseException as error:
                    if key_error is None:
                        key_error = error
                    else:
                        key_error.add_note("Owned Space release failed: " + str(error))
            if key_error is not None:
                raise key_error
            state["translation_close_requested"] = True
            yield from wait(lambda: state["translation_returned"]
                            and not native.user.IsWindow(handle),
                            "the actual translation modal returned and was destroyed for " + mode)
            cycle.update(modal_returned=True, dialog_destroyed=True)
            persist()
            yield from wait(lambda: native.user.GetForegroundWindow() == owner_handle
                            and owner.IsActive(), "the exact initiating " + mode + " regains native foreground")
            cycle.update(foreground_after=int(native.user.GetForegroundWindow() or 0),
                         owner_active_after=bool(owner.IsActive()), status="PASS")
            check("translation " + mode + " closes and returns native foreground to its actual owner",
                  cycle["modal_returned"] and cycle["dialog_destroyed"]
                  and cycle["foreground_after"] == owner_handle and cycle["owner_active_after"])
            persist()

        def sequence():
            yield from wait(lambda: native.user.GetForegroundWindow() == frame_handle,
                            "the real desktop is foreground")
            frame.choice.SetFocus()
            yield from wait(lambda: native.focus() == frame.choice.GetHandle(),
                            "a main-frame control holds native focus")
            snapshot("main-before-report")
            frame.report("Synthetic main-frame status — Перевірка Ω")
            yield from wait(lambda: native.focus() == frame.status.GetHandle(),
                            "an active main-frame report still focuses its status")
            row = snapshot("main-after-report")
            check("main-frame status reporting retains its existing focus behavior",
                  row["foreground_hwnd"] == frame_handle and row["frame_active"]
                  and frame.status.GetValue() == "Synthetic main-frame status — Перевірка Ω")
            yield from translation_cycle("default_frame", frame)

            panel = state["panel"] = show_local_planner(frame)
            panel_handle = panel.GetHandle()
            yield from wait(lambda: native.user.GetForegroundWindow() == panel_handle,
                            "the actual modeless planner owns foreground")
            panel.status.SetFocus()
            yield from wait(lambda: native.focus() == panel.status.GetHandle(),
                            "the planner's real status control holds focus")
            before = snapshot("modeless-before-job")
            check("the real planner is a distinct owned active top-level window",
                  before["foreground_pid"] == os.getpid()
                  and before["panel_active"] and not before["frame_active"]
                  and panel.GetParent() is frame and not panel.IsModal()
                  and not panel.session.has_owner())

            def completed(result):
                received.append(result)
                panel.report("Synthetic native job finished — Перевірено Ω")

            check("the real planner session accepts exactly one harmless background job",
                  panel.session.begin("Synthetic native focus job", worker, completed))
            snapshot("modeless-immediately-after-submit")
            yield from wait(entered.is_set, "the real executor entered the harmless worker", seconds=5)
            during = snapshot("modeless-worker-active")
            check("the harmless operation runs on the real background executor",
                  report["worker_thread_id"] != main_thread and frame.working and panel.session.busy)
            check("the active modeless planner retains native focus during its background job",
                  during["foreground_hwnd"] == panel_handle
                  and during["focus_hwnd"] == panel.status.GetHandle()
                  and during["panel_active"] and not during["frame_active"])
            release.set()
            yield from wait(lambda: exited.is_set() and not frame.working and not panel.session.busy
                            and len(received) == 1, "the actual frame and panel finish the same job")
            after = snapshot("modeless-after-completion")
            check("the settled result preserves native modeless focus and exact callback data",
                  after["foreground_hwnd"] == panel_handle
                  and after["focus_hwnd"] == panel.status.GetHandle()
                  and received == [{"status": "VERIFIED", "outcome": "MODEL_FREE_NATIVE_FOCUS"}]
                  and panel.status.GetValue() == "Synthetic native job finished — Перевірено Ω")
            check("the model-free regression never selects or starts a model",
                  selected_companion("planner") is None and not panel.session.has_owner()
                  and frame.library is library and frame.active == (workspace, None))
            yield from translation_cycle("planner_dialog", panel)
            check("both owner cycles finish without selecting a model or starting shared work",
                  [row["mode"] for row in report["translation_owner_cycles"]] ==
                      ["default_frame", "planner_dialog"]
                  and all(row["status"] == "PASS" for row in report["translation_owner_cycles"])
                  and selected_companion("planner") is None
                  and selected_companion("translation") is None
                  and not panel.session.has_owner() and not frame.working)
            state["finished"] = True

        script = iter(sequence())

        def close_owned():
            release.set()
            if state["translation_pending"]:
                return  # A failed late queued opener must observe failure before owner cleanup.
            dialog = state["translation"]
            if state["translation_open"] and (dialog is None or not bool(dialog)):
                dialog = find_translation()
            if state["translation_open"]:
                if (dialog is not None and bool(dialog) and not dialog.IsBeingDeleted()
                        and not state["translation_close_requested"]):
                    state["translation_close_requested"] = True
                    dialog.Close()
                return  # The actual ShowModal caller must return before either owner closes.
            handle = state["translation_handle"]
            if handle and native.user.IsWindow(handle):
                return  # Destroy may still be queued after the actual modal call returned.
            if frame.working:
                return
            panel = state["panel"]
            if panel is not None and bool(panel) and not panel.IsBeingDeleted():
                panel.Close()
                return
            if not state["closing"]:
                state["closing"] = True
                frame.Close()
                return
            if not native.user.IsWindow(frame_handle):
                report["owned_cleanup"] = "PASS"
                gui.ExitMainLoop()

        def tick():
            try:
                if state["failed"] or state["finished"]:
                    # The original failure settles the real worker and owned
                    # windows within the unchanged hard 105-second boundary.
                    close_owned()
                elif time.monotonic() >= global_deadline:
                    raise TimeoutError("The model-free native focus regression exceeded 90 seconds.")
                else:
                    pending = state["pending"]
                    if pending is not None:
                        if pending[0]():
                            state["pending"] = None
                        elif time.monotonic() >= state["deadline"]:
                            raise TimeoutError("Timed out: " + pending[1])
                    if state["pending"] is None:
                        try:
                            pending = next(script)
                        except StopIteration:
                            close_owned()
                        else:
                            state["pending"] = pending
                            state["deadline"] = time.monotonic() + pending[2]
                            phase(pending[1])
            except BaseException:
                fail(traceback.format_exc())
            if gui.IsMainLoopRunning():
                timers.append(wx.CallLater(25, tick))

        def watchdog():
            if not done.wait(SECONDS + 15):
                report["status"] = "FAIL"
                report["owned_cleanup"] = "NOT_CONFIRMED"
                report["errors"].append("The model-free desktop did not settle within its hard bound.")
                try:
                    persist()
                finally:
                    os._exit(124)

        threading.Thread(target=watchdog, daemon=True, name="native-focus-watchdog").start()
        try:
            with application_lease(prefix=Path(sys.prefix)):
                wx.CallAfter(tick)
                gui.MainLoop()
                if not state["finished"] or state["failed"] or report.get("owned_cleanup") != "PASS":
                    raise AssertionError("The actual modeless focus sequence did not pass.")
                report["installed_after"] = utility["installed_identity"](
                    arguments.checkout, arguments.source_commit, arguments.source_tree)
                check("all installed Python source bytes remain exact",
                      report["installed_after"] == identity)
        finally:
            release.set()
            for timer in timers:
                timer.Stop()
            if not frame.working and (not entered.is_set() or exited.is_set()):
                done.set()
    del runtime_handle


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("checkout", "utility", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("source-commit", "source-tree", "utility-git-blob"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--language", choices=("en", "uk"), required=True)
    arguments = parser.parse_args(argv)
    for value in (arguments.source_commit, arguments.source_tree, arguments.utility_git_blob):
        if re.fullmatch("[0-9a-f]{40}", value) is None:
            parser.error("Use the exact complete lowercase source identities.")
    arguments.checkout = arguments.checkout.resolve(strict=True)
    arguments.utility = arguments.utility.resolve(strict=True)
    arguments.output = arguments.output.absolute()
    arguments.output.mkdir(parents=False, exist_ok=False)
    report = {"status": "FAIL", "source_commit": arguments.source_commit,
              "source_tree": arguments.source_tree, "language": arguments.language,
              "scope": "ACTUAL_FULL_F317_MODELESS_JOB_AND_TRANSLATION_OWNER_FOCUS_ONLY",
              "model_download": "NOT_RUN", "model_admission": "NOT_RUN",
              "model_inference": "NOT_RUN", "native_nvda": "NOT_RUN",
              "phase": "installed-origin", "checks": [], "errors": [], "observations": [],
              "translation_owner_cycles": [],
              "owned_cleanup": "NOT_CONFIRMED"}
    writing = threading.RLock()

    def persist():
        with writing:
            raw = json.dumps(report, ensure_ascii=True, indent=2) + "\n"
            if len(raw.encode("utf-8")) > 65536:
                raise RuntimeError("The bounded focus receipt exceeded 64 KiB.")
            (arguments.output / "qualification.json").write_text(raw, encoding="utf-8")

    persist()
    try:
        run_probe(arguments, report, persist)
        report["status"], report["phase"] = "PASS", "complete"
    except BaseException:
        report["errors"].append(traceback.format_exc()[:16384])
    finally:
        persist()
    print(json.dumps(report, ensure_ascii=True), flush=True)
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
