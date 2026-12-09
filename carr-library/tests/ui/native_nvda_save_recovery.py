"""Owned application crash, ordinary native backup/restore, and fresh NVDA replay.

This diagnostic runs only on the already admitted disposable Windows source
runner. The parent holds the exact Popen it terminates. The first actual desktop
stays alive after real Ctrl+S/Save All and an ordinary UI backup; its main loop
does not exit normally. A different process restores through the ordinary
dialogs, chooses their default Open later, explicitly opens the restored folder,
and reads the saved note with genuine NVDA/eSpeak and bound WASAPI capture.

Inputs and provider profile are authored synthetic data. The profile points to
an owned loopback listener; it has no credential and must receive zero requests.
No installed-app, physical-keyboard, human-listening or model-quality verdict is
made. The 520-document scale and real-model graph gates remain separate evidence.
"""
from __future__ import annotations

from argparse import ArgumentParser
from contextlib import ExitStack
import ctypes
from dataclasses import asdict
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
import traceback
from uuid import uuid4


CHECKOUT = Path(__file__).resolve().parents[2]
FIRST_NOTE = "Native Control S saved this exact research note."
FINAL_NOTE = "Native Save All retained this note after an application crash."
SOURCE = "Railway libraries support academic research. Український оригінал незмінний."


