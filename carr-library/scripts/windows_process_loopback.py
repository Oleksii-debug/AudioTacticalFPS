"""Owned NVDA process-loopback source prototype; native execution is NOT_RUN.

The API is separate from IMMDevice endpoint capture. It changes no driver,
microphone privacy, default route or policy. The caller retains its admitted
NVDA runtime and original Popen until the native worker actually settles.
"""
from __future__ import annotations
import ctypes as C
import hashlib
import importlib.util
import math
import os
from pathlib import Path
import struct
import subprocess
import sys
import threading
import time
import uuid


def _sibling(filename, name):
    path = Path(__file__).resolve().with_name(filename)
    existing = sys.modules.get(name)
    if existing is not None:
        if Path(existing.__file__).resolve() != path:
            raise RuntimeError("The process-loopback sibling origin changed.")
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    sys.modules[name] = value
    try:
        spec.loader.exec_module(value)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return value


pcm = _sibling("windows_wasapi_capture.py", "_process_loopback_pcm")
inventory = _sibling("windows_render_endpoints.py", "_process_loopback_threads")
Error, require = pcm.CaptureError, pcm.require
PTR, PPTR, U32, U64, I32, I64, HRESULT, GUID = (
    pcm.PTR, pcm.PPTR, pcm.U32, pcm.U64, pcm.I32, pcm.I64, pcm.HRESULT, pcm.GUID)
CALL = getattr(C, "WINFUNCTYPE", C.CFUNCTYPE)
DEVICE = r"VAD\Process_Loopback"
INCLUDE_TARGET_PROCESS_TREE = 0
STREAM_FLAGS = 0x80060000  # LOOPBACK | EVENTCALLBACK | AUTOCONVERTPCM
FORMAT = struct.pack("<HHIIHHH", 1, 2, 44100, 176400, 4, 16, 0)
ACTIVATION_SECONDS, MAX_SECONDS, MAX_BYTES = 10.0, 30.0, 16 * 1024 * 1024
CLIENT_IID = "1CB9AD4C-DBFA-4C32-B178-C2F568A703B2"
CAPTURE_IID = "C8ADBD64-E71E-48A0-A4DE-185C395CD317"
CALLBACK_IID = "41D949AB-9862-444A-80F6-C261334DA5EB"
UNKNOWN_IID = "00000000-0000-0000-C000-000000000046"
MARSHAL_IID = "00000003-0000-0000-C000-000000000046"
# After all counted native owners close, keep inert ctypes callback/vtable
# storage through the final native Release return and diagnostic process exit.
_CALLBACK_STORAGE, _CALLBACK_STORAGE_LOCK = [], threading.Lock()


class Activation(C.Structure):
    _fields_ = [("activation_type", U32), ("target_process_id", U32), ("mode", U32)]


class Blob(C.Structure):
    _fields_ = [("size", U32), ("data", PTR)]


class VariantValue(C.Union):
    _fields_ = [("blob", Blob), ("alignment", U64 * 2)]


class PropVariant(C.Structure):
    _fields_ = [("vt", C.c_uint16), ("reserved1", C.c_uint16),
                ("reserved2", C.c_uint16), ("reserved3", C.c_uint16),
                ("value", VariantValue)]


class FileTime(C.Structure):
    _fields_ = [("low", U32), ("high", U32)]


def _keep(first, later, label):
    if first is None:
        return later
    if first is not later:
        try:
            first.add_note(label + ": " + type(later).__name__ + ": " + str(later))
        except BaseException:
            pass
    return first


def _hr(code, operation):
    code = int(code) & 0xFFFFFFFF
    require(code == 0, operation + " failed: HRESULT 0x%08X" % code)


def _vcall(pointer, slot, restype, types, *args):
    table = C.cast(pointer, C.POINTER(C.POINTER(PTR))).contents
    return CALL(restype, PTR, *types)(table[slot])(pointer, *args)


def _release(pointer):
    if pointer and pointer.value:
        _vcall(pointer, 2, U32, ())


