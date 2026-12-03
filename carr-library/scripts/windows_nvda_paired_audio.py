"""Short owned NVDA/VBCABLE paired-capture diagnostic.

This observes one prepared render speaker and the independently observed active
capture endpoint of its exact native adapter. It changes no default, volume,
latency, driver option or existing NVDA acceptance oracle. A completed diagnostic
can retain a FAIL/all-zero stream; it is never product or physical-hearing PASS.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import importlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
import traceback
from uuid import uuid4

CHECKOUT = Path(__file__).resolve().parents[1]
MAX_CAPTURE_SECONDS = 20.0
MAX_CAPTURE_BYTES = 16 * 1024 * 1024
MAX_REPORT_BYTES = 8 * 1024 * 1024
CLEANUP_DEADLINE_SECONDS = 12.0
SCENARIO_SECONDS = 90.0
SOURCE_NAME = "Paired audio diagnostic source"
SCRIPT_NAMES = ("windows_nvda_reader_smoke", "nvda_render_capture",
                "windows_render_endpoints", "windows_wasapi_capture")
HELPER_FILES = (*[name + ".py" for name in SCRIPT_NAMES],
                "windows_nvda_paired_audio.py", "nvda_acceptance_observer.py",
                "nvda_vbcable_receipt.py", "windows_prerequisite_command.py")


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def load_source(name):
    require(name in SCRIPT_NAMES, "The diagnostic helper is not admitted.")
    path = CHECKOUT / "scripts" / (name + ".py")
    unique = "_resonance_paired_" + name
    spec = importlib.util.spec_from_file_location(unique, path)
    require(spec is not None and spec.loader is not None, "The exact source helper is absent.")
    module = importlib.util.module_from_spec(spec)
    previous = sys.modules.get(unique)
    sys.modules[unique] = module
    try:
        spec.loader.exec_module(module)
        require(Path(module.__file__).resolve(strict=True) == path.resolve(strict=True),
                "The diagnostic helper has another source origin.")
        return module
    except BaseException:
        if previous is None:
            sys.modules.pop(unique, None)
        else:
            sys.modules[unique] = previous
        raise


def file_record(path, maximum):
    path = Path(path)
    require(not path.is_symlink() and path.is_file(), "An owned diagnostic file is absent or indirect.")
    before = path.stat()
    require(0 < before.st_size <= maximum, "An owned diagnostic file exceeds its byte bound.")
    digest, count = sha256(), 0
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        require((opened.st_dev, opened.st_ino, opened.st_size) ==
                (before.st_dev, before.st_ino, before.st_size), "The owned diagnostic file changed at open.")
        while block := stream.read(65536):
            count += len(block)
            require(count <= maximum, "The owned diagnostic file grew beyond its bound.")
            digest.update(block)
        after = os.fstat(stream.fileno())
    final = path.stat()
    identity = lambda row: (row.st_dev, row.st_ino, row.st_size, row.st_mtime_ns)
    require(identity(before) == identity(opened) == identity(after) == identity(final)
            and count == before.st_size, "The owned diagnostic file changed while hashing.")
    return dict(bytes=count, sha256=digest.hexdigest())


def preserve_profile_snapshot(source, destination):
    """Retain only this run's fresh private INI before its existing equality check."""
    before = file_record(source, 65536)
    with Path(source).open("rb") as stream:
        raw = stream.read(65537)
    require(len(raw) == before["bytes"] and sha256(raw).hexdigest() == before["sha256"]
            and file_record(source, 65536) == before,
            "The private diagnostic profile changed during snapshot admission.")
    with Path(destination).open("xb") as stream:
        require(stream.write(raw) == len(raw), "The private profile snapshot was partly written.")
    require(file_record(destination, 65536) == before,
            "The private profile snapshot differs from its admitted bytes.")
    return dict(file=Path(destination).name, **before)


def helper_hashes():
    return {name: file_record(CHECKOUT / "scripts" / name, 512 * 1024)
            for name in HELPER_FILES}


def record_problem(errors, label, error):
    if len(errors) >= 32:
        return
    errors.append(error)
    if len(errors) > 1 and error is not errors[0]:
        try:
            errors[0].add_note(label + ": " + type(error).__name__ + ": " + str(error))
        except BaseException:
            pass


