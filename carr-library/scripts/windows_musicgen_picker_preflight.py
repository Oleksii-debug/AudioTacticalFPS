"""Exercise the exact MusicGen probe helpers against real Windows common dialogs.

Only synthetic owned files, wx dialogs and a benign owned Python child are used. No application, installer,
model, generation, downloaded archive member or user library is executed.
A successful result qualifies these helper interactions only.
"""
from __future__ import annotations

import argparse
import faulthandler
import hashlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import traceback
import zipfile

PROBE_BLOB = "1dd37a20c176d62b66832636258b6a99a4b7ee82"
BASE_SOURCE = "db4b882a6962107161ed6bfa4c7ad1ffe6775e39"
MODES = ("open", "save", "folder", "chain", "cleanup-file", "cleanup-folder", "save-default", "owned-worker")
CHILD_SECONDS = 120
ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "scripts/windows_musicgen_setup_smoke.py"


def require(value, message):
    if not value:
        raise AssertionError(message)


def identity(path):
    raw = path.read_bytes()
    return {
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "git_blob": hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest(),
    }


def save(path, document):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(document, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")


def checked_probe():
    require(sys.platform == "win32" and sys.flags.isolated
            and sys.dont_write_bytecode and sys.flags.utf8_mode,
            "Run native Windows Python with -I -B -X utf8.")
    require(type(PROBE_BLOB) is str and re.fullmatch("[0-9a-f]{40}", PROBE_BLOB),
            "Bind the independently reviewed exact helper before execution.")
    before = identity(PROBE)
    require(before["git_blob"] == PROBE_BLOB, "The actual helper differs from its trusted Git blob.")
    spec = importlib.util.spec_from_file_location("_res05_exact_picker_probe", PROBE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    require(identity(PROBE) == before, "The helper changed during import.")
    return module, before


def owned_worker(work, output):
    """Run one benign real Windows JobProcess through the exact observed alias."""
    probe, before = checked_probe()
    from carr_library.audio import capture_process, engines, windows_job

    state = {
        "schema": "res05-native-owned-launch-case/1", "status": "FAIL",
        "mode": "owned-worker", "source_commit": os.environ.get("GITHUB_SHA"),
        "base_source": BASE_SOURCE, "helper": before,
        "scope": "actual Windows owned-process observer with a benign Python child",
        "product_execution": "NOT_RUN", "model_execution": "NOT_RUN",
        "installer_execution": "NOT_RUN", "physical_keyboard": "NOT_RUN",
        "errors": [], "cleanup_finished": False,
    }
    modules = {
        "capture_process": (capture_process, "f55ee680c0d1e0924f030c60e1532dcd14670da6"),
        "engines": (engines, "dcc94b74cb4462f15cd8c6f66054440e13ac396c"),
        "windows_job": (windows_job, "64953a31f6949c9f85ff5a2c6426f6126715e473"),
    }
    observer = None
    original = engines.start_owned_process
    audit_calls = []
    accepted = False
    try:
        require(original is capture_process.start_owned_process,
                "The actual engine launch alias differs from its native-owned factory.")
        state["production_modules"] = {}
        for name, (module, expected) in modules.items():
            source = ROOT / "src/carr_library/audio" / (name + ".py")
            installed = Path(module.__file__).resolve(strict=True)
            actual = identity(installed)
            require(actual == identity(source) and actual["git_blob"] == expected,
                    "The actual installed native owner differs from the pinned source: " + name)
            state["production_modules"][name] = {"source": str(source), "installed": str(installed), **actual}

        executable = Path(sys._base_executable).resolve(strict=True)
        cwd = executable.parent.parent.resolve(strict=True)
        worker = (
            "import json, os, sys\n"
            "incoming = sys.stdin.buffer.read(4097)\n"
            "print(json.dumps({'pid': os.getpid(), 'parent_pid': os.getppid(), "
            "'executable': sys.executable, 'cwd': os.getcwd(), 'argv': sys.argv, "
            "'stdin': incoming.decode('ascii'), 'isolated': sys.flags.isolated, "
            "'dont_write_bytecode': sys.dont_write_bytecode, "
            "'offline': os.environ.get('HF_HUB_OFFLINE'), "
            "'pythonpath': os.environ.get('PYTHONPATH')}, sort_keys=True), flush=True)\n"
        )
        command = [str(executable), "-I", "-B", "-u", "-c", worker]
        environment = {key: value for key, value in os.environ.items()
                       if key.casefold() != "pythonpath"}
        environment["HF_HUB_OFFLINE"] = "1"
        marker = b"res05-owned-native-observer\n"
        incoming_path, outgoing_path, errors_path = (work / name for name in
            ("owned-input.txt", "owned-output.json", "owned-stderr.txt"))
        incoming_path.write_bytes(marker)

        def audit(event, values):
            if event == "subprocess.Popen":
                audit_calls.append(event)

        sys.addaudithook(audit)
        observer = probe.MusicGenLaunchObserver(engines, lambda: (executable, worker))
        with incoming_path.open("rb") as incoming, outgoing_path.open("x+b") as outgoing, errors_path.open("x+b") as errors:
            process = engines.start_owned_process(command, stdin_file=incoming,
                stdout=outgoing, stderr=errors, env=environment, cwd=str(cwd))
            try:
                state["returned_process_type"] = type(process).__module__ + "." + type(process).__qualname__
                state["returned_process_pid"] = process.pid
                require(isinstance(process, windows_job.JobProcess),
                        "The real Windows launch did not return its actual JobProcess owner.")
                state["child_exit"] = process.wait(timeout=15)
            finally:
                state["cleanup_return"] = capture_process.stop_owned_process(process)
                state["family_quiescent"] = getattr(process, "_carr_family_quiescent", False)
                state["cleanup_finished"] = state["cleanup_return"] is True and state["family_quiescent"] is True
            outgoing.flush()
            errors.flush()
            outgoing.seek(0)
            errors.seek(0)
            raw, stderr = outgoing.read(65537), errors.read(65537)
        require(len(raw) <= 65536 and len(stderr) <= 65536,
                "The benign native child exceeded its bounded output allowance.")
        state["stdout"] = identity(outgoing_path)
        state["stderr"] = identity(errors_path)
        state["child"] = child_result = json.loads(raw)
        state["subprocess_popen_audit_events"] = len(audit_calls)
        observer.verify(state)
        require(state["cleanup_finished"] and state["child_exit"] == 0 and not stderr,
                "The actual native child did not exit cleanly and settle its owned family.")
        require(child_result["pid"] == process.pid == observer.launches[0]["pid"]
                and child_result["parent_pid"] == os.getpid(),
                "The observer's PID differs from the returned owner or actual native child.")
        require(Path(child_result["executable"]).resolve(strict=True) == executable
                and Path(child_result["cwd"]).resolve(strict=True) == cwd
                and child_result["argv"] == ["-c"]
                and child_result["stdin"] == marker.decode("ascii")
                and child_result["isolated"] == 1 and child_result["dont_write_bytecode"] is True
                and child_result["offline"] == "1" and not child_result["pythonpath"],
                "The real child did not receive the exact isolated launch, streams, cwd and environment.")
        require(not audit_calls,
                "The actual native-owned route unexpectedly passed through subprocess.Popen.")
        for name, (module, _) in modules.items():
            require(identity(Path(module.__file__)) == {
                key: state["production_modules"][name][key] for key in ("bytes", "sha256", "git_blob")},
                "An actual production module changed during the native preflight: " + name)
        accepted = True
    except BaseException:
        state["errors"].append(traceback.format_exc())
    finally:
        if observer is not None:
            try:
                observer.record(state)
                observer.close()
            except BaseException:
                state["errors"].append(traceback.format_exc())
        state["original_alias_restored"] = engines.start_owned_process is original
        state["subprocess_popen_audit_events"] = len(audit_calls)
        state["helper_after"] = identity(PROBE)
        if accepted and not state["errors"] and state["original_alias_restored"] and state["helper_after"] == before:
            state["status"] = "PASS"
        save(output, state)
        print("RES05_PICKER_CASE_RESULT " + json.dumps(state, ensure_ascii=False, sort_keys=True), flush=True)
    return 0 if state["status"] == "PASS" else 1


def child(mode, work, output):
    if mode == "owned-worker":
        return owned_worker(work, output)
    probe, before = checked_probe()
    # Match run_ui(): COM is first imported on the GUI thread, before the MTA observer.
    import comtypes.client
    comtypes.client.gen_dir = None
    import wx

    state = {
        "schema": "res05-native-common-picker-case/1", "status": "FAIL",
        "mode": mode, "source_commit": os.environ.get("GITHUB_SHA"),
        "base_source": BASE_SOURCE, "helper": before,
        "scope": "synthetic owned native common-dialog helper interactions",
        "native_actions": [], "events": [], "errors": [],
        "intentional_failure_requested": False, "native_returned": False,
        "inner_returned": False, "outer_returned": False, "cleanup_finished": False,
        "product_execution": "NOT_RUN", "model_execution": "NOT_RUN",
        "installer_execution": "NOT_RUN", "physical_keyboard": "NOT_RUN",
    }
    negative = mode.startswith("cleanup-")
    folder = mode in ("folder", "cleanup-folder")
    saving = mode in ("save", "save-default")
    selected = work / ("ціль Ω" if folder else ("Новий результат Ω.wav" if saving else "Вхід Ω.zip"))
    runtime_input = None
    if mode == "save-default":
        runtime_folder = work / "runtime"
        runtime_folder.mkdir()
        runtime_input = runtime_folder / "ffmpeg.exe"
        runtime_input.write_text("Synthetic selection input only; never executed.\n", encoding="utf-8")
        output_folder = work / "requested outputs Ω"
        output_folder.mkdir()
        selected = output_folder / "relocated-musicgen.wav"
        state["preceding_open_expected"] = str(runtime_input.resolve(strict=True))
        state["production_save_options"] = {"defaultFile": "music.wav", "defaultDir": None,
                                             "style": "wx.FD_SAVE"}
    if folder:
        selected.mkdir()
    elif not saving:
        with zipfile.ZipFile(selected, "x") as archive:
            archive.writestr("owned-probe.txt", "Synthetic file-picker input only.\n")
    expected = str(selected.resolve(strict=not saving))
    state["expected_path"] = expected
    chain_folder = work / "Послідовна папка Ω"
    if mode == "chain":
        chain_folder.mkdir()
        state["expected_chain_folder"] = str(chain_folder.resolve(strict=True))
    title = "Resonance owned " + mode + " picker"
    stop = threading.Event()
    observer_done = threading.Event()
    windows = {}
    objects = {}
    app = wx.App(False)
    frame = wx.Frame(None, title="Resonance native picker preflight")
    app.SetTopWindow(frame)
    frame.Show()

    def note(event, **values):
        state["events"].append({"event": event, **values})
        print("RES05_PICKER_PREFLIGHT " + json.dumps(
            state["events"][-1], ensure_ascii=False, sort_keys=True), flush=True)

    def error(message):
        state["errors"].append(message)
        note("error", message=message)

    def finish():
        state["cleanup_finished"] = True
        note("main-frame-finish", native_returned=state["native_returned"],
             inner_returned=state["inner_returned"], outer_returned=state["outer_returned"])
        frame.Destroy()
        app.ExitMainLoop()

    cleanup = probe.CleanupOwnedModals(wx, frame, finish, error,
        native_picker=lambda: getattr(objects.get("native_controls"), "active_picker", None))

    def bind_close(dialog, name, prerequisite):
        def close(event):
            if not state[prerequisite]:
                error("An outer wx modal was closed before its inner dialog returned: " + name)
            note(name + "-close", prerequisite=bool(state[prerequisite]))
            dialog.EndModal(wx.ID_CANCEL)
        dialog.Bind(wx.EVT_CLOSE, close)

    def native_result(dialog, label, *, has_path=True):
        note("native-show-begin", mode=mode, label=label)
        try:
            result = dialog.ShowModal()
            path = dialog.GetPath() if has_path and result == wx.ID_OK else None
            note("native-show-returned", label=label, result=result, path=path)
            return result, path
        finally:
            dialog.Destroy()
            note("native-destroyed", label=label)

    def show_picker():
        try:
            if mode == "save-default":
                preceding = wx.FileDialog(windows["inner"], message=title + " runtime",
                    wildcard="FFmpeg executable (ffmpeg.exe)|ffmpeg.exe|Executable (*.exe)|*.exe",
                    style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
                preceding_result, preceding_path = native_result(preceding, "preceding-runtime")
                state["preceding_open_result"] = preceding_result
                state["preceding_open_path"] = preceding_path
                require(preceding_result == wx.ID_OK
                        and str(Path(preceding_path).resolve(strict=True)) == state["preceding_open_expected"],
                        "The real preceding runtime picker did not return the exact owned input.")
                state["working_directory_before_save"] = os.getcwd()
                native = wx.FileDialog(windows["inner"], message=title,
                    wildcard="PCM WAV (*.wav)|*.wav", style=wx.FD_SAVE, defaultFile="music.wav")
            elif folder:
                native = wx.DirDialog(windows["inner"], message=title,
                    defaultPath=str(work), style=wx.DD_DEFAULT_STYLE | wx.DD_DIR_MUST_EXIST)
            else:
                native = wx.FileDialog(windows["inner"], message=title,
                    defaultDir=str(work),
                    wildcard="WAV files (*.wav)|*.wav" if saving else "ZIP files (*.zip)|*.zip",
                    style=(wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT) if saving
                          else (wx.FD_OPEN | wx.FD_FILE_MUST_EXIST))
            result, path = native_result(native, "first")
            state["native_result"], state["native_path"] = result, path
            if mode == "chain":
                require(result == wx.ID_OK, "The first real chained picker did not accept.")
                directory = wx.DirDialog(windows["inner"], message=title + " folder",
                    defaultPath=str(work), style=wx.DD_DEFAULT_STYLE | wx.DD_DIR_MUST_EXIST)
                directory_result, directory_path = native_result(directory, "folder")
                state["chain_folder_result"] = directory_result
                state["chain_folder_path"] = directory_path
                require(directory_result == wx.ID_OK, "The next real chained folder picker did not accept.")
                confirmation = wx.MessageDialog(windows["inner"],
                    "Synthetic owned input preflight only. No model, installer or user file will run.",
                    caption=title + " consent", style=wx.YES_NO | wx.NO_DEFAULT | wx.ICON_INFORMATION)
                confirmation_result, _ = native_result(confirmation, "consent", has_path=False)
                state["chain_consent_result"] = confirmation_result
            state["native_returned"] = True
        except BaseException:
            error(traceback.format_exc())

    def show_inner():
        inner = wx.Dialog(windows["outer"], title="Resonance owned inner setup")
        windows["inner"] = inner
        bind_close(inner, "inner", "native_returned")
        try:
            wx.CallAfter(show_picker)
            result = inner.ShowModal()
            state["inner_result"] = result
            state["inner_returned"] = True
            note("inner-show-returned", result=result)
        except BaseException:
            error(traceback.format_exc())
        finally:
            inner.Destroy()
            note("inner-destroyed")
            if not negative:
                wx.CallAfter(windows["outer"].EndModal, wx.ID_OK)

    def show_outer():
        outer = wx.Dialog(frame, title="Resonance owned outer settings")
        windows["outer"] = outer
        bind_close(outer, "outer", "inner_returned")
        try:
            user, handle = cleanup._native_api(), int(outer.GetHandle())
            owner = int(user.GetWindow(handle, 4) or 0)
            note("outer-native-before-show", window=handle, owner_window=owner,
                 window_exists=bool(user.IsWindow(handle)), owner_exists=bool(user.IsWindow(owner)),
                 window_enabled=bool(user.IsWindowEnabled(handle)), owner_enabled=bool(user.IsWindowEnabled(owner)),
                 parent_visible=bool(frame.IsShown()))
            wx.CallAfter(show_inner)
            result = outer.ShowModal()
            state["outer_result"] = result
            state["outer_returned"] = True
            note("outer-show-returned", result=result)
        except BaseException:
            error(traceback.format_exc())
        finally:
            outer.Destroy()
            note("outer-destroyed")
            if not negative:
                wx.CallAfter(finish)

    def observe():
        controls = None
        try:
            controls = probe.NativeControls(stop, state["native_actions"])
            objects["native_controls"] = controls
            if negative:
                picker = controls.window(title)
                controls.track_picker(picker, title)
                state["intentional_failure_requested"] = True
                note("intentional-native-picker-failure")
            else:
                if mode == "save-default":
                    controls.picker(title + " runtime", runtime_input)
                controls.picker(title, selected, folder=folder, save=saving)
                if mode == "chain":
                    controls.picker(title + " folder", chain_folder, folder=True)
                    confirmation = controls.window(title + " consent")
                    controls.button(confirmation, ("Yes",))
                    controls.until(lambda: True if not any(row["title"] == title + " consent"
                        for row in controls.visible_windows()) else None, "chained confirmation closed")
                controls.window("Resonance owned inner setup")
                note("actual-picker-helper-returned")
        except BaseException:
            error(traceback.format_exc())
        finally:
            if controls is not None:
                try:
                    controls.close()
                except BaseException:
                    error(traceback.format_exc())
            observer_done.set()
            if negative or state["errors"]:
                wx.CallAfter(cleanup.request)
            else:
                wx.CallAfter(windows["inner"].EndModal, wx.ID_OK)

    def deadline():
        error("The isolated native helper case exceeded its 100-second GUI deadline.")
        cleanup.request()

    thread = threading.Thread(target=observe, name="res05-picker-preflight-uia", daemon=True)
    faulthandler.dump_traceback_later(30, repeat=True, file=sys.stderr)
    try:
        thread.start()
        wx.CallAfter(show_outer)
        watchdog = wx.CallLater(100000, deadline)
        app.MainLoop()
        thread.join(10)
        stop.set()
        watchdog.Stop()
        require(observer_done.is_set() and not thread.is_alive(), "The owned UIA observer did not settle.")
        require(not state["errors"], "The actual native helper reported an unexpected error.")
        require(all(state[name] for name in
                    ("native_returned", "inner_returned", "outer_returned", "cleanup_finished")),
                "The actual nested native/wx modal lifecycle did not finish.")
        if negative:
            require(state["intentional_failure_requested"], "The native picker was not actually observed before cleanup.")
            require(all(state[name] == wx.ID_CANCEL for name in
                        ("native_result", "inner_result", "outer_result")),
                    "The failure cleanup did not cancel all three real modal levels.")
            require(state["native_actions"] and all(
                action.get("action") == "native-window" for action in state["native_actions"]),
                "Negative cleanup must not send acceptance input or change the native path.")
        else:
            require(state["native_result"] == wx.ID_OK, "The real native picker did not accept.")
            require(str(Path(state["native_path"]).resolve(strict=not saving)) == expected,
                    "The native picker returned another path.")
            require(state["inner_result"] == wx.ID_OK and state["outer_result"] == wx.ID_OK,
                    "The positive nested wx modal lifecycle did not finish normally.")
            require(not saving or not selected.exists(), "The path-selection preflight must not create an output file.")
            if mode == "chain":
                require(state.get("chain_folder_result") == wx.ID_OK
                        and str(Path(state["chain_folder_path"]).resolve(strict=True)) == state["expected_chain_folder"]
                        and state.get("chain_consent_result") == wx.ID_YES,
                        "The complete synchronous native picker/consent chain did not finish.")
        require(identity(PROBE) == before, "The exact helper changed during native execution.")
        state["status"] = "PASS"
    except BaseException:
        error(traceback.format_exc())
    finally:
        stop.set()
        faulthandler.cancel_dump_traceback_later()
        state["helper_after"] = identity(PROBE)
        save(output, state)
        print("RES05_PICKER_CASE_RESULT " + json.dumps(state, ensure_ascii=False, sort_keys=True), flush=True)
    return 0 if state["status"] == "PASS" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--case", choices=MODES)
    args = parser.parse_args()
    args.work = args.work.resolve()
    args.report = args.report.resolve()
    require(not args.report.exists(), "Use a fresh preflight report.")
    require(args.work.is_dir(), "The workflow must provide its fresh owned work directory.")
    args.report.parent.mkdir(parents=True, exist_ok=True)
    if args.case:
        return child(args.case, args.work, args.report)

    _, before = checked_probe()
    require(re.fullmatch("[0-9a-f]{40}", os.environ.get("GITHUB_SHA", "")),
            "The actual diagnostics workflow source commit is required.")
    require(not any(args.work.iterdir()), "Use an empty owned preflight workspace.")
    report = {
        "schema": "res05-native-common-picker-preflight/1", "status": "FAIL",
        "source_commit": os.environ["GITHUB_SHA"], "base_source": BASE_SOURCE,
        "helper": before, "python": sys.version, "platform": sys.platform,
        "wxpython": importlib.metadata.version("wxpython"),
        "comtypes": importlib.metadata.version("comtypes"),
        "cases": [], "product_execution": "NOT_RUN", "model_execution": "NOT_RUN",
        "installer_execution": "NOT_RUN", "physical_keyboard": "NOT_RUN",
    }
    started = time.monotonic()
    for mode in MODES:
        work = args.work / mode
        work.mkdir()
        child_report = args.report.parent / (mode + ".json")
        command = [sys.executable, "-I", "-B", "-X", "utf8", str(Path(__file__).resolve()),
                   "--case", mode, "--work", str(work), "--report", str(child_report)]
        record = {"mode": mode, "status": "FAIL", "command": command}
        try:
            completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       timeout=CHILD_SECONDS, check=False)
            raw = completed.stdout
            record["exit"] = completed.returncode
        except subprocess.TimeoutExpired as failure:
            raw = failure.stdout or b""
            record["timeout_seconds"] = CHILD_SECONDS
        require(len(raw) <= 4 * 1024**2, "An original helper log exceeded its bounded diagnostic allowance.")
        log = args.report.parent / (mode + ".log")
        with log.open("xb") as stream:
            stream.write(raw)
        record["log"] = identity(log)
        print(raw.decode("utf-8", errors="backslashreplace"), end="", flush=True)
        if child_report.is_file():
            original = child_report.read_bytes()
            document = json.loads(original)
            record["original_report"] = identity(child_report)
            record["actual"] = document
            if record.get("exit") == 0 and document.get("status") == "PASS":
                record["status"] = "PASS"
        report["cases"].append(record)
        if record["status"] != "PASS":
            report["not_run_cases"] = list(MODES[len(report["cases"]):])
            break
    report["helper_after"] = identity(PROBE)
    report["elapsed_seconds"] = round(time.monotonic() - started, 3)
    if (len(report["cases"]) == len(MODES)
            and all(item["status"] == "PASS" for item in report["cases"])
            and report["helper_after"] == before):
        report["status"] = "PASS"
    save(args.report, report)
    print("RES05_PICKER_PREFLIGHT_RESULT " + json.dumps(report, ensure_ascii=False, sort_keys=True), flush=True)
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
