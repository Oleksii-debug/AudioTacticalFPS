"""Finite D04-B qualification on an owned signed Windows audio adapter.

This opens the production DirectShow input and WinMM player against generated six-tone
stimulus. It does not record a person, change microphone consent, patch product
APIs, or establish physical hearing, dry monitoring, or D04-C acceptance.
The final verdict also requires the unchanged fixture's external cleanup.
"""
from __future__ import annotations

from argparse import ArgumentParser
from array import array
import ctypes as C
from dataclasses import asdict
from hashlib import sha256
import importlib.util
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import sys
import threading
from time import monotonic, sleep
import traceback
import wave

ROOT = Path(__file__).resolve().parents[1]
RATE = 24000
MAX_BYTES = 32 * 1024**2
ROWS = ("capture", "controls", "cancel", "reopen", "edit", "mix_export",
        "playback", "cleanup", "source")


def require(value, message):
    if not value:
        raise AssertionError(message)


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def helper(name):
    path = ROOT / "scripts" / (name + ".py")
    spec = importlib.util.spec_from_file_location("_d04_" + name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    require(Path(module.__file__).resolve() == path, "Helper source origin changed.")
    return module


def pcm(path):
    """Independent, bounded PCM16 decoding, including the complete RIFF extent."""
    path = Path(path)
    require(44 <= path.stat().st_size <= MAX_BYTES, "PCM extent exceeds the retained allowance.")
    raw = path.read_bytes()
    require(raw[:4] == b"RIFF" and raw[8:12] == b"WAVE"
            and struct.unpack_from("<I", raw, 4)[0] + 8 == len(raw), "Incomplete RIFF PCM.")
    with wave.open(str(path), "rb") as reader:
        frames, rate, channels, width = (reader.getnframes(), reader.getframerate(),
                                        reader.getnchannels(), reader.getsampwidth())
        require(reader.getcomptype() == "NONE" and width == 2 and frames > 0
                and channels in (1, 2) and rate == RATE, "Unexpected PCM geometry.")
        data = reader.readframes(frames)
        require(len(data) == frames * channels * width and not reader.readframes(1),
                "PCM frame extent differs from its header.")
    values = array("h", data)
    if sys.byteorder != "little":
        values.byteswap()
    return dict(frames=frames, sample_rate=rate, channels=channels, width=width,
                sha256=sha256(raw).hexdigest(), pcm_sha256=sha256(data).hexdigest()), data, values


def tone_proof(data, tone):
    values = array("h", data)
    if sys.byteorder != "little":
        values.byteswap()
    require(values and max(map(abs, values)) > 0, "Captured input contains no signal.")
    # Analyze the unchanged scorer at 8 kHz, as in its existing WAV decoder.
    return tone.match_tone_sequence([v / 32768 for v in values[::3]], RATE / 3, speed=1.0)


def retained_segments(path, receipt, tone):
    geometry, data, _ = pcm(path)
    require(geometry["channels"] == 1 and geometry["sha256"] == receipt["audio"]["sha256"]
            and geometry["frames"] == receipt["audio"]["frames"], "Recorded identity differs.")
    segments = receipt["segments"]
    require(len(segments) == 2 and [s["ended_by"] for s in segments] == ["paused", "stopped"],
            "The actual pause/resume take must retain two consecutive segments.")
    offset, joined, proof = 0, bytearray(), []
    for segment in segments:
        require(segment["start_frame"] == offset and segment["frames"] > 0,
                "Retained segment geometry is not consecutive.")
        chunk = data[offset * 2:(offset + segment["frames"]) * 2]
        require(len(chunk) == segment["frames"] * 2
                and sha256(chunk).hexdigest() == segment["pcm_sha256"], "Segment PCM identity changed.")
        proof.append(dict(**segment, signature=tone_proof(chunk, tone)))
        joined.extend(chunk)
        offset += segment["frames"]
    require(offset == geometry["frames"] and bytes(joined) == data, "Joined PCM differs from both segments.")
    return dict(geometry=geometry, segments=proof, exact_joined_pcm=True)


def verify_mix(master, stems):
    geometry, _, actual = pcm(master)
    require(len(stems) == 2 and geometry["channels"] == 2, "Two foreground stems are required.")
    rows, signals = [], []
    for path in stems:
        row, _, signal = pcm(path)
        require((row["frames"], row["sample_rate"], row["channels"]) ==
                (geometry["frames"], RATE, 2), "Stem geometry differs from the master.")
        require(max(map(abs, signal)) > 0, "A foreground stem is silent.")
        rows.append(row)
        signals.append(signal)
    factor = 10 ** (-3 / 20)
    maximum_error = max(abs(out - (a + b) * factor)
                        for out, a, b in zip(actual, *signals))
    peak_sum = max(abs(a + b) for a, b in zip(*signals))
    require(peak_sum < 32768 * .95 and max(map(abs, actual)) < 32768 * .95,
            "The fixture activated the safety limiter.")
    require(maximum_error <= 1, "Master is not the measured sum of both stems at minus 3 dB.")
    omitted_errors = [max(abs(out - signal * factor) for out, signal in zip(actual, channel))
                      for channel in signals]
    require(all(error > 1 for error in omitted_errors), "Both foreground stems must contribute.")
    return dict(master=geometry, stems=rows, gain_db=-3, maximum_pcm16_error=maximum_error,
                omitted_stem_errors=omitted_errors, pre_master_peak=peak_sum,
                limiter_inactive=True, all_samples_compared=len(actual))


def select_input(devices, native_rows, topology, adapter, monikers=()):
    """Join opaque identities; never infer a device from its friendly name."""
    require(len({r["endpoint_id"] for r in topology}) == len(topology), "Duplicate capture endpoint.")
    require(len({r["interface"] for r in native_rows}) == len(native_rows), "Duplicate waveIn interface.")
    owned = {r["endpoint_id"].casefold(): r for r in topology
             if r["adapter_instance_id"] == adapter and r["data_flow"] == "eCapture" and r["state"] == 1}
    matches = []
    for device in devices:
        for row in native_rows:
            same = (device.backend == "winmm" and row["interface"] == device.alternative)
            if device.backend == "dshow":
                linked = [item for item in monikers if item["alternative"] == device.alternative]
                require(len(linked) <= 1, "Duplicated exact DirectShow moniker.")
                same = len(linked) == 1 and linked[0]["wave_in_id"] == row["index"]
            if same and row["endpoint_id"].casefold() in owned:
                matches.append((device, row, owned[row["endpoint_id"].casefold()]))
    require(len(matches) == 1, "No unique production input belongs to the exact owned adapter.")
    return matches[0]


def directshow_listing(ffmpeg, output):
    """Retain the bounded, read-only production listing before route admission."""
    from carr_library.audio.capture_process import run_process
    from carr_library.audio.capture_types import AudioBudget
    from carr_library.audio.recording import parse_devices
    command = [str(ffmpeg), "-hide_banner", "-nostdin", "-list_devices", "true",
               "-f", "dshow", "-i", "dummy"]
    before = digest(ffmpeg)
    result = run_process(command, budget=AudioBudget(timeout=15, max_log_bytes=512 * 1024),
                         cancelled=lambda: False, allow_failure=True, owned_tree=True)
    report = dict(argv=command, returncode=result.returncode, executable_sha256=before,
                  actual_capture="NOT_RUN", product_exit_eligible=result.returncode in (0, 1))
    for name in ("stdout", "stderr"):
        value = getattr(result, name)
        path = output / ("directshow-listing." + name)
        path.write_bytes(value)
        report[name] = dict(path=path.name, bytes=len(value), sha256=sha256(value).hexdigest())
    try:
        report["parsed_devices"] = [asdict(item) for item in parse_devices(result.stderr)]
    except Exception:
        report["parse_failure"] = traceback.format_exc()
    report["executable_unchanged"] = digest(ffmpeg) == before
    return report


def capture_topology():
    """Use the reviewed COM owners with actual eCapture enumeration and topology."""
    endpoints = helper("windows_render_endpoints")
    require(endpoints.IS_WINDOWS and C.sizeof(endpoints.PVOID) == 8
            and C.sizeof(endpoints._GUID) == 16 and C.sizeof(endpoints._PropertyKey) == 20
            and C.sizeof(endpoints._PropVariant) == 24 and endpoints._PropVariant.value.offset == 8,
            "Native capture inventory requires the reviewed Windows x64 property ABI.")
    class CaptureNative(endpoints._Native):
        def row(self, enumerator, device):
            state = self.state(device)
            endpoint_id = self.string("IMMDevice.GetId", lambda out:
                self.call(device, 5, [C.POINTER(endpoints.PVOID)], out))
            with self.pointer("IMMEndpoint.QueryInterface", lambda out:
                    self.call(device, 0, [C.POINTER(endpoints._GUID), C.POINTER(endpoints.PVOID)],
                              C.byref(endpoints.IID_ENDPOINT), out)) as endpoint:
                flow = endpoints.HRESULT()
                endpoints._hr(self.call(endpoint, 3, [C.POINTER(endpoints.HRESULT)], C.byref(flow)),
                              "IMMEndpoint.GetDataFlow")
                require(flow.value == 1, "The selected input is not eCapture.")
            with self.pointer("IMMDevice.Activate(IDeviceTopology)", lambda out:
                    self.call(device, 3, [C.POINTER(endpoints._GUID), endpoints.DWORD, endpoints.PVOID,
                                         C.POINTER(endpoints.PVOID)],
                              C.byref(endpoints.IID_TOPOLOGY), 23, None, out)) as topology:
                count = endpoints.DWORD()
                endpoints._hr(self.call(topology, 3, [C.POINTER(endpoints.DWORD)], C.byref(count)),
                              "GetConnectorCount")
                require(count.value == 1, "Capture topology must have one connector.")
                with self.pointer("IDeviceTopology.GetConnector", lambda out:
                        self.call(topology, 4, [endpoints.DWORD, C.POINTER(endpoints.PVOID)], 0, out)) as connector:
                    adapter_id = self.string("IConnector.GetDeviceIdConnectedTo", lambda out:
                        self.call(connector, 10, [C.POINTER(endpoints.PVOID)], out))
            with self.pointer("IMMDeviceEnumerator.GetDevice", lambda out:
                    self.call(enumerator, 5, [C.c_wchar_p, C.POINTER(endpoints.PVOID)], adapter_id, out)) as adapter:
                require(self.string("Adapter.GetId", lambda out:
                        self.call(adapter, 5, [C.POINTER(endpoints.PVOID)], out)) == adapter_id,
                        "Capture adapter identity changed.")
                with self.pointer("Adapter.OpenPropertyStore", lambda out:
                        self.call(adapter, 4, [endpoints.DWORD, C.POINTER(endpoints.PVOID)], 0, out)) as properties:
                    instance = self.instance_id(properties)
            require(self.state(device) == state, "Capture endpoint state changed.")
            return dict(endpoint_id=endpoint_id, adapter_device_id=adapter_id,
                        adapter_instance_id=instance, data_flow="eCapture", state=state, connector_count=1)

        def snapshot(self, enumerator):
            rows = []
            with self.pointer("EnumAudioEndpoints(eCapture)", lambda out:
                    self.call(enumerator, 3, [endpoints.HRESULT, endpoints.DWORD,
                                             C.POINTER(endpoints.PVOID)], 1, 1, out)) as collection:
                count = endpoints.DWORD()
                endpoints._hr(self.call(collection, 3, [C.POINTER(endpoints.DWORD)], C.byref(count)), "GetCount")
                require(count.value <= endpoints.MAX_ENDPOINTS, "Capture inventory exceeds its bound.")
                for index in range(count.value):
                    with self.pointer("IMMDeviceCollection.Item", lambda out:
                            self.call(collection, 4, [endpoints.DWORD, C.POINTER(endpoints.PVOID)], index, out)) as device:
                        rows.append(self.row(enumerator, device))
            require(len({row["endpoint_id"] for row in rows}) == len(rows), "Duplicate capture endpoint.")
            observed = sorted(rows, key=lambda row: row["endpoint_id"])
            self.observations.append(observed)
            return observed

    outcome = {}
    def observe():
        try:
            owner = CaptureNative(endpoints._system_library(), timeout=10)
            owner.observations = []
            rows = owner.observe()
            require(len(owner.observations) == 2 and owner.observations == [rows, rows],
                    "Both complete MMDevice capture observations are required.")
            outcome["observations"] = owner.observations
        except BaseException as exc:
            outcome["error"] = exc
    worker = threading.Thread(target=observe, name="d04-capture-topology", daemon=True)
    worker.start()
    worker.join(12)
    require(not worker.is_alive(), "Capture topology worker did not retire; stop this probe.")
    if "error" in outcome:
        raise outcome["error"]
    return outcome["observations"]


def wavein_inventory(tone):
    from carr_library.audio import windows_recording
    dll = windows_recording._api()
    observations = []
    deadline = monotonic() + 10
    for _ in range(2):
        rows = []
        for interface, (index, name) in windows_recording._devices(dll, lambda: monotonic() >= deadline).items():
            size = C.c_size_t()
            require(dll.waveInMessage(C.c_void_p(index), tone.DRV_QUERYFUNCTIONINSTANCEIDSIZE,
                                     C.addressof(size), 0) == 0, "waveIn endpoint size query failed.")
            require(4 <= size.value <= 4096 and size.value % 2 == 0, "Invalid waveIn endpoint size.")
            buffer = C.create_string_buffer(size.value)
            C.memset(C.addressof(buffer), 0xff, size.value)
            require(dll.waveInMessage(C.c_void_p(index), tone.DRV_QUERYFUNCTIONINSTANCEID,
                                     C.addressof(buffer), size.value) == 0, "waveIn endpoint query failed.")
            rows.append(dict(index=index, name=name, interface=interface,
                             endpoint_id=tone.endpoint_text(buffer.raw)))
        require(monotonic() < deadline, "waveIn endpoint discovery exceeded its time budget.")
        observations.append(rows)
    require(observations[0] == observations[1], "The complete waveIn inventory changed during binding.")
    return observations


def directshow_inventory():
    """Resolve actual moniker/WaveInID; never substitute a friendly-name match.

    Microsoft documents WaveInID as VT_I4 and the corresponding waveIn index.
    FFmpeg's dshow_cycle_devices replaces moniker ':' with '_' in its alternative
    name. Both complete observations retain the original display name as well.
    """
    endpoints = helper("windows_render_endpoints")
    outcome = {}
    def observe():
        owner = None
        initialized = False
        primary = None
        try:
            owner = endpoints._Native(endpoints._system_library(), timeout=10)
            status = owner.library.CoInitializeEx(None, 0)
            initialized = status >= 0
            endpoints._hr(status, "CoInitializeEx DirectShow inventory")
            require(status in (0, 1), "Unexpected COM initialization result.")
            create = endpoints._GUID.parse("62be5d10-60eb-11d0-bd3b-00a0c911ce86")
            create_iid = endpoints._GUID.parse("29840822-5b84-11d0-bd3b-00a0c911ce86")
            category = endpoints._GUID.parse("33d9a762-90c8-11d0-bd43-00a0c911ce86")
            bag_iid = endpoints._GUID.parse("55272a00-42cb-11ce-8135-00aa004bb851")
            owner.library.CreateBindCtx.argtypes = [endpoints.DWORD, C.POINTER(endpoints.PVOID)]
            owner.library.CreateBindCtx.restype = endpoints.HRESULT
            automation = C.WinDLL("oleaut32.dll", winmode=0x0800)
            automation.VariantClear.argtypes = [C.POINTER(endpoints._PropVariant)]
            automation.VariantClear.restype = endpoints.HRESULT
            observations = []
            with owner.pointer("CoCreateInstance SystemDeviceEnum", lambda out:
                    owner.library.CoCreateInstance(C.byref(create), None, 1, C.byref(create_iid), out)) as devices:
                for _ in range(2):
                    rows = []
                    with owner.pointer("CreateClassEnumerator AudioInputDeviceCategory", lambda out:
                            owner.call(devices, 3, [C.POINTER(endpoints._GUID), C.POINTER(endpoints.PVOID),
                                                   endpoints.DWORD], C.byref(category), out, 0)) as enumerator:
                        for _ in range(129):
                            moniker, fetched = endpoints.PVOID(), endpoints.DWORD()
                            primary_moniker = None
                            try:
                                status = owner.call(enumerator, 3, [endpoints.DWORD, C.POINTER(endpoints.PVOID),
                                    C.POINTER(endpoints.DWORD)], 1, C.byref(moniker), C.byref(fetched))
                                if status == 1:
                                    require(not moniker.value and fetched.value == 0, "Invalid end of moniker enumeration.")
                                    break
                                endpoints._hr(status, "IEnumMoniker.Next")
                                require(status == 0 and moniker.value and fetched.value == 1 and len(rows) < 128,
                                        "DirectShow inventory exceeds its complete bounded extent.")
                                with owner.pointer("CreateBindCtx", lambda out:
                                        owner.library.CreateBindCtx(0, out)) as bind:
                                    display = owner.string("IMoniker.GetDisplayName", lambda out:
                                        owner.call(moniker, 20, [endpoints.PVOID, endpoints.PVOID,
                                            C.POINTER(endpoints.PVOID)], bind, None, out))
                                with owner.pointer("IMoniker.BindToStorage", lambda out:
                                        owner.call(moniker, 9, [endpoints.PVOID, endpoints.PVOID,
                                            C.POINTER(endpoints._GUID), C.POINTER(endpoints.PVOID)],
                                            None, None, C.byref(bag_iid), out)) as bag:
                                    value, primary_variant = endpoints._PropVariant(), None
                                    try:
                                        endpoints._hr(owner.call(bag, 3, [C.c_wchar_p,
                                            C.POINTER(endpoints._PropVariant), endpoints.PVOID],
                                            "WaveInID", C.byref(value), None), "IPropertyBag.Read WaveInID")
                                        require(value.vt == 3, "WaveInID is not its documented VT_I4.")
                                        wave_in_id = C.c_int32.from_address(C.addressof(value) + 8).value
                                        require(0 <= wave_in_id < 128, "WaveInID is outside native inventory bounds.")
                                    except BaseException as exc:
                                        primary_variant = exc
                                        raise
                                    finally:
                                        endpoints._cleanup(primary_variant, "WaveInID VARIANT cleanup", lambda:
                                            endpoints._hr(automation.VariantClear(C.byref(value)), "VariantClear"))
                                rows.append(dict(moniker=display, alternative=display.replace(":", "_"),
                                                 wave_in_id=wave_in_id))
                            except BaseException as exc:
                                primary_moniker = exc
                                raise
                            finally:
                                if moniker.value:
                                    endpoints._cleanup(primary_moniker, "Moniker cleanup", lambda: owner.release(moniker))
                    require(len({row["alternative"] for row in rows}) == len(rows), "Duplicated moniker identity.")
                    observations.append(rows)
            require(observations[0] == observations[1], "DirectShow moniker inventory changed during observation.")
            outcome["observations"] = observations
        except BaseException as exc:
            primary = exc
            outcome["error"] = exc
        finally:
            if initialized:
                try:
                    endpoints._cleanup(primary, "DirectShow COM apartment cleanup", owner.library.CoUninitialize)
                except BaseException as exc:
                    outcome["error"] = exc
    worker = threading.Thread(target=observe, name="d04-directshow-monikers", daemon=True)
    worker.start()
    worker.join(12)
    require(not worker.is_alive(), "DirectShow observation owner did not retire; stop this probe.")
    if "error" in outcome:
        raise outcome["error"]
    return outcome["observations"]


def query_input_formats(index):
    """Read-only WAVE_FORMAT_QUERY diagnostics; this never opens a microphone."""
    from carr_library.audio import windows_recording
    dll = windows_recording._api()
    rows = []
    for rate in (16000, 24000, 44100, 48000):
        for channels in (1, 2):
            width = channels * 2
            fmt = windows_recording._WAVEFORMATEX(1, channels, rate, rate * width, width, 16, 0)
            code = int(dll.waveInOpen(None, index, C.byref(fmt), 0, 0, 1))
            rows.append(dict(sample_rate=rate, channels=channels, pcm_bits=16,
                             flags="WAVE_FORMAT_QUERY", result=code))
    return rows


def observe_consent():
    import winreg
    rows = []
    locations = ((winreg.HKEY_CURRENT_USER, "HKCU", r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"),
                 (winreg.HKEY_CURRENT_USER, "HKCU", r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone\NonPackaged"),
                 (winreg.HKEY_LOCAL_MACHINE, "HKLM", r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"),
                 (winreg.HKEY_LOCAL_MACHINE, "HKLM", r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone\NonPackaged"),
                 (winreg.HKEY_LOCAL_MACHINE, "HKLM", r"Software\Policies\Microsoft\Windows\AppPrivacy"))
    for hive, label, key in locations:
        row = dict(hive=label, key=key, values={})
        try:
            with winreg.OpenKey(hive, key, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as handle:
                for name in ("Value", "LetAppsAccessMicrophone", "LetDesktopAppsAccessMicrophone"):
                    try:
                        value, kind = winreg.QueryValueEx(handle, name)
                        row["values"][name] = dict(value=value, kind=kind)
                    except FileNotFoundError:
                        pass
        except FileNotFoundError:
            row["absent"] = True
        rows.append(row)
    return dict(observations=rows, changes="NOT_RUN", authorization="owned generated stimulus only")


class CaptureWorker:
    def __init__(self, service, device):
        from carr_library.audio.recording import RecordingOptions
        self.stop, self.cancel, self.pause = threading.Event(), threading.Event(), threading.Event()
        self.states, self.progress, self.result, self.error = [], [], None, None
        def capture():
            try:
                self.result = service.capture(device.id, title="D04 owned generated input",
                    options=RecordingOptions(max_seconds=60, sample_rate=RATE, channels=1, max_bytes=MAX_BYTES),
                    stop_requested=self.stop.is_set, cancelled=self.cancel.is_set,
                    pause_requested=self.pause.is_set, progress=self.progress.append,
                    state_changed=lambda state: self.states.append(asdict(state)))
            except BaseException as exc:
                self.error = exc
        self.thread = threading.Thread(target=capture, name="d04-production-capture", daemon=True)

    def start(self):
        self.thread.start()
        return self

    def wait(self, predicate, *, seconds=20):
        deadline = monotonic() + seconds
        while monotonic() < deadline:
            if self.error is not None:
                raise self.error
            if predicate():
                return
            require(self.thread.is_alive(), "Capture returned before the requested native control settled.")
            sleep(.02)
        raise TimeoutError("Actual capture/control progress exceeded its finite allowance.")

    def retire(self):
        self.cancel.set()
        self.pause.clear()
        self.thread.join(12)
        require(not self.thread.is_alive(), "The actual capture worker has not retired.")


def player_wait(player, state, *, seconds=15):
    deadline = monotonic() + seconds
    while monotonic() < deadline:
        status = player.status()
        require(status.state not in ("error", "unavailable"), "Actual player failed: " + str(status.error))
        if status.state == state:
            return status.to_dict()
        sleep(.02)
    raise TimeoutError("Native playback did not reach " + state)


def exercise_capture(service, device, player, output_id, stimulus, report):
    from carr_library.audio.capture_types import AudioCancelled
    from carr_library.operations import ResourceBroker
    workers = []
    try:
        # Start the deterministic render before opening the virtual capture pin.
        # This isolates whether an idle virtual cable caused the prior -5 exit.
        report["capture_probe_order"] = "playback_before_each_capture_open"
        player.play(stimulus, device_id=output_id)
        player_wait(player, "playing")
        first = CaptureWorker(service, device).start()
        workers.append(first)
        first.wait(lambda: first.progress and first.progress[-1] > 0)
        first.wait(lambda: first.progress[-1] >= 9)
        first.pause.set()
        first.wait(lambda: first.states[-1]["state"] == "paused")
        player.stop()
        paused = dict(first.states[-1])
        paths = sorted(service.root.glob(".pending-recording-*/segment-*.wav"))
        require(len(paths) == 1, "Pause must retain exactly its first actual segment.")
        before = {str(path): (path.stat().st_size, digest(path)) for path in paths}
        progress = first.progress[-1]
        sleep(.35)
        require(first.states[-1] == paused and first.progress[-1] == progress
                and before == {str(path): (path.stat().st_size, digest(path)) for path in paths},
                "Pause did not retain stable frames and exact segment bytes.")
        recording_count = sum(row["state"] == "recording" for row in first.states)
        player.play(stimulus, device_id=output_id)
        player_wait(player, "playing")
        first.pause.clear()
        first.wait(lambda: sum(row["state"] == "recording" for row in first.states) > recording_count)
        first.wait(lambda: first.progress[-1] >= paused["frames"] / RATE + 9)
        first.stop.set()
        first.thread.join(15)
        player.stop()
        require(not first.thread.is_alive(), "Stopped capture did not retire.")
        if first.error is not None:
            raise first.error
        take = first.result
        require(take and take["completion"] == "stopped" and not take["monitoring"]["enabled"],
                "Native stop did not publish the explicit unmonitored take.")
        report["controls"] = dict(status="PASS", states=first.states, progress=first.progress,
            paused=paused, stable_segment=before, completion=take["completion"], exact_pause_bytes=True)
        paths = [Path(take["path"]), service.root / (take["id"] + ".json")]
        preserved = {str(path): digest(path) for path in paths}
        previous = service.list()
        player.play(stimulus, device_id=output_id)
        player_wait(player, "playing")
        second = CaptureWorker(service, device).start()
        workers.append(second)
        second.wait(lambda: second.progress and second.progress[-1] > 0)
        second.wait(lambda: second.progress[-1] >= 1)
        second.cancel.set()
        second.thread.join(15)
        player.stop()
        require(not second.thread.is_alive() and isinstance(second.error, AudioCancelled)
                and second.result is None, "Actual cancellation did not raise AudioCancelled.")
        broker = ResourceBroker.for_app(service.library_root)
        require(service.list() == previous and preserved == {str(path): digest(path) for path in paths}
                and not broker.snapshot()["leases"]
                and not list(service.root.glob(".pending-recording-*")),
                "Cancellation changed a retained take or left a capture reservation.")
        report["cancel"] = dict(status="PASS", exception=type(second.error).__name__,
            progress=second.progress, preserved_sha256=preserved, no_new_take=True, leases=[])
        return take
    finally:
        failures = []
        for worker in workers:
            try:
                worker.retire()
            except BaseException as exc:
                failures.append(repr(exc))
        try:
            player.stop()
        except BaseException as exc:
            failures.append(repr(exc))
        report["capture_worker_cleanup"] = dict(status="FAIL" if failures else "PASS",
            failures=failures, retired=all(not worker.thread.is_alive() for worker in workers))
        require(not failures, "Capture cleanup failed: " + repr(failures))


def edit_and_export(take, project, ffmpeg, broker):
    from carr_library.audio.clips import ClipEditor
    from carr_library.audio.production import render_project
    original = digest(take["path"])
    script = "[output format=mp3 sample_rate=24000 stems=true]\n[master mix=1]\n[master-effect gain gain_db=-3]\n[duration 9]\n"
    editor = ClipEditor(script, project)
    added = editor.apply(dict(action="add", scene_id=editor.plan.scenes[0].id,
        source=take["path"], source_sha256=original, values=dict(track="microphone", duration=9)))
    editor = ClipEditor(added["script"], project)
    edited = editor.apply(dict(action="edit", clip_id=added["clip_id"],
        values=dict(trim_start=.125, duration=8.5, gain_db=-6)))
    editor = ClipEditor(edited["script"], project)
    second = editor.apply(dict(action="add", scene_id=editor.plan.scenes[0].id,
        source=take["path"], source_sha256=original,
        values=dict(track="sfx", trim_start=.125, duration=8.5, gain_db=-12)))
    editor = ClipEditor(second["script"], project)
    save(project / "typed-plan.json", editor.plan.to_dict())
    (project / "production.txt").write_text(editor.script, encoding="utf-8")
    result = render_project(editor.plan, project, engine=None, ffmpeg=ffmpeg, broker=broker)
    directory = Path(result["manifest"]).parent
    stems = [directory / name for name, label in result["stem_labels"].items()
             if label in ("Clip track: microphone (pre-master)", "Clip track: sfx (pre-master)")]
    proof = verify_mix(directory / "master.wav", stems)
    require(result["frames"] == 9 * RATE and result["status"] == "complete"
            and Path(result["output"]).suffix == ".mp3" and Path(result["output"]).stat().st_size > 0,
            "WAV/MP3 production did not complete with its exact duration.")
    for row in result["files"]:
        require(digest(directory / row["name"]) == row["sha256"], "Production manifest identity changed.")
    reopened = ClipEditor(editor.script, project)
    resumed = render_project(reopened.plan, project, engine=None, ffmpeg=ffmpeg, broker=broker)
    require(resumed == result and digest(take["path"]) == original and not broker.snapshot()["leases"],
            "Reopened typed production changed its original input or accepted output.")
    return (dict(status="PASS", added=added["clip_id"], edited=edited["clip_id"],
                 source_sha256=original, source_unchanged=True, plan=editor.plan.to_dict()),
            dict(status="PASS", measurements=proof, result=result, reopened_exact=True), directory / "master.wav")


def source_identity(expected):
    def git(*args):
        return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=ROOT, timeout=15,
                                       text=True, encoding="utf-8").strip()
    require(git("rev-parse", "HEAD") == expected, "Wrong exact product source revision.")
    require(not git("diff", "HEAD", "--name-only"), "Tracked source changed in the qualification checkout.")
    paths = (Path(__file__), ROOT / "scripts/test_res04_native_input_qualification.py",
             ROOT.parent / ".github/workflows/res04-native-input-qualification.yml",
             ROOT / "scripts/prepare_nvda_acceptance.ps1", ROOT / "scripts/windows_nvda_player_smoke.py",
             ROOT / "scripts/windows_nvda_reader_smoke.py", ROOT / "scripts/prepare_nvda_portable.py",
             ROOT / "scripts/wdk_devcon.ps1",
             ROOT / "scripts/windows_render_endpoints.py", ROOT / "scripts/windows_wasapi_capture.py",
             ROOT / "scripts/nvda_render_capture.py", ROOT / "packaging/windows-cp311.lock",
             ROOT / "packaging/windows-sync-test-cp311.lock")
    return dict(commit=expected, tree=git("rev-parse", "HEAD^{tree}"),
                source_tree=git("rev-parse", "HEAD:carr-library/src"),
                files={str(path.relative_to(ROOT.parent)): digest(path) for path in paths})


def observed_worker_failure(exc):
    from carr_library.audio.capture_process import AudioWorkerExit
    from carr_library.audio.recording import DirectShowStartError
    outer = type(exc)
    if outer not in (AudioWorkerExit, DirectShowStartError):
        return None
    cause = exc.__cause__ if outer is DirectShowStartError else exc
    if type(cause) is not AudioWorkerExit:
        return None
    details = getattr(cause, "diagnostic_exit_receipt", None)
    if details is None:
        return None
    code = cause.returncode
    signed = code - 2**32 if 2**31 <= code < 2**32 else code
    return dict(error_kind=outer.__name__, native_returncode=code,
                signed_returncode=signed, stopped=cause.stopped, **details)


def loaded_modules():
    rows = {}
    for name, module in tuple(sys.modules.items()):
        if name == "bootstrap" or name.startswith(("bootstrap.", "carr_library")):
            path = getattr(module, "__file__", None)
            if path is not None:
                path = Path(path).resolve(strict=True)
                require(path.is_relative_to(ROOT) and path.suffix == ".py", "Product module is not exact checkout source.")
                rows[name] = dict(path=str(path.relative_to(ROOT.parent)), sha256=digest(path))
    return rows


def run(args):
    report = dict(schema="res04-native-input/1", status="FAIL", source_commit=args.source_commit,
        criteria={name: "NOT_RUN" for name in ROWS}, failures=[], cleanup_failures=[],
        physical_microphone="NOT_RUN", manual_listening="NOT_RUN", manual_nvda="NOT_RUN",
        physical_keyboard="NOT_RUN", dry_monitoring="NOT_RUN", d04_c="NOT_RUN")
    args.output.mkdir(parents=True, exist_ok=False)
    destination = args.output / "result.json"
    player = broker = capture = None
    try:
        require(sys.platform == "win32" and sys.flags.isolated and sys.dont_write_bytecode,
                "Run this actual Windows qualifier with Python -I -B.")
        sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
        support = helper("windows_nvda_reader_smoke")
        tone = helper("windows_nvda_player_smoke")
        receipt, runner_temp, _ = support.admit_owned_runtime(args.receipt, args.source_commit)
        report["fixture"] = receipt
        report["before"] = source_identity(args.source_commit)
        report["consent"] = observe_consent()
        from carr_library.audio.recording import RecordingService
        from carr_library.audio.player import WavePlayer
        from carr_library.audio.runtime import FFMPEG_WINDOWS_SHA256, verify_runtime
        from carr_library.operations import ResourceBroker
        require(digest(args.ffmpeg) == FFMPEG_WINDOWS_SHA256, "Unpinned export runtime.")
        report["ffmpeg"] = verify_runtime(args.ffmpeg.parent)
        endpoint = support.selected_render_endpoint(receipt)
        require(endpoint is not None, "The owned adapter needs its exact WASAPI output.")
        output_binding = tone.observe_player_device(endpoint["endpoint_id"])
        report["output_binding"] = output_binding
        output_id = output_binding["selected"]["index"]
        stimulus = args.output / "generated-six-tone.wav"
        report["stimulus"] = tone.write_source(stimulus)
        private = args.output / "private-library"
        private.mkdir()
        broker = ResourceBroker.for_app(private)
        player = WavePlayer()
        require(player.backend == "Windows WinMM waveOut", "Production playback backend changed.")
        (args.output / "isolated-profile").mkdir()
        with support.isolated_product_locations(args.output / "isolated-profile"):
            service = RecordingService(private, ffmpeg=args.ffmpeg, broker=broker)
            report["directshow_listing"] = directshow_listing(args.ffmpeg, args.output)
            require(report["directshow_listing"]["executable_unchanged"], "Listing runtime changed.")
            topology = capture_topology()
            report["capture_topology_observations"] = topology
            inventory = wavein_inventory(tone)
            report["wavein_observations"] = inventory
            monikers = directshow_inventory()
            report["directshow_observations"] = monikers
            devices = service.devices()
            report["production_discovered_devices"] = [asdict(item) for item in devices]
            device, native, selected = select_input(devices, inventory[0], topology[0],
                                                    endpoint["adapter_instance_id"], monikers[0])
            report["input_binding"] = dict(environment=dict(backend="dshow", ffmpeg=str(args.ffmpeg),
                product_api_patches=False), discovered=[asdict(item) for item in devices],
                topology_observations=topology, topology_observation_passes=len(topology),
                wavein_observations=inventory, directshow_observations=monikers,
                selected_device=asdict(device), native=native, selected_endpoint=selected)
            report["native_format_queries"] = query_input_formats(native["index"])
            require(device.backend == "dshow", "The declared production DirectShow route was not discovered.")
            take = exercise_capture(service, device, player, output_id, stimulus, report)
            proof = retained_segments(Path(take["path"]), take, tone)
            require(capture_topology() == topology and wavein_inventory(tone) == inventory
                    and directshow_inventory() == monikers,
                    "Input topology, moniker or interface changed after actual capture.")
            report["capture"] = dict(status="PASS", take=take, proof=proof,
                                     native_backend=device.backend, topology_unchanged=True)
            report["criteria"].update(capture="PASS", controls="PASS", cancel="PASS")
            reopened = RecordingService(private, broker=broker).get(take["id"])
            require(reopened == take, "Fresh RecordingService could not verify the actual saved take.")
            report["reopen"] = dict(status="PASS", take=reopened)
            report["criteria"]["reopen"] = "PASS"
            project = args.output / "production"
            project.mkdir()
            report["edit"], report["mix_export"], master = edit_and_export(take, project, args.ffmpeg, broker)
            report["criteria"].update(edit="PASS", mix_export="PASS")
            capture = support.create_render_capture(receipt, args.output / "export-playback-loopback.wav")
            try:
                with capture:
                    player.play(master, device_id=output_id)
                    active = player_wait(player, "playing")
                    completed = player_wait(player, "completed")
                    require(completed["position_frames"] == 9 * RATE and completed["buffered_bytes"] == 0,
                            "Export playback did not consume the exact master frames.")
            finally:
                report["loopback"] = capture.evidence()
            samples, rate, descriptor = tone.captured_mono(capture.path, support)
            proof = tone.match_tone_sequence(samples, rate, speed=1.0)
            report["playback"] = dict(status="PASS", active=active, completed=completed,
                signature=proof, format=descriptor, master_sha256=digest(master),
                loopback_sha256=digest(capture.path), endpoint_id=endpoint["endpoint_id"])
            report["criteria"]["playback"] = "PASS"
        report["after"] = source_identity(args.source_commit)
        require(report["before"] == report["after"], "Qualification source changed during native execution.")
        report["product_modules"] = loaded_modules()
        report["criteria"]["source"] = "PASS"
    except BaseException as exc:
        observation = observed_worker_failure(exc)
        if observation is not None:
            report["owned_worker_exit_observation"] = observation
        report["failures"].append(traceback.format_exc())
        print(traceback.format_exc(), flush=True)
    finally:
        if player is not None:
            try:
                player.close()
                report["player_cleanup"] = player.status().to_dict()
                require(player.status().state == "closed", "Actual player owner has not closed.")
            except BaseException:
                report["cleanup_failures"].append(traceback.format_exc())
        if broker is not None:
            try:
                report["broker_after"] = broker.snapshot()
                require(not report["broker_after"]["leases"], "Native qualification leaked a resource lease.")
            except BaseException:
                report["cleanup_failures"].append(traceback.format_exc())
        if not report["failures"] and not report["cleanup_failures"]:
            report["criteria"]["cleanup"] = "PENDING_SIGNED_FIXTURE_CLEANUP"
            report["status"] = "NATIVE_PASS_PENDING_SIGNED_FIXTURE_CLEANUP"
        save(destination, report)
    return 0 if report["status"] == "NATIVE_PASS_PENDING_SIGNED_FIXTURE_CLEANUP" else 1


def finalize(args):
    path = args.output / "result.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    try:
        require(report["status"] == "NATIVE_PASS_PENDING_SIGNED_FIXTURE_CLEANUP"
                and not report["failures"] and not report["cleanup_failures"], "Primary native qualification did not pass.")
        audio = json.loads((args.receipt.parent / "nvda-audio.json").read_text(encoding="utf-8-sig"))
        require(audio["status"] == audio["cleanup"] == "PASS"
                and audio["run_id"] == os.environ["GITHUB_RUN_ID"]
                and audio["run_attempt"] == os.environ["GITHUB_RUN_ATTEMPT"]
                and audio["device_ids"] == report["fixture"]["audio_endpoint"]["device_ids"],
                "Owned signed fixture did not pass exact cleanup.")
        require(audio["loopback_registry"]["cleanup"] == "PASS", "Owned loopback registry cleanup failed.")
        quiescence = json.loads((args.receipt.parent / "audio-service-quiescence.json").read_text(encoding="utf-8-sig"))
        require(quiescence["status"] == "PASS" and not quiescence["errors"]
                and all(row["restored"] for row in quiescence["after"]), "Audio services did not restore their original states.")
        report["audio_service_quiescence"] = quiescence
        require(source_identity(args.source_commit) == report["before"] == report["after"],
                "Final source postflight differs from the actual source run.")
        for row in report["product_modules"].values():
            require(digest(ROOT.parent / row["path"]) == row["sha256"], "Imported product source changed.")
        contracts = json.loads((args.receipt.parent / "source-contracts.json").read_text(encoding="utf-8"))
        require(contracts["status"] == "PASS" and contracts["tests"] == 13
                and contracts["skipped"] == contracts["errors"] == contracts["failures"] == 0,
                "Source contracts did not pass completely.")
        report["source_contracts"] = contracts
        report["source_contracts"]["console_sha256"] = digest(args.receipt.parent / "source-contracts.txt")
        report["fixture_cleanup"] = audio
        report["criteria"]["cleanup"] = "PASS"
        require(set(report["criteria"]) == set(ROWS) and set(report["criteria"].values()) == {"PASS"},
                "The complete original nine-row criterion did not pass.")
        report["status"] = "PASS"
    except BaseException:
        report["cleanup_failures"].append(traceback.format_exc())
        report["status"] = "FAIL"
    save(path, report)
    print(json.dumps({key: report[key] for key in ("status", "criteria", "failures", "cleanup_failures")}), flush=True)
    return 0 if report["status"] == "PASS" else 1


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ffmpeg", type=Path)
    parser.add_argument("--finalize", action="store_true")
    args = parser.parse_args(argv)
    args.receipt, args.output = args.receipt.resolve(), args.output.resolve()
    if not args.finalize:
        require(args.ffmpeg is not None, "Select the pinned export runtime explicitly.")
        args.ffmpeg = args.ffmpeg.resolve(strict=True)
    return finalize(args) if args.finalize else run(args)


if __name__ == "__main__":
    raise SystemExit(main())