def stream_observation(core, *, endpoint_id, data_flow, path):
    """Keep signal refusal distinct from a complete, positively closed observation."""
    require(type(core) is dict and core.get("endpoint_id") == endpoint_id
            and core.get("data_flow") == ("eRender" if data_flow == 0 else "eCapture")
            and core.get("stream_flags") == (0x20000 if data_flow == 0 else 0),
            "The returned capture belongs to another explicit native stream.")
    require(core.get("observation_completed") is True
            and core.get("native_cleanup_complete") is True
            and core.get("wav_finalized_and_closed") is True
            and core.get("cleanup") == "OWNED_RESOURCES_CLOSED"
            and not core.get("error_notes"),
            "The real stream or its native/file cleanup did not complete.")
    signal = core.get("signal_requirement_met")
    require(type(signal) is bool and core.get("status") == ("CAPTURED" if signal else "FAIL"),
            "The strict original signal verdict is missing or inconsistent.")
    if not signal:
        require(core.get("error") == "CaptureError: The endpoint produced no non-silent sample evidence.",
                "A different capture failure cannot be relabeled as a zero-signal observation.")
    row = file_record(path, MAX_CAPTURE_BYTES + 256)
    require(row == dict(bytes=core.get("wav_bytes"), sha256=core.get("wav_sha256")),
            "The retained original WAV differs from the capture's closed-file hash.")
    require(type(core.get("frames")) is int and core["frames"] >= 0
            and type(core.get("nonzero_samples")) is int and core["nonzero_samples"] >= 0,
            "The real packet/sample counters are missing.")
    classification = ("NON_SILENT_SAMPLES" if signal else
                      "NO_PACKETS" if core["frames"] == 0 else
                      "ZERO_SAMPLES" if core["nonzero_samples"] == 0 else "BELOW_EXISTING_SIGNAL_THRESHOLD")
    return dict(observation="COMPLETE", signal_observation=classification,
                strict_capture_status=core["status"], wav=row,
                audio_acceptance="NOT_QUALIFIED_BY_DIAGNOSTIC", capture=core)


