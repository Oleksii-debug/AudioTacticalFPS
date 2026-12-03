"""Capture one explicit Windows render endpoint through WASAPI loopback.

This acceptance helper uses only the Windows audio engine's IAudioCaptureClient
packets. It does not hook a synthesizer or NVDA, choose a default device, change
routing, or install a driver. See docs/WASAPI_CAPTURE_ACCEPTANCE.md for scope.
"""
from __future__ import annotations

import argparse
import ctypes
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import struct
import sys
import threading
import time
import traceback
import uuid

MAX_SECONDS = 180.0
MAX_AUDIO_BYTES = 64 * 1024 * 1024
MAX_PACKET_BYTES = 8 * 1024 * 1024
MAX_PACKETS = 65536
SIGNAL_THRESHOLD = 1e-5
SILENT = 2
DISCONTINUITY = 1
TIMESTAMP_ERROR = 4
BUFFER_EMPTY = 0x08890001
PCM_SUBFORMAT = "00000001-0000-0010-8000-00aa00389b71"
FLOAT_SUBFORMAT = "00000003-0000-0010-8000-00aa00389b71"


class CaptureError(RuntimeError):
    def __init__(self, message, evidence=None):
        super().__init__(message)
        self.evidence = evidence


def require(condition, message):
    if not condition:
        raise CaptureError(message)


def _limits(endpoint_id, seconds, max_bytes):
    require(type(endpoint_id) is str and endpoint_id and "\0" not in endpoint_id,
            "An explicit nonempty endpoint ID is required.")
    require(len(endpoint_id.encode("utf-16-le")) <= 2048,
            "The explicit endpoint ID exceeds the bounded UTF-16 allowance.")
    require(type(seconds) in (int, float) and math.isfinite(seconds)
            and .25 <= seconds <= MAX_SECONDS, "Capture duration must be 0.25–180 seconds.")
    require(type(max_bytes) is int and 1 <= max_bytes <= MAX_AUDIO_BYTES,
            "The audio byte bound must be 1–67108864.")