def _bind(library, name, arguments, result):
    function = getattr(library, name)
    function.argtypes, function.restype = arguments, result
    return function


class _WinApi:
    def __init__(self):
        require(sys.platform == "win32" and C.sizeof(PTR) == 8,
                "The process-loopback prototype requires 64-bit Windows.")
        require(sys.getwindowsversion().build >= 20348,
                "Microsoft's process-loopback sample requires Windows build 20348 or later.")
        require(C.sizeof(Activation) == 12 and C.sizeof(PropVariant) == 24
                and PropVariant.value.offset == 8 and C.sizeof(GUID) == 16,
                "The reviewed process-loopback ABI layout changed.")
        self.kernel = C.WinDLL("kernel32", use_last_error=True)
        self.ole = C.WinDLL("ole32", use_last_error=True)
        self.audio = C.WinDLL("mmdevapi", use_last_error=True)
        k, o, a = self.kernel, self.ole, self.audio
        _bind(k, "GetCurrentProcess", [], PTR)
        _bind(k, "GetProcessId", [PTR], U32)
        _bind(k, "DuplicateHandle", [PTR, PTR, PTR, PPTR, U32, I32, U32], I32)
        _bind(k, "QueryFullProcessImageNameW", [PTR, U32, C.c_wchar_p, C.POINTER(U32)], I32)
        _bind(k, "GetProcessTimes", [PTR] + [C.POINTER(FileTime)] * 4, I32)
        _bind(k, "WaitForSingleObject", [PTR, U32], U32)
        _bind(k, "CreateEventW", [PTR, I32, I32, C.c_wchar_p], PTR)
        _bind(k, "CloseHandle", [PTR], I32)
        _bind(o, "CoInitializeEx", [PTR, U32], HRESULT)
        _bind(o, "CoUninitialize", [], None)
        _bind(o, "CoCreateFreeThreadedMarshaler", [PTR, PPTR], HRESULT)
        _bind(a, "ActivateAudioInterfaceAsync",
              [C.c_wchar_p, C.POINTER(GUID), C.POINTER(PropVariant), PTR, PPTR], HRESULT)


class _OwnedNvda:
    """Duplicate only a caller-owned handle; never OpenProcess or terminate a PID."""
    def __init__(self, process, executable, kernel):
        require(type(process) is subprocess.Popen,
                "Supply the actual caller-owned NVDA Popen, not a PID or lookup.")
        require(type(process.pid) is int and 0 < process.pid <= 0xFFFFFFFF,
                "The owned NVDA PID must be a positive DWORD.")
        self.process, self.kernel, self.pid = process, kernel, process.pid
        self.path = Path(executable).resolve(strict=True)
        require(self.path.is_file() and self.path.name.casefold() in ("nvda.exe", "nvda_nouiaccess.exe"),
                "The expected executable must be the caller's admitted NVDA image.")
        self.original_handle = int(process._handle)
        require(self.original_handle > 0, "The owned NVDA has no retained native process handle.")
        self.handle, self.identity, self.closed = PTR(), None, False

    def __enter__(self):
        k = self.kernel
        require(int(k.GetProcessId(PTR(self.original_handle))) == self.pid,
                "The retained Popen handle does not name its recorded PID.")
        current = k.GetCurrentProcess()
        try:
            require(k.DuplicateHandle(current, PTR(self.original_handle), current,
                                      C.byref(self.handle), 0x00101000, False, 0),
                    "The owned process observation handle could not be duplicated.")
            require(bool(self.handle.value), "DuplicateHandle returned no observation handle.")
            self.identity = self.observe()
            return self
        except BaseException as first:
            try:
                self.close()
            except BaseException as later:
                _keep(first, later, "Owned process handle cleanup also failed")
            raise

    def observe(self):
        require(self.process.pid == self.pid and int(self.process._handle) == self.original_handle,
                "The caller-owned Popen identity changed.")
        k = self.kernel
        require(int(k.GetProcessId(self.handle)) == self.pid
                and int(k.WaitForSingleObject(self.handle, 0)) == 258,
                "The exact retained NVDA process is no longer live.")
        buffer, size = C.create_unicode_buffer(32768), U32(32768)
        require(k.QueryFullProcessImageNameW(self.handle, 0, buffer, C.byref(size))
                and 0 < size.value < 32768, "The owned NVDA image could not be observed.")
        image = Path(buffer.value).resolve(strict=True)
        require(os.path.normcase(str(image)) == os.path.normcase(str(self.path)),
                "The retained process is not the admitted NVDA executable.")
        times = [FileTime() for _ in range(4)]
        require(k.GetProcessTimes(self.handle, *(C.byref(value) for value in times)),
                "The owned NVDA creation identity could not be observed.")
        created = int(times[0].low) | (int(times[0].high) << 32)
        require(created > 0, "The owned NVDA process has no creation timestamp.")
        result = dict(pid=self.pid, image=str(image), creation_filetime=str(created))
        if self.identity is not None:
            require(result == self.identity, "The retained NVDA creation/image identity changed.")
        return result

    def close(self):
        if self.handle.value and not self.closed:
            require(self.kernel.CloseHandle(self.handle), "The owned process handle did not close.")
            self.closed, self.handle = True, PTR()

    def __exit__(self, kind, first, tb):
        try:
            self.close()
        except BaseException as later:
            if first is None:
                raise
            _keep(first, later, "Owned process handle cleanup also failed")
        return False