class PairedStreams:
    """Two real native apartments; stop both before waiting for either owner."""
    def __init__(self, capture, pair, directory, nvda_pid):
        self.capture, self.directory, self.nvda_pid = capture, Path(directory), nvda_pid
        self.stop = threading.Event()
        self.rows = {}
        for name, key, flow in (("render_loopback", "render_endpoint", 0),
                                ("paired_capture", "capture_endpoint", 1)):
            endpoint = pair[key]["endpoint_id"]
            self.rows[name] = dict(endpoint_id=endpoint, data_flow=flow,
                path=self.directory / (name + ".wav"), ready=threading.Event(),
                done=threading.Event(), thread=None, core=None, error=None,
                acquisition="NOT_REQUESTED", startup_error=None,
                ready_at=None, finished_at=None)
        self.started = False
        self.cleanup_wait = dict(deadline_seconds=CLEANUP_DEADLINE_SECONDS,
                                 deadline_exceeded=False, all_workers_settled=False)

    def _run(self, row):
        capture = self.capture
        try:
            backend = capture._NativeWasapi(row["endpoint_id"], data_flow=row["data_flow"])
            def ready(record):
                require(record.get("capture_started") is True
                        and record.get("endpoint_id") == row["endpoint_id"],
                        "The actual native capture did not identify its startup.")
                row["ready_at"] = time.monotonic()
                row["ready"].set()
            row["core"] = capture._capture_session(
                backend, row["endpoint_id"], row["path"], MAX_CAPTURE_SECONDS,
                MAX_CAPTURE_BYTES, stop=self.stop, ready=ready, data_flow=row["data_flow"],
                observed_process_id=self.nvda_pid if row["data_flow"] == 0 else None)
        except BaseException as error:
            row["error"] = error
            row["core"] = getattr(error, "evidence", None)
        finally:
            try:
                row["finished_at"] = time.monotonic()
            except BaseException as error:
                if row["error"] is None:
                    row["error"] = error
                else:
                    try:
                        row["error"].add_note("Final capture clock also failed: " + str(error))
                    except BaseException:
                        pass
            finally:
                # This target-finally witness is independent of Thread's sentinel.
                row["done"].set()

    def start(self):
        require(not self.started, "The paired native streams cannot be reused.")
        self.started = True
        for name, row in self.rows.items():
            row["thread"] = threading.Thread(target=self._run, args=(row,),
                name="paired-audio-" + name, daemon=False)
            row["acquisition"] = "START_UNCONFIRMED"
            try:
                row["thread"].start()
            except BaseException as primary:
                row["startup_error"] = primary
                try:
                    support = load_source("windows_render_endpoints")
                    if support._confirmed_thread_creation_failure(row["thread"], primary):
                        row["acquisition"] = "NOT_ACQUIRED"
                except BaseException as secondary:
                    try:
                        primary.add_note("Native thread acquisition check also failed: " + str(secondary))
                    except BaseException:
                        pass
                raise
            row["acquisition"] = "STARTED"
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            ended = [row for row in self.rows.values() if row["done"].is_set()]
            if ended:
                if ended[0]["error"] is not None:
                    raise ended[0]["error"]
                raise RuntimeError("A paired native stream ended before both real captures became ready.")
            if all(row["ready"].is_set() for row in self.rows.values()):
                return
            time.sleep(.01)
        raise TimeoutError("Both owned native streams did not start within ten seconds.")

    def observe_render_after_capture_denial(self, original):
        """Keep the original paired failure while observing the already owned render.

        This opt-in diagnostic neither retries capture nor changes any permission.
        The denied capture must have closed its native scope before proceeding.
        """
        denied, render = self.rows["paired_capture"], self.rows["render_loopback"]
        core = denied["core"]
        expected = "IAudioClient.Initialize(shared eCapture) failed: HRESULT 0x80070005"
        require(self.started and denied["acquisition"] == "STARTED"
                and denied["startup_error"] is None and denied["done"].is_set()
                and not denied["ready"].is_set() and denied["ready_at"] is None
                and denied["error"] is original and isinstance(original, self.capture.CaptureError)
                and getattr(original, "evidence", None) is core
                and not getattr(original, "__notes__", ())
                and str(original) == "WASAPI capture did not qualify: " + expected
                and type(core) is dict and core.get("status") == "FAIL"
                and core.get("endpoint_id") == denied["endpoint_id"]
                and core.get("data_flow") == "eCapture" and core.get("stream_flags") == 0
                and core.get("error") == "CaptureError: " + expected
                and core.get("error_notes") == []
                and core.get("native_cleanup_complete") is True
                and core.get("wav_finalized_and_closed") is False
                and core.get("frames") == 0 and core.get("nonzero_samples") == 0
                and not core.get("observation_completed"),
                "Render follow-up requires the exact already closed capture access denial.")
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            require(not self.stop.is_set() and render["acquisition"] == "STARTED"
                    and render["startup_error"] is None and not render["done"].is_set()
                    and render["error"] is None,
                    "The original owned render stream is no longer available.")
            if render["ready"].is_set():
                return dict(status="RENDER_READY_FOR_OBSERVATION",
                    paired_capture="FAIL_ACCESS_DENIED", capture_retries=0,
                    native_capture_closed=True, original_error=str(original),
                    render_endpoint_id=render["endpoint_id"], render_ready_at=render["ready_at"],
                    privacy_changes="NONE", audio_acceptance="NOT_QUALIFIED_BY_DIAGNOSTIC")
            time.sleep(.01)
        raise TimeoutError("The already owned render stream did not become ready within ten seconds.")

    def finish(self, report):
        """Retain every enclosing owner until both native workers actually stop.

        Twelve seconds is a diagnostic deadline, never permission to abandon
        a COM/WAV owner. Late settlement keeps the original deadline failure.
        Every join/state/clock probe is inside the interruption retry boundary.
        The CI process/job bound is the outer operational limit, not a settlement.
        """
        errors, deadline, pending = [], None, []
        for name, row in self.rows.items():
            if row["thread"] is None:
                continue
            if row["startup_error"] is not None:
                record_problem(errors, name + " native thread startup", row["startup_error"])
            if row["acquisition"] == "NOT_ACQUIRED":
                report[name] = dict(endpoint_id=row["endpoint_id"], data_flow=row["data_flow"],
                    acquisition="NOT_ACQUIRED", observation="NOT_STARTED",
                    original_error=type(row["startup_error"]).__name__ + ": " + str(row["startup_error"]))
            else:
                pending.append(name)
        while True:
            try:
                self.stop.set()  # signal both before observing/waiting for either
                if not pending:
                    break
                try:
                    now = time.monotonic()
                    if deadline is None:
                        deadline = now + CLEANUP_DEADLINE_SECONDS
                    if now >= deadline and not self.cleanup_wait["deadline_exceeded"]:
                        self.cleanup_wait["deadline_exceeded"] = True
                        record_problem(errors, "owned capture deadline", TimeoutError(
                            "Paired native cleanup exceeded twelve seconds; owners remain retained until settlement."))
                except BaseException as error:
                    record_problem(errors, "owned cleanup clock", error)
                for name in tuple(pending):
                    row, thread = self.rows[name], self.rows[name]["thread"]
                    try:
                        # CPython 3.11 interrupted join can mark its sentinel
                        # stopped prematurely. Only the target can set done,
                        # after native capture/WAV cleanup has actually returned.
                        if not row["done"].is_set():
                            row["done"].wait(.05)
                        if not row["done"].is_set():
                            continue
                        thread.join(.05)
                        if thread.is_alive():
                            continue
                    except BaseException as error:
                        record_problem(errors, name + " retained native wait", error)
                        continue
                    # Only this actual settled observation permits row admission.
                    pending.remove(name)
                    result = dict(endpoint_id=row["endpoint_id"], data_flow=row["data_flow"],
                                  ready_at=row["ready_at"], finished_at=row["finished_at"],
                                  native_worker_settled=True, target_finally_observed=True,
                                  acquisition=row["acquisition"], capture=row["core"])
                    report[name] = result
                    if row["startup_error"] is not None:
                        result["startup_error"] = type(row["startup_error"]).__name__ + ": " + str(row["startup_error"])
                    if row["error"] is not None:
                        result["original_error"] = type(row["error"]).__name__ + ": " + str(row["error"])
                    try:
                        result.update(stream_observation(row["core"], endpoint_id=row["endpoint_id"],
                            data_flow=row["data_flow"], path=row["path"]))
                        original = row["error"]
                        if original is not None and not (
                                isinstance(original, self.capture.CaptureError)
                                and original.evidence is row["core"]
                                and not getattr(original, "__notes__", ())
                                and row["core"]["signal_requirement_met"] is False):
                            raise original
                    except BaseException as error:
                        original = row["error"]
                        if original is not None and original is not error:
                            try:
                                original.add_note("Stream completion evidence also refused: " + str(error))
                            except BaseException:
                                pass
                        record_problem(errors, name, original if original is not None else error)
            except BaseException as error:
                # A second interruption in a probe/wait cannot escape ownership.
                record_problem(errors, "retained paired cleanup", error)
        self.cleanup_wait["all_workers_settled"] = True
        if errors:
            raise errors[0]


