"""Read native audio state without creating a stream or changing audio settings.

This diagnostic accompanies an already owned NVDA process. It is not audio
acceptance: process/session membership, volume and mute observations cannot
replace real non-silent WASAPI packets. Only the explicitly supplied endpoint
is inspected. No default endpoint, playback, capture or volume setter is used.
"""
from __future__ import annotations

import ctypes
from hashlib import sha256
import math
from pathlib import Path
import sys
import threading
from time import monotonic_ns
import uuid


MAX_SESSIONS = 64
HRESULT = ctypes.c_int32
U32 = ctypes.c_uint32
I32 = ctypes.c_int32
PTR = ctypes.c_void_p
PPTR = ctypes.POINTER(PTR)
FLOAT = ctypes.c_float


class ObservationError(RuntimeError):
    pass


def require(value, message):
    if not value:
        raise ObservationError(message)


class GUID(ctypes.Structure):
    _fields_ = [("data1", U32), ("data2", ctypes.c_uint16),
                ("data3", ctypes.c_uint16), ("data4", ctypes.c_ubyte * 8)]


def _guid(text):
    return GUID.from_buffer_copy(uuid.UUID(text).bytes_le)


def _valid_arguments(endpoint_id, expected_pid):
    require(type(endpoint_id) is str and endpoint_id and endpoint_id != "default"
            and not any(ord(c) < 32 or c in "\x85\u2028\u2029" for c in endpoint_id)
            and len(endpoint_id.encode("utf-16-le", errors="strict")) <= 2048,
            "One explicit bounded native endpoint ID is required.")
    require(type(expected_pid) is int and 0 < expected_pid <= 0xFFFFFFFF,
            "The actual owned NVDA process ID is required.")


