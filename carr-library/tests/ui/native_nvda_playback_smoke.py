"""Owned Windows NVDA/eSpeak journey through the real independent player dialog.

Source-only disposable CI; no application installation or user profile. The
player prepares real FFmpeg PCM but never starts content playback. The captured
WASAPI signal belongs to the selected render endpoint; it is not a physical
listening verdict or process-attributed playback proof.
"""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from hashlib import sha256
import importlib.util
import json
import math
import os
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
from time import monotonic
import traceback
import wave

ROOT = Path(__file__).resolve().parents[2]
SPEECH_NAMES = frozenset(("open", "speed", "pitch", "volume", "pan", "bytes", "seconds",
    "prepare", "prepared", "position", "pause", "seek", "seek refusal", "play",
    "invalid position", "stop", "stopped", "close", "return"))


def speech_requirements(language):
    assert language in ("en", "uk")
    uk = language == "uk"
    return {
        "open": ["Незалежні параметри відтворення" if uk else "Independent playback controls"],
        "speed": ["Множник швидкості відтворення" if uk else "Playback speed multiplier"],
        "pitch": ["Висота тону відтворення" if uk else "Playback pitch"],
        "volume": ["Гучність відтворення" if uk else "Playback volume"],
        "pan": ["Баланс стерео" if uk else "Stereo balance"],
        "bytes": ["Ліміт тимчасового PCM" if uk else "Temporary PCM allowance"],
        "seconds": ["Ліміт часу підготовки" if uk else "Preparation and restore allowance"],
        "prepare": ["Підготувати копію для відтворення" if uk else "Prepare playback copy"],
        "prepared": ["Підготовлено" if uk else "Prepared", "Натисніть" if uk else "Choose Play explicitly"],
        "position": ["Позиція в оригінальному записі" if uk else "Original recording position"],
        "pause": ["Призупинити" if uk else "Pause"],
        "seek": ["Перейти до позиції в оригіналі" if uk else "Go to original position"],
        "seek refusal": ["Почніть відтворення підготовленого запису перед переходом до позиції."
                         if uk else "Start the prepared recording before seeking."],
        "play": ["Відтворити підготовлену копію" if uk else "Play prepared copy"],
        "invalid position": ["Введіть скінченне десяткове число." if uk else
                             "Original recording position must be a finite number between 0 and 1.0."],
        "stop": ["Зупинити відтворення" if uk else "Stop playback"],
        "stopped": ["Підготовлене відтворення зупинено; перевірена копія залишається доступною."
                    if uk else "Prepared playback stopped; its checked copy remains available."],
        "close": ["Закрити параметри відтворення" if uk else "Close playback controls"],
        "return": ["Відкрити незалежний плеєр" if uk else "Open independent player"],
    }


def owned_speech(rows, after, *, nvda_pid, product_pid):
    """Only actual eSpeak input focused on this probe's native product window."""
    return [row for row in rows[after:] if row.get("kind") == "synth_speech"
            and row.get("pid") == nvda_pid and row.get("synth") == "espeak"
            and row.get("focus", {}).get("process_id") == product_pid]


def verify_assertions(report, rows):
    by_sequence = {row["sequence"]: row for row in rows}
    assert len(by_sequence) == len(rows), "Duplicated native transcript sequence"
    assertions = report["speech_assertions"]
    assert len(assertions) == len(SPEECH_NAMES)
    assert {row["name"] for row in assertions} == SPEECH_NAMES
    requirements = speech_requirements(report["ui_language"])
    for assertion in assertions:
        assert assertion["required_text"] == requirements[assertion["name"]]
        evidence = [by_sequence[seq] for seq in assertion["sequences"]]
        assert evidence and len({row["sequence"] for row in evidence}) == len(evidence)
        assert evidence == owned_speech(evidence, 0, nvda_pid=report["nvda"]["pid"],
                                        product_pid=report["product_pid"])
        assert [row["text"] for row in evidence] == assertion["actual_text"]
        joined = " ".join(row["text"] for row in evidence).casefold()
        assert assertion["required_text"]
        assert all(part and part.casefold() in joined for part in assertion["required_text"])


