"""Owned NVDA process-loopback source prototype; native execution is NOT_RUN.

The API is separate from IMMDevice endpoint capture. It changes no driver,
microphone privacy, default route or policy. The caller retains its admitted
NVDA runtime and original process owner until the native worker actually settles.
The Popen API remains available; native integration uses the explicit JobProcess API.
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
AGILE_IID = "94EA2B94-E9CC-49E0-C0FF-EE64CA8F5B90"
MAX_QUERY_OBSERVATIONS = 32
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
        return self._observe_native_identity()

    def _observe_native_identity(self):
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



def owned_job_support():
    """Load only the exact reviewed first-party process-family source graph."""
    return _sibling("nvda_owned_process.py", "_process_loopback_jobs").support()


def _job_fields(process, family):
    require(type(process) is family.jobs.JobProcess,
            "Supply the exact first-party JobProcess, never a PID, Popen or substitute.")
    info = getattr(process, "_process", None)
    require(type(info) is family.jobs._ProcessInfo
            and type(getattr(process, "pid", None)) is int
            and 0 < process.pid <= 0xFFFFFFFF and process.pid == info.dwProcessId,
            "The owned job leader has no exact recorded native identity.")
    handle, job = info.hProcess, getattr(process, "_job", None)
    require(type(handle) is int and handle > 0 and type(job) is int and job > 0
            and getattr(process, "_carr_family_quiescent", False) is False,
            "The owned job or original process handle is already closed.")
    return process.pid, handle, job


class _OwnedJobNvda(_OwnedNvda):
    """Observe a native leader already owned by the reviewed creation-time job."""
    def __init__(self, process, executable, kernel):
        self.family = owned_job_support()
        require(type(process) is self.family.jobs.JobProcess,
                "Only the exact first-party JobProcess may enter job capture.")
        self.owner_lock = getattr(process, "_cleanup_lock", None)
        require(type(self.owner_lock) is type(threading.Lock()),
                "The native family has no original cleanup lock.")
        with self.owner_lock:
            pid, handle, job = _job_fields(process, self.family)
        self.process, self.kernel, self.pid = process, kernel, pid
        self.original_handle, self.original_job = handle, job
        self.path = Path(executable).resolve(strict=True)
        require(self.path.is_file() and self.path.name.casefold() in ("nvda.exe", "nvda_nouiaccess.exe"),
                "The expected executable must be the caller's admitted NVDA image.")
        self.handle, self.identity, self.closed = PTR(), None, False

    def _check_locked(self):
        require(_job_fields(self.process, self.family)
                == (self.pid, self.original_handle, self.original_job),
                "The retained job, process handle or leader identity changed.")
        belongs = I32()
        require(self.process._api.IsProcessInJob(PTR(self.original_handle), PTR(self.original_job),
                                                C.byref(belongs))
                and belongs.value == 1,
                "The retained NVDA leader is not in its actual private native job.")
        require(int(self.kernel.GetProcessId(PTR(self.original_handle))) == self.pid,
                "The original job leader handle does not name the recorded PID.")

    def __enter__(self):
        try:
            # The same native owner's cleanup lock protects the original handle
            # through membership, duplication and the first identity observation.
            with self.owner_lock:
                self._check_locked()
                current = self.kernel.GetCurrentProcess()
                require(self.kernel.DuplicateHandle(current, PTR(self.original_handle), current,
                        C.byref(self.handle), 0x00101000, False, 0),
                        "The owned job leader observation handle could not be duplicated.")
                require(bool(self.handle.value), "DuplicateHandle returned no observation handle.")
                self.identity = self._observe_native_identity()
            return self
        except BaseException as first:
            try:
                self.close()
            except BaseException as later:
                _keep(first, later, "Owned job observation handle cleanup also failed")
            raise

    def observe(self):
        with self.owner_lock:
            self._check_locked()
            return self._observe_native_identity()

class _Completion:
    """FTM-aggregated real COM object; callbacks grant no PID/audio authority."""
    def __init__(self, ole):
        self.ole, self.marshaler = ole, PTR()
        self.lock, self.done = threading.Lock(), threading.Event()
        self.references, self.calls, self.error, self.closed = 1, 0, None, False
        self.ftm_hresult = None
        self.queries, self.query_overflow = [], 0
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
            self.ftm_hresult = int(ole.CoCreateFreeThreadedMarshaler(
                self.pointer, C.byref(self.marshaler))) & 0xFFFFFFFF
            _hr(self.ftm_hresult, "CoCreateFreeThreadedMarshaler")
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
        name, code, route, returned = None, -2147467259, "ERROR", False
        try:
            if not iid or not output:
                code, route = -2147467261, "INVALID_ARGUMENT"
                return code
            output[0] = None
            name = str(uuid.UUID(bytes_le=C.string_at(iid, 16)))
            if name in (UNKNOWN_IID.lower(), CALLBACK_IID.lower(), AGILE_IID.lower()):
                # IAgileObject is an IUnknown-only marker. Match WRL FtmBase:
                # the same identity and one balanced external reference.
                self.addref(this)
                output[0] = self.pointer.value
                code, route, returned = 0, "CALLBACK_IDENTITY", True
                return code
            if name == MARSHAL_IID.lower() and self.marshaler.value:
                code = _vcall(self.marshaler, 0, HRESULT, (C.POINTER(GUID), PPTR), iid, output)
                route, returned = "FREE_THREADED_MARSHALER", bool(output[0])
                return code
            code, route = -2147467262, "NO_INTERFACE"
            return code
        except BaseException as error:
            self.failure(error)
            code, route = -2147467259, "ERROR"
            return code
        finally:
            self.observe_query(name, code, route, returned)

    def observe_query(self, name, code, route, returned):
        # A diagnostic failure cannot change the COM method's actual HRESULT.
        # It remains a qualification error through the existing callback owner.
        try:
            with self.lock:
                if len(self.queries) == MAX_QUERY_OBSERVATIONS:
                    self.query_overflow = min(self.query_overflow + 1, 2**31 - 1)
                    return
                self.queries.append(dict(iid=name, hresult=int(code) & 0xFFFFFFFF,
                                         route=route, returned_interface=bool(returned)))
        except BaseException as error:
            self.failure(error)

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

    def __init__(self, process, executable):
        self.process, self.executable = process, executable
        self.thread = None
        self.api = self.target = self.callback = None
        self.references, self.operation, self.event = [], PTR(), PTR()
        self.initialized = self.started = self.cleanup_complete = False
        self.activation_attempted = self.activation_returned = False
        self.activation_code = None
        self.initialize_code = self.buffer_size_code = None
        self.initialize_attempted = self.buffer_size_attempted = False
        self.apartment_code = self.get_result_code = self.activation_result_code = None
        self.operation_returned = False
        self.client = self.capture = None
        self.format, self.buffer_frames = pcm.MixFormat.parse(FORMAT), 0
        self.maximum_packet_frames = 2 * self.format.sample_rate

    def _target_owner(self):
        return _OwnedNvda(self.process, self.executable, self.api.kernel)

    def __enter__(self):
        self.thread = threading.get_ident()
        self.api = _WinApi()
        try:
            self.target = self._target_owner()
            self.target.__enter__()
            code = int(self.api.ole.CoInitializeEx(None, 0)) & 0xFFFFFFFF
            self.apartment_code = code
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
            self.operation_returned = bool(self.operation.value)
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
            self.get_result_code = int(code) & 0xFFFFFFFF
            self.activation_result_code = int(result.value) & 0xFFFFFFFF
            _hr(code, "GetActivateResult")
            _hr(result.value, "Process-loopback activation result")
            require(bool(unknown.value), "Activation succeeded without an audio interface.")
            self.client = self._interface(unknown, 0, (C.POINTER(GUID),),
                (C.byref(iid),), "QueryInterface(IAudioClient)")
            raw_format = C.create_string_buffer(FORMAT, len(FORMAT))
            self._owner()
            self.initialize_attempted = True
            self.initialize_code = int(_vcall(self.client, 3, HRESULT,
                (I32, U32, I64, I64, PTR, PTR),
                0, STREAM_FLAGS, 0, 0, C.cast(raw_format, PTR), None)) & 0xFFFFFFFF
            _hr(self.initialize_code, "IAudioClient.Initialize(process LOOPBACK/event/autoconvert)")
            frames = U32()
            self._owner()
            self.buffer_size_attempted = True
            self.buffer_size_code = int(_vcall(self.client, 4, HRESULT,
                (C.POINTER(U32),), C.byref(frames))) & 0xFFFFFFFF
            self.buffer_frames = int(frames.value)
            _hr(self.buffer_size_code, "IAudioClient.GetBufferSize")
            # This is engine capacity metadata, not a request to allocate or
            # copy that amount. Process packets have their own fixed PCM bound.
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

    def stream_setup_observation(self):
        self._owner()
        return dict(schema="resonance-process-loopback-stream-setup/1",
            share_mode=0, stream_flags=STREAM_FLAGS,
            requested_buffer_duration_100ns=0, requested_periodicity_100ns=0,
            requested_format=self.format.record(),
            initialize_attempted=self.initialize_attempted, initialize_hresult=self.initialize_code,
            get_buffer_size_attempted=self.buffer_size_attempted,
            get_buffer_size_hresult=self.buffer_size_code,
            get_buffer_size_result_valid=(None if self.buffer_size_code is None else self.buffer_size_code == 0),
            reported_engine_capacity_frames=(None if self.buffer_size_code is None else self.buffer_frames),
            engine_capacity_used_as_copy_size=False,
            maximum_packet_frames=self.maximum_packet_frames,
            maximum_packet_bytes=min(pcm.MAX_PACKET_BYTES,
                                     self.maximum_packet_frames * self.format.block_align),
            native_cleanup_complete=self.cleanup_complete)

    def packet(self, remaining_bytes):
        """Copy one process packet within the fixed budget, not engine capacity."""
        count = U32()
        self._call(self.capture, 5, (C.POINTER(U32),),
                   (C.byref(count),), "IAudioCaptureClient.GetNextPacketSize")
        if not count.value:
            return None
        require(count.value <= self.maximum_packet_frames,
                "The next process packet exceeds the two-second frame bound: %d." % count.value)
        require(count.value * self.format.block_align <= min(pcm.MAX_PACKET_BYTES, remaining_bytes),
                "The announced process packet exceeds the remaining audio byte bound.")
        data, frames, flags, position, qpc = PTR(), U32(), U32(), U64(), U64()
        code = self._call(self.capture, 3,
            (PPTR, C.POINTER(U32), C.POINTER(U32), C.POINTER(U64), C.POINTER(U64)),
            tuple(C.byref(value) for value in (data, frames, flags, position, qpc)),
            "IAudioCaptureClient.GetBuffer", allowed=(0, pcm.BUFFER_EMPTY))
        if code == pcm.BUFFER_EMPTY:
            require(frames.value == 0, "An empty native process buffer reported frames.")
            return None
        consumed, primary = 0, None
        try:
            size = frames.value * self.format.block_align
            require(0 < frames.value <= self.maximum_packet_frames,
                    "The acquired process packet exceeds the two-second frame bound: %d." % frames.value)
            require(not flags.value & ~7, "An acquired process packet has unknown status flags.")
            require(size <= min(pcm.MAX_PACKET_BYTES, remaining_bytes),
                    "The acquired process packet exceeds the remaining audio byte bound.")
            if flags.value & pcm.SILENT:
                payload = self.format.silence(frames.value)
            else:
                require(bool(data.value), "A non-silent native process packet has no data.")
                payload = C.string_at(data, size)
            consumed = frames.value
            return pcm.Packet(payload, frames.value, flags.value, position.value, qpc.value)
        except BaseException as error:
            primary = error
            raise
        finally:
            try:
                self._call(self.capture, 4, (U32,), (consumed,), "IAudioCaptureClient.ReleaseBuffer")
            except BaseException as later:
                if primary is None:
                    raise
                _keep(primary, later, "The acquired process buffer could not be released")

    def activation_observation(self):
        self._owner()
        callback = self.callback
        observed = dict(schema="resonance-process-loopback-activation/1",
            requested_apartment="COINIT_MULTITHREADED", requested_apartment_flag=0,
            coinitialize_hresult=self.apartment_code, device_interface=DEVICE,
            requested_interface=CLIENT_IID.lower(),
            activation_attempted=self.activation_attempted,
            activation_returned=self.activation_returned, direct_hresult=self.activation_code,
            operation_returned=self.operation_returned, get_result_hresult=self.get_result_code,
            activation_result_hresult=self.activation_result_code,
            activation_result_valid=(None if self.get_result_code is None else self.get_result_code == 0),
            native_cleanup_complete=self.cleanup_complete,
            callback=None)
        if callback is not None:
            with callback.lock:
                observed["callback"] = dict(
                    free_threaded_marshaler_hresult=callback.ftm_hresult,
                    completed_calls=callback.calls, completion_signalled=callback.done.is_set(),
                    closed=callback.closed, remaining_references=callback.references,
                    query_interfaces=[dict(row) for row in callback.queries],
                    query_overflow=callback.query_overflow,
                    error=None if callback.error is None else
                        dict(type=type(callback.error).__name__, message=str(callback.error)[:512]))
        return observed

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



class _NativeJobProcessLoopback(_NativeProcessLoopback):
    def _target_owner(self):
        return _OwnedJobNvda(self.process, self.executable, self.api.kernel)


# Preserve the actual owner type when callers inject a portable backend factory.
_NATIVE_LOOPBACK_TYPE = _NativeProcessLoopback


def _capture(backend, output, seconds, max_bytes, stop, ready, clock=time.monotonic):
    """Exact existing packet/WAV primitives with process, not endpoint, identity."""
    evidence = dict(status="FAIL", capture_api="WASAPI process loopback",
        mode="INCLUDE_TARGET_PROCESS_TREE", mode_value=0, device_interface=DEVICE,
        endpoint_binding="NOT_APPLICABLE_PROCESS_FILTER", stream_flags=STREAM_FLAGS,
        actual_native="NOT_ASSERTED_BY_PROTOCOL_CORE", nvda_utterance_identity="NOT_ESTABLISHED",
        physical_hearing="NOT_RUN", output=str(output), maximum_seconds=seconds,
        maximum_audio_bytes=max_bytes, packets=[], frames=0, audio_bytes=0,
        nonzero_samples=0, signal_packets=0, silent_packets=0,
        discontinuities=0, timestamp_errors=0, peak_normalized=0.0)
    sink = None
    try:
        with backend:
            fmt = backend.format
            require(type(fmt) is pcm.MixFormat and fmt.raw == FORMAT,
                    "The process format differs from the explicit Microsoft sample format.")
            identity = backend.observe()
            evidence["target"], evidence["format"] = identity, fmt.record()
            with pcm._WaveSink(output, fmt) as sink:
                backend.start()
                started = clock()
                deadline, next_identity = started + seconds, started
                evidence["started_monotonic"] = started
                evidence["clock_scope"] = dict(
                    host_clock=time.get_clock_info("monotonic").implementation,
                    packet_qpc_units="100 nanoseconds",
                    host_and_packet_epochs_combined=False)
                ready(dict(target=identity, format=fmt.record(), capture_started=True,
                           started_monotonic=started))
                while True:
                    now = clock()
                    if stop.is_set():
                        evidence["ended_by"] = "caller_stop"
                        break
                    if now >= deadline:
                        evidence["ended_by"] = "duration"
                        break
                    if now >= next_identity:
                        require(backend.observe() == identity, "The owned process changed during capture.")
                        next_identity = now + .25
                    packet = backend.packet(max_bytes - sink.audio_bytes)
                    if packet is None:
                        backend.wait(min(.05, max(0.0, deadline - clock())))
                        continue
                    require(len(evidence["packets"]) < pcm.MAX_PACKETS, "The packet bound was exhausted.")
                    require(type(packet) is pcm.Packet and type(packet.frames) is int and packet.frames > 0
                            and len(packet.data) == packet.frames * fmt.block_align
                            and type(packet.flags) is int and packet.flags & ~7 == 0,
                            "The process-loopback packet is inconsistent.")
                    require(type(packet.device_position) is int and 0 <= packet.device_position < 2**64
                            and type(packet.qpc_100ns) is int and 0 <= packet.qpc_100ns < 2**64,
                            "The original clock fields are not unsigned 64-bit integers.")
                    require(len(packet.data) <= min(pcm.MAX_PACKET_BYTES, max_bytes - sink.audio_bytes),
                            "The audio byte bound was exhausted; no packet was truncated.")
                    if packet.flags & pcm.SILENT:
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
                    evidence["signal_packets"] += peak >= pcm.SIGNAL_THRESHOLD
                    evidence["peak_normalized"] = max(evidence["peak_normalized"], peak)
                    evidence["discontinuities"] += bool(packet.flags & pcm.DISCONTINUITY)
                    evidence["timestamp_errors"] += bool(packet.flags & pcm.TIMESTAMP_ERROR)
                    evidence["packets"].append(dict(frames=packet.frames, flags=packet.flags,
                        device_position=packet.device_position, qpc_100ns=packet.qpc_100ns,
                        payload_sha256=hashlib.sha256(packet.data).hexdigest(),
                        nonzero_samples=nonzero, peak_normalized=peak))
                require(backend.observe() == identity, "The owned process changed at capture completion.")
                evidence["finished_monotonic"] = clock()
                evidence["capture_seconds"] = evidence["finished_monotonic"] - started
                evidence["audio_sha256"] = sink.digest.hexdigest()
                evidence["observation_completed"] = True
                evidence["signal_requirement_met"] = bool(
                    evidence["signal_packets"] and evidence["nonzero_samples"])
                require(evidence["signal_requirement_met"],
                        "Process loopback produced no non-silent sample evidence.")
        if isinstance(backend, _NATIVE_LOOPBACK_TYPE):
            evidence["activation"] = backend.activation_observation()
            evidence["native_stream_setup"] = backend.stream_setup_observation()
            require(evidence["activation"]["callback"]["query_overflow"] == 0,
                    "The native callback query observation exceeded its complete bound.")
        evidence["status"] = "CAPTURED"
    except BaseException as first:
        if isinstance(backend, _NATIVE_LOOPBACK_TYPE):
            try:
                evidence["activation"] = backend.activation_observation()
            except BaseException as later:
                _keep(first, later, "Native activation observation also failed")
            try:
                evidence["native_stream_setup"] = backend.stream_setup_observation()
            except BaseException as later:
                _keep(first, later, "Native stream setup observation also failed")
        evidence["error"] = type(first).__name__ + ": " + str(first)
        evidence["error_notes"] = list(getattr(first, "__notes__", ()))
        evidence["native_cleanup_complete"] = backend.cleanup_complete is True
        evidence["wav_finalized_and_closed"] = bool(sink and sink.finalized and sink.closed)
        if sink is not None and sink.finalized:
            evidence["wav_bytes"], evidence["wav_sha256"] = sink.wav_bytes, sink.wav_sha256
        if isinstance(first, (KeyboardInterrupt, SystemExit)):
            first.evidence = evidence
            raise
        raise Error("Owned process-loopback capture did not qualify: " + str(first), evidence) from first
    evidence["native_cleanup_complete"] = backend.cleanup_complete is True
    evidence["wav_finalized_and_closed"] = sink.finalized and sink.closed
    evidence["wav_bytes"], evidence["wav_sha256"] = sink.wav_bytes, sink.wav_sha256
    return evidence


def capture_owned_process(process, expected_executable, output, *, seconds=20.0,
                          max_bytes=MAX_BYTES, on_ready=None):
    """Capture only a supplied owned NVDA tree; run readiness action on caller.

    The caller retains its verified NVDA image/profile and Popen until return.
    No arbitrary-PID CLI is provided. Deadline/callback/interrupt failure requests
    stop, then retains all scopes through the worker's own target-finally event.
    The callback timing is not proof of any NVDA script or utterance execution.
    """
    require(type(seconds) in (int, float) and .25 <= seconds <= MAX_SECONDS and math.isfinite(seconds),
            "Choose a finite process-loopback duration from 0.25 to 30 seconds.")
    require(type(max_bytes) is int and 1 <= max_bytes <= MAX_BYTES,
            "Choose a process-loopback byte bound from 1 to 16777216.")
    require(on_ready is None or callable(on_ready), "The readiness action must be callable.")
    require(type(process) is subprocess.Popen and sys.platform == "win32",
            "Actual process loopback requires a retained Windows NVDA Popen.")
    return _capture_owned_worker(process, expected_executable, output,
        seconds=seconds, max_bytes=max_bytes, on_ready=on_ready, native_factory=_NativeProcessLoopback)


def capture_owned_job_process(process, expected_executable, output, *, seconds=20.0,
                              max_bytes=MAX_BYTES, on_ready=None):
    """Capture the exact reviewed JobProcess leader/tree without adopting a PID.

    The caller must retain the native job and original handle through capture,
    then stop_owned_process must positively settle the complete family before
    any runtime/profile/file/policy scope is released. This function observes
    the owned leader; it never closes or terminates the caller's native job.
    """
    require(type(seconds) in (int, float) and .25 <= seconds <= MAX_SECONDS and math.isfinite(seconds),
            "Choose a finite process-loopback duration from 0.25 to 30 seconds.")
    require(type(max_bytes) is int and 1 <= max_bytes <= MAX_BYTES,
            "Choose a process-loopback byte bound from 1 to 16777216.")
    require(on_ready is None or callable(on_ready), "The readiness action must be callable.")
    require(sys.platform == "win32", "Owned job process loopback requires Windows.")
    family = owned_job_support()
    require(type(process) is family.jobs.JobProcess,
            "Actual job process loopback requires the exact first-party JobProcess.")
    lock = getattr(process, "_cleanup_lock", None)
    require(type(lock) is type(threading.Lock()), "The native family has no original cleanup lock.")
    with lock:
        _job_fields(process, family)
    result = _capture_owned_worker(process, expected_executable, output,
        seconds=seconds, max_bytes=max_bytes, on_ready=on_ready, native_factory=_NativeJobProcessLoopback)
    result["caller_family_owner"] = "CREATION_TIME_PRIVATE_WINDOWS_JOB"
    return result


def _capture_owned_worker(process, expected_executable, output, *, seconds, max_bytes,
                          on_ready, native_factory):
    stop, started, done = threading.Event(), threading.Event(), threading.Event()
    outcome, action = {}, dict(called=False, returned=False, nvda_script_execution="NOT_ESTABLISHED")
    def ready(value):
        outcome["ready"] = value
        started.set()
    def run():
        try:
            backend = native_factory(process, expected_executable)
            outcome["result"] = _capture(backend, output, seconds, max_bytes, stop, ready)
        except BaseException as error:
            outcome["error"] = error
        finally:
            done.set()
    worker = threading.Thread(target=run, name="resonance-owned-process-loopback", daemon=False)
    first = None
    try:
        worker.start()
    except BaseException as error:
        first = error
        try:
            if inventory._confirmed_thread_creation_failure(worker, first):
                raise first
        except BaseException as later:
            if later is first:
                raise
            _keep(first, later, "Native thread-creation observation also failed")
        # An uncertain handoff may already own COM; keep the original process,
        # runtime/profile/file scopes until its own target-finally witness.
    try:
        deadline = time.monotonic() + ACTIVATION_SECONDS + seconds + 2.0
        while first is None and not done.is_set():
            if started.is_set() and not action["called"] and on_ready is not None:
                action["called"] = True
                action["started_monotonic"] = time.monotonic()
                payload = outcome["ready"]
                on_ready(dict(payload, target=dict(payload["target"]), format=dict(payload["format"])))
                action["finished_monotonic"] = time.monotonic()
                action["returned"] = True
            if time.monotonic() >= deadline:
                raise TimeoutError("The owned process-loopback observation exceeded its deadline.")
            done.wait(.01)
    except BaseException as error:
        first = _keep(first, error, "Caller process-loopback observation")
    if first is not None:
        try:
            stop.set()
        except BaseException as error:
            _keep(first, error, "Caller capture stop request")
    try:
        inventory._retain_observer_until_settled(worker, done, 2.0)
    except BaseException as error:
        first = _keep(first, error, "Retained process-loopback worker cleanup")
    if "error" in outcome:
        first = _keep(first, outcome["error"], "Settled native capture")
    if first is not None:
        if hasattr(first, "evidence") and type(first.evidence) is dict:
            first.evidence["caller_action"] = action
        raise first.with_traceback(first.__traceback__)
    require("result" in outcome and "ready" in outcome, "The native worker supplied no complete observation.")
    require(on_ready is None or action["returned"],
            "Capture completed before the requested readiness action could run.")
    result = outcome["result"]
    require(result["native_cleanup_complete"] and result["wav_finalized_and_closed"],
            "Native and WAV owners must close before process audio qualifies.")
    result["caller_action"] = action
    result["actual_native"], result["status"] = "EXECUTED", "PROCESS_AUDIO_CAPTURED"
    return result