class _NativeObservation:
    """One COM apartment, only counted references acquired by this observer.

    IID and method order follow Microsoft's WinSDK headers at win32metadata
    d31cac6680cadbaf39045301128048baccec92d2: audiopolicy.h and
    endpointvolume.h. BOOL/DWORD/HRESULT remain 32 bit on Windows x64.
    """

    def __init__(self, endpoint_id):
        self.endpoint_id = endpoint_id
        self.references = []
        self.thread = None
        self.ole = None
        self.initialized = False
        self.device = None

    def _owner(self):
        require(threading.get_ident() == self.thread,
                "Native audio observation changed its owning thread.")

    def _call(self, pointer, slot, types, args, operation, *, success_codes=(0,)):
        self._owner()
        table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(PTR))).contents
        invoke = ctypes.WINFUNCTYPE(HRESULT, PTR, *types)(table[slot])
        code = int(invoke(pointer, *args)) & 0xFFFFFFFF
        require(code in success_codes, operation + " failed: HRESULT 0x%08X" % code)
        return code

    def _keep(self, pointer, operation):
        require(bool(pointer.value), operation + " returned a null interface.")
        self.references.append(pointer)
        return pointer

    def _interface(self, pointer, slot, types, args, operation):
        result = PTR()
        self._call(pointer, slot, (*types, PPTR), (*args, ctypes.byref(result)), operation)
        return self._keep(result, operation)

    def _query(self, pointer, identifier, operation):
        iid = _guid(identifier)
        return self._interface(pointer, 0, (ctypes.POINTER(GUID),),
                               (ctypes.byref(iid),), operation)

    def _activate(self, identifier, operation):
        iid = _guid(identifier)
        return self._interface(self.device, 3, (ctypes.POINTER(GUID), U32, PTR),
                               (ctypes.byref(iid), 1, None), operation)

    def _scalar(self, pointer, slot, operation):
        value = FLOAT()
        self._call(pointer, slot, (ctypes.POINTER(FLOAT),),
                   (ctypes.byref(value),), operation)
        require(math.isfinite(value.value) and 0 <= value.value <= 1,
                operation + " returned an invalid volume scalar.")
        return value.value

    def _mute(self, pointer, slot, operation):
        value = I32()
        self._call(pointer, slot, (ctypes.POINTER(I32),),
                   (ctypes.byref(value),), operation)
        require(value.value in (0, 1), operation + " returned an invalid BOOL.")
        return bool(value.value)

    def __enter__(self):
        require(sys.platform == "win32", "Native audio state requires Windows.")
        require(self.thread is None and not self.initialized,
                "A native audio observation cannot be reused.")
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
        # A caller's existing STA is retained; RPC_E_CHANGED_MODE transfers no
        # initialization ownership. A successful S_FALSE does transfer it.
        require(code in (0, 1, 0x80010106), "CoInitializeEx failed: 0x%08X" % code)
        self.initialized = code in (0, 1)
        try:
            clsid = _guid("BCDE0395-E52F-467C-8E3D-C4579291692E")
            iid = _guid("A95664D2-9614-4F35-A746-DE8DB63617E6")
            enumerator = PTR()
            code = int(self.ole.CoCreateInstance(ctypes.byref(clsid), None, 1,
                       ctypes.byref(iid), ctypes.byref(enumerator))) & 0xFFFFFFFF
            require(code == 0, "CoCreateInstance failed: 0x%08X" % code)
            enumerator = self._keep(enumerator, "MMDeviceEnumerator")
            self.device = self._interface(enumerator, 5, (ctypes.c_wchar_p,),
                             (self.endpoint_id,), "IMMDeviceEnumerator.GetDevice")
            return self
        except BaseException as primary:
            self.__exit__(type(primary), primary, primary.__traceback__)
            raise

    def observe(self, expected_pid):
        actual_id = PTR()
        self._call(self.device, 5, (PPTR,), (ctypes.byref(actual_id),), "IMMDevice.GetId")
        require(bool(actual_id.value), "The observed device has no endpoint ID.")
        try:
            units = ctypes.cast(actual_id, ctypes.POINTER(ctypes.c_uint16))
            raw = bytearray()
            for index in range(1025):
                value = units[index]
                if value == 0:
                    break
                require(index < 1024, "The observed endpoint ID is unterminated or too long.")
                raw.extend(int(value).to_bytes(2, "little"))
            require(raw.decode("utf-16-le", errors="strict") == self.endpoint_id,
                    "The actual native endpoint ID differs from the requested ID.")
        finally:
            self.ole.CoTaskMemFree(actual_id)
        state = U32()
        self._call(self.device, 6, (ctypes.POINTER(U32),),
                   (ctypes.byref(state),), "IMMDevice.GetState")
        endpoint = self._query(self.device, "1BE09788-6894-4089-8586-9A2A6C265AC5",
                               "IMMDevice.QueryInterface(IMMEndpoint)")
        flow = I32()
        self._call(endpoint, 3, (ctypes.POINTER(I32),),
                   (ctypes.byref(flow),), "IMMEndpoint.GetDataFlow")
        require(state.value == 1 and flow.value == 0,
                "The explicit endpoint is not an active render endpoint.")
        volume = self._activate("5CDF2C82-841E-4546-9722-0CF74078229A",
                                "IMMDevice.Activate(IAudioEndpointVolume)")
        endpoint_volume = self._scalar(volume, 9, "IAudioEndpointVolume.GetMasterVolumeLevelScalar")
        endpoint_muted = self._mute(volume, 15, "IAudioEndpointVolume.GetMute")
        manager = self._activate("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F",
                                 "IMMDevice.Activate(IAudioSessionManager2)")
        sessions = self._interface(manager, 5, (), (), "IAudioSessionManager2.GetSessionEnumerator")
        count = I32()
        self._call(sessions, 3, (ctypes.POINTER(I32),),
                   (ctypes.byref(count),), "IAudioSessionEnumerator.GetCount")
        require(0 <= count.value <= MAX_SESSIONS, "The native session inventory exceeds its bound.")
        rows = []
        for index in range(count.value):
            control = self._interface(sessions, 4, (I32,), (index,),
                                      "IAudioSessionEnumerator.GetSession")
            details = self._query(control, "bfb7ff88-7239-4fc9-8fa2-07c950be9c6d",
                                   "IAudioSessionControl.QueryInterface(IAudioSessionControl2)")
            pid, session_state = U32(), I32()
            # A nonzero success (including a cross-process session) is retained
            # as observed HRESULT and never represented as single-process proof.
            code = self._call(details, 14, (ctypes.POINTER(U32),), (ctypes.byref(pid),),
                              "IAudioSessionControl2.GetProcessId", success_codes=range(0x80000000))
            self._call(control, 3, (ctypes.POINTER(I32),),
                       (ctypes.byref(session_state),), "IAudioSessionControl.GetState")
            require(session_state.value in (0, 1, 2), "Unknown native audio session state.")
            simple = self._query(control, "87CE5498-68D6-44E5-9215-6DA47EF883D8",
                                  "IAudioSessionControl.QueryInterface(ISimpleAudioVolume)")
            rows.append(dict(index=index, process_id=pid.value,
                process_id_hresult="0x%08X" % code, single_process=code == 0,
                expected_process=code == 0 and pid.value == expected_pid,
                state={0: "inactive", 1: "active", 2: "expired"}[session_state.value],
                volume=self._scalar(simple, 4, "ISimpleAudioVolume.GetMasterVolume"),
                muted=self._mute(simple, 6, "ISimpleAudioVolume.GetMute")))
        return dict(endpoint_id=self.endpoint_id, endpoint_state="active", data_flow="eRender",
                    endpoint_volume=endpoint_volume, endpoint_muted=endpoint_muted,
                    sessions=rows, expected_process_sessions=sum(row["expected_process"] for row in rows))

    def __exit__(self, kind, primary, tb):
        self._owner()
        errors = []
        while self.references:
            pointer = self.references.pop()
            try:
                table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(PTR))).contents
                ctypes.WINFUNCTYPE(U32, PTR)(table[2])(pointer)
            except BaseException as error:
                errors.append(error)
        if self.initialized:
            try:
                self.ole.CoUninitialize()
            except BaseException as error:
                errors.append(error)
            self.initialized = False
        if errors:
            interrupts = [error for error in errors if not isinstance(error, Exception)]
            first = primary if primary is not None else (interrupts or errors)[0]
            if primary is not None and isinstance(primary, Exception) and interrupts:
                first = interrupts[0]
                first.add_note("Primary native audio diagnostic failure: " + str(primary))
            for error in errors:
                if error is not first:
                    first.add_note("Native audio diagnostic cleanup also failed: " + str(error))
            if first is not primary:
                raise first from primary
        return False