@dataclass(frozen=True)
class MixFormat:
    raw: bytes
    kind: str
    channels: int
    sample_rate: int
    bits: int
    valid_bits: int
    block_align: int
    channel_mask: int

    @classmethod
    def parse(cls, raw):
        require(type(raw) is bytes and len(raw) in (18, 40),
                "Only complete bounded WAVEFORMATEX/EXTENSIBLE descriptors are accepted.")
        tag, channels, rate, average, align, bits, extra = struct.unpack_from("<HHIIHHH", raw)
        require(len(raw) == 18 + extra and extra in (0, 22),
                "The format extension length is inconsistent.")
        valid_bits, mask = bits, 0
        if tag == 0xFFFE:
            require(extra == 22, "WAVEFORMATEXTENSIBLE requires its complete 22-byte extension.")
            valid_bits, mask = struct.unpack_from("<HI", raw, 18)
            subformat = str(uuid.UUID(bytes_le=raw[24:40]))
            require(subformat in (PCM_SUBFORMAT, FLOAT_SUBFORMAT),
                    "The negotiated subformat is neither PCM nor IEEE float.")
            kind = "pcm" if subformat == PCM_SUBFORMAT else "float"
        else:
            require(extra == 0 and tag in (1, 3), "Unsupported negotiated audio format.")
            kind = "pcm" if tag == 1 else "float"
        require(1 <= channels <= 32 and 8000 <= rate <= 384000,
                "The negotiated channel count or sample rate is outside the capture bounds.")
        require(bits in ((8, 16, 24, 32) if kind == "pcm" else (32, 64)),
                "Unsupported negotiated sample container width.")
        require(align == channels * (bits // 8) and average == rate * align,
                "The negotiated frame alignment or byte rate is inconsistent.")
        require(1 <= valid_bits <= bits and (kind == "pcm" or valid_bits == bits),
                "The negotiated valid sample width is inconsistent.")
        require(not mask or mask.bit_count() == channels,
                "The channel mask does not describe the negotiated channels.")
        return cls(raw, kind, channels, rate, bits, valid_bits, align, mask)

    def record(self):
        return dict(kind=self.kind, channels=self.channels, sample_rate=self.sample_rate,
                    container_bits=self.bits, valid_bits=self.valid_bits,
                    block_align=self.block_align, channel_mask=self.channel_mask,
                    waveformat_hex=self.raw.hex(),
                    waveformat_sha256=hashlib.sha256(self.raw).hexdigest())

    def silence(self, frames):
        # The SILENT flag makes the buffer contents undefined; unsigned 8-bit PCM
        # silence is 128, whereas signed PCM and IEEE floating point use zero.
        value = b"\x80" if self.kind == "pcm" and self.bits == 8 else b"\0"
        return value * (frames * self.block_align)

    def signal(self, data):
        require(len(data) % self.block_align == 0, "A packet is not a whole number of frames.")
        if self.kind == "float":
            values = (x[0] for x in struct.iter_unpack("<f" if self.bits == 32 else "<d", data))
            scale = 1.0
        elif self.bits == 8:
            values = (x - 128 for x in data)
            scale = 128.0
        elif self.bits == 24:
            values = (int.from_bytes(data[i:i + 3], "little", signed=True)
                      for i in range(0, len(data), 3))
            scale = float(1 << 23)
        else:
            values = (x[0] for x in struct.iter_unpack("<h" if self.bits == 16 else "<i", data))
            scale = float(1 << (self.bits - 1))
        nonzero, peak = 0, 0.0
        for value in values:
            require(math.isfinite(value), "A captured IEEE sample is non-finite.")
            if self.kind == "pcm" and self.valid_bits < self.bits:
                require(not (int(value) & ((1 << (self.bits - self.valid_bits)) - 1)),
                        "A PCM sample violates its negotiated valid-bit padding.")
            amplitude = abs(value / scale)
            nonzero += value != 0
            peak = max(peak, amplitude)
        return int(nonzero), peak


@dataclass(frozen=True)
class Packet:
    data: bytes
    frames: int
    flags: int
    device_position: int
    qpc_100ns: int


# Fixed-width types are deliberate: ctypes.c_long is 64-bit on some test hosts,
# while Windows HRESULT/LONG and DWORD remain 32-bit on x64.
HRESULT = ctypes.c_int32
U32 = ctypes.c_uint32
U64 = ctypes.c_uint64
I32 = ctypes.c_int32
I64 = ctypes.c_int64
PTR = ctypes.c_void_p
PPTR = ctypes.POINTER(PTR)


class GUID(ctypes.Structure):
    _fields_ = [("data1", U32), ("data2", ctypes.c_uint16),
                ("data3", ctypes.c_uint16), ("data4", ctypes.c_ubyte * 8)]


def _guid(value):
    return GUID.from_buffer_copy(uuid.UUID(value).bytes_le)


class _NativeWasapi:
    """One COM apartment and only this capture's counted native references."""

    def __init__(self, endpoint_id, *, data_flow=0):
        require(type(data_flow) is int and data_flow in (0, 1),
                "Capture requires one explicit eRender or eCapture flow.")
        self.data_flow = data_flow
        self.cleanup_complete = False
        self.endpoint_id = endpoint_id
        self.references = []
        self.initialized = self.started = False
        self.thread = None
        self.ole = None
        self.device = self.endpoint = self.client = self.capture = None
        self.format = None
        self.buffer_frames = 0

    def _owner(self):
        require(threading.get_ident() == self.thread, "Native capture changed its owning thread.")

    def _call(self, pointer, slot, types, args, operation, allowed=(0,)):
        self._owner()
        table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(PTR))).contents
        call = ctypes.WINFUNCTYPE(HRESULT, PTR, *types)(table[slot])
        code = int(call(pointer, *args)) & 0xFFFFFFFF
        require(code in allowed, operation + " failed: HRESULT 0x%08X" % code)
        return code

    def _owned(self, pointer, operation):
        require(bool(pointer.value), operation + " returned a null interface.")
        self.references.append(pointer)
        return pointer

    def _interface(self, pointer, slot, types, args, operation):
        result = PTR()
        self._call(pointer, slot, (*types, PPTR), (*args, ctypes.byref(result)), operation)
        return self._owned(result, operation)

    def _id(self):
        result = PTR()
        self._call(self.device, 5, (PPTR,), (ctypes.byref(result),), "IMMDevice.GetId")
        require(bool(result.value), "IMMDevice.GetId returned no ID.")
        try:
            units = ctypes.cast(result, ctypes.POINTER(ctypes.c_uint16))
            raw = bytearray()
            for index in range(1025):
                unit = int(units[index])
                if unit == 0:
                    return bytes(raw).decode("utf-16-le", errors="strict")
                require(index < 1024, "The actual endpoint ID exceeds its bound.")
                raw.extend(struct.pack("<H", unit))
            raise CaptureError("The actual endpoint ID is unterminated.")
        finally:
            self.ole.CoTaskMemFree(result)

    def _mix(self):
        result = PTR()
        self._call(self.client, 8, (PPTR,), (ctypes.byref(result),), "IAudioClient.GetMixFormat")
        require(bool(result.value), "IAudioClient.GetMixFormat returned no format.")
        try:
            prefix = ctypes.string_at(result, 18)
            extra = struct.unpack_from("<H", prefix, 16)[0]
            require(extra in (0, 22), "The native format extension exceeds the supported bound.")
            raw = ctypes.string_at(result, 18 + extra)
            MixFormat.parse(raw)
            return raw
        finally:
            self.ole.CoTaskMemFree(result)

    def snapshot(self):
        state, flow = U32(), I32()
        self._call(self.device, 6, (ctypes.POINTER(U32),),
                   (ctypes.byref(state),), "IMMDevice.GetState")
        self._call(self.endpoint, 3, (ctypes.POINTER(I32),),
                   (ctypes.byref(flow),), "IMMEndpoint.GetDataFlow")
        return dict(endpoint_id=self._id(), state=state.value, flow=flow.value,
                    format_bytes=self._mix() if self.client is not None else None)

    def audio_diagnostics(self, process_id):
        """Read-only Core Audio observations for this endpoint and one owned PID.

        Session indices are transient observations, never binary/process
        authority. No setters, notifications, default-device changes, stream
        activation or synth-buffer inspection are used by this observer.
        """
        require(type(process_id) is int and 0 < process_id <= 0xFFFFFFFF,
                "The observed audio process ID must be one positive DWORD.")
        self._owner()
        initial = len(self.references)
        record = dict(status="OBSERVING", endpoint_id=self.endpoint_id,
                      requested_process_id=process_id, sessions=[],
                      session_inventory_scope="SNAPSHOT_NOT_EXHAUSTIVE",
                      zero_matching_sessions="DOES_NOT_PROVE_ABSENCE")
        primary = None

        def interface(owner, value, name, *, activate=False, optional=False):
            iid, result = _guid(value), PTR()
            slot = 3 if activate else 0
            types = ((ctypes.POINTER(GUID), U32, PTR, PPTR) if activate
                     else (ctypes.POINTER(GUID), PPTR))
            args = ((ctypes.byref(iid), 1, None, ctypes.byref(result)) if activate
                    else (ctypes.byref(iid), ctypes.byref(result)))
            allowed = (0, 0x80004002, 0x80004001) if optional else (0,)
            hr = self._call(owner, slot, types, args, name, allowed=allowed)
            if hr:
                require(not result.value, "An unavailable diagnostic returned an owned interface.")
                return None, dict(status="UNAVAILABLE", hresult="0x%08X" % hr)
            return self._owned(result, name), None

        def scalar(owner, slot, operation):
            value = ctypes.c_float()
            self._call(owner, slot, (ctypes.POINTER(ctypes.c_float),),
                       (ctypes.byref(value),), operation)
            require(math.isfinite(value.value) and 0.0 <= value.value <= 1.0,
                    operation + " returned an invalid normalized value.")
            return float(value.value)

        def muted(owner, slot, operation):
            value = I32()
            self._call(owner, slot, (ctypes.POINTER(I32),),
                       (ctypes.byref(value),), operation)
            require(value.value in (0, 1), operation + " returned an invalid BOOL.")
            return bool(value.value)

        def meter(owner, *, activate):
            value, absent = interface(owner, "C02216F6-8C67-4B5B-9D00-D008E73E0064",
                "IMMDevice.Activate(IAudioMeterInformation)" if activate
                else "IAudioSessionControl.QueryInterface(IAudioMeterInformation)",
                activate=activate, optional=True)
            if absent is not None:
                return absent
            return dict(status="OBSERVED",
                        peak=scalar(value, 3, "IAudioMeterInformation.GetPeakValue"))

        try:
            volume, _ = interface(self.device, "5CDF2C82-841E-4546-9722-0CF74078229A",
                                  "IMMDevice.Activate(IAudioEndpointVolume)", activate=True)
            record["endpoint_volume"] = dict(
                master_volume=scalar(volume, 9, "IAudioEndpointVolume.GetMasterVolumeLevelScalar"),
                muted=muted(volume, 15, "IAudioEndpointVolume.GetMute"))
            record["endpoint_meter"] = meter(self.device, activate=True)
            manager, _ = interface(self.device, "77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F",
                                   "IMMDevice.Activate(IAudioSessionManager2)", activate=True)
            enumerator = self._interface(manager, 5, (), (),
                                        "IAudioSessionManager2.GetSessionEnumerator")
            count = I32()
            self._call(enumerator, 3, (ctypes.POINTER(I32),), (ctypes.byref(count),),
                       "IAudioSessionEnumerator.GetCount")
            require(0 <= count.value <= 64, "The audio session inventory exceeds its 64-session bound.")
            record["enumerated_sessions"] = count.value
            record["other_process_sessions"] = 0
            for index in range(count.value):
                control = self._interface(enumerator, 4, (I32,), (index,),
                                          "IAudioSessionEnumerator.GetSession")
                control2, _ = interface(control, "BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D",
                                        "IAudioSessionControl.QueryInterface(IAudioSessionControl2)")
                observed = U32()
                hr = self._call(control2, 14, (ctypes.POINTER(U32),),
                    (ctypes.byref(observed),), "IAudioSessionControl2.GetProcessId",
                    allowed=(0, 0x0889000D))  # AUDCLNT_S_NO_SINGLE_PROCESS
                if observed.value != process_id:
                    record["other_process_sessions"] += 1
                    continue
                state = I32()
                self._call(control2, 3, (ctypes.POINTER(I32),), (ctypes.byref(state),),
                           "IAudioSessionControl.GetState")
                require(state.value in (0, 1, 2), "The audio session has an unknown native state.")
                simple, _ = interface(control, "87CE5498-68D6-44E5-9215-6DA47EF883D8",
                                       "IAudioSessionControl.QueryInterface(ISimpleAudioVolume)")
                record["sessions"].append(dict(
                    enumeration_index=index, reported_process_id=observed.value,
                    attribution=("SINGLE_PROCESS" if hr == 0 else "MULTI_PROCESS_INITIAL_PID"),
                    state=state.value,
                    master_volume=scalar(simple, 4, "ISimpleAudioVolume.GetMasterVolume"),
                    muted=muted(simple, 6, "ISimpleAudioVolume.GetMute"),
                    meter=meter(control, activate=False)))
            record["matching_sessions"] = len(record["sessions"])
            record["status"] = "OBSERVED"
        except BaseException as exc:
            primary = exc
        finally:
            # These references never outlive this observation, even if reading
            # an attribute fails. The capture's earlier owners remain held.
            while len(self.references) > initial:
                pointer = self.references.pop()
                try:
                    table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(PTR))).contents
                    ctypes.WINFUNCTYPE(U32, PTR)(table[2])(pointer)
                except BaseException as cleanup:
                    if primary is None:
                        primary = cleanup
                    else:
                        primary.add_note("Read-only audio observation release also failed: " + str(cleanup))
        if primary is not None:
            record.update(status="ERROR", error=type(primary).__name__ + ": " + str(primary),
                          error_notes=list(getattr(primary, "__notes__", ())))
            if isinstance(primary, (KeyboardInterrupt, SystemExit)):
                raise primary
            raise CaptureError("Read-only Core Audio observation failed: " + str(primary), record) from primary
        return record

    def __enter__(self):
        require(sys.platform == "win32", "Actual WASAPI requires Windows.")
        require(not self.initialized and self.thread is None, "A native capture cannot be reused.")
        self.thread = threading.get_ident()
        self.ole = ctypes.WinDLL("ole32", use_last_error=True)
        self.ole.CoInitializeEx.argtypes = [PTR, U32]
        self.ole.CoInitializeEx.restype = HRESULT
        self.ole.CoUninitialize.argtypes = []
        self.ole.CoUninitialize.restype = None
        self.ole.CoTaskMemFree.argtypes = [PTR]
        self.ole.CoTaskMemFree.restype = None
        self.ole.CoCreateInstance.argtypes = [ctypes.POINTER(GUID), PTR, U32,
                                             ctypes.POINTER(GUID), PPTR]
        self.ole.CoCreateInstance.restype = HRESULT
        code = int(self.ole.CoInitializeEx(None, 0)) & 0xFFFFFFFF
        require(code in (0, 1), "CoInitializeEx failed: HRESULT 0x%08X" % code)
        self.initialized = True  # S_FALSE also requires a matching CoUninitialize.
        try:
            clsid = _guid("BCDE0395-E52F-467C-8E3D-C4579291692E")
            iid = _guid("A95664D2-9614-4F35-A746-DE8DB63617E6")
            enumerator = PTR()
            code = int(self.ole.CoCreateInstance(ctypes.byref(clsid), None, 1,
                                                ctypes.byref(iid), ctypes.byref(enumerator))) & 0xFFFFFFFF
            require(code == 0, "CoCreateInstance failed: HRESULT 0x%08X" % code)
            enumerator = self._owned(enumerator, "MMDeviceEnumerator")
            self.device = self._interface(enumerator, 5, (ctypes.c_wchar_p,),
                                          (self.endpoint_id,), "IMMDeviceEnumerator.GetDevice")
            iid = _guid("1BE09788-6894-4089-8586-9A2A6C265AC5")
            self.endpoint = self._interface(self.device, 0, (ctypes.POINTER(GUID),),
                                            (ctypes.byref(iid),), "IMMDevice.QueryInterface(IMMEndpoint)")
            state = self.snapshot()
            _same_endpoint(state, self.endpoint_id, data_flow=self.data_flow)
            iid = _guid("1CB9AD4C-DBFA-4C32-B178-C2F568A703B2")
            self.client = self._interface(self.device, 3,
                (ctypes.POINTER(GUID), U32, PTR), (ctypes.byref(iid), 1, None),
                "IMMDevice.Activate(IAudioClient)")
            self.format = MixFormat.parse(self._mix())
            native_format = ctypes.create_string_buffer(self.format.raw, len(self.format.raw))
            flags = 0x00020000 if self.data_flow == 0 else 0
            self._call(self.client, 3, (I32, U32, I64, I64, PTR, PTR),
                (0, flags, 10_000_000, 0, ctypes.cast(native_format, PTR), None),
                "IAudioClient.Initialize(shared LOOPBACK)" if flags else
                "IAudioClient.Initialize(shared eCapture)")
            frames = U32()
            self._call(self.client, 4, (ctypes.POINTER(U32),),
                       (ctypes.byref(frames),), "IAudioClient.GetBufferSize")
            require(0 < frames.value <= 2 * self.format.sample_rate,
                    "The native endpoint buffer exceeds the two-second frame bound.")
            self.buffer_frames = frames.value
            iid = _guid("C8ADBD64-E71E-48A0-A4DE-185C395CD317")
            self.capture = self._interface(self.client, 14, (ctypes.POINTER(GUID),),
                (ctypes.byref(iid),), "IAudioClient.GetService(IAudioCaptureClient)")
            return self
        except BaseException as primary:
            try:
                self.close()
            except BaseException as cleanup:
                primary.add_note("Owned native setup cleanup also failed: " + str(cleanup))
            raise

    def start(self):
        require(not self.started, "The owned capture is already started.")
        self._call(self.client, 10, (), (), "IAudioClient.Start")
        self.started = True

    def packet(self, remaining_bytes):
        count = U32()
        self._call(self.capture, 5, (ctypes.POINTER(U32),),
                   (ctypes.byref(count),), "IAudioCaptureClient.GetNextPacketSize")
        if not count.value:
            return None
        require(count.value <= self.buffer_frames, "The next packet exceeds the endpoint buffer.")
        data, frames, flags, position, qpc = PTR(), U32(), U32(), U64(), U64()
        code = self._call(self.capture, 3,
            (PPTR, ctypes.POINTER(U32), ctypes.POINTER(U32),
             ctypes.POINTER(U64), ctypes.POINTER(U64)),
            tuple(ctypes.byref(value) for value in (data, frames, flags, position, qpc)),
            "IAudioCaptureClient.GetBuffer", allowed=(0, BUFFER_EMPTY))
        if code == BUFFER_EMPTY:
            require(frames.value == 0, "An empty native buffer reported frames.")
            return None
        consumed = 0
        primary = None
        try:
            size = frames.value * self.format.block_align
            require(0 < frames.value <= self.buffer_frames,
                    "The acquired packet exceeds the endpoint frame bound.")
            require(not flags.value & ~7, "An acquired packet has unknown status flags.")
            require(size <= min(MAX_PACKET_BYTES, remaining_bytes),
                    "The acquired packet exceeds the remaining audio byte bound.")
            if flags.value & SILENT:
                payload = self.format.silence(frames.value)
            else:
                require(bool(data.value), "A non-silent native packet has no data.")
                payload = ctypes.string_at(data, size)
            consumed = frames.value
            return Packet(payload, frames.value, flags.value, position.value, qpc.value)
        except BaseException as exc:
            primary = exc
            raise
        finally:
            try:
                self._call(self.capture, 4, (U32,), (consumed,), "IAudioCaptureClient.ReleaseBuffer")
            except BaseException as cleanup:
                if primary is None:
                    raise
                primary.add_note("The acquired buffer could not be released: " + str(cleanup))

    def close(self):
        self._owner()
        errors = []
        if self.started:
            try:
                self._call(self.client, 11, (), (), "IAudioClient.Stop")
            except BaseException as exc:
                errors.append(exc)
            self.started = False
        while self.references:
            pointer = self.references.pop()
            try:
                table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(PTR))).contents
                ctypes.WINFUNCTYPE(U32, PTR)(table[2])(pointer)
            except BaseException as exc:
                errors.append(exc)
        if self.initialized:
            self.ole.CoUninitialize()
            self.initialized = False
        if errors:
            raise CaptureError("Owned WASAPI cleanup failed: " + "; ".join(str(x) for x in errors))
        self.cleanup_complete = True

    def __exit__(self, kind, primary, tb):
        try:
            self.close()
        except BaseException as cleanup:
            if primary is None:
                raise
            primary.add_note("Owned WASAPI cleanup also failed: " + str(cleanup))
        return False


