"""Model-free native job-focus regression on the full installed f317 desktop.

Use the actual installed .venv/Scripts/python.exe -I -B -X utf8. The
production DesktopFrame, planner window, PlannerPanelSession, executor,
report method and completion dispatch are unchanged. A bounded harmless
worker exercises the same background-job path without acquiring, admitting,
loading or requesting a model. No native focus is repaired after submission.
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
                 "closing": False, "pending": None, "deadline": None}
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
            state["finished"] = True

        script = iter(sequence())

        def close_owned():
            release.set()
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
              "scope": "ACTUAL_FULL_F317_MODELESS_JOB_FOCUS_ONLY",
              "model_download": "NOT_RUN", "model_admission": "NOT_RUN",
              "model_inference": "NOT_RUN", "native_nvda": "NOT_RUN",
              "phase": "installed-origin", "checks": [], "errors": [], "observations": [],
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