def verify_report(directory, source_commit, language):
    report = json.loads((directory / "result.json").read_text(encoding="utf-8"))
    assert report["status"] == "PASS" and not report["failures"]
    assert report["source_commit"] == source_commit and report["ui_language"] == language
    assert report["mode"] == "source" and report["application_installed"] is False
    assert report["source_uninstalled_required"] is True
    assert report["application_build"] == report["application_install"] == "NOT_RUN"
    assert report["manual_listening"] == report["physical_keyboard"] == "NOT_RUN"
    assert report["content_playback"] == "NOT_RUN"
    assert report["actual_ffmpeg"] == "PASS"
    assert report["prepared_pcm"]["frames"] == 6400 and report["prepared_pcm"]["channels"] == 2
    assert report["prepared_pcm"]["controls"] == [1.25, 3.0, 0.5, -0.25]
    assert report["original_sha256_before"] == report["original_sha256_after"]
    assert report["restored_queue"] == report["original_queue"]
    assert report["restored_state"] == "stopped" and report["native_focus_return"] is True
    assert report["private_pcm_removed"] is True and report["workspace_closed"] is True
    assert report["nvda_shutdown"]["status"] == "PASS"
    assert report["nvda_shutdown"]["owned_pid"] == report["nvda"]["pid"]
    assert report["nvda_shutdown"]["forced_termination"] is False
    assert report["nvda_shutdown"]["exit_code"] == 0
    transcript = directory / "profile/resonance-speech.jsonl"
    assert sha256(transcript.read_bytes()).hexdigest() == report["transcript_sha256"]
    rows = [json.loads(row) for row in transcript.read_text(encoding="utf-8").splitlines()]
    assert rows[-1]["kind"] == "observer_stopped"
    assert all(row["pid"] == report["nvda"]["pid"] for row in rows)
    verify_assertions(report, rows)
    endpoint = report["owned_source_runtime"]["render_capture"]["endpoint"]
    assert report["selected_render_endpoint"] == endpoint
    assert report["nvda"]["configured_output_device"] == rows[-1]["configured_output_device"] == endpoint["endpoint_id"]
    audio = report["loopback_render_audio"]
    assert audio["status"] == audio["binding_status"] == "PASS"
    assert audio["backend"] == "wasapi-loopback" and audio["actual_native"] == "WASAPI_CAPTURED"
    assert audio["selected_endpoint"] == audio["binding_before"] == audio["binding_after"] == endpoint
    assert audio["cleanup"] == "OWNED_RESOURCES_CLOSED" and audio["ended_by"] == "owner_stop"
    assert audio["capture_error"] is None and not audio["capture_errors"]
    assert audio["signal_packets"] >= 10 and audio["nonzero_samples"] > 0
    assert audio["speaker_or_process_identity"] == "NOT_ESTABLISHED"
    pcm = directory / "synthetic-player-nvda-output.wav"
    assert pcm.stat().st_size == audio["wav_bytes"]
    assert sha256(pcm.read_bytes()).hexdigest() == audio["wav_sha256"]
    required = {"bootstrap", "carr_library.ui.playback_controls", "carr_library.audio.player",
                "carr_library.audio.playback_processing"}
    assert required <= set(report["product_module_sha256"])
    for name, digest in report["product_module_sha256"].items():
        parts = name.split(".")
        assert parts[0] in ("bootstrap", "carr_library")
        path = ROOT / ("bootstrap" if parts[0] == "bootstrap" else "src/carr_library")
        path = path.joinpath(*parts[1:])
        path = path / "__init__.py" if path.is_dir() else path.with_suffix(".py")
        assert sha256(path.read_bytes()).hexdigest() == digest
    assert report["probe_sha256"] == sha256(Path(__file__).read_bytes()).hexdigest()
    print("PASS: native player keyboard, actual eSpeak transcript, FFmpeg PCM and owned WASAPI receipt.")