def queued_nonce(reader, rows, *, after, pid, hwnd, marker, source):
    found = reader.spoken(rows, after, pid, text=marker, name=SOURCE_NAME)
    if found is None:
        return None
    require(found["focus"].get("hwnd") == hwnd
            and found["focus"].get("role") == "EDITABLETEXT"
            and reader.native_text_matches(found["focus"].get("text_info"), source),
            "The actual queued nonce/native source belongs to another owned control.")
    return found


def exercise_nonce(reader, native, nvda, events, report, deadline):
    """One owned nonmodal window; only real NVDA keyboard and queued speech."""
    import wx
    require(wx.Platform == "__WXMSW__", "The diagnostic requires actual Windows wx controls.")
    gui = wx.App(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    frame = None
    primary = None
    try:
        nonce = uuid4().hex
        marker = reader.spoken_source_marker(nonce)
        source = "Paired audio diagnostic " + marker + "."
        report.update(nonce=nonce, source_text=source,
                      source_sha256=sha256(source.encode("utf-8")).hexdigest(),
                      spoken_marker=marker, source_name=SOURCE_NAME)
        frame = wx.Frame(None, title="Owned paired audio diagnostic", size=(900, 300))
        panel = wx.Panel(frame)
        layout = wx.BoxSizer(wx.VERTICAL)
        label = wx.StaticText(panel, label=SOURCE_NAME)
        text = wx.TextCtrl(panel, value=source, style=wx.TE_MULTILINE | wx.TE_READONLY)
        text.SetName(SOURCE_NAME)
        layout.Add(label, 0, wx.ALL, 8)
        layout.Add(text, 1, wx.EXPAND | wx.ALL, 8)
        panel.SetSizer(layout)
        frame.Show()
        frame.Raise()
        text.SetInsertionPoint(0)
        text.SetFocus()
        simulator = wx.UIActionSimulator()

        def healthy():
            require(nvda.poll() is None, "The owned NVDA stopped during the short diagnostic.")
            require(time.monotonic() < deadline, "The short diagnostic exceeded its deadline.")
        def pump(predicate, seconds):
            end = min(deadline, time.monotonic() + seconds)
            while time.monotonic() < end:
                gui.Yield()
                healthy()
                if predicate():
                    return True
                wx.MilliSleep(20)
            return False
        def foreground():
            return (wx.Window.FindFocus() is text and native.GetForegroundWindow() == frame.GetHandle()
                    and reader.window_pid(native, frame.GetHandle()) == os.getpid())
        def verify_foreground():
            require(foreground(), "The owned diagnostic text must hold actual foreground focus.")
        require(pump(foreground, 5), "The diagnostic window did not acquire its own native focus.")
        require(text.GetInsertionPoint() == 0 and text.GetValue() == source,
                "The fresh source/caret changed before the actual say-all gesture.")
        rows = reader.read_events(events)
        after = rows[-1]["sequence"] if rows else 0
        report["gesture_started_at"] = time.monotonic()
        reader.press_nvda_key(simulator, wx.WXK_DOWN, insert_key=wx.WXK_INSERT,
                              verify_foreground=verify_foreground)
        report["keyboard_event"] = dict(command="say_all", modifier="extended_insert", key="down")
        found = None
        def heard_queued():
            nonlocal found
            found = queued_nonce(reader, reader.read_events(events), after=after,
                pid=os.getpid(), hwnd=text.GetHandle(), marker=marker, source=source)
            return found is not None
        require(pump(heard_queued, 8), "Real owned NVDA did not queue the complete fresh nonce.")
        report["queued_speech"] = found
        report["queued_speech_observed_at"] = time.monotonic()
        # Queue observation precedes physical rendering; retain a bounded tail.
        tail = time.monotonic() + 3
        require(pump(lambda: time.monotonic() >= tail, 4), "The bounded render tail did not complete.")
        require(text.GetValue() == source, "The diagnostic source changed while being read.")
    except BaseException as error:
        primary = error
        raise
    finally:
        errors = []
        for label, action in (("window", lambda: frame.Destroy() if frame is not None else None),
                              ("pending window events", gui.ProcessPendingEvents)):
            try:
                action()
            except BaseException as error:
                record_problem(errors, label, error)
        del activation
        try:
            gui.Destroy()
        except BaseException as error:
            record_problem(errors, "owned wx application", error)
        if errors:
            if primary is not None:
                for error in errors:
                    primary.add_note("Owned diagnostic GUI cleanup also failed: " + str(error))
            else:
                raise errors[0]


def validate_overlap(report):
    require(set(report.get("streams", {})) == {"render_loopback", "paired_capture"},
            "Both actual streams must retain independent results.")
    start, queued = report.get("gesture_started_at"), report.get("queued_speech_observed_at")
    require(type(start) in (int, float) and type(queued) in (int, float)
            and 0 <= start <= queued, "The actual speech interval is absent or reversed.")
    for row in report["streams"].values():
        require(row.get("observation") == "COMPLETE" and row.get("native_worker_settled") is True
                and row.get("target_finally_observed") is True
                and type(row.get("ready_at")) in (int, float)
                and type(row.get("finished_at")) in (int, float)
                and row["ready_at"] <= start <= queued < row["finished_at"],
                "The actual nonce was not observed while both captures were active.")


def validate_render_overlap(report):
    """Observe one explicit render interval without accepting the paired diagnostic."""
    row = report.get("streams", {}).get("render_loopback", {})
    start, queued = report.get("gesture_started_at"), report.get("queued_speech_observed_at")
    require(type(start) in (int, float) and type(queued) in (int, float)
            and 0 <= start <= queued and row.get("observation") == "COMPLETE"
            and row.get("native_worker_settled") is True
            and row.get("target_finally_observed") is True
            and type(row.get("ready_at")) in (int, float)
            and type(row.get("finished_at")) in (int, float)
            and row["ready_at"] <= start <= queued < row["finished_at"],
            "The real queued nonce did not overlap the completed owned render observation.")
    return dict(status="OBSERVED_RENDER_INTERVAL", signal_observation=row["signal_observation"],
                strict_capture_status=row["strict_capture_status"],
                paired_audio_acceptance="FAIL", audio_acceptance="NOT_QUALIFIED_BY_DIAGNOSTIC")


def run(args, report):
    reader = load_source("windows_nvda_reader_smoke")
    receipt, runner_temp, executable = reader.admit_owned_runtime(args.nvda_receipt, args.source_commit)
    require(receipt["audio_endpoint"].get("preparation") == "ordinary_signed_vbcable_pack46_x64_driver",
            "This paired diagnostic is restricted to the current-run ordinary signed VBCABLE receipt.")
    adapter = load_source("nvda_render_capture")
    endpoint = adapter.receipt_endpoint(receipt)
    policy = adapter.receipt_selection_policy(receipt)
    require(endpoint is not None and policy == adapter.OWNED_SPEAKERS_POLICY,
            "The prepared speaker policy is required before native paired discovery.")
    report["runtime_receipt"] = receipt
    report.update(reader.application_identity("source", require_uninstalled=True))
    sys.path[:0] = [str(CHECKOUT / "src"), str(CHECKOUT)]
    importlib.import_module("bootstrap")
    importlib.import_module("carr_library")
    report["module_origins_before"] = reader.module_origins("source",
        required_modules=("bootstrap", "carr_library"))
    report["helper_origins_before"] = helper_hashes()
    endpoints, capture = load_source("windows_render_endpoints"), load_source("windows_wasapi_capture")
    native = reader.native_functions()
    reader.require_no_nvda(native)
    pair = endpoints.observe_capture_pair(endpoint, selection_policy=policy)
    report["pair_before"] = pair
    deadline = time.monotonic() + SCENARIO_SECONDS
    with TemporaryDirectory(prefix="nvda-paired-audio-", dir=runner_temp) as temporary:
        private = Path(temporary)
        events = private / "nvda-events.ndjson"
        errors, nvda, streams = [], None, None
        with reader.isolated_product_locations(private):
            profile, observer, environment = reader.isolated_profile(
                private, events, output_device=endpoint["endpoint_id"])
            report["profile_before"] = preserve_profile_snapshot(
                profile / "nvda.ini", args.report.parent / "profile-before.ini")
            report["profile_sha256"] = report["profile_before"]["sha256"]
            try:
                reader.require_no_nvda(native)
                nvda = subprocess.Popen([str(executable), "--minimal", "--no-sr-flag",
                    "--config-path", str(profile), "--log-file", str(args.report.parent / "nvda.log"),
                    "--log-level", "20", "--lang", "en"], env=environment,
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                report["owned_nvda_pid"] = nvda.pid
                ready = None
                startup = min(deadline, time.monotonic() + 30)
                while time.monotonic() < startup and nvda.poll() is None:
                    ready = next((row for row in reader.read_events(events) if row.get("kind") == "ready"), None)
                    if ready is not None:
                        break
                    time.sleep(.05)
                require(ready is not None, "The actual owned official NVDA did not become ready.")
                reader.validate_ready(ready, pid=nvda.pid, target_pid=os.getpid(), profile=profile,
                    observer=observer, output_device=endpoint["endpoint_id"])
                report["nvda_startup"] = ready
                streams = PairedStreams(capture, pair, args.report.parent, nvda.pid)
                try:
                    streams.start()
                except BaseException as error:
                    if not getattr(args, "observe_render_after_capture_denial", False):
                        raise
                    record_problem(errors, "original paired startup", error)
                    report["render_followup"] = streams.observe_render_after_capture_denial(error)
                exercise_nonce(reader, native, nvda, events, report, deadline)
            except BaseException as error:
                record_problem(errors, "owned scenario", error)
            finally:
                if streams is not None:
                    try:
                        report["streams"] = {}
                        streams.finish(report["streams"])
                    except BaseException as error:
                        record_problem(errors, "paired capture completion", error)
                    finally:
                        report["capture_cleanup_wait"] = dict(streams.cleanup_wait)
                try:
                    report["pair_after"] = endpoints.observe_capture_pair(endpoint, selection_policy=policy)
                    require(report["pair_after"] == pair,
                            "The complete owned paired topology/properties changed during the observation.")
                except BaseException as error:
                    report["pair_after_error"] = str(error)
                    if hasattr(error, "paired_endpoint_observation"):
                        report["pair_after_refusal"] = error.paired_endpoint_observation
                    record_problem(errors, "final paired topology", error)
                if nvda is not None:
                    try:
                        report["nvda_shutdown"] = {}
                        reader.shutdown_owned_nvda(nvda, native, report["nvda_shutdown"])
                    except BaseException as error:
                        record_problem(errors, "owned NVDA shutdown", error)
                try:
                    if events.exists():
                        shutil.copyfile(events, args.report.parent / "nvda-events.ndjson")
                    rows = reader.read_events(events, complete=True)
                    require(rows and rows[-1].get("kind") == "stopped"
                            and rows[-1].get("configured_output_device") == endpoint["endpoint_id"],
                            "The actual passive observer did not close with the unchanged selected route.")
                    report["transcript"] = file_record(events, reader.MAX_TRANSCRIPT_BYTES)
                    report["transcript_records"] = len(rows)
                    report["profile_after"] = preserve_profile_snapshot(
                        profile / "nvda.ini", args.report.parent / "profile-after.ini")
                    require(report["profile_after"]["sha256"] == report["profile_sha256"],
                            "The private NVDA profile changed during the observation.")
                except BaseException as error:
                    record_problem(errors, "original transcript/profile", error)
        if report.get("render_followup"):
            try:
                report["render_followup"]["interval"] = validate_render_overlap(report)
            except BaseException as error:
                report["render_followup"]["interval_error"] = str(error)
                record_problem(errors, "render follow-up interval", error)
        if errors:
            raise errors[0]
    validate_overlap(report)
    report["module_origins_after"] = reader.module_origins("source",
        required_modules=("bootstrap", "carr_library"))
    report["helper_origins_after"] = helper_hashes()
    require(report["module_origins_before"] == report["module_origins_after"]
            and report["helper_origins_before"] == report["helper_origins_after"],
            "Executed source bytes changed during the native diagnostic.")
    report["status"] = "DIAGNOSTIC_COMPLETED"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nvda-receipt", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--observe-render-after-capture-denial", action="store_true",
                        help="Keep paired FAIL and observe the existing render after exact closed capture denial.")
    args = parser.parse_args(argv)
    require(sys.platform == "win32" and sys.flags.isolated and sys.dont_write_bytecode
            and sys.flags.utf8_mode == 1, "Use actual Windows Python -I -B -X utf8.")
    args.report = args.report.resolve()
    require(args.report.name == "report.json"
            and args.report.parent == CHECKOUT / "nvda-paired-results" / "paired",
            "Use the new fixed owned paired diagnostic report directory.")
    args.report.parent.mkdir(parents=True, exist_ok=False)
    report = dict(status="FAIL", source_commit=args.source_commit,
                  diagnostic="SIMULTANEOUS_OWNED_RENDER_AND_CAPTURE",
                  product_nvda_acceptance="NOT_RUN", audio_acceptance="NOT_QUALIFIED_BY_DIAGNOSTIC",
                  physical_hearing="NOT_RUN", stream_to_utterance_identity="NOT_ESTABLISHED",
                  default_route_changes="NONE", application_build="NOT_RUN",
                   render_followup_requested=args.observe_render_after_capture_denial)
    try:
        run(args, report)
    except BaseException as error:
        report["error"] = traceback.format_exc()
        if hasattr(error, "paired_endpoint_observation"):
            report["pair_refusal"] = error.paired_endpoint_observation
    raw = json.dumps(report, ensure_ascii=True, indent=2) + "\n"
    require(len(raw.encode("ascii")) <= MAX_REPORT_BYTES, "The original paired report exceeds its bound.")
    with args.report.open("x", encoding="utf-8") as stream:
        stream.write(raw)
    # Original complete packet/property evidence remains in the artifact.
    summary = {key: report.get(key) for key in (
        "status", "source_commit", "diagnostic", "product_nvda_acceptance",
        "audio_acceptance", "owned_nvda_pid", "queued_speech", "nvda_shutdown", "error",
        "render_followup_requested", "render_followup", "profile_before", "profile_after")}
    summary["streams"] = {name: {key: row.get(key) for key in (
        "observation", "signal_observation", "strict_capture_status", "endpoint_id", "wav")}
        for name, row in report.get("streams", {}).items()}
    summary["report"] = file_record(args.report, MAX_REPORT_BYTES)
    print(json.dumps(summary, ensure_ascii=True), flush=True)
    return 0 if report["status"] == "DIAGNOSTIC_COMPLETED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
