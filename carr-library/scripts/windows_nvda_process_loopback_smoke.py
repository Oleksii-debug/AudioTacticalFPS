"""Separate native NVDA script -> synth -> owned-process PCM observation.

The caller consumes the existing current-run official portable-NVDA admission.
It prepares no driver/device, changes no default route or privacy setting, and
never uses another NVDA instance. It is not product-reader or listening acceptance.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager, ExitStack
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time
import traceback
from uuid import uuid4

CHECKOUT = Path(__file__).resolve().parents[1]
SCRIPT_NAMES = ("windows_process_loopback", "windows_nvda_reader_smoke",
                "nvda_process_loopback_evidence", "nvda_process_loopback_observer")
SOURCE_FILES = (
    *(name + ".py" for name in SCRIPT_NAMES),
    "windows_nvda_process_loopback_smoke.py", "windows_wasapi_capture.py",
    "windows_render_endpoints.py", "nvda_render_capture.py", "nvda_vbcable_receipt.py",
    "windows_prerequisite_command.py", "nvda_owned_process.py",
)
MAX_REPORT = 8 * 1024 * 1024
CAPTURE_SECONDS = 20.0
BOOTSTRAP = (
    "from . import evidence, observer\n"
    "GlobalPlugin = observer.plugin_class(evidence)\n"
)
PROFILE = """[general]
language = en
showWelcomeDialogAtStartup = False
saveConfigurationOnExit = False
askToExit = False
[update]
askedAllowUsageStats = True
autoCheck = False
startupNotification = False
allowUsageStats = False
[speech]
synth = espeak
[[espeak]]
rate = 50
[keyboard]
keyboardLayout = desktop
NVDAModifierKeys = 4
[development]
enableScratchpadDir = True
[virtualBuffers]
autoSayAllOnPageLoad = False
"""
CONFIG_FIELDS = ("version", "config_path", "configured_output_device", "synthesizer",
                 "synth_rate", "keyboard_layout", "nvda_modifier_keys",
                 "save_configuration_on_exit", "observer_path")


def require(value, message):
    if not value:
        raise ValueError(message)


def keep(first, later, label):
    if first is None:
        return later
    if later is not first:
        try:
            first.add_note(label + ": " + type(later).__name__ + ": " + str(later))
        except BaseException:
            pass
    return first


def load_source(name):
    require(name in SCRIPT_NAMES, "The process observation helper is not selected.")
    path = CHECKOUT / "scripts" / (name + ".py")
    unique = "_resonance_process_" + name
    spec = importlib.util.spec_from_file_location(unique, path)
    require(spec is not None and spec.loader is not None, "The exact selected source helper is absent.")
    module = importlib.util.module_from_spec(spec)
    old = sys.modules.get(unique)
    sys.modules[unique] = module
    try:
        spec.loader.exec_module(module)
        require(Path(module.__file__).resolve(strict=True) == path.resolve(strict=True),
                "A selected source helper was substituted.")
        return module
    except BaseException:
        if old is None:
            sys.modules.pop(unique, None)
        else:
            sys.modules[unique] = old
        raise


def file_identity(value):
    return (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns)


@contextmanager
def held_file(path, maximum, expected=None):
    """Hold the original reader across its complete consumer/owner scope."""
    path = Path(path)
    require(not path.is_symlink(), "An observed input is an indirect file.")
    before = path.stat()
    require(stat.S_ISREG(before.st_mode) and 0 < before.st_size <= maximum,
            "An observed input is absent, empty or oversized.")
    stream, first = path.open("rb"), None
    def observe():
        require(not path.is_symlink() and file_identity(path.stat()) == file_identity(before)
                == file_identity(os.fstat(stream.fileno())), "A held input identity changed.")
        stream.seek(0)
        count, digest = 0, sha256()
        while block := stream.read(65536):
            count += len(block)
            require(count <= maximum, "A held input exceeded its byte bound.")
            digest.update(block)
        require(count == before.st_size and file_identity(path.stat()) == file_identity(before)
                == file_identity(os.fstat(stream.fileno())), "A held input changed while hashing.")
        return dict(bytes=count, sha256=digest.hexdigest())
    try:
        record = observe()
        require(expected is None or record == expected, "The held input differs from its admitted bytes.")
        yield record
    except BaseException as error:
        first = error
        raise
    finally:
        try:
            if "record" in locals():
                require(observe() == record, "The original held input changed during its owned consumer.")
        except BaseException as error:
            if first is None:
                first = error
            else:
                keep(first, error, "Final held input observation also failed")
        try:
            stream.close()
        except BaseException as error:
            first = keep(first, error, "Held input reader close also failed")
        if first is not None and sys.exc_info()[0] is None:
            raise first.with_traceback(first.__traceback__)


def read_bytes(path, maximum):
    with held_file(path, maximum) as record:
        with Path(path).open("rb") as source:
            raw = source.read(maximum + 1)
        require(len(raw) == record["bytes"] and sha256(raw).hexdigest() == record["sha256"],
                "The retained original bytes changed on read.")
    return raw


def write_new(path, raw):
    require(type(raw) is bytes, "Only explicit original byte strings may be retained.")
    stream, first = Path(path).open("xb"), None
    try:
        require(stream.write(raw) == len(raw), "The original evidence write was incomplete.")
    except BaseException as error:
        first = error
        raise
    finally:
        try:
            stream.close()
        except BaseException as error:
            if first is None:
                raise
            keep(first, error, "Original evidence close also failed")
    return dict(bytes=len(raw), sha256=sha256(raw).hexdigest())


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "An original event contains a duplicate JSON key.")
        result[key] = value
    return result


def read_events(path, *, complete=False):
    if not Path(path).exists():
        return []
    with Path(path).open("rb") as source:
        raw = source.read(MAX_REPORT + 1)
    require(len(raw) <= MAX_REPORT, "The original native transcript exceeds its byte bound.")
    if complete:
        require(raw.endswith(b"\n"), "The closed original native transcript is incomplete.")
    lines = raw.splitlines(keepends=True)
    if lines and not lines[-1].endswith(b"\n"):
        lines.pop()
    require(len(lines) <= 10000, "The original native transcript exceeds its event bound.")
    rows = []
    for line in lines:
        require(len(line) <= 512 * 1024, "An original native event exceeds its bound.")
        row = json.loads(line.decode("ascii"), object_pairs_hook=unique_object,
                         parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
        require(type(row) is dict and row.get("sequence") == len(rows) + 1,
                "The original native transcript sequence differs.")
        rows.append(row)
    return rows


def prepare_profile(private, executable, output_device, reader):
    profile = private / "nvda-profile"
    package = profile / "scratchpad" / "globalPlugins" / "processLoopbackEvidence"
    package.mkdir(parents=True, exist_ok=False)
    events = private / "nvda-events.ndjson"
    inputs = {
        "__init__.py": BOOTSTRAP.encode("ascii"),
        "evidence.py": read_bytes(CHECKOUT / "scripts/nvda_process_loopback_evidence.py", 128 * 1024),
        "observer.py": read_bytes(CHECKOUT / "scripts/nvda_process_loopback_observer.py", 128 * 1024),
    }
    plugin = {name: write_new(package / name, raw) for name, raw in inputs.items()}
    ini = (PROFILE + reader.render_capture_support().profile_audio_section(output_device)).encode("utf-8")
    before = write_new(profile / "nvda.ini", ini)
    write_new(private.parent / "profile-before.ini", ini)
    completion_path, session_nonce = private / "observer-complete.json", uuid4().hex
    environment = dict(os.environ, RESONANCE_NVDA_TARGET_PID=str(os.getpid()),
        RESONANCE_NVDA_EVENTS=str(events), RESONANCE_NVDA_RUNTIME=str(executable.parent),
        RESONANCE_NVDA_COMPLETION=str(completion_path), RESONANCE_NVDA_SESSION_NONCE=session_nonce)
    for name in ("APPDATA", "LOCALAPPDATA"):
        path = private / name.lower()
        path.mkdir()
        environment[name] = str(path)
    return dict(profile=profile, package=package, events=events, environment=environment,
                plugin=plugin, before=before, completion_path=completion_path, session_nonce=session_nonce)


def check_configuration(row, *, profile, observer, output_device):
    require(row.get("version") == "2026.3.2" and row.get("synthesizer") == "espeak"
            and type(row.get("synth_rate")) is int and row["synth_rate"] == 50
            and row.get("keyboard_layout") == "desktop"
            and type(row.get("nvda_modifier_keys")) is int and row["nvda_modifier_keys"] == 4
            and row.get("save_configuration_on_exit") is False
            and row.get("configured_output_device") == output_device,
            "The actual new private speech/keyboard/route configuration differs.")
    require(Path(row.get("config_path", "")).resolve(strict=True) == profile
            and Path(row.get("observer_path", "")).resolve(strict=True) == observer,
            "NVDA loaded another profile or passive observer.")
    return {key: row[key] for key in CONFIG_FIELDS}


def final_observed_index(rows, marker, after):
    """An early stopping observation only; complete validation occurs after exit."""
    queued = [row for row in rows if row.get("kind") == "queued" and row.get("sequence", 0) > after
              and row.get("execution", {}).get("status") == "OBSERVED_EXECUTING_SELECTED_SAY_ALL"
              and marker in " ".join(row.get("text", []))]
    if len(queued) != 1:
        return None
    synths = [row for row in rows if row.get("kind") == "synth"
              and row["sequence"] > queued[0]["sequence"]
              and marker in " ".join(row.get("text", []))]
    if len(synths) != 1 or not synths[0].get("indices"):
        return None
    synth = synths[0]
    indexes = [row for row in rows if row.get("kind") == "index"
               and row["sequence"] > synth["sequence"]
               and row.get("synth_token") == synth.get("synth_token")
               and row.get("index") == synth["indices"][-1]]
    if len(indexes) != 1:
        return None
    return next((row for row in rows if row.get("kind") == "done"
                 and row["sequence"] > indexes[0]["sequence"]
                 and row.get("synth_token") == synth.get("synth_token")), None)



def _focus_clock(value):
    require(type(value) is dict and set(value) == {"ticks", "frequency"}
            and all(type(value[key]) is str and re.fullmatch(r"0|[1-9][0-9]{0,18}", value[key])
                    for key in ("ticks", "frequency")),
            "The original focus observation needs exact decimal QPC operands.")
    ticks, frequency = int(value["ticks"]), int(value["frequency"])
    require(0 <= ticks < 2**63 and 0 < frequency <= 10**12,
            "The focus observation clock exceeds its native bounds.")
    return ticks, frequency


def observed_owned_edit(rows, *, nvda_pid, target_pid, hwnd, source, after_sequence):
    """Wait for NVDA's own focus event, retaining the original row.

    Native foreground alone can precede NVDA's asynchronous focus processing.
    Later contrary observations invalidate an earlier matching focus event;
    queued text or a source nonce cannot create focus or script authority.
    """
    require(type(rows) is list and len(rows) <= 10000
            and type(nvda_pid) is int and 0 < nvda_pid <= 0xFFFFFFFF
            and type(target_pid) is int and 0 < target_pid <= 0xFFFFFFFF
            and nvda_pid != target_pid and type(hwnd) is int and 0 < hwnd < 2**64
            and type(source) is str and 0 < len(source) <= 1024
            and type(after_sequence) is int and 0 <= after_sequence <= len(rows),
            "The current owned edit focus boundary is invalid.")

    def matching(value):
        return (type(value) is dict and value.get("owned") is True
                and type(value.get("process_id")) is int and value["process_id"] == target_pid
                and type(value.get("hwnd")) is int and value["hwnd"] == hwnd
                and value.get("role") == "EDITABLETEXT"
                and type(value.get("text_info")) is str
                and value["text_info"].replace("\r\n", "\n") == source.replace("\r\n", "\n")
                and type(value.get("states")) is list and len(value["states"]) <= 64
                and all(type(item) is str for item in value["states"])
                and len(set(value["states"])) == len(value["states"])
                and {"FOCUSED", "FOCUSABLE", "MULTILINE", "READONLY"} <= set(value["states"])
                and not ({"INVISIBLE", "OFFSCREEN", "UNAVAILABLE"} & set(value["states"])))

    selected = None
    for number, row in enumerate(rows, 1):
        if (type(row) is not dict or type(row.get("sequence")) is not int
                or row["sequence"] != number or type(row.get("nvda_pid")) is not int
                or row["nvda_pid"] != nvda_pid or type(row.get("target_pid")) is not int
                or row["target_pid"] != target_pid):
            return None
        kind = row.get("kind")
        if (type(kind) is not str or kind not in {
                "ready", "focus", "queued", "synth", "index", "done",
                "cancel", "stopped", "observer_error"}
                or kind in ("observer_error", "stopped")
                or (kind == "ready" and number != 1)):
            return None
        if number <= after_sequence:
            continue
        if kind == "ready":
            return None
        elif kind == "focus":
            selected = row if matching(row.get("focus")) else None
        elif "focus" in row and not matching(row["focus"]):
            selected = None
    if selected is not None:
        _focus_clock(selected.get("qpc"))
    return selected


def require_focus_admission(report, rows):
    """Re-admit each original focus prefix after the observer has closed."""
    value = report.get("focus_admission")
    require(type(value) is dict and set(value) == {
                "schema", "status", "maximum_focus_wait_seconds", "maximum_action_seconds",
                "after_sequence", "checks"}
            and value.get("schema") == "resonance-owned-edit-focus-admission/1"
            and value.get("status") == "OBSERVED_BEFORE_SINGLE_GESTURE"
            and type(value.get("maximum_focus_wait_seconds")) is int
            and value["maximum_focus_wait_seconds"] == 4
            and type(value.get("maximum_action_seconds")) is int
            and value["maximum_action_seconds"] == 16
            and type(value.get("after_sequence")) is int
            and 0 <= value["after_sequence"] < len(rows)
            and type(value.get("checks")) is list and len(value["checks"]) == 3,
            "The exact original owned-focus admission is incomplete.")
    keys = dict(nvda_pid=report["owned_nvda_pid"], target_pid=report["target_pid"],
                hwnd=report["edit_hwnd"], source=report["source_text"],
                after_sequence=value["after_sequence"])
    times, prefixes = [], []
    for check, phase in zip(value["checks"], ("focus_ready", "before_modifier", "before_command")):
        require(type(check) is dict and set(check) == {
                    "phase", "through_sequence", "focus_event", "checked_qpc"}
                and check.get("phase") == phase and type(check.get("through_sequence")) is int
                and value["after_sequence"] < check["through_sequence"] <= len(rows),
                "An original key-boundary focus prefix is invalid.")
        prefix = rows[:check["through_sequence"]]
        actual = observed_owned_edit(prefix, **keys)
        require(actual is not None and actual == check["focus_event"],
                "A stored focus witness differs from its original observer prefix.")
        checked, frequency = _focus_clock(check["checked_qpc"])
        for row in (actual, prefix[-1]):
            ticks, observed_frequency = _focus_clock(row.get("qpc"))
            require(observed_frequency == frequency and ticks <= checked,
                    "The original NVDA focus prefix follows its caller observation.")
        times.append((checked, frequency))
        prefixes.append(check["through_sequence"])
    before, frequency = _focus_clock(report["keyboard"]["before_qpc"])
    after, after_frequency = _focus_clock(report["keyboard"]["after_qpc"])
    require(report["keyboard"].get("sent") is True
            and all(item[1] == frequency for item in times) and after_frequency == frequency
            and times[0][0] <= before <= times[1][0] <= times[2][0] <= after
            and prefixes[0] <= prefixes[1] <= prefixes[2]
            and type(report.get("after_sequence")) is int
            and prefixes[0] <= report["after_sequence"] <= prefixes[1],
            "The actual single keyboard action is not bracketed by its owned-focus checks.")
    return value


def exercise_owned_text(reader, native, nvda, events, report, qpc):
    import wx
    require(wx.Platform == "__WXMSW__", "Use the actual Windows wx native control.")
    gui = wx.App(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    frame, first = None, None
    deadline = time.monotonic() + 16
    try:
        nonce = uuid4().hex
        marker = reader.spoken_source_marker(nonce)
        source = "Process audio observation " + marker + "."
        frame = wx.Frame(None, title="Owned process audio observation", size=(900, 300))
        text = wx.TextCtrl(frame, value=source, style=wx.TE_MULTILINE | wx.TE_READONLY)
        text.SetName("Owned process audio source")
        initial_rows = read_events(events)
        focus_after = initial_rows[-1]["sequence"] if initial_rows else 0
        admission = dict(schema="resonance-owned-edit-focus-admission/1", status="WAITING",
            maximum_focus_wait_seconds=4, maximum_action_seconds=16,
            after_sequence=focus_after, checks=[])
        report.update(nonce=nonce, spoken_marker=marker, source_text=source,
            source_sha256=sha256(source.encode("utf-8")).hexdigest(), target_pid=os.getpid(),
            edit_hwnd=int(text.GetHandle()), focus_admission=admission)
        frame.Show()
        frame.Raise()
        text.SetInsertionPoint(0)
        text.SetFocus()
        simulator = wx.UIActionSimulator()
        def healthy():
            require(nvda.poll() is None and time.monotonic() < deadline,
                    "The owned native scenario stopped or exceeded its finite action budget.")
        def pump(predicate, seconds):
            end = min(deadline, time.monotonic() + seconds)
            while time.monotonic() < end:
                gui.Yield()
                healthy()
                if time.monotonic() >= end:
                    break
                if predicate():
                    return True
                wx.MilliSleep(20)
            return False
        def foreground():
            return (wx.Window.FindFocus() is text and native.GetForegroundWindow() == frame.GetHandle()
                    and reader.window_pid(native, frame.GetHandle()) == os.getpid())
        focus_rows, focus_event = [], None
        def observed_foreground():
            nonlocal focus_rows, focus_event
            if not foreground():
                focus_event = None
                return False
            focus_rows = read_events(events)
            focus_event = observed_owned_edit(focus_rows, nvda_pid=nvda.pid,
                target_pid=os.getpid(), hwnd=int(text.GetHandle()), source=source,
                after_sequence=focus_after)
            return focus_event is not None
        def record_focus(phase):
            admission["checks"].append(dict(phase=phase,
                through_sequence=focus_rows[-1]["sequence"], focus_event=focus_event,
                checked_qpc=qpc()))
        def verify_foreground():
            healthy()
            require(observed_foreground(),
                    "The original native edit must retain both native and observed NVDA focus.")
            require(text.GetInsertionPoint() == 0 and text.GetValue() == source,
                    "The actual source/caret changed before the selected keyboard action.")
            require(len(admission["checks"]) in (1, 2), "The single owned keyboard action repeated.")
            record_focus("before_modifier" if len(admission["checks"]) == 1 else "before_command")
        require(pump(observed_foreground, 4),
                "The owned edit did not acquire both native and observed NVDA focus.")
        record_focus("focus_ready")
        after = focus_rows[-1]["sequence"]
        report.update(after_sequence=after,
            keyboard=dict(modifier="extended_insert", key="down", command="say_all",
                          requested=True, sent=False, before_qpc=qpc()))
        reader.press_nvda_key(simulator, wx.WXK_DOWN, insert_key=wx.WXK_INSERT,
                              verify_foreground=verify_foreground)
        report["keyboard"].update(sent=True, after_qpc=qpc())
        admission["status"] = "OBSERVED_BEFORE_SINGLE_GESTURE"
        require(pump(lambda: final_observed_index(read_events(events), marker, after) is not None, 10),
                "The real selected say-all script did not produce a complete synth/index/done observation.")
        report["observed_done"] = final_observed_index(read_events(events), marker, after)
        require(text.GetValue() == source, "The actual native source changed during synthesis.")
    except BaseException as error:
        first = error
        raise
    finally:
        errors = []
        for label, action in (
            ("owned text window", lambda: frame.Destroy() if frame is not None else None),
            ("owned pending GUI events", gui.ProcessPendingEvents),
        ):
            try:
                action()
            except BaseException as error:
                errors.append((label, error))
        del activation
        try:
            gui.Destroy()
        except BaseException as error:
            errors.append(("owned wx application", error))
        for label, error in errors:
            first = keep(first, error, label)
        if first is not None and sys.exc_info()[0] is None:
            raise first.with_traceback(first.__traceback__)


def stop_and_retain(nvda, reader, native, observation, first):
    """A timeout/error never releases files/profile before this Popen settles."""
    observation.update(status="FAIL", owned_pid=nvda.pid, forced_termination=False)
    try:
        require(nvda.poll() is None, "The owned NVDA stopped before controlled shutdown.")
        hwnd = native.FindWindowW("wxWindowClassNR", "NVDA")
        require(hwnd and reader.window_pid(native, hwnd) == nvda.pid,
                "Refusing a quit message to a window outside the exact owned NVDA.")
        observation["window_handle"] = int(hwnd)
        require(native.PostMessageW(hwnd, 0x0012, 0, 0), "The owned quit request failed.")
        observation["request"] = "WM_QUIT to retained owned PID window"
        nvda.wait(timeout=15)
        require(nvda.returncode == 0, "The owned NVDA did not exit successfully.")
        observation["status"] = "PASS"
    except BaseException as error:
        first = keep(first, error, "Owned NVDA shutdown")
    deadline, timed_out, terminate_requested = None, False, False
    while True:
        try:
            if nvda.poll() is not None:
                break
            if not terminate_requested:
                nvda.terminate()
                terminate_requested = True
                observation["forced_termination"] = True
            now = time.monotonic()
            if deadline is None:
                deadline = now + 10
            if now >= deadline and not timed_out:
                timed_out = True
                first = keep(first, TimeoutError("The exact owned NVDA remains pending after shutdown."),
                             "Retained process settlement")
            try:
                nvda.wait(timeout=.1)
            except subprocess.TimeoutExpired:
                pass
        except BaseException as error:
            first = keep(first, error, "Retained process settlement observation")
    observation["retained_owner_settled"] = True
    observation["settled_exit_code"] = nvda.returncode
    return first



def _job_settled(nvda, family):
    require(type(nvda) is family.jobs.JobProcess,
            "Settlement requires the same exact first-party JobProcess.")
    with nvda._cleanup_lock:
        return (getattr(nvda, "_carr_family_quiescent", False) is True
                and nvda._job is None
                and nvda._process.hProcess is None and nvda._process.hThread is None
                and not nvda._members and not nvda._verified_members)


def stop_job_and_retain(nvda, family, reader, native, observation, first):
    """Keep every enclosing input until the reviewed native family is quiescent."""
    require(type(nvda) is family.jobs.JobProcess,
            "Shutdown requires the exact creation-time native family owner.")
    observation.update(status="FAIL", owned_pid=nvda.pid, owner="WINDOWS_JOB_PROCESS",
                       forced_leader_termination=False, family_stop_requested=False,
                       retained_owner_settled=False)
    graceful = False
    try:
        require(nvda.poll() is None, "The owned NVDA stopped before controlled shutdown.")
        hwnd = native.FindWindowW("wxWindowClassNR", "NVDA")
        require(hwnd and reader.window_pid(native, hwnd) == nvda.pid,
                "Refusing a quit message to a window outside the exact owned NVDA.")
        observation["window_handle"] = int(hwnd)
        require(native.PostMessageW(hwnd, 0x0012, 0, 0), "The owned quit request failed.")
        observation["request"] = "WM_QUIT to retained owned job leader"
        nvda.wait(timeout=15)
        require(nvda.returncode == 0, "The owned NVDA did not exit successfully.")
        graceful = True
    except BaseException as error:
        first = keep(first, error, "Owned NVDA leader shutdown")
    # A signaled leader is not a family witness. This must run after normal
    # WM_QUIT too: NVDA's cross-architecture injection helper can outlive it.
    while True:
        try:
            if _job_settled(nvda, family):
                break
            observation["family_stop_requested"] = True
            try:
                if nvda.poll() is None:
                    observation["forced_leader_termination"] = True
            except BaseException as error:
                first = keep(first, error, "Leader exit observation before family cleanup")
            require(family.process.stop_owned_process(nvda) is True,
                    "The reviewed family cleanup did not confirm settlement.")
            require(_job_settled(nvda, family),
                    "The private job or retained native member handles remain pending.")
            break
        except BaseException as error:
            # The actual shared owner defers interrupts until its quiescent
            # event. All additional observations/retries stay inside retention.
            first = keep(first, error, "Retained whole-family settlement")
    observation.update(retained_owner_settled=True, whole_family_settled=True,
                       private_job_closed=True, original_leader_handle_closed=True,
                       pending_native_member_handles=0, settled_exit_code=nvda.returncode)
    if graceful:
        observation["status"] = "PASS"
    return first


def run(args, report):
    require(sys.platform == "win32" and os.name == "nt",
            "Actual NVDA family observation requires native Windows.")
    reader, capture, contracts, observer = (load_source(name) for name in (
        "windows_nvda_reader_smoke", "windows_process_loopback",
        "nvda_process_loopback_evidence", "nvda_process_loopback_observer"))
    family = capture.owned_job_support()
    receipt, runner_temp, executable = reader.admit_owned_runtime(args.nvda_receipt, args.source_commit)
    require(executable.parent.name == "portable", "Use this run's exact official portable preparation.")
    native = reader.native_functions()
    reader.require_no_nvda(native)
    endpoint = reader.selected_render_endpoint(receipt)
    require(type(endpoint) is dict and type(endpoint.get("endpoint_id")) is str,
            "The existing current-run render route must be admitted before starting NVDA.")
    output_device = endpoint["endpoint_id"]
    report.update(nvda_runtime=receipt, selected_existing_render_endpoint=endpoint)
    require(executable.is_relative_to(runner_temp), "The admitted NVDA lies outside the owned hosted run.")
    private = args.report.parent / "private"
    private.mkdir()
    first, nvda, profile = None, None, None
    rows, capture_result, origins, completion = None, None, None, None
    with ExitStack() as held:
        report["helper_origins_before"] = {
            name: held.enter_context(held_file(CHECKOUT / "scripts" / name, 512 * 1024))
            for name in SOURCE_FILES
        }
        report["process_family_source_files"] = []
        for record in family.records:
            observed = held.enter_context(held_file(CHECKOUT / record["path"], 256 * 1024,
                {key: record[key] for key in ("bytes", "sha256")}))
            report["process_family_source_files"].append(dict(record, observed=observed))
        held.enter_context(held_file(executable, 16 * 1024 * 1024,
            dict(bytes=executable.stat().st_size, sha256=receipt["executable_sha256"])))
        archive = executable.parent.parent / "nvda_2026.3.2.exe"
        report["official_archive"] = held.enter_context(held_file(archive, reader.ASSET_BYTES,
            dict(bytes=reader.ASSET_BYTES, sha256=reader.ASSET_SHA256)))
        try:
            profile = prepare_profile(private, executable, output_device, reader)
            for name, record in profile["plugin"].items():
                held.enter_context(held_file(profile["package"] / name, 128 * 1024, record))
            report["profile_before"] = profile["before"]
            reader.require_no_nvda(native)
            nvda = family.process.start_owned_process([str(executable), "--minimal", "--no-sr-flag",
                "--config-path", str(profile["profile"]),
                "--log-file", str(args.report.parent / "nvda.log"), "--log-level", "20", "--lang", "en"],
                env=profile["environment"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            require(type(nvda) is family.jobs.JobProcess,
                    "Native startup did not return its exact creation-time job owner.")
            report["process_family_owner"] = "FIRST_PARTY_JOB_LIST_AT_CREATE_PROCESS"
            report["owned_nvda_pid"] = nvda.pid
            startup, ready = time.monotonic() + 30, None
            while time.monotonic() < startup and nvda.poll() is None:
                ready = next((row for row in read_events(profile["events"]) if row.get("kind") == "ready"), None)
                if ready is not None:
                    break
                time.sleep(.05)
            require(ready is not None and ready.get("nvda_pid") == nvda.pid
                    and ready.get("target_pid") == os.getpid(), "The actual owned observer did not become ready.")
            report["configuration_before"] = check_configuration(ready, profile=profile["profile"],
                observer=profile["package"] / "observer.py", output_device=output_device)
            origins = contracts.code_origins(ready.get("code_origins"))
            members = {}
            for row in origins.values():
                record = row["origin_file"]
                relative = contracts.relative_name(record["relative_path"])
                if relative in members:
                    require(members[relative] == record, "One actual runtime origin has conflicting identities.")
                    continue
                member = executable.parent / relative
                require(member.resolve(strict=True).is_relative_to(executable.parent),
                        "An observed runtime code origin escaped the admitted portable directory.")
                held.enter_context(held_file(member, 128 * 1024 * 1024,
                    {key: record[key] for key in ("bytes", "sha256")}))
                members[relative] = record
            report["selected_code_origins"] = origins
            report["retained_runtime_members"] = members
            action_error = None
            def action(native_ready):
                nonlocal action_error
                try:
                    require(native_ready["target"]["pid"] == nvda.pid
                            and native_ready["capture_started"] is True,
                            "The actual process capture started with another owner.")
                    exercise_owned_text(reader, native, nvda, profile["events"], report, observer.Qpc())
                except BaseException as error:
                    # Let the bounded native capture retain its original complete
                    # packet report. The action failure still governs the verdict.
                    action_error = error
                    report["native_action_error"] = "".join(traceback.format_exception(error))
            try:
                capture_result = capture.capture_owned_job_process(nvda, executable,
                    args.report.parent / "owned-process.wav", seconds=CAPTURE_SECONDS, on_ready=action)
                report["process_capture"] = capture_result
            except BaseException as error:
                if type(getattr(error, "evidence", None)) is dict:
                    report["process_capture"] = error.evidence
                if action_error is not None:
                    keep(action_error, error, "Original native capture also failed")
                    raise action_error.with_traceback(action_error.__traceback__)
                raise
            if action_error is not None:
                raise action_error.with_traceback(action_error.__traceback__)
        except BaseException as error:
            first = error
        finally:
            if nvda is not None:
                report["nvda_shutdown"] = {}
                first = stop_job_and_retain(nvda, family, reader, native, report["nvda_shutdown"], first)
            # These reads only occur after the complete native job family and
            # capture/COM owners settle. The fresh private files remain retained, never deleted here.
            if profile is not None:
                try:
                    raw = read_bytes(profile["profile"] / "nvda.ini", 65536)
                    report["profile_after"] = write_new(args.report.parent / "profile-after.ini", raw)
                    report["profile_bytes_unchanged"] = report["profile_before"] == report["profile_after"]
                    rows = read_events(profile["events"], complete=True)
                    raw = read_bytes(profile["events"], MAX_REPORT)
                    report["original_transcript"] = write_new(args.report.parent / "nvda-events.ndjson", raw)
                    completion_raw = read_bytes(profile["completion_path"], 65536)
                    completion_row = json.loads(completion_raw.decode("ascii"), object_pairs_hook=unique_object)
                    completion = dict(record=completion_row, transcript=raw,
                        session_nonce=profile["session_nonce"],
                        observer_path=str(profile["package"] / "observer.py"))
                    report["closed_observer"] = contracts.observer_completion(
                        completion, rows, nvda.pid, os.getpid())
                    report["original_observer_completion"] = write_new(
                        args.report.parent / "observer-complete.json", completion_raw)
                    require(rows and rows[-1].get("kind") == "stopped", "The actual observer did not close completely.")
                    report["configuration_after"] = check_configuration(rows[-1], profile=profile["profile"],
                        observer=profile["package"] / "observer.py", output_device=output_device)
                    require(report["configuration_before"] == report["configuration_after"],
                            "The actual selected private speech/keyboard/route settings changed.")
                except BaseException as error:
                    first = keep(first, error, "Closed original profile/transcript readmission")
        if first is not None:
            raise first.with_traceback(first.__traceback__)
        require(capture_result is not None and rows is not None and report["keyboard"]["sent"] is True,
                "The actual script/capture observation is incomplete.")
        wav = read_bytes(args.report.parent / "owned-process.wav", contracts.MAX_PCM + 1024)
        require_focus_admission(report, rows)
        report["binding"] = contracts.bind_interval(capture_result, rows, wav,
            nvda_pid=nvda.pid, target_pid=os.getpid(), hwnd=report["edit_hwnd"],
            source=report["source_text"], marker=report["spoken_marker"],
            after_sequence=report["after_sequence"], expected_origins=origins,
            gesture_window={key: report["keyboard"][key] for key in ("before_qpc", "after_qpc")},
            completion=completion)
    report["status"] = "SCRIPT_SYNTH_PROCESS_PCM_OBSERVED"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nvda-receipt", required=True, type=Path)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args(argv)
    require(sys.platform == "win32" and sys.flags.isolated and sys.dont_write_bytecode
            and sys.flags.utf8_mode == 1, "Use Windows Python -I -B -X utf8.")
    require(re.fullmatch("[0-9a-f]{40}", args.source_commit) is not None, "Use an immutable source commit.")
    runner_temp = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    args.report = args.report.resolve()
    require(args.report.name == "report.json" and args.report.parent.is_relative_to(runner_temp)
            and args.report.parent != runner_temp, "Use a new report directory inside this owned runner.")
    args.report.parent.mkdir(parents=True, exist_ok=False)
    report = dict(status="FAIL", source_commit=args.source_commit,
        observation="SELECTED_NVDA_SCRIPT_SYNTH_PROCESS_PCM",
        semantic_listening="NOT_RUN", acoustic_text_identity="NOT_ESTABLISHED",
        physical_hearing="NOT_RUN", product_reader_acceptance="NOT_RUN",
        device_driver_actions="NONE", privacy_trust_default_route_changes="NONE",
        prior_render_and_capture_failures="UNCHANGED")
    first = None
    try:
        run(args, report)
    except BaseException as error:
        first = error
        report["error"] = "".join(traceback.format_exception(error))
    try:
        raw = (json.dumps(report, ensure_ascii=True, allow_nan=False, indent=2) + "\n").encode("ascii")
        require(len(raw) <= MAX_REPORT, "The complete native report exceeds its bound.")
        record = write_new(args.report, raw)
        print("OWNED_NVDA_PROCESS_OBSERVATION " + json.dumps(
            dict(status=report["status"], source_commit=args.source_commit,
                 binding=report.get("binding"), error=report.get("error"), report=record),
            ensure_ascii=True, allow_nan=False), flush=True)
    except BaseException as error:
        first = keep(first, error, "Original report retention also failed")
    if first is not None:
        raise first.with_traceback(first.__traceback__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