def observe_audio_state(endpoint_id, expected_pid):
    """Best-effort passive diagnostics; never an audio PASS or a route change.

    Getter/cleanup failures are retained without replacing the caller's primary
    product or audio acceptance outcome. Interrupts are not suppressed.
    """
    report = dict(schema=1, status="DIAGNOSTIC_ERROR", endpoint_id=endpoint_id,
                  expected_process_id=expected_pid, monotonic_ns=monotonic_ns(),
                  scope="READ_ONLY_EXPLICIT_ENDPOINT_SESSION_STATE",
                  audio_acceptance="NOT_ESTABLISHED", audio_settings_changed=False)
    try:
        _valid_arguments(endpoint_id, expected_pid)
        report["observer_sha256"] = sha256(Path(__file__).read_bytes()).hexdigest()
        if sys.platform != "win32":
            report.update(status="NOT_RUN", reason="Windows native APIs are required.")
            return report
        with _NativeObservation(endpoint_id) as native:
            observed = native.observe(expected_pid)
        report.update(observed, status="PASS_READ_ONLY_OBSERVATION", cleanup="OWNED_REFERENCES_RELEASED")
    except Exception as error:
        report.update(error=type(error).__name__ + ": " + str(error),
                      error_notes=list(getattr(error, "__notes__", ())))
    return report