def load_research():
    path = Path(__file__).with_name("native_nvda_research_smoke.py")
    spec = importlib.util.spec_from_file_location("owned_save_recovery_research", path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def write_json(path, value):
    """Publish a complete flushed record; parent never admits a partial report."""
    path = Path(path)
    pending = path.with_suffix(path.suffix + ".writing")
    with pending.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    pending.replace(path)


def inventory(root):
    return {path.relative_to(root).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in sorted(Path(root).rglob("*")) if path.is_file()}


def evidence_value(library, workspace, topic):
    return json.loads(json.dumps([asdict(row) for row in library.evidence(workspace, topic)],
                                sort_keys=True, ensure_ascii=False))


def owned_ready(report, process, challenge, source, language, native, support):
    """Validate the live process/window lease before abrupt termination."""
    require(process.poll() is None, "Application already exited before the deliberate crash.")
    require(report.get("status") == "READY_TO_CRASH" and report.get("phase") == "save"
            and report.get("challenge") == challenge and report.get("source_commit") == source
            and report.get("ui_language") == language
            and report.get("product_pid") == process.pid,
            "Crash preparation does not identify this exact owned application.")
    hwnd = report.get("application_window")
    require(type(hwnd) is int and hwnd > 0 and native.IsWindow(hwnd)
            and support.window_pid(native, hwnd) == process.pid,
            "Refusing to terminate without this live owned application window.")
    require(report.get("application_main_loop") == "LIVE"
            and report.get("normal_application_shutdown") is False,
            "A normally closed application is not crash evidence.")


def check_observation(report, directory, source, language):
    """Independently check transcript, owned shutdown, source bytes and PCM."""
    directory = Path(directory)
    require(report["source_commit"] == source and report["ui_language"] == language,
            "Observation source or language differs.")
    require(not report["failures"] and report["mode"] == "source"
            and report["application_installed"] is False
            and report["source_uninstalled_required"] is True, "Observation scope failed.")
    require(report["probe_sha256"] == sha256(Path(__file__).read_bytes()).hexdigest(),
            "Executed recovery probe bytes differ.")
    for key, path in (("research_helper_sha256", CHECKOUT / "tests/ui/native_nvda_research_smoke.py"),
                      ("owned_support_sha256", CHECKOUT / "scripts/windows_nvda_reader_smoke.py"),
                      ("observer_sha256", CHECKOUT / "tests/ui/nvda_capture_plugin.py")):
        require(report[key] == sha256(path.read_bytes()).hexdigest(), "Executed native helper differs: " + key)
    require(report["observer_sha256"] == sha256((directory /
        "profile/scratchpad/globalPlugins/resonanceAcceptance.py").read_bytes()).hexdigest(),
        "Owned NVDA loaded another observation plugin.")
    for name, digest in report["product_module_sha256"].items():
        parts = name.split(".")
        require(parts[0] in ("bootstrap", "carr_library"), "Unexpected module root.")
        path = (CHECKOUT if parts[0] == "bootstrap" else CHECKOUT / "src").joinpath(*parts)
        path = path / "__init__.py" if path.is_dir() else path.with_suffix(".py")
        require(sha256(path.read_bytes()).hexdigest() == digest, "Executed module differs: " + name)
    required = {"bootstrap", "carr_library.application", "carr_library.ui.desktop_app",
                "carr_library.library_backup"}
    require(required.issubset(report["product_module_sha256"]), "Production route did not execute.")
    shutdown = report["nvda_shutdown"]
    nvda = report["nvda"]
    require(shutdown["status"] == "PASS" and shutdown["exit_code"] == 0
            and shutdown["forced_termination"] is False and shutdown["owned_pid"] == nvda["pid"],
            "Owned NVDA did not close normally.")
    transcript = directory / "profile/resonance-speech.jsonl"
    require(sha256(transcript.read_bytes()).hexdigest() == report["transcript_sha256"],
            "The closed speech transcript changed.")
    rows = [json.loads(line) for line in transcript.read_text(encoding="utf-8").splitlines()]
    by_sequence = {row["sequence"]: row for row in rows}
    ready = [row for row in rows if row["kind"] == "ready"]
    require(len(by_sequence) == len(rows) and ready == [nvda]
            and rows[-1]["kind"] == "observer_stopped"
            and all(row["pid"] == nvda["pid"] for row in rows), "Speech provenance differs.")
    require(nvda["synth"] == rows[-1]["synth"] == "espeak", "Real eSpeak is required.")
    assertions = report["speech_assertions"]
    require(assertions, "No actual speech assertions.")
    for assertion in assertions:
        selected = [by_sequence[number] for number in assertion["sequences"]]
        require(selected and all(row["kind"] == "synth_speech" and row["synth"] == "espeak"
                and row.get("focus", {}).get("process_id") == report["product_pid"]
                for row in selected), "Speech did not belong to this actual desktop.")
        require([row["text"] for row in selected] == assertion["actual_text"],
                "Speech assertion substituted another text.")
        actual = " ".join(assertion["actual_text"]).casefold()
        require(all(part.casefold() in actual for part in assertion["required_text"]),
                "Required words were not spoken.")
    receipt = report["owned_source_runtime"]
    selected = receipt["render_capture"]
    require(selected["schema"] == 1 and selected["backend"] == "wasapi-loopback",
            "Capture receipt does not admit the selected native backend.")
    endpoint = selected["endpoint"]
    require(endpoint["adapter_instance_id"] == receipt["audio_endpoint"]["device_ids"][0],
            "Capture endpoint does not belong to the admitted audio device.")
    audio = report["loopback_render_audio"]
    require(report["selected_render_endpoint"] == endpoint
            and audio["status"] == "PASS" and audio["backend"] == "wasapi-loopback"
            and audio["actual_native"] == "WASAPI_CAPTURED" and audio["binding_status"] == "PASS"
            and audio["selected_endpoint"] == audio["binding_before"] == audio["binding_after"] == endpoint
            and audio["endpoint_id"] == endpoint["endpoint_id"]
            and audio["cleanup"] == "OWNED_RESOURCES_CLOSED" and audio["ended_by"] == "owner_stop"
            and audio["capture_error"] is None and not audio["capture_errors"]
            and audio["signal_packets"] >= 10 and audio["nonzero_samples"] > 0
            and audio["packet_count"] == len(audio["packets"]) >= 10,
            "Actual bound non-silent WASAPI capture did not pass.")
    require(nvda["configured_output_device"] == rows[-1]["configured_output_device"] == endpoint["endpoint_id"],
            "NVDA selected another output device.")
    require(set(audio["source_helper_sha256"]) == {
        "nvda_render_capture.py", "windows_render_endpoints.py", "windows_wasapi_capture.py"},
        "Capture helper provenance is incomplete.")
    for name, digest in audio["source_helper_sha256"].items():
        require(name in {"nvda_render_capture.py", "windows_render_endpoints.py", "windows_wasapi_capture.py"}
                and sha256((CHECKOUT / "scripts" / name).read_bytes()).hexdigest() == digest,
                "Capture helper differs.")
    wave = directory / "native-output.wav"
    require(wave.stat().st_size == audio["wav_bytes"]
            and sha256(wave.read_bytes()).hexdigest() == audio["wav_sha256"], "Captured PCM changed.")
    require(report["physical_keyboard"] == report["manual_listening"] == "NOT_RUN"
            and audio["physical_hearing"] == "NOT_RUN"
            and audio["speaker_or_process_identity"] == "NOT_ESTABLISHED", "Unestablished scope was promoted.")


def child(args):
    research = load_research()
    support = research.owned_source_support()
    receipt, runner_temp, nvda_executable = support.admit_owned_runtime(args.receipt, args.source_commit)
    endpoint = support.selected_render_endpoint(receipt)
    research.bind_owned_imports(support, "source")
    from carr_library.application import LibraryApp
    from carr_library.providers import ProfileStore
    import wx
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui.backup_dialog_labels import backup_caption
    from carr_library.ui.keyboard_labels import dialog_text
    from carr_library.ui.api_connection_labels import UK

    config = json.loads(args.config.read_text(encoding="utf-8"))
    root = Path(config["private"]).resolve(strict=True)
    require(root.is_relative_to(runner_temp), "Data must be in this runner's owned storage.")
    directory = args.output.resolve()
    directory.mkdir()
    private = root / ("private-" + args.phase)
    private.mkdir()
    report = dict(status="FAIL", phase=args.phase, mode="source", source_commit=args.source_commit,
                  ui_language=args.ui_language, product_pid=os.getpid(), challenge=config["challenge"],
                  checks=[], failures=[], keyboard_events=[], speech_assertions=[],
                  physical_keyboard="NOT_RUN", manual_listening="NOT_RUN",
                  owned_source_runtime=receipt, selected_render_endpoint=endpoint,
                  probe_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                  research_helper_sha256=sha256((CHECKOUT / "tests/ui/native_nvda_research_smoke.py").read_bytes()).hexdigest(),
                  owned_support_sha256=sha256((CHECKOUT / "scripts/windows_nvda_reader_smoke.py").read_bytes()).hexdigest(),
                  observer_sha256=sha256((CHECKOUT / "tests/ui/nvda_capture_plugin.py").read_bytes()).hexdigest(),
                  **support.application_identity("source", require_uninstalled=True))
    native = support.native_functions()
    from ctypes import wintypes
    native.GetFocus.restype = wintypes.HWND
    native.GetDlgCtrlID.argtypes = [wintypes.HWND]
    native.GetDlgCtrlID.restype = ctypes.c_int
    native.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    native.GetWindowTextW.restype = ctypes.c_int
    gui = frame = nvda = capture = events_path = None
    observation_closed = False
    timers = []
    resources = ExitStack()
    resources.enter_context(support.isolated_product_locations(private))
    driver = None

    def save_report(name="result.json"):
        write_json(directory / name, report)

    def fail(reason):
        if report["failures"]:
            return
        report["failures"].append(reason)
        report["status"] = "FAIL"
        print("FAIL: " + reason, flush=True)
        if gui is not None:
            outer = gui.GetMainLoop()
            if outer is not None:
                outer.ScheduleExit()
            for window in list(wx.GetTopLevelWindows()):
                if isinstance(window, wx.Dialog) and window.IsModal():
                    window.EndModal(wx.ID_CANCEL)

    def check(label, condition):
        require(condition, label)
        report["checks"].append(label)
        print("PASS: " + label, flush=True)

    def title(hwnd):
        text = ctypes.create_unicode_buffer(2048)
        native.GetWindowTextW(hwnd, text, len(text))
        return text.value

    def owned_foreground():
        hwnd = native.GetForegroundWindow()
        require(hwnd and support.window_pid(native, hwnd) == os.getpid(),
                "Tested application does not own native foreground input.")
        return hwnd

    def press(code, modifiers=wx.MOD_NONE):
        hwnd = owned_foreground()
        require(simulator.Char(code, modifiers), "Windows rejected a native keyboard event.")
        report["keyboard_events"].append(dict(key=code, modifiers=modifiers, window=int(hwnd)))

    def type_text(text):
        owned_foreground()
        require(simulator.Text(text.encode("ascii")), "Windows rejected native typed text.")
        report["keyboard_events"].append(dict(typed_ascii=text))

    def wait(predicate, label, timeout=15):
        yield predicate, label, timeout

    def modal(caption):
        return next((window for window in wx.GetTopLevelWindows()
                     if isinstance(window, wx.Dialog) and window.IsShown()
                     and window.GetTitle() == caption), None)

    def descendants(window):
        pending = list(window.GetChildren())
        while pending:
            current = pending.pop(0)
            yield current
            pending.extend(current.GetChildren())

    def named(window, name):
        matches = [control for control in descendants(window) if control.GetName() == name]
        require(len(matches) == 1, "Expected one named native control: " + name)
        return matches[0]

    def tab_to(control, label, maximum=30):
        for _ in range(maximum):
            if wx.Window.FindFocus() == control:
                return
            press(wx.WXK_TAB)
            yield from wait(lambda: True, "native Tab delivery")
        raise AssertionError("Tab did not reach " + label)

    def command(query):
        press(ord("P"), wx.MOD_CONTROL | wx.MOD_SHIFT)
        caption = dialog_text(args.ui_language, "Find a command")
        yield from wait(lambda: modal(caption), "ordinary command launcher")
        window = modal(caption)
        search = named(window, dialog_text(args.ui_language, "Search commands by name"))
        results = named(window, dialog_text(args.ui_language, "Matching commands and shortcuts"))
        yield from wait(lambda: wx.Window.FindFocus() == search, "launcher native search focus")
        type_text(query)
        yield from wait(lambda: search.GetValue() == query and results.GetCount() == 1,
                        "one exact ordinary command: " + query)
        run = window.FindWindow(wx.ID_OK)
        require(run.IsEnabled(), "Ordinary command unavailable: " + query)
        yield from tab_to(run, "Run command")
        press(wx.WXK_SPACE)
        # The command may immediately enter another nested native dialog.
        yield from wait(lambda: modal(caption) is None, "launcher dispatched " + query)

    def choose_directory(path, caption):
        """Navigate the real Windows chooser; no SetPath or fake modal result."""
        path = Path(path).resolve(strict=True)
        require(path.is_relative_to(root), "Chooser destination is outside this owned fixture.")
        yield from wait(lambda: native.GetForegroundWindow()
                        and support.window_pid(native, native.GetForegroundWindow()) == os.getpid()
                        and native.GetForegroundWindow() != frame.GetHandle()
                        and not frame.IsEnabled(), "native folder chooser: " + caption)
        handle = owned_foreground()
        report.setdefault("directory_choosers", []).append(dict(
            requested_caption=caption, observed_title=title(handle), window=int(handle), path=str(path)))
        press(ord("D"), wx.MOD_ALT)
        type_text(str(path))
        press(wx.WXK_RETURN)
        yield from wait(lambda: True, "native folder address navigation")
        # IDOK belongs to the actual shell picker, not an injected wx event.
        for _ in range(25):
            focused = native.GetFocus()
            if focused and native.GetDlgCtrlID(focused) == wx.ID_OK:
                break
            # Native common-dialog IDOK is 1; wx.ID_OK is 5100.
            if focused and native.GetDlgCtrlID(focused) == 1:
                break
            press(wx.WXK_TAB)
            yield from wait(lambda: True, "native folder chooser Tab delivery")
        else:
            raise AssertionError("Native Select Folder button was not reachable.")
        press(wx.WXK_RETURN)
        yield from wait(lambda: not native.IsWindow(handle) or native.GetForegroundWindow() != handle,
                        "native folder selection accepted")

    def read_aloud(control, expected, label):
        mark = len(support.read_events(events_path))
        class SavedNoteReadAll(research.NativeReadAll):
            # The shared original-source reader correctly requires read-only
            # text. A saved research note is an editable native control. Keep
            # its exact bytes and foreground lease throughout the same native
            # gesture, without changing either the product or original reader.
            def _guard(self):
                focus = wx.Window.FindFocus()
                owner = wx.GetTopLevelParent(focus) if focus is not None else None
                require(isinstance(self.control, wx.TextCtrl) and self.control.IsEditable()
                        and focus == self.control and int(self.control.GetHandle()) == self.hwnd
                        and owner is not None and self.foreground() == owner.GetHandle()
                        and self.control.GetValue() == self.source and not frame.evidence._dirty(),
                        "Native reading lost its exact durably saved note or foreground owner.")
        reader_type = SavedNoteReadAll if control.IsEditable() else research.NativeReadAll
        reader = reader_type(wx, simulator, native.GetForegroundWindow,
                             report["keyboard_events"], control, expected, True)
        def speech_rows():
            return [row for row in support.read_events(events_path)[mark:]
                    if row["kind"] == "synth_speech"
                    and row.get("focus", {}).get("process_id") == os.getpid()]
        completed = False
        try:
            yield from wait(lambda: reader() and expected.casefold() in " ".join(
                row["text"] for row in speech_rows()).casefold(), "actual NVDA: " + label, 25)
            rows = speech_rows()
            report["speech_assertions"].append(dict(name=label, required_text=[expected],
                sequences=[row["sequence"] for row in rows], actual_text=[row["text"] for row in rows]))
            completed = True
        finally:
            reader.close(suppress_errors=not completed)

    def close_observation():
        nonlocal observation_closed, capture, nvda
        if observation_closed:
            return
        support.record_capture_boundary(report, "end")
        capture.__exit__(None, None, None)
        report["loopback_render_audio"] = capture.evidence()
        require(capture.error is None and capture.packet_count >= 10
                and capture.nonzero_packets >= 10, "Native capture did not contain speech PCM.")
        capture = None
        report["nvda_shutdown"] = {}
        support.shutdown_owned_nvda(nvda, native, report["nvda_shutdown"])
        from carr_library.audio.capture_process import stop_owned_process
        stop_owned_process(nvda)
        final = support.read_events(events_path, complete=True)
        require(final and final[-1]["kind"] == "observer_stopped", "Observer transcript did not close.")
        support.validate_voice(final[-1], args.ui_language)
        report["transcript_sha256"] = sha256(events_path.read_bytes()).hexdigest()
        report["product_module_sha256"] = support.module_origins("source", required_modules=(
            "bootstrap", "carr_library.application", "carr_library.ui.desktop_app", "carr_library.library_backup"))
        observation_closed = True

    try:
        support.require_no_nvda(native)
        class ProbeApp(wx.App):
            def OnExceptionInMainLoop(self):
                fail(traceback.format_exc())
                return False
        gui = ProbeApp(False)
        # The recovery phase awaits the ordinary close handler's exact native
        # destruction receipt before its independent final verdict.
        gui.SetExitOnFrameDelete(False)
        simulator = wx.UIActionSimulator()
        library = LibraryApp(root / ("live-library" if args.phase == "save" else "empty-recovery-library"))
        frame = DesktopFrame(library, ui_language=args.ui_language)
        if args.phase == "save":
            frame._open_workspace(config["workspace"], config["topic"])
        frame.SetSize((1180, 980))
        gui.SetTopWindow(frame)
        frame.Show()
        frame.Raise()
        nvda, events_path, identity = research.start_nvda(nvda_executable.parent, directory / "profile",
            directory / "nvda.log", "espeak", event_reader=support.read_events,
            output_device=endpoint["endpoint_id"], ui_language=args.ui_language)
        report["nvda"] = identity
        capture = support.create_render_capture(receipt, directory / "native-output.wav")
        capture.__enter__()
        support.record_capture_boundary(report, "start")

        def sequence():
            nonlocal frame
            if args.phase == "save":
                yield from wait(lambda: not frame.working and frame.evidence is not None
                                and frame.evidence.displayed is not None, "initial native evidence")
                # Only this initial anchor is programmatic. All subsequent
                # edits, command selection and folder choices are native keys.
                frame._restore_note_focus()
                yield from wait(lambda: wx.Window.FindFocus() == frame.evidence.note, "initial note focus")
                press(ord("A"), wx.MOD_CONTROL)
                type_text(FIRST_NOTE)
                yield from wait(lambda: frame.evidence.note.GetValue() == FIRST_NOTE and frame.evidence._dirty(),
                                "typed first dirty note")
                press(ord("S"), wx.MOD_CONTROL)
                yield from wait(lambda: not frame.working and not frame.evidence._dirty()
                                and library.evidence(config["workspace"], config["topic"])[0].note == FIRST_NOTE,
                                "actual Ctrl+S durable note", 25)
                # Saving intentionally announces its status; return by Tab.
                yield from tab_to(frame.evidence.note, "saved note editor")
                press(ord("A"), wx.MOD_CONTROL)
                type_text(FINAL_NOTE)
                yield from wait(lambda: frame.evidence.note.GetValue() == FINAL_NOTE and frame.evidence._dirty(),
                                "typed second dirty note")
                press(ord("S"), wx.MOD_CONTROL | wx.MOD_SHIFT)
                yield from wait(lambda: not frame.working and not frame._save_coordinator.busy
                                and not frame.evidence._dirty()
                                and library.evidence(config["workspace"], config["topic"])[0].note == FINAL_NOTE,
                                "actual Ctrl+Shift+S durable note", 25)
                yield from tab_to(frame.evidence.note, "durably saved note editor")
                yield from read_aloud(frame.evidence.note, FINAL_NOTE, "saved note before crash")
                report["saved_evidence"] = evidence_value(library, config["workspace"], config["topic"])
                yield from command("Back up all libraries")
                capacity = backup_caption(args.ui_language, "Complete-backup capacity")
                yield from wait(lambda: modal(capacity), "ordinary backup capacity dialog")
                check("ordinary capacity remains the default", modal(capacity).GetSelection() == 0)
                press(wx.WXK_RETURN)
                yield from wait(lambda: modal(capacity) is None, "capacity choice accepted")
                yield from choose_directory(root / "backups", "backup parent")
                complete = backup_caption(args.ui_language, "Backup complete")
                yield from wait(lambda: modal(complete), "ordinary backup completion", 120)
                window = modal(complete)
                reader = named(window, complete)
                text = reader.GetValue()
                checksums = re.findall(r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])", text)
                folders = list((root / "backups").iterdir())
                check("UI displayed exactly one independently retained backup checksum",
                      len(checksums) == len(folders) == 1 and str(folders[0]) in text)
                report["archive"] = str(folders[0])
                report["manifest_sha256"] = checksums[0]
                report["archive_inventory"] = inventory(folders[0])
                report["ordinary_backup_ui"] = "PASS"
                check("backup checksum came from the native read-only summary", not reader.IsEditable())
                press(wx.WXK_ESCAPE)
                yield from wait(lambda: modal(complete) is None and frame.IsEnabled(), "return to live desktop")
                check("source profile still exists before crash",
                      len(ProfileStore(library.root / "api-connections.json").profiles()) == 1)
                close_observation()
                report.update(status="READY_TO_CRASH", application_window=int(frame.GetHandle()),
                              application_main_loop="LIVE", normal_application_shutdown=False,
                              ctrl_s="PASS", save_all="PASS")
                save_report("ready.json")
                print("READY_TO_CRASH: owned application remains in its main loop", flush=True)
                # Parent observes the flushed report and live owned HWND, then
                # terminates its held process. There is deliberately no return
                # from MainLoop, close event, Destroy or graceful application exit.
                yield from wait(lambda: False, "parent must abruptly terminate the held application", 40)
                raise AssertionError("Application was not terminated by its owning parent.")
            else:
                before = json.loads(Path(config["ready_report"]).read_text(encoding="utf-8"))
                original_empty_root = frame.library.root
                yield from wait(lambda: frame.IsShown() and frame.IsEnabled(), "fresh recovery desktop")
                # Initial empty frame focus is an explicit setup anchor.
                frame.status.SetFocus()
                yield from command("Restore backup to a new folder")
                yield from choose_directory(Path(before["archive"]), "saved backup")
                verify = backup_caption(args.ui_language, "Verify backup")
                yield from wait(lambda: modal(verify), "ordinary checksum entry")
                dialog = modal(verify)
                entries = [control for control in descendants(dialog) if isinstance(control, wx.TextCtrl)]
                require(len(entries) == 1 and wx.Window.FindFocus() == entries[0], "Checksum entry lacks native focus.")
                type_text(before["manifest_sha256"])
                press(wx.WXK_RETURN)
                yield from wait(lambda: modal(verify) is None, "checksum choice accepted")
                yield from choose_directory(root / "restores", "restored-library parent")
                complete = backup_caption(args.ui_language, "Restore complete")
                yield from wait(lambda: modal(complete) and isinstance(modal(complete), wx.MessageDialog),
                                "ordinary restore open-now question", 120)
                # The product deliberately defaults to No. Enter must retain
                # the current root and show the Open later summary.
                press(wx.WXK_RETURN)
                yield from wait(lambda: modal(complete) and not isinstance(modal(complete), wx.MessageDialog),
                                "default Open later summary")
                summary = named(modal(complete), complete)
                folders = list((root / "restores").iterdir())
                check("restore default Open later leaves current library unchanged",
                      frame.library.root == original_empty_root and len(folders) == 1
                      and str(folders[0]) in summary.GetValue())
                restored = folders[0]
                report["restore_default_open_later"] = "PASS"
                press(wx.WXK_ESCAPE)
                yield from wait(lambda: modal(complete) is None, "dismiss restore summary")
                yield from command("Open existing library folder")
                yield from choose_directory(restored, "existing restored library")
                yield from wait(lambda: not frame.working and frame.library.root == restored,
                                "ordinary explicit restored-folder open", 40)
                report["restored_root"] = str(restored)
                # Navigate the ordinary native scope picker and Open button.
                yield from tab_to(frame.choice, "library and topic selection")
                index = frame.scopes.index((config["workspace"], config["topic"]))
                press(wx.WXK_HOME)
                for _ in range(index):
                    press(wx.WXK_DOWN)
                    yield from wait(lambda: True, "native topic selection")
                yield from wait(lambda: frame.choice.GetSelection() == index, "exact restored topic selected")
                press(wx.WXK_TAB)
                yield from wait(lambda: isinstance(wx.Window.FindFocus(), wx.Button), "native Open selected scope")
                press(wx.WXK_SPACE)
                yield from wait(lambda: not frame.working and frame.active == (config["workspace"], config["topic"])
                                and frame.evidence is not None and frame.evidence.displayed is not None,
                                "restored topic actually opened", 30)
                # The ordinary scope-open handler focuses the Search input.
                # Ctrl+Tab moves notebook pages from a child control without
                # assuming the native tab strip is in the ordinary Tab cycle.
                for _ in range(frame.book.GetPageCount() + 1):
                    if frame.book.GetCurrentPage() == frame.evidence:
                        break
                    press(wx.WXK_TAB, wx.MOD_CONTROL)
                    yield from wait(lambda: True, "native evidence tab selection")
                require(frame.book.GetCurrentPage() == frame.evidence, "Evidence page not reachable.")
                yield from tab_to(frame.evidence.note, "restored saved note")
                check("fresh desktop presents exact durable note without unsaved changes",
                      frame.evidence.note.GetValue() == FINAL_NOTE and not frame.evidence._dirty())
                yield from read_aloud(frame.evidence.note, FINAL_NOTE, "restored saved note")
                check("restored originals and all evidence are exact",
                      evidence_value(frame.library, config["workspace"], config["topic"]) == before["saved_evidence"]
                      and {asset: sha256(frame.library.assets.resolve(asset).read_bytes()).hexdigest()
                           for asset in config["originals"]} == config["originals"])
                yield from command("AI and API connections")
                caption = UK["AI and API connections"] if args.ui_language == "uk" else "AI and API connections"
                yield from wait(lambda: modal(caption), "ordinary API settings on restored root")
                profiles_name = UK["Saved provider accounts"] if args.ui_language == "uk" else "Saved provider accounts"
                status_name = UK["Connection status"] if args.ui_language == "uk" else "Connection status"
                empty = "No profiles. Local voices and local music do not require API keys."
                empty = UK[empty] if args.ui_language == "uk" else empty
                profiles = named(modal(caption), profiles_name)
                status = named(modal(caption), status_name)
                check("ordinary restored settings require explicit reconnection",
                      profiles.GetCount() == 0 and status.GetValue() == empty
                      and not (restored / "api-connections.json").exists()
                      and not (restored / "api-operations.sqlite").exists())
                yield from tab_to(status, "restored connection status")
                yield from read_aloud(status, empty, "restored connection status")
                press(wx.WXK_ESCAPE)
                yield from wait(lambda: modal(caption) is None, "close restored connection settings")
                check("UI recovery did not change archive or revive original library",
                      inventory(Path(before["archive"])) == before["archive_inventory"]
                      and not (root / "live-library").exists())
                report.update(ordinary_restore_ui="PASS", ordinary_reopen_ui="PASS",
                              exact_saved_evidence=True, exact_originals=True, archive_unchanged=True,
                              restored_profile_count=0, restored_reconnection_ui="PASS")
                close_observation()
                report["normal_recovery_close"] = yield from research.retire_source_desktop(wx, gui, frame)
                frame = None
                report["status"] = "PASS"
                gui.ExitMainLoop()

        driver = sequence()
        pending = [None]
        def step():
            if report["failures"] or report["status"] in ("PASS", "READY_TO_CRASH"):
                return
            try:
                if pending[0] is not None:
                    predicate, label, deadline = pending[0]
                    if predicate():
                        report["checks"].append(label)
                        print("PASS: " + label, flush=True)
                        pending[0] = None
                    elif monotonic() >= deadline:
                        focused = wx.Window.FindFocus()
                        raise TimeoutError(label + "; foreground=" + title(native.GetForegroundWindow())
                            + "; focus=" + (repr((type(focused).__name__, focused.GetName())) if focused else "none"))
                if pending[0] is None:
                    predicate, label, seconds = next(driver)
                    pending[0] = predicate, label, monotonic() + seconds
                timers.append(wx.CallLater(100, step))
            except StopIteration:
                if report["status"] != "PASS":
                    fail("Native sequence ended without its verdict.")
            except BaseException:
                fail(traceback.format_exc())
        timers.append(wx.CallLater(400, step))
        timers.append(wx.CallLater(240000, fail, "Native recovery phase exceeded its hard deadline."))
        gui.MainLoop()
    except BaseException:
        report["failures"].append(traceback.format_exc())
    finally:
        if driver is not None:
            try:
                driver.close()
            except BaseException:
                report["failures"].append(traceback.format_exc())
        for timer in timers:
            timer.Stop()
        if not observation_closed:
            try:
                if capture is not None:
                    capture.__exit__(None, None, None)
                    report["loopback_render_audio"] = capture.evidence()
                if nvda is not None:
                    report["nvda_shutdown"] = {}
                    support.shutdown_owned_nvda(nvda, native, report["nvda_shutdown"])
                    from carr_library.audio.capture_process import stop_owned_process
                    stop_owned_process(nvda)
            except BaseException:
                report["failures"].append(traceback.format_exc())
        if frame is not None:
            try:
                frame.cancel_event.set()
                # This path is failure cleanup. Successful recovery uses the
                # ordinary close handler and waits for exact native retirement.
                frame.operation_progress.close()
                frame.executor.shutdown(wait=True, cancel_futures=True)
                frame.Destroy()
            except BaseException:
                report["failures"].append(traceback.format_exc())
        resources.close()
        if report["failures"] or args.phase == "save":
            report["status"] = "FAIL"
        save_report()
        print(json.dumps({"status": report["status"], "failures": report["failures"]}), flush=True)
    return 0 if report["status"] == "PASS" else 1