def load_research_support():
    path = Path(__file__).with_name("native_nvda_research_smoke.py")
    spec = importlib.util.spec_from_file_location("player_research_nvda_support", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(args):
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    report = dict(status="FAIL", ui_language=args.ui_language, mode="source", checks=[], failures=[],
        speech_assertions=[], keyboard_events=[], application_build="NOT_RUN", application_install="NOT_RUN",
        physical_keyboard="NOT_RUN", manual_listening="NOT_RUN", physical_audio="NOT_RUN",
        content_playback="NOT_RUN", actual_ffmpeg="NOT_RUN", source_commit=args.source_commit)
    resources = ExitStack()
    process = capture = events_path = gui = frame = player = executor = window = workspace = None
    support = native = None
    timers, held = [], []
    state = {}
    try:
        if sys.platform != "win32":
            raise RuntimeError("Actual disposable Windows source qualification is required.")
        probe = load_research_support()
        support = probe.owned_source_support()
        receipt, runner_temp, executable = support.admit_owned_runtime(args.owned_source_receipt, args.source_commit)
        assert args.nvda_root.resolve(strict=True) == executable.parent
        endpoint = support.selected_render_endpoint(receipt)
        report.update(support.application_identity("source", require_uninstalled=True),
            owned_source_runtime=receipt, selected_render_endpoint=endpoint, product_pid=os.getpid(),
            probe_sha256=sha256(Path(__file__).read_bytes()).hexdigest())
        private = Path(resources.enter_context(TemporaryDirectory(prefix="res08-owned-player-", dir=runner_temp))).resolve()
        resources.enter_context(support.isolated_product_locations(private))
        report["profile_isolation"] = {key: os.environ[key] for key in ("APPDATA", "LOCALAPPDATA")}
        probe.bind_owned_imports(support, "source")
        native = support.native_functions()
        support.require_no_nvda(native)
        import wx
        from carr_library.audio.ffmpeg import wav_info
        from carr_library.audio.player import WavePlayer
        from carr_library.audio.runtime import resolve_ffmpeg, verify_runtime
        from carr_library.ui.playback_controls import PlaybackControlsDialog, PlaybackWorkspace

        ffmpeg = resolve_ffmpeg()
        assert ffmpeg is not None
        report["ffmpeg_runtime"] = verify_runtime(ffmpeg.parent)
        original = private / "Україна {джерело}.wav"
        with wave.open(str(original), "wb") as stream:
            stream.setparams((1, 2, 8000, 8000, "NONE", "PCM"))
            stream.writeframes(b"".join(struct.pack("<h", round(4000 * math.sin(2 * math.pi * 440 * i / 8000)))
                                        for i in range(8000)))
        report["original_sha256_before"] = sha256(original.read_bytes()).hexdigest()
        library = private / "library"
        library.mkdir()
        player = WavePlayer()
        player.set_playlist([original])
        report["original_queue"] = list(map(str, player.playlist))
        workspace = PlaybackWorkspace(player, original, library_root=library, ffmpeg=ffmpeg)
        executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="player-acceptance")
        process, events_path, identity = probe.start_nvda(executable.parent, output / "profile",
            output / "nvda.log", "espeak", event_reader=support.read_events,
            output_device=endpoint["endpoint_id"], ui_language=args.ui_language)
        report["nvda"] = identity
        capture = support.create_render_capture(receipt, output / "synthetic-player-nvda-output.wav")
        capture.__enter__()
        state["capture_started"] = True
        support.record_capture_boundary(report, "start")

        def check(name, condition):
            if not condition:
                raise AssertionError(name)
            report["checks"].append(name)
            print("PASS: " + name, flush=True)

        def fail(reason):
            if state.get("failed"):
                return
            state["failed"] = True
            report["failures"].append(reason)
            for key in reversed(held):
                try:
                    simulator.KeyUp(key)
                except BaseException:
                    report["failures"].append(traceback.format_exc())
            held.clear()
            for timer in timers:
                timer.Stop()
            if gui is not None and gui.GetMainLoop() is not None:
                gui.GetMainLoop().ScheduleExit()
            if window is not None and window.dialog.IsModal():
                window.dialog.EndModal(wx.ID_CANCEL)

        class ProbeApp(wx.App):
            def OnExceptionInMainLoop(self):
                fail(traceback.format_exc())
                return False

        gui = ProbeApp(False)
        simulator = wx.UIActionSimulator()
        uk = args.ui_language == "uk"
        opener_name = "Відкрити незалежний плеєр" if uk else "Open independent player"
        frame = wx.Frame(None, title="Owned independent player acceptance")
        opener = wx.Button(frame, label=opener_name)
        opener.SetName(opener_name)
        frame.Show()
        frame.Raise()
        gui.SetTopWindow(frame)
        opener.SetFocus()  # The only fixture focus anchor; later actions are OS key events.

        def open_player(_event):
            nonlocal window
            window = PlaybackControlsDialog(frame, workspace, executor=executor, language=args.ui_language)
            try:
                window.show()
            except BaseException:
                fail(traceback.format_exc())
            state["modal_returned"] = True

        opener.Bind(wx.EVT_BUTTON, open_player)

        def focused(control):
            current = wx.Window.FindFocus()
            while current is not None:
                if current == control:
                    return True
                current = current.GetParent()
            return False

        def wait(predicate, label, timeout=12):
            yield predicate, label, timeout

        def foreground_guard():
            focus = wx.Window.FindFocus()
            owner = wx.GetTopLevelParent(focus) if focus is not None else None
            if owner is None or native.GetForegroundWindow() != owner.GetHandle():
                raise RuntimeError("The tested native window lost foreground input ownership.")
            return focus

        def chord(*keys):
            # One edge per event-loop turn preserves NVDA gesture reinjection.
            for down, key in [(True, key) for key in keys] + [(False, key) for key in reversed(keys)]:
                focus = foreground_guard()
                hwnd = int(focus.GetHandle())
                if down:
                    held.append(key)
                accepted = (simulator.KeyDown if down else simulator.KeyUp)(key)
                report["keyboard_events"].append(dict(event="down" if down else "up", key=key,
                    hwnd=hwnd, wx_accepted=bool(accepted)))
                if not accepted:
                    raise RuntimeError("Windows rejected an owned native key edge.")
                if not down:
                    held.remove(key)
                yield from wait(lambda: True, "native key edge delivered")

        def mark():
            return len(support.read_events(events_path))

        def rows_since(after):
            return owned_speech(support.read_events(events_path), after, nvda_pid=process.pid, product_pid=os.getpid())

        def speech(after, name, parts):
            assert parts == speech_requirements(args.ui_language)[name]
            def spoken():
                text = " ".join(row["text"] for row in rows_since(after)).casefold()
                return all(part.casefold() in text for part in parts)
            yield from wait(spoken, "actual NVDA: " + name)
            rows = rows_since(after)
            report["speech_assertions"].append(dict(name=name, required_text=parts,
                sequences=[row["sequence"] for row in rows], actual_text=[row["text"] for row in rows]))

        def focus_and_speak(control, name, parts):
            after = mark()
            if focused(control):
                yield from chord(wx.WXK_SHIFT, wx.WXK_TAB)
                yield from wait(lambda: not focused(control), "native previous focus before " + name)
            for _ in range(24):
                if focused(control):
                    break
                yield from chord(wx.WXK_TAB)
            yield from wait(lambda: focused(control), "native focus: " + name)
            yield from speech(after, name, parts)

        def text(value):
            yield from chord(wx.WXK_CONTROL, ord("A"))
            focus = foreground_guard()
            if not simulator.Text(value.encode("ascii")):
                raise RuntimeError("Windows rejected native numeric input.")
            report["keyboard_events"].append(dict(typed_ascii=value, hwnd=int(focus.GetHandle())))
            yield from wait(lambda: True, "native text delivered")

        def sequence():
            yield from wait(lambda: focused(opener), "initial native opener focus")
            after = mark()
            yield from chord(wx.WXK_SPACE)
            yield from wait(lambda: window is not None and window.dialog.IsModal(), "native player opened")
            check("real product modal owns the parent", not frame.IsEnabled())
            yield from speech(after, "open", ["Незалежні параметри відтворення" if uk else "Independent playback controls"])
            fields = (
                ("speed", "1.25", 1.25, "Множник швидкості відтворення" if uk else "Playback speed multiplier"),
                ("pitch", "3", 3, "Висота тону відтворення" if uk else "Playback pitch"),
                ("volume", "0.5", .5, "Гучність відтворення" if uk else "Playback volume"),
                ("pan", "-0.25", -.25, "Баланс стерео" if uk else "Stereo balance"),
                ("bytes", "8", 8, "Ліміт тимчасового PCM" if uk else "Temporary PCM allowance"),
                ("seconds", "20", 20, "Ліміт часу підготовки" if uk else "Preparation and restore allowance"))
            for key, typed, value, caption in fields:
                control = window.fields[key]
                yield from focus_and_speak(control, key, [caption])
                yield from text(typed)
                yield from chord(wx.WXK_TAB)
                check("native numeric input: " + key, control.GetValue() == value)
            yield from focus_and_speak(window.buttons["prepare"], "prepare",
                ["Підготувати копію для відтворення" if uk else "Prepare playback copy"])
            yield from chord(wx.WXK_SPACE)
            yield from wait(lambda: not window.busy and workspace.selection is not None,
                            "actual FFmpeg preparation settled", 30)
            pcm = workspace.selection.prepared
            info = wav_info(pcm.audio)
            check("real FFmpeg speed and stereo frame result", (info.frames, info.channels) == (6400, 2))
            controls = pcm.controls
            check("all independent controls reached production", (controls.speed, controls.pitch_semitones,
                  controls.volume, controls.pan) == (1.25, 3, .5, -.25))
            report["prepared_pcm"] = dict(frames=info.frames, channels=info.channels,
                controls=[controls.speed, controls.pitch_semitones, controls.volume, controls.pan],
                sha256=sha256(pcm.audio.read_bytes()).hexdigest())
            state["prepared_path"] = pcm.audio
            report["actual_ffmpeg"] = "PASS"
            check("preparation never starts content playback", player.path is None and player.status().state == "stopped")
            yield from focus_and_speak(window.status, "prepared",
                ["Підготовлено" if uk else "Prepared", "Натисніть" if uk else "Choose Play explicitly"])
            yield from focus_and_speak(window.position, "position",
                ["Позиція в оригінальному записі" if uk else "Original recording position"])
            yield from text("0.25")
            yield from focus_and_speak(window.buttons["pause"], "pause",
                ["Призупинити" if uk else "Pause"])
            yield from focus_and_speak(window.buttons["seek"], "seek",
                ["Перейти до позиції в оригіналі" if uk else "Go to original position"])
            yield from chord(wx.WXK_SPACE)
            refusal = ("Почніть відтворення підготовленого запису перед переходом до позиції."
                       if uk else "Start the prepared recording before seeking.")
            check("actual pre-play seek refusal", window.status.GetValue() == refusal and player.path is None)
            yield from focus_and_speak(window.status, "seek refusal", [refusal])
            # Return through ordinary Tab order, without adding a second speech assertion.
            for _ in range(24):
                if focused(window.position):
                    break
                yield from chord(wx.WXK_TAB)
            check("native input reaches original-time field", focused(window.position))
            yield from text("nan")
            yield from focus_and_speak(window.buttons["play"], "play",
                ["Відтворити підготовлену копію" if uk else "Play prepared copy"])
            yield from chord(wx.WXK_SPACE)
            invalid = ("Введіть скінченне десяткове число." if uk else
                       "Original recording position must be a finite number between 0 and 1.0.")
            check("nonfinite position refuses device start", window.status.GetValue() == invalid
                  and player.path is None and player.status().state == "stopped")
            yield from focus_and_speak(window.status, "invalid position", [invalid])
            yield from focus_and_speak(window.buttons["stop"], "stop",
                ["Зупинити відтворення" if uk else "Stop playback"])
            yield from chord(wx.WXK_SPACE)
            stopped = ("Підготовлене відтворення зупинено; перевірена копія залишається доступною."
                       if uk else "Prepared playback stopped; its checked copy remains available.")
            check("Stop preserves its checked PCM", window.status.GetValue() == stopped
                  and workspace.ready() == pcm.audio and player.status().state == "stopped")
            yield from focus_and_speak(window.status, "stopped", [stopped])
            yield from focus_and_speak(window.buttons["close"], "close",
                ["Закрити параметри відтворення" if uk else "Close playback controls"])
            after = mark()
            yield from chord(wx.WXK_SPACE)
            yield from wait(lambda: state.get("modal_returned") and workspace.closed,
                            "native Close settled owned worker and playlist", 30)
            yield from wait(lambda: frame.IsEnabled() and focused(opener), "native focus returned to opener")
            yield from speech(after, "return", [opener_name])
            report["native_focus_return"] = True
            report["restored_queue"] = list(map(str, player.playlist))
            report["restored_state"] = player.status().state
            report["original_sha256_after"] = sha256(original.read_bytes()).hexdigest()
            report["private_pcm_removed"] = not state["prepared_path"].exists()
            report["workspace_closed"] = workspace.closed
            check("original bytes and stopped queue restored", report["original_sha256_before"] ==
                report["original_sha256_after"] and report["original_queue"] == report["restored_queue"]
                and report["restored_state"] == "stopped" and report["private_pcm_removed"])
            state["journey_complete"] = True
            gui.ExitMainLoop()
            yield from ()

        driver, pending = sequence(), [None]

        def step():
            if state.get("failed") or state.get("journey_complete"):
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
                if not state.get("journey_complete"):
                    fail("Native player sequence ended without its acceptance verdict.")
            except BaseException:
                fail(traceback.format_exc())

        timers.append(wx.CallLater(300, step))
        timers.append(wx.CallLater(180000, fail, "Native player journey exceeded 180 seconds."))
        gui.MainLoop()
        driver.close()
        if not state.get("journey_complete"):
            raise AssertionError("Native player route did not finish.")
        report["product_module_sha256"] = support.module_origins("source", required_modules=(
            "bootstrap", "carr_library.ui.playback_controls", "carr_library.audio.player",
            "carr_library.audio.playback_processing"))
    except BaseException:
        report["failures"].append(traceback.format_exc())
    finally:
        for timer in timers:
            try:
                timer.Stop()
            except BaseException:
                report["failures"].append(traceback.format_exc())
        if executor is not None:
            try:
                executor.shutdown(wait=True, cancel_futures=True)
            except BaseException:
                report["failures"].append(traceback.format_exc())
        if workspace is not None and not workspace.closed:
            try:
                workspace.close(restore=False)
            except BaseException:
                report["failures"].append(traceback.format_exc())
        if player is not None:
            try:
                player.close()
            except BaseException:
                report["failures"].append(traceback.format_exc())
        if frame is not None:
            try:
                frame.Destroy()
                gui.Yield()
            except BaseException:
                report["failures"].append(traceback.format_exc())
        if capture is not None:
            try:
                if state.get("capture_started"):
                    support.record_capture_boundary(report, "end")
                    capture.__exit__(None, None, None)
                report["loopback_render_audio"] = capture.evidence()
                assert capture.error is None and capture.packet_count >= 10 and capture.nonzero_packets >= 10
            except BaseException:
                report["failures"].append(traceback.format_exc())
        if process is not None:
            try:
                report["nvda_shutdown"] = {}
                support.shutdown_owned_nvda(process, native, report["nvda_shutdown"])
            except BaseException:
                report["failures"].append(traceback.format_exc())
            finally:
                try:
                    from carr_library.audio.capture_process import stop_owned_process
                    stop_owned_process(process)
                except BaseException:
                    report["failures"].append(traceback.format_exc())
        if events_path is not None:
            try:
                rows = support.read_events(events_path, complete=True)
                assert rows[-1]["kind"] == "observer_stopped"
                support.validate_voice(rows[-1], args.ui_language)
                report["transcript_sha256"] = sha256(events_path.read_bytes()).hexdigest()
                report["transcript_records"] = len(rows)
                verify_assertions(report, rows)
            except BaseException:
                report["failures"].append(traceback.format_exc())
        try:
            resources.close()
        except BaseException:
            report["failures"].append(traceback.format_exc())
        report["status"] = "PASS" if state.get("journey_complete") and not report["failures"] else "FAIL"
        (output / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({key: report[key] for key in ("status", "failures", "actual_ffmpeg")}, ensure_ascii=False), flush=True)
    return 0 if report["status"] == "PASS" else 1


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ui-language", choices=("en", "uk"), required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--nvda-root", type=Path)
    parser.add_argument("--owned-source-receipt", type=Path)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    if args.verify_only:
        verify_report(args.output, args.source_commit, args.ui_language)
        return 0
    if args.nvda_root is None or args.owned_source_receipt is None:
        parser.error("The actual owned runtime receipt and portable NVDA root are required.")
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