class _Completion:
    """FTM-aggregated real COM object; callbacks grant no PID/audio authority."""
    def __init__(self, ole):
        self.ole, self.marshaler = ole, PTR()
        self.lock, self.done = threading.Lock(), threading.Event()
        self.references, self.calls, self.error, self.closed = 1, 0, None, False
        qi_type = CALL(HRESULT, PTR, C.POINTER(GUID), PPTR)
        count_type = CALL(U32, PTR)
        completed_type = CALL(HRESULT, PTR, PTR)
        self.callbacks = (qi_type(self.query), count_type(self.addref),
                          count_type(self.release), completed_type(self.completed))
        self.vtable = (PTR * 4)(*(C.cast(value, PTR).value for value in self.callbacks))
        self.object = (PTR * 1)(C.cast(self.vtable, PTR).value)
        self.pointer = C.cast(self.object, PTR)
        with _CALLBACK_STORAGE_LOCK:
            require(len(_CALLBACK_STORAGE) < 8, "This diagnostic process exhausted its eight callback slots.")
            _CALLBACK_STORAGE.append(self)
        try:
            _hr(ole.CoCreateFreeThreadedMarshaler(self.pointer, C.byref(self.marshaler)),
                "CoCreateFreeThreadedMarshaler")
            require(bool(self.marshaler.value), "The callback has no free-threaded marshaler.")
        except BaseException as first:
            try:
                self.close()
            except BaseException as later:
                _keep(first, later, "Completion constructor cleanup also failed")
            raise

    def failure(self, error):
        with self.lock:
            self.error = _keep(self.error, error, "Native callback also failed")

    def query(self, this, iid, output):
        try:
            if not iid or not output:
                return -2147467261
            output[0] = None
            name = str(uuid.UUID(bytes_le=C.string_at(iid, 16)))
            if name in (UNKNOWN_IID.lower(), CALLBACK_IID.lower()):
                self.addref(this)
                output[0] = self.pointer.value
                return 0
            if name == MARSHAL_IID.lower() and self.marshaler.value:
                return _vcall(self.marshaler, 0, HRESULT, (C.POINTER(GUID), PPTR), iid, output)
            return -2147467262
        except BaseException as error:
            self.failure(error)
            return -2147467259

    def addref(self, this):
        try:
            with self.lock:
                self.references += 1
                return self.references
        except BaseException as error:
            self.failure(error)
            return 1

    def release(self, this):
        try:
            with self.lock:
                if self.references <= 0:
                    raise Error("The completion handler was released more than acquired.")
                self.references -= 1
                return self.references
        except BaseException as error:
            self.failure(error)
            return 1

    def completed(self, this, operation):
        try:
            require(bool(operation), "The activation callback supplied no operation.")
            with self.lock:
                self.calls += 1
                require(self.calls == 1, "The activation callback repeated.")
        except BaseException as error:
            self.failure(error)
        finally:
            self.done.set()
        return 0

    def count(self):
        with self.lock:
            return self.references

    def close(self):
        require(self.count() == 1, "External completion-handler references remain.")
        _release(self.marshaler)
        self.marshaler = PTR()
        require(self.release(self.pointer) == 0, "The caller completion reference did not settle.")
        self.closed = True