def parent(args):
    research = load_research()
    support = research.owned_source_support()
    receipt, runner_temp, _nvda = support.admit_owned_runtime(args.receipt, args.source_commit)
    research.bind_owned_imports(support, "source")
    from carr_library.application import LibraryApp
    from carr_library.library_backup import verify_backup
    from carr_library.providers import ProfileStore, ProviderProfile
    output = args.output.resolve()
    output.mkdir()
    report = dict(status="FAIL", source_commit=args.source_commit, ui_language=args.ui_language,
                  application_build="NOT_RUN", application_install="NOT_RUN", failures=[])
    requests = []
    class Listener(BaseHTTPRequestHandler):
        def do_POST(self):
            requests.append({"method": "POST", "path": self.path})
            self.send_error(503, "No provider work is authorized in crash recovery.")
        def do_GET(self):
            requests.append({"method": "GET", "path": self.path})
            self.send_error(503, "No provider work is authorized in crash recovery.")
        def log_message(self, *unused):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Listener)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    processes = []
    try:
        with TemporaryDirectory(prefix="res12-owned-app-crash-", dir=runner_temp) as temporary:
            root = Path(temporary)
            for name in ("backups", "restores"):
                (root / name).mkdir()
            library = LibraryApp(root / "live-library")
            workspace = library.create_workspace("Native crash recovery library")
            topic = library.create_topic(workspace, "Native crash recovery topic")
            originals = {}
            for index in range(3):
                record = library.add_text(workspace, "Native source " + str(index),
                    SOURCE if index == 0 else "Independent retained synthetic source " + str(index), language="en")
                originals[record["asset"]] = sha256(library.assets.resolve(record["asset"]).read_bytes()).hexdigest()
            hit, = library.search(workspace, "Railway")
            library.save_hit(workspace, topic, hit.ref, hit.revision, "Initial saved note.")
            profile = ProviderProfile("crash-reconnect", "Synthetic local recovery profile", "openai-compatible",
                "http://127.0.0.1:" + str(server.server_port) + "/v1", "synthetic-not-a-model", ("llm",), local=True)
            ProfileStore(library.root / "api-connections.json").save(profile)
            config = dict(private=str(root), workspace=workspace, topic=topic, originals=originals,
                          challenge=uuid4().hex, ready_report=str(output / "save/ready.json"))
            config_path = root / "scenario.json"
            write_json(config_path, config)
            native = support.native_functions()
            for phase in ("save", "restore"):
                with (output / (phase + "-console.txt")).open("wb") as console:
                    command = [sys.executable, "-I", "-B", "-X", "utf8", str(Path(__file__).resolve()),
                        "--phase", phase, "--config", str(config_path), "--output", str(output / phase),
                        "--receipt", str(args.receipt.resolve()), "--source-commit", args.source_commit,
                        "--ui-language", args.ui_language]
                    process = subprocess.Popen(command, stdout=console, stderr=subprocess.STDOUT)
                    processes.append(process)
                    if phase == "save":
                        ready_path = output / "save/ready.json"
                        deadline = monotonic() + 270
                        while not ready_path.exists() and process.poll() is None and monotonic() < deadline:
                            sleep(0.1)
                        require(ready_path.exists(), "Save desktop did not prepare a real crash: "
                                + str(process.poll()) + "; inspect save-console.txt.")
                        before = json.loads(ready_path.read_text(encoding="utf-8"))
                        owned_ready(before, process, config["challenge"], args.source_commit,
                                    args.ui_language, native, support)
                        check_observation(before, output / "save", args.source_commit, args.ui_language)
                        # Recheck the live lease after byte/speech verification.
                        owned_ready(before, process, config["challenge"], args.source_commit,
                                    args.ui_language, native, support)
                        process.terminate()
                        code = process.wait(timeout=15)
                        require(code != 0 and not native.IsWindow(before["application_window"]),
                                "Held application did not die abruptly.")
                        report["application_crash"] = dict(status="PASS", pid=process.pid, exit_code=code,
                            request="TerminateProcess on held Popen after live owned-window recheck",
                            normal_shutdown=False, child_report_sha256=sha256(ready_path.read_bytes()).hexdigest())
                        verify_backup(before["archive"], before["manifest_sha256"])
                        (root / "live-library").rename(root / "detached-original-library")
                        require(not (root / "live-library").exists(), "Original source root was not detached.")
                    else:
                        code = process.wait(timeout=270)
                        require(code == 0, "Fresh recovery desktop failed: " + str(code) + "; inspect restore-console.txt.")
                        after = json.loads((output / "restore/result.json").read_text(encoding="utf-8"))
                        require(after["status"] == "PASS" and after["product_pid"] == process.pid
                                and after["product_pid"] != before["product_pid"]
                                and after["challenge"] == config["challenge"], "Fresh process identity differs.")
                        check_observation(after, output / "restore", args.source_commit, args.ui_language)
                        restored_path = Path(after["restored_root"]).resolve(strict=True)
                        require(restored_path.is_relative_to(root / "restores"), "Unexpected recovered root.")
                        restored = LibraryApp(restored_path)
                        require(evidence_value(restored, workspace, topic) == before["saved_evidence"]
                                and {asset: sha256(restored.assets.resolve(asset).read_bytes()).hexdigest()
                                     for asset in originals} == originals
                                and inventory(Path(before["archive"])) == before["archive_inventory"],
                                "Independent parent byte/evidence verification failed.")
                        report["recovery"] = dict(status="PASS", pid=process.pid,
                            ordinary_restore_ui=after["ordinary_restore_ui"], ordinary_reopen_ui=after["ordinary_reopen_ui"],
                            default_open_later=after["restore_default_open_later"],
                            exact_saved_evidence=True, exact_originals=True, originals=len(originals),
                            archive_unchanged=True, original_root_detached=True,
                            restored_reconnection_ui=after["restored_reconnection_ui"], restored_profile_count=0,
                            child_report_sha256=sha256((output / "restore/result.json").read_bytes()).hexdigest())
            require(not requests, "Opening or restoring unexpectedly contacted the owned profile endpoint.")
            report.update(status="PASS", controlled_profile_requests=len(requests),
                          ctrl_s="PASS", save_all="PASS", actual_application_crash="PASS",
                          actual_nvda_replay="PASS", actual_wasapi="PASS", physical_keyboard="NOT_RUN",
                          manual_listening="NOT_RUN", private_runtime_inference="NOT_RUN")
    except BaseException:
        report["failures"].append(traceback.format_exc())
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=15)
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        write_json(output / "result.json", report)
        print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    return 0 if report["status"] == "PASS" else 1


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--ui-language", choices=("en", "uk"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--phase", choices=("save", "restore"))
    parser.add_argument("--config", type=Path)
    args = parser.parse_args(argv)
    require((args.phase is None) == (args.config is None), "Child phase and scenario must be supplied together.")
    return child(args) if args.phase is not None else parent(args)


if __name__ == "__main__":
    import faulthandler
    faulthandler.enable()
    raise SystemExit(main())
