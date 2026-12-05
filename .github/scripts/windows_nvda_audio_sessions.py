"""Bounded, passive Core Audio observations for an already-owned NVDA process.

Run this sidecar after NVDA's actual PID and literal selected endpoint ID are
known, before the existing native speech gesture. The owner must retain and
check that process's identity and liveness; a PID does not authenticate NVDA.
Sample during that speech;
create the initially absent --stop-file to stop, then collect --output before
NVDA teardown. The owner must impose an external process deadline (sampling
seconds + snapshot timeout + two-second cleanup allowance). Never run this
synchronous observer in the GUI thread. It neither generates audio nor changes
routing, defaults, mute, volume, session state, or device configuration.

OBSERVED is diagnostic evidence, not speech, capture, or audible-output PASS.
Only GetProcessId S_OK plus the exact PID establishes a matching session.
AUDCLNT_S_NO_SINGLE_PROCESS identifies an initial creator, not a sole owner.
Endpoint meters precede endpoint-volume attenuation and can return zero for
software-metered exclusive streams. Session/endpoint activity, volume and peak
values do not establish quote identity or successful physical playback.

Primary ABI: microsoft/win32metadata generation/WinSDK/RecompiledIdlHeaders/um
audiopolicy.h f6495aedc7c72fb7ae56eba49e3f81aa7cdc6c7a;
endpointvolume.h 5c3c214e8afbd747dcc5504a682222c2c627cc49;
Audioclient.h e93bcfd8f3bb3db63903a5451e96fb61d35a433d.
https://learn.microsoft.com/windows/win32/api/audiopolicy/nf-audiopolicy-iaudiosessioncontrol2-getprocessid
https://learn.microsoft.com/windows/win32/api/audiopolicy/nf-audiopolicy-iaudiosessioncontrol2-getsessioninstanceidentifier
https://learn.microsoft.com/windows/win32/api/endpointvolume/nn-endpointvolume-iaudiometerinformation
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import ctypes as C
from datetime import datetime, timezone
from hashlib import sha256
import importlib.util
import json
import math
import os
from pathlib import Path
import stat
import threading
import time


_DEPENDENCY = Path(__file__).resolve().parents[2] / "carr-library/scripts/windows_render_endpoints.py"
_spec = importlib.util.spec_from_file_location("_nvda_session_render_endpoints", _DEPENDENCY)
if _spec is None or _spec.loader is None:
    raise RuntimeError("The checkout's reviewed endpoint helper cannot be loaded.")
_base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_base)

DiagnosticError = _base.InventoryError
CleanupPending = _base.InventoryCleanupPending
InventoryError, InventoryCleanupPending = DiagnosticError, CleanupPending
require = _base.require
HRESULT, DWORD, PVOID, _GUID = _base.HRESULT, _base.DWORD, _base.PVOID, _base._GUID
IS_WINDOWS = _base.IS_WINDOWS
MAX_ENDPOINTS = _base.MAX_ENDPOINTS
MAX_SESSIONS, MAX_MATCHES, MAX_CHANNELS = 256, 32, 64
MAX_SAMPLES, MAX_SAMPLING_SECONDS = 120, 30.0
MAX_SECONDS, CLEANUP_WAIT_SECONDS = _base.MAX_SECONDS, _base.CLEANUP_WAIT_SECONDS
MAX_REPORT_BYTES = _base.MAX_REPORT_BYTES
E_NOINTERFACE, E_NOTFOUND = 0x80004002, 0x80070490
AUDCLNT_S_NO_SINGLE_PROCESS = 0x0889000D
_system_library = _base._system_library

IID_SESSION_MANAGER2 = _GUID.parse("77aa99a0-1bd6-484f-8bc7-2c654c9a9b6f")
IID_SESSION_CONTROL2 = _GUID.parse("bfb7ff88-7239-4fc9-8fa2-07c950be9c6d")
IID_SIMPLE_AUDIO_VOLUME = _GUID.parse("87ce5498-68d6-44e5-9215-6da47ef883d8")
IID_CHANNEL_AUDIO_VOLUME = _GUID.parse("1c158861-b533-4b30-b1cf-e853e51c59b8")
IID_AUDIO_METER = _GUID.parse("c02216f6-8c67-4b5b-9d00-d008e73e0064")
IID_ENDPOINT_VOLUME = _GUID.parse("5cdf2c82-841e-4546-9722-0cf74078229a")


def _request(selected_endpoint_id, nvda_pid, timeout):
    _base._text(selected_endpoint_id, "The selected endpoint ID")
    require(selected_endpoint_id.casefold() != "default", "Use the literal selected endpoint ID, not default.")
    require(type(nvda_pid) is int and 0 < nvda_pid <= 0xFFFFFFFF, "The NVDA PID must be a positive DWORD.")
    require(type(timeout) in (int, float) and math.isfinite(timeout) and 0 < timeout <= MAX_SECONDS,
            "Choose a finite snapshot deadline of at most ten seconds.")


def _ok(result, label):
    _base._hr(result, label)
    require(result == 0, label + " returned an unexpected success code.")
    return result


class _NativeSessions(_base._Native):
    """One-thread COM owner; the injected library supports portable ABI tests."""

    def __init__(self, library, *, selected_endpoint_id, nvda_pid, timeout=2.0, clock=time.monotonic):
        _request(selected_endpoint_id, nvda_pid, timeout)
        super().__init__(library, timeout=timeout, clock=clock)
        self.selected_endpoint_id, self.nvda_pid = selected_endpoint_id, nvda_pid
        self.total_sessions, self.matches = 0, 0

    @contextmanager
    def interface(self, label, invoke, *, unavailable=()):
        pointer, primary = PVOID(), None
        try:
            self.check()
            result = invoke(C.byref(pointer))
            self.check()
            if result & 0xFFFFFFFF in unavailable:
                require(not pointer.value, label + " returned an object with an unavailable HRESULT.")
                yield None
            else:
                _ok(result, label)
                require(bool(pointer), label + " returned no owned object.")
                yield pointer
        except BaseException as error:
            primary = error
            raise
        finally:
            if pointer.value:
                _base._cleanup(primary, label + " cleanup", lambda: self.release(pointer))

    def query(self, owner, iid, label, *, optional=False):
        return self.interface(label, lambda out: self.call(owner, 0,
            [C.POINTER(_GUID), C.POINTER(PVOID)], C.byref(iid), out),
            unavailable=(E_NOINTERFACE,) if optional else ())

    def activate(self, device, iid, label, *, optional=False):
        return self.interface(label, lambda out: self.call(device, 3,
            [C.POINTER(_GUID), DWORD, PVOID, C.POINTER(PVOID)], C.byref(iid), 23, None, out),
            unavailable=(E_NOINTERFACE,) if optional else ())

    def scalar(self, owner, slot, label):
        value = C.c_float()
        _ok(self.call(owner, slot, [C.POINTER(C.c_float)], C.byref(value)), label)
        require(math.isfinite(value.value) and 0 <= value.value <= 1,
                label + " returned a nonfinite or out-of-range scalar.")
        return value.value

    def mute(self, owner, slot, label):
        value = C.c_int32()
        _ok(self.call(owner, slot, [C.POINTER(C.c_int32)], C.byref(value)), label)
        require(value.value in (0, 1), label + " returned an invalid BOOL.")
        return bool(value.value)

    def volume(self, owner, *, endpoint=False):
        if endpoint:
            context = self.activate(owner, IID_ENDPOINT_VOLUME, "Activate(IAudioEndpointVolume)", optional=True)
            master_slot, mute_slot = 9, 15
        else:
            context = self.query(owner, IID_SIMPLE_AUDIO_VOLUME, "QueryInterface(ISimpleAudioVolume)", optional=True)
            master_slot, mute_slot = 4, 6
        with context as volume:
            if volume is None:
                return dict(status="UNAVAILABLE", hresult="0x80004002")
            return dict(status="OBSERVED", master_scalar=self.scalar(volume, master_slot, "GetMasterVolume"),
                        mute=self.mute(volume, mute_slot, "GetMute"))

    def meter(self, owner, *, endpoint=False):
        context = (self.activate(owner, IID_AUDIO_METER, "Activate(IAudioMeterInformation)", optional=True)
                   if endpoint else self.query(owner, IID_AUDIO_METER, "QueryInterface(IAudioMeterInformation)", optional=True))
        with context as meter:
            if meter is None:
                return dict(status="UNAVAILABLE", hresult="0x80004002")
            peak = self.scalar(meter, 3, "IAudioMeterInformation.GetPeakValue")
            support = DWORD()
            _ok(self.call(meter, 6, [C.POINTER(DWORD)], C.byref(support)), "IAudioMeterInformation.QueryHardwareSupport")
            return dict(status="OBSERVED", peak_scalar=peak, hardware_support=support.value,
                        hardware_meter=bool(support.value & 4))

    def channels(self, owner):
        with self.query(owner, IID_CHANNEL_AUDIO_VOLUME, "QueryInterface(IChannelAudioVolume)", optional=True) as volume:
            if volume is None:
                return dict(status="UNAVAILABLE", hresult="0x80004002")
            count = DWORD()
            _ok(self.call(volume, 3, [C.POINTER(DWORD)], C.byref(count)), "IChannelAudioVolume.GetChannelCount")
            require(0 < count.value <= MAX_CHANNELS, "Session volume exceeds the channel bound.")
            values = (C.c_float * count.value)()
            _ok(self.call(volume, 7, [DWORD, C.POINTER(C.c_float)], count.value, values), "IChannelAudioVolume.GetAllVolumes")
            levels = list(values)
            require(all(math.isfinite(value) and 0 <= value <= 1 for value in levels),
                    "Session channel volume contains a nonfinite or out-of-range scalar.")
            return dict(status="OBSERVED", levels=levels)

    def session(self, control):
        with self.query(control, IID_SESSION_CONTROL2, "QueryInterface(IAudioSessionControl2)") as session:
            pid = DWORD()
            result = self.call(session, 14, [C.POINTER(DWORD)], C.byref(pid))
            _base._hr(result, "IAudioSessionControl2.GetProcessId")
            require(result in (0, AUDCLNT_S_NO_SINGLE_PROCESS), "GetProcessId returned an unrecognized success code.")
            if pid.value != self.nvda_pid:
                return None, False
            self.matches += 1
            require(self.matches <= MAX_MATCHES, "Matching sessions exceed their finite bound.")
            state = C.c_int32()
            _ok(self.call(session, 3, [C.POINTER(C.c_int32)], C.byref(state)), "IAudioSessionControl.GetState")
            require(state.value in (0, 1, 2), "Audio session state is outside its native enumeration.")
            row = dict(
                session_id=self.string("GetSessionIdentifier", lambda out:
                    _ok(self.call(session, 12, [C.POINTER(PVOID)], out), "GetSessionIdentifier")),
                session_instance_id=self.string("GetSessionInstanceIdentifier", lambda out:
                    _ok(self.call(session, 13, [C.POINTER(PVOID)], out), "GetSessionInstanceIdentifier")),
                process_id=pid.value, get_process_id_hresult="0x%08X" % result, state=state.value)
            if result == AUDCLNT_S_NO_SINGLE_PROCESS:
                row["process_ownership"] = "MULTI_PROCESS_INITIAL_PID"
                return row, True
            row.update(process_ownership="EXACT_PID", volume=self.volume(session),
                       channel_volume=self.channels(session), meter=self.meter(session))
            return row, False

    def endpoint(self, device, default_id):
        state = self.state(device)
        endpoint_id = self.string("IMMDevice.GetId", lambda out:
            _ok(self.call(device, 5, [C.POINTER(PVOID)], out), "IMMDevice.GetId"))
        with self.query(device, _base.IID_ENDPOINT, "QueryInterface(IMMEndpoint)") as endpoint:
            flow = C.c_int32()
            _ok(self.call(endpoint, 3, [C.POINTER(C.c_int32)], C.byref(flow)), "IMMEndpoint.GetDataFlow")
            require(flow.value == 0, "An enumerated active endpoint is not eRender.")
        row = dict(endpoint_id=endpoint_id, state=state, data_flow="eRender",
                   is_selected=endpoint_id == self.selected_endpoint_id,
                   is_default_console=endpoint_id == default_id,
                   endpoint_volume=self.volume(device, endpoint=True), endpoint_meter=self.meter(device, endpoint=True),
                   sessions=[], ambiguous_target_creator_sessions=[])
        with self.activate(device, IID_SESSION_MANAGER2, "Activate(IAudioSessionManager2)") as manager:
            with self.interface("IAudioSessionManager2.GetSessionEnumerator", lambda out:
                    self.call(manager, 5, [C.POINTER(PVOID)], out)) as sessions:
                count = C.c_int32()
                _ok(self.call(sessions, 3, [C.POINTER(C.c_int32)], C.byref(count)), "IAudioSessionEnumerator.GetCount")
                require(0 <= count.value <= MAX_SESSIONS - self.total_sessions, "Audio sessions exceed their snapshot bound.")
                self.total_sessions += count.value
                row["enumerated_session_count"] = count.value
                for index in range(count.value):
                    with self.interface("IAudioSessionEnumerator.GetSession", lambda out:
                            self.call(sessions, 4, [C.c_int32, C.POINTER(PVOID)], index, out)) as control:
                        observed, ambiguous = self.session(control)
                        if observed is not None:
                            row["ambiguous_target_creator_sessions" if ambiguous else "sessions"].append(observed)
        identities = [item["session_instance_id"] for item in row["sessions"] + row["ambiguous_target_creator_sessions"]]
        require(len(set(identities)) == len(identities), "The endpoint returned duplicate session instance IDs.")
        require(self.state(device) == state, "The endpoint changed state during session observation.")
        return row

    def observe(self):
        self.check()
        initialized, primary = False, None
        try:
            result = self.library.CoInitializeEx(None, 0)
            initialized = result >= 0
            _base._hr(result, "CoInitializeEx")
            require(result in (0, 1), "CoInitializeEx returned an unexpected success code.")
            with self.interface("CoCreateInstance(IMMDeviceEnumerator)", lambda out:
                    self.library.CoCreateInstance(C.byref(_base.CLSID_ENUMERATOR), None, 1,
                                                  C.byref(_base.IID_ENUMERATOR), out)) as enumerator:
                with self.interface("GetDefaultAudioEndpoint(eRender, eConsole)", lambda out:
                        self.call(enumerator, 4, [C.c_int32, C.c_int32, C.POINTER(PVOID)], 0, 0, out),
                        unavailable=(E_NOTFOUND,)) as default:
                    default_id = None if default is None else self.string("Default IMMDevice.GetId", lambda out:
                        _ok(self.call(default, 5, [C.POINTER(PVOID)], out), "Default IMMDevice.GetId"))
                rows = []
                with self.interface("EnumAudioEndpoints(eRender, ACTIVE)", lambda out:
                        self.call(enumerator, 3, [C.c_int32, DWORD, C.POINTER(PVOID)], 0, 1, out)) as collection:
                    count = DWORD()
                    _ok(self.call(collection, 3, [C.POINTER(DWORD)], C.byref(count)), "IMMDeviceCollection.GetCount")
                    require(count.value <= MAX_ENDPOINTS, "Active render endpoints exceed their finite bound.")
                    for index in range(count.value):
                        with self.interface("IMMDeviceCollection.Item", lambda out:
                                self.call(collection, 4, [DWORD, C.POINTER(PVOID)], index, out)) as device:
                            rows.append(self.endpoint(device, default_id))
                identifiers = [row["endpoint_id"] for row in rows]
                require(len(set(identifiers)) == len(identifiers), "The collection contains duplicate endpoint IDs.")
                self.check()
                return dict(default_console_endpoint_id=default_id,
                            default_console_status="OBSERVED" if default_id is not None else "NOT_FOUND",
                            endpoints=sorted(rows, key=lambda row: row["endpoint_id"]),
                            enumerated_session_count=self.total_sessions)
        except BaseException as error:
            primary = error
            raise
        finally:
            if initialized:
                def dispose():
                    self.thread_check()
                    self.library.CoUninitialize()
                _base._cleanup(primary, "COM apartment cleanup", dispose)


def _metadata(selected_endpoint_id, nvda_pid):
    return dict(schema=1, status="OBSERVED", kind="carr-nvda-audio-session-observation",
                observed_at_utc=datetime.now(timezone.utc).isoformat(), selected_endpoint_id=selected_endpoint_id,
                nvda_pid=nvda_pid, observer_pid=os.getpid(),
                source_script_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                endpoint_helper_sha256=sha256(_DEPENDENCY.read_bytes()).hexdigest(),
                routing_changed=False, volume_changed=False, audio_generated=False, snapshot_atomic=False,
                audible_output="NOT_ESTABLISHED", quote_identity="NOT_ESTABLISHED")


def observe_sessions(*, selected_endpoint_id, nvda_pid, timeout=2.0):
    """One snapshot on a fresh MTA; cleanup cannot exceed two extra seconds.

    CleanupPending means that a synchronous COM call did not settle. The owner
    must terminate this observer process; no partial snapshot is returned.
    """
    _request(selected_endpoint_id, nvda_pid, timeout)
    require(IS_WINDOWS and C.sizeof(PVOID) == 8 and C.sizeof(_GUID) == 16,
            "Native audio-session observation requires 64-bit Windows.")
    deadline, outcome = time.monotonic() + timeout, {}
    def run():
        try:
            library = _system_library()
            remaining = deadline - time.monotonic()
            require(remaining > 0, "Session observation expired before COM initialization.")
            outcome["snapshot"] = _NativeSessions(library, selected_endpoint_id=selected_endpoint_id,
                                                  nvda_pid=nvda_pid, timeout=remaining).observe()
        except BaseException as error:
            outcome["error"] = error
    worker = threading.Thread(target=run, name="resonance-nvda-audio-sessions", daemon=True)
    worker.start()
    worker.join(timeout + CLEANUP_WAIT_SECONDS)
    if worker.is_alive():
        raise CleanupPending("The audio-session worker did not finish cleanup; stop its owned probe process.")
    if "error" in outcome:
        raise outcome["error"]
    require("snapshot" in outcome, "The session worker returned no complete snapshot.")
    report = _metadata(selected_endpoint_id, nvda_pid)
    report.update(outcome["snapshot"])
    report["actual_native"] = "CORE_AUDIO_SESSIONS_OBSERVED"
    report["selected_endpoint_present"] = any(row["is_selected"] for row in report["endpoints"])
    _encode(report)
    return report


def _encode(report):
    raw = (json.dumps(report, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n").encode("utf-8")
    require(len(raw) <= MAX_REPORT_BYTES, "The audio-session report exceeds its byte bound.")
    return raw


def sample_sessions(*, selected_endpoint_id, nvda_pid, seconds=12.0, interval=0.25, timeout=2.0,
                    stop_requested=lambda: False, observe=None, clock=time.monotonic, sleep=time.sleep):
    """Sample during real speech; a stop callback is polled between snapshots."""
    _request(selected_endpoint_id, nvda_pid, timeout)
    require(type(seconds) in (int, float) and math.isfinite(seconds) and 0 < seconds <= MAX_SAMPLING_SECONDS,
            "Choose a finite sampling duration of at most thirty seconds.")
    require(type(interval) in (int, float) and math.isfinite(interval) and 0 < interval <= 1,
            "Choose a positive sampling interval of at most one second.")
    require(callable(stop_requested), "The owner stop probe must be callable.")
    observe = observe_sessions if observe is None else observe
    require(callable(observe), "The observation function must be callable.")
    report = _metadata(selected_endpoint_id, nvda_pid)
    report.update(kind="carr-nvda-audio-session-samples", seconds=seconds, interval=interval, snapshots=[])
    start = clock()
    deadline = start + seconds
    for _ in range(MAX_SAMPLES):
        if stop_requested():
            report["ended_by"] = "owner_stop"
            break
        remaining = deadline - clock()
        if remaining <= 0:
            report["ended_by"] = "time_bound"
            break
        report["snapshots"].append(observe(selected_endpoint_id=selected_endpoint_id, nvda_pid=nvda_pid,
                                            timeout=min(timeout, remaining)))
        _encode(report)
        if stop_requested():
            report["ended_by"] = "owner_stop"
            break
        remaining = deadline - clock()
        if remaining <= 0:
            report["ended_by"] = "time_bound"
            break
        sleep(min(interval, remaining))
    else:
        report["ended_by"] = "sample_bound"
    report.update(sample_count=len(report["snapshots"]), elapsed_seconds=max(0.0, clock() - start))
    report["actual_native"] = ("CORE_AUDIO_SESSIONS_OBSERVED" if report["snapshots"]
        and all(row.get("actual_native") == "CORE_AUDIO_SESSIONS_OBSERVED" for row in report["snapshots"])
        else "NOT_ESTABLISHED" if report["snapshots"] else "NOT_RUN")
    _encode(report)
    return report


def _stop_probe(path):
    if path is None:
        return lambda: False
    require(not os.path.lexists(path), "The owner stop file must be absent when sampling starts.")
    def stopped():
        try:
            info = path.lstat()
        except FileNotFoundError:
            return False
        require(stat.S_ISREG(info.st_mode) and info.st_size == 0,
                "The owner stop sentinel must be an empty regular file, without a symlink.")
        return True
    return stopped


def _save(path, report):
    raw = _encode(report)
    stream, primary = path.open("xb"), None
    try:
        require(stream.write(raw) == len(raw), "The audio-session report write was incomplete.")
        stream.flush()
    except BaseException as error:
        primary = error
        raise
    finally:
        _base._cleanup(primary, "Audio-session report close", stream.close)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selected-endpoint-id", required=True)
    parser.add_argument("--nvda-pid", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--stop-file", type=Path)
    parser.add_argument("--seconds", type=float, default=12.0)
    parser.add_argument("--interval", type=float, default=0.25)
    parser.add_argument("--timeout-seconds", type=float, default=2.0)
    args = parser.parse_args(argv)
    report, code = dict(schema=1, status="FAIL", kind="carr-nvda-audio-session-samples", actual_native="NOT_RUN"), 1
    try:
        _request(args.selected_endpoint_id, args.nvda_pid, args.timeout_seconds)
        stop = _stop_probe(args.stop_file)
        report.update(_metadata(args.selected_endpoint_id, args.nvda_pid),
                      kind="carr-nvda-audio-session-samples", snapshots=[])
        def retain(**request):
            report["actual_native"] = "ATTEMPTED"
            snapshot = observe_sessions(**request)
            trial = dict(report, snapshots=report["snapshots"] + [snapshot])
            # Retain complete snapshots on a later failure, reserving room for
            # a bounded diagnostic error and cleanup notes in the same file.
            require(len(_encode(trial)) <= MAX_REPORT_BYTES - 8192,
                    "Complete session samples reached the report byte bound.")
            report["snapshots"].append(snapshot)
            return snapshot
        report = sample_sessions(selected_endpoint_id=args.selected_endpoint_id, nvda_pid=args.nvda_pid,
                                 seconds=args.seconds, interval=args.interval, timeout=args.timeout_seconds,
                                 stop_requested=stop, observe=retain)
        code = 0
    except BaseException as error:
        report.update(status="INTERRUPTED" if isinstance(error, (KeyboardInterrupt, InterruptedError)) else "FAIL",
                      error=(type(error).__name__ + ": " + str(error))[:2048],
                      error_notes=[str(note)[:1024] for note in list(getattr(error, "__notes__", ()))[:5]],
                      sample_count=len(report.get("snapshots", ())), ended_by="error")
        if isinstance(error, (KeyboardInterrupt, InterruptedError)):
            code = 130
    try:
        _save(args.output, report)
    except BaseException as error:
        report.update(status="FAIL", output_error=type(error).__name__ + ": " + str(error))
        code = 1
    summary = {key: report[key] for key in ("schema", "status", "kind", "sample_count", "ended_by", "error", "output_error") if key in report}
    summary["output"] = str(args.output)
    print(json.dumps(summary, ensure_ascii=False), flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