def _retain_until(predicate, *, first=None, seconds=ACTIVATION_SECONDS, label="Native activation"):
    """Record a deadline failure, never release a possible owner on that basis."""
    deadline, late = None, False
    while True:
        try:
            if predicate():
                break
            now = time.monotonic()
            if deadline is None:
                deadline = now + seconds
            if not late and now >= deadline:
                late = True
                first = _keep(first, TimeoutError(label + " exceeded its deadline; ownership remained retained."),
                              label + " deadline")
            time.sleep(.01)
        except BaseException as error:
            first = _keep(first, error, label + " retained wait")
    return first


class _NativeProcessLoopback:
    _owner = pcm._NativeWasapi._owner
    _call = pcm._NativeWasapi._call
    _owned = pcm._NativeWasapi._owned
    _interface = pcm._NativeWasapi._interface
    start = pcm._NativeWasapi.start
    packet = pcm._NativeWasapi.packet

    def __init__(self, process, executable):
        self.process, self.executable = process, executable
        self.thread = None
        self.api = self.target = self.callback = None
        self.references, self.operation, self.event = [], PTR(), PTR()
        self.initialized = self.started = self.cleanup_complete = False
        self.activation_attempted = self.activation_returned = False
        self.activation_code = None
        self.client = self.capture = None
        self.format, self.buffer_frames = pcm.MixFormat.parse(FORMAT), 0

    def __enter__(self):
        self.thread = threading.get_ident()
        self.api = _WinApi()
        try:
            self.target = _OwnedNvda(self.process, self.executable, self.api.kernel)
            self.target.__enter__()
            code = int(self.api.ole.CoInitializeEx(None, 0)) & 0xFFFFFFFF
            require(code in (0, 1), "The owned worker could not initialize its MTA apartment.")
            self.initialized = True
            self.callback = _Completion(self.api.ole)
            self.params = Activation(1, self.target.pid, INCLUDE_TARGET_PROCESS_TREE)
            self.variant = PropVariant()
            self.variant.vt = 65
            self.variant.value.blob = Blob(C.sizeof(self.params), C.cast(C.pointer(self.params), PTR))
            iid = pcm._guid(CLIENT_IID)
            self.activation_attempted = True
            self.activation_code = int(self.api.audio.ActivateAudioInterfaceAsync(
                DEVICE, C.byref(iid), C.byref(self.variant), self.callback.pointer,
                C.byref(self.operation))) & 0xFFFFFFFF
            self.activation_returned = True
            _hr(self.activation_code, "ActivateAudioInterfaceAsync")
            require(bool(self.operation.value), "Successful activation returned no owned operation.")
            first = _retain_until(self.callback.done.is_set)
            if self.callback.error is not None:
                first = _keep(first, self.callback.error, "Activation callback failed")
            if first is not None:
                raise first
            result, unknown = HRESULT(), PTR()
            code = _vcall(self.operation, 3, HRESULT, (C.POINTER(HRESULT), PPTR),
                         C.byref(result), C.byref(unknown))
            if unknown.value:
                self._owned(unknown, "GetActivateResult(IUnknown)")
            _hr(code, "GetActivateResult")
            _hr(result.value, "Process-loopback activation result")
            require(bool(unknown.value), "Activation succeeded without an audio interface.")
            self.client = self._interface(unknown, 0, (C.POINTER(GUID),),
                (C.byref(iid),), "QueryInterface(IAudioClient)")
            raw_format = C.create_string_buffer(FORMAT, len(FORMAT))
            self._call(self.client, 3, (I32, U32, I64, I64, PTR, PTR),
                (0, STREAM_FLAGS, 0, 0, C.cast(raw_format, PTR), None),
                "IAudioClient.Initialize(process LOOPBACK/event/autoconvert)")
            frames = U32()
            self._call(self.client, 4, (C.POINTER(U32),), (C.byref(frames),),
                       "IAudioClient.GetBufferSize")
            require(0 < frames.value <= 2 * self.format.sample_rate,
                    "The native process buffer exceeds the two-second frame bound.")
            self.buffer_frames = int(frames.value)
            self.event = PTR(self.api.kernel.CreateEventW(None, False, False, None))
            require(bool(self.event.value), "The capture sample event could not be created.")
            self._call(self.client, 13, (PTR,), (self.event,), "IAudioClient.SetEventHandle")
            capture_iid = pcm._guid(CAPTURE_IID)
            self.capture = self._interface(self.client, 14, (C.POINTER(GUID),),
                (C.byref(capture_iid),), "IAudioClient.GetService(IAudioCaptureClient)")
            self.target.observe()
            return self
        except BaseException as first:
            try:
                self.close()
            except BaseException as later:
                _keep(first, later, "Owned process-loopback setup cleanup also failed")
            raise

    def observe(self):
        self._owner()
        return self.target.observe()

    def wait(self, seconds):
        self._owner()
        milliseconds = max(0, min(50, math.ceil(seconds * 1000)))
        code = int(self.api.kernel.WaitForSingleObject(self.event, milliseconds))
        require(code in (0, 258), "The owned process-loopback sample wait failed.")

    def close(self):
        self._owner()
        first = None
        pending = self.callback is not None and self.activation_attempted and (
            not self.activation_returned or self.activation_code == 0 or bool(self.operation.value))
        if pending:
            first = _retain_until(self.callback.done.is_set, label="Activation cleanup")
        if self.started:
            try:
                self._call(self.client, 11, (), (), "IAudioClient.Stop")
            except BaseException as error:
                first = _keep(first, error, "Audio client stop")
            self.started = False
        while self.references:
            pointer = self.references.pop()
            try:
                _release(pointer)
            except BaseException as error:
                first = _keep(first, error, "Native audio interface release")
        try:
            _release(self.operation)
            self.operation = PTR()
        except BaseException as error:
            first = _keep(first, error, "Activation operation release")
        if self.callback is not None:
            first = _retain_until(lambda: self.callback.count() == 1, first=first,
                                  label="Completion-handler external references")
            if self.callback.error is not None:
                first = _keep(first, self.callback.error, "Completion callback result")
            try:
                self.callback.close()
            except BaseException as error:
                first = _keep(first, error, "Completion handler release")
        if self.event.value:
            try:
                require(self.api.kernel.CloseHandle(self.event), "The sample event did not close.")
                self.event = PTR()
            except BaseException as error:
                first = _keep(first, error, "Sample event close")
        if self.initialized:
            try:
                self.api.ole.CoUninitialize()
                self.initialized = False
            except BaseException as error:
                first = _keep(first, error, "Owned MTA uninitialization")
        if self.target is not None:
            try:
                self.target.close()
            except BaseException as error:
                first = _keep(first, error, "Owned NVDA observation handle close")
        if first is not None:
            raise first
        self.cleanup_complete = True

    def __exit__(self, kind, first, tb):
        try:
            self.close()
        except BaseException as later:
            if first is None:
                raise
            _keep(first, later, "Owned process-loopback cleanup also failed")
        return False