def _same_endpoint(snapshot, endpoint_id, *, data_flow=0):
    require(type(data_flow) is int and data_flow in (0, 1),
            "The capture flow must be the explicit native eRender or eCapture value.")
    require(snapshot["endpoint_id"] == endpoint_id,
            "The returned endpoint ID differs from the explicitly requested ID.")
    require(snapshot["state"] == 1 and snapshot["flow"] == data_flow,
            "The explicit endpoint is inactive or has a different native data flow.")


class _WaveSink:
    def __init__(self, path, fmt):
        self.path, self.format = Path(path), fmt
        self.stream = None
        self.closed = self.finalized = False
        self.audio_bytes = 0
        self.digest = hashlib.sha256()

    def __enter__(self):
        self.stream = self.path.open("x+b", buffering=0)
        raw = self.format.raw
        prefix = b"RIFF" + struct.pack("<I", 0) + b"WAVE"
        prefix += b"fmt " + struct.pack("<I", len(raw)) + raw + b"\0" * (len(raw) % 2)
        self.fact_position = len(prefix) + 8
        prefix += b"fact" + struct.pack("<II", 4, 0)
        self.data_size_position = len(prefix) + 4
        prefix += b"data" + struct.pack("<I", 0)
        self.header = prefix
        try:
            require(self.stream.write(prefix) == len(prefix), "The WAV header write was incomplete.")
        except BaseException as primary:
            try:
                self.stream.close()
            except BaseException as cleanup:
                primary.add_note("Owned WAV close also failed: " + str(cleanup))
            raise
        return self

    def write(self, data):
        offset = 0
        while offset < len(data):
            written = self.stream.write(memoryview(data)[offset:])
            require(type(written) is int and written > 0, "The WAV write made no progress.")
            self.audio_bytes += written
            self.digest.update(data[offset:offset + written])
            offset += written

    def __exit__(self, kind, primary, tb):
        pending = primary
        try:
            if self.audio_bytes % 2:
                require(self.stream.write(b"\0") == 1, "The WAV alignment write failed.")
            expected_size = len(self.header) + self.audio_bytes + self.audio_bytes % 2
            require(self.stream.seek(0, 2) == expected_size, "The owned WAV size changed unexpectedly.")
            header = bytearray(self.header)
            struct.pack_into("<I", header, 4, expected_size - 8)
            struct.pack_into("<I", header, self.fact_position, self.audio_bytes // self.format.block_align)
            struct.pack_into("<I", header, self.data_size_position, self.audio_bytes)
            self.stream.seek(0)
            require(self.stream.write(header) == len(header), "The final WAV header write failed.")
            self.stream.flush()
            self.stream.seek(0)
            require(self.stream.read(len(header)) == header, "The owned WAV header differs after writing.")
            digest, audio = hashlib.sha256(header), hashlib.sha256()
            remaining = self.audio_bytes
            while remaining:
                block = self.stream.read(min(64 * 1024, remaining))
                require(bool(block), "The owned WAV is truncated.")
                digest.update(block)
                audio.update(block)
                remaining -= len(block)
            require(audio.hexdigest() == self.digest.hexdigest(), "The owned WAV samples changed after writing.")
            if self.audio_bytes % 2:
                require(self.stream.read(1) == b"\0", "The owned WAV padding changed.")
                digest.update(b"\0")
            require(self.stream.read(1) == b"", "The owned WAV grew beyond its admitted payload.")
            self.wav_bytes, self.wav_sha256 = expected_size, digest.hexdigest()
            self.finalized = True
        except BaseException as cleanup:
            if primary is None:
                pending = cleanup
                raise
            primary.add_note("Owned partial WAV finalization also failed: " + str(cleanup))
        finally:
            try:
                self.stream.close()
                self.closed = True
            except BaseException as cleanup:
                if pending is None:
                    raise
                pending.add_note("Owned WAV close also failed: " + str(cleanup))
        return False


def _capture_session(backend, endpoint_id, output, seconds, max_bytes, *,
                     stop=None, ready=None, clock=time.monotonic, wait=time.sleep,
                     observed_process_id=None, data_flow=0):
    """Protocol core; fake backend tests exercise this without native PASS claims."""
    require(type(data_flow) is int and data_flow in (0, 1),
            "The protocol requires one explicit native data flow.")
    _limits(endpoint_id, seconds, max_bytes)
    require(observed_process_id is None or (type(observed_process_id) is int
            and 0 < observed_process_id <= 0xFFFFFFFF),
            "The diagnostic process ID must be one positive DWORD.")
    evidence = dict(status="FAIL", capture_api=("WASAPI IAudioCaptureClient LOOPBACK"
                    if data_flow == 0 else "WASAPI IAudioCaptureClient eCapture"),
        data_flow="eRender" if data_flow == 0 else "eCapture",
        stream_flags=0x00020000 if data_flow == 0 else 0,
        endpoint_id=endpoint_id, output=str(output), maximum_seconds=seconds,
        maximum_audio_bytes=max_bytes, actual_native="NOT_ASSERTED_BY_PROTOCOL_CORE",
        physical_hearing="NOT_RUN", speaker_or_process_identity="NOT_ESTABLISHED",
        packets=[], frames=0, audio_bytes=0, nonzero_samples=0, signal_packets=0,
        silent_packets=0, discontinuities=0, timestamp_errors=0, peak_normalized=0.0)
    sink = None
    try:
        with backend:
            fmt = backend.format
            require(type(fmt) is MixFormat, "The native backend did not supply a parsed format.")
            snapshot = backend.snapshot()
            _same_endpoint(snapshot, endpoint_id, data_flow=data_flow)
            require(snapshot["format_bytes"] == fmt.raw, "The endpoint format changed before capture.")
            evidence["format"] = fmt.record()
            if hasattr(backend, "buffer_frames"):
                require(type(backend.buffer_frames) is int and 0 < backend.buffer_frames <= 2 * fmt.sample_rate,
                        "The observed native buffer size exceeds its existing frame bound.")
                evidence["native_buffer_frames"] = backend.buffer_frames
            with _WaveSink(output, fmt) as sink:
                backend.start()
                started = clock()
                deadline = started + seconds
                next_check = started
                next_audio_observation = started + 1.0

                def observe_audio(phase):
                    if observed_process_id is None:
                        return
                    rows = evidence.setdefault("audio_observations", [])
                    require(len(rows) < math.ceil(seconds) + 2,
                            "The read-only audio observation count exceeds its bound.")
                    row = dict(phase=phase, elapsed_seconds=max(0.0, clock() - started),
                               captured_frames=evidence["frames"],
                               captured_nonzero_samples=evidence["nonzero_samples"])
                    try:
                        row["native"] = backend.audio_diagnostics(observed_process_id)
                    except CaptureError as error:
                        row["native"] = error.evidence or dict(status="ERROR", error=str(error))
                        rows.append(row)
                        raise
                    rows.append(row)

                observe_audio("capture_started")
                if ready is not None:
                    ready(dict(endpoint_id=endpoint_id, format=fmt.record(),
                               capture_started=True, output=str(output)))
                while True:
                    now = clock()
                    if stop is not None and stop.is_set():
                        evidence["ended_by"] = "owner_stop"
                        break
                    if now >= deadline:
                        require(stop is None, "The duration bound expired before the owner stopped capture.")
                        evidence["ended_by"] = "duration"
                        break
                    if observed_process_id is not None and now >= next_audio_observation:
                        observe_audio("capturing")
                        next_audio_observation = now + 1.0
                    if now >= next_check:
                        current = backend.snapshot()
                        _same_endpoint(current, endpoint_id, data_flow=data_flow)
                        require(current["format_bytes"] == fmt.raw, "The endpoint format changed during capture.")
                        next_check = now + .25
                    packet = backend.packet(max_bytes - sink.audio_bytes)
                    if packet is None:
                        wait(min(.005, max(0, deadline - clock())))
                        continue
                    require(len(evidence["packets"]) < MAX_PACKETS, "The packet-count bound was exhausted.")
                    require(type(packet) is Packet and 0 < packet.frames
                            and len(packet.data) == packet.frames * fmt.block_align,
                            "The backend returned an inconsistent capture packet.")
                    require(packet.flags & ~7 == 0, "The backend returned unknown capture flags.")
                    require(len(packet.data) <= min(MAX_PACKET_BYTES, max_bytes - sink.audio_bytes),
                            "The audio byte bound was exhausted; no packet was truncated.")
                    if packet.flags & SILENT:
                        require(packet.data == fmt.silence(packet.frames),
                                "A SILENT packet was not represented as format-correct silence.")
                        nonzero, peak = 0, 0.0
                        evidence["silent_packets"] += 1
                    else:
                        nonzero, peak = fmt.signal(packet.data)
                    sink.write(packet.data)
                    evidence["frames"] += packet.frames
                    evidence["audio_bytes"] = sink.audio_bytes
                    evidence["nonzero_samples"] += nonzero
                    evidence["signal_packets"] += peak >= SIGNAL_THRESHOLD
                    evidence["peak_normalized"] = max(evidence["peak_normalized"], peak)
                    evidence["discontinuities"] += bool(packet.flags & DISCONTINUITY)
                    evidence["timestamp_errors"] += bool(packet.flags & TIMESTAMP_ERROR)
                    evidence["packets"].append(dict(frames=packet.frames, flags=packet.flags,
                        device_position=packet.device_position, qpc_100ns=packet.qpc_100ns,
                        nonzero_samples=nonzero, peak_normalized=peak,
                        payload_sha256=hashlib.sha256(packet.data).hexdigest()))
                final = backend.snapshot()
                _same_endpoint(final, endpoint_id, data_flow=data_flow)
                require(final["format_bytes"] == fmt.raw, "The endpoint format changed at capture completion.")
                evidence["capture_seconds"] = clock() - started
                observe_audio("capture_finishing")
                evidence["audio_sha256"] = sink.digest.hexdigest()
                evidence["observation_completed"] = True
                evidence["signal_requirement_met"] = bool(
                    evidence["signal_packets"] > 0 and evidence["nonzero_samples"] > 0)
                require(evidence["signal_requirement_met"],
                        "The endpoint produced no non-silent sample evidence.")
        # PASS is deliberately not assigned by this testable protocol core.
        evidence["status"] = "CAPTURED"
        evidence["cleanup"] = "OWNED_RESOURCES_CLOSED"
        evidence["native_cleanup_complete"] = getattr(backend, "cleanup_complete", False) is True
        evidence["wav_finalized_and_closed"] = sink.finalized and sink.closed
        evidence["wav_bytes"] = sink.wav_bytes
        evidence["wav_sha256"] = sink.wav_sha256
        return evidence
    except BaseException as exc:
        evidence["status"] = "FAIL"
        evidence["error"] = "%s: %s" % (type(exc).__name__, exc)
        evidence["error_notes"] = list(getattr(exc, "__notes__", ()))
        evidence["native_cleanup_complete"] = getattr(backend, "cleanup_complete", False) is True
        evidence["wav_finalized_and_closed"] = bool(sink is not None and sink.finalized and sink.closed)
        if sink is not None:
            evidence["partial_audio_bytes"] = sink.audio_bytes
            if sink.finalized and sink.closed:
                evidence["wav_bytes"], evidence["wav_sha256"] = sink.wav_bytes, sink.wav_sha256
        if evidence["native_cleanup_complete"] and evidence["wav_finalized_and_closed"]:
            evidence["cleanup"] = "OWNED_RESOURCES_CLOSED"
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        raise CaptureError("WASAPI capture did not qualify: " + str(exc), evidence) from exc


def capture_endpoint(endpoint_id, output, *, seconds=30.0,
                     max_bytes=32 * 1024 * 1024, stop=None, ready=None,
                     observed_process_id=None):
    """Synchronously capture real Windows loopback; the caller owns its thread."""
    require(sys.platform == "win32", "Actual WASAPI capture is NOT_RUN outside Windows.")
    result = _capture_session(_NativeWasapi(endpoint_id), endpoint_id, output,
                              seconds, max_bytes, stop=stop, ready=ready,
                              observed_process_id=observed_process_id)
    result["status"] = "PASS"
    result["actual_native"] = "WASAPI_CAPTURED"
    return result


class WasapiLoopbackCapture:
    """Context adapter: all COM calls and releases stay on one owned worker."""

    def __init__(self, endpoint_id, output, *, seconds=MAX_SECONDS,
                 max_bytes=32 * 1024 * 1024, observed_process_id=None):
        _limits(endpoint_id, seconds, max_bytes)
        require(observed_process_id is None or (type(observed_process_id) is int
                and 0 < observed_process_id <= 0xFFFFFFFF),
                "The diagnostic process ID must be one positive DWORD.")
        self.observed_process_id = observed_process_id
        self.endpoint_id, self.output = endpoint_id, Path(output)
        self.seconds, self.max_bytes = seconds, max_bytes
        self._stop, self._ready = threading.Event(), threading.Event()
        self._thread = None
        self.result, self.error = None, None

    def _run(self):
        try:
            diagnostics = ({} if self.observed_process_id is None else
                           {"observed_process_id": self.observed_process_id})
            self.result = capture_endpoint(self.endpoint_id, self.output, seconds=self.seconds,
                max_bytes=self.max_bytes, stop=self._stop, ready=lambda record: self._ready.set(),
                **diagnostics)
        except BaseException as exc:
            self.error = exc
        finally:
            self._ready.set()

    def __enter__(self):
        require(self._thread is None, "An owned capture context cannot be reused.")
        self._thread = threading.Thread(target=self._run, name="owned-wasapi-loopback", daemon=True)
        self._thread.start()
        if not self._ready.wait(15):
            self._stop.set()
            self._thread.join(10)
            raise CaptureError("The native capture did not become ready within its startup bound.")
        if self.error is not None:
            self._thread.join(10)
            raise self.error
        return self

    def __exit__(self, kind, primary, tb):
        self._stop.set()
        self._thread.join(10)
        problem = self.error
        if self._thread.is_alive():
            problem = CaptureError("Owned native cleanup did not finish; capture is NOT_COMPLETE.")
            self.error = problem
        if problem is not None:
            if primary is None:
                raise problem
            primary.add_note("WASAPI capture also failed: " + str(problem))
        return False

    def evidence(self):
        if self.error is not None and isinstance(self.error, CaptureError):
            return self.error.evidence or dict(status="FAIL", error=str(self.error))
        require(self.result is not None and self._thread is not None and not self._thread.is_alive(),
                "Capture evidence is incomplete while its worker is active.")
        return self.result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint-id", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--ready", type=Path)
    parser.add_argument("--seconds", type=float, default=30.0)
    parser.add_argument("--max-bytes", type=int, default=32 * 1024 * 1024)
    args = parser.parse_args(argv)
    report = dict(status="FAIL", actual_native="NOT_RUN", physical_hearing="NOT_RUN")
    code = 1
    try:
        _limits(args.endpoint_id, args.seconds, args.max_bytes)
        paths = [args.output, args.report] + ([args.ready] if args.ready is not None else [])
        resolved = [path.resolve(strict=False) for path in paths]
        require(len(set(resolved)) == len(resolved), "Capture outputs must be distinct.")
        require(all(not path.exists() and not path.is_symlink() for path in paths),
                "Capture outputs must not replace an existing file or link.")
        if sys.platform != "win32":
            report["status"] = "NOT_RUN"
            report["reason"] = "Windows WASAPI is unavailable on this platform."
            code = 77
        else:
            def ready(record):
                if args.ready is not None:
                    with args.ready.open("x", encoding="utf-8") as stream:
                        json.dump(record, stream, ensure_ascii=False, indent=2)
                        stream.write("\n")
            report = capture_endpoint(args.endpoint_id, args.output, seconds=args.seconds,
                                      max_bytes=args.max_bytes, ready=ready)
            code = 0
    except BaseException as exc:
        report = getattr(exc, "evidence", None) or report
        report["status"] = "FAIL"
        report["error"] = traceback.format_exc()
    try:
        with args.report.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
    except OSError as exc:
        print("Capture report could not be written without replacing a file: " + str(exc), file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
