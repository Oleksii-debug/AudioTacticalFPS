"""Installed MADLAD7 v2 bridge; one admitted CT2 runtime owned by the parent Job.

The installed runtime-helper pin binds the reviewed current CORE adapter.
No model, UI or owner acceptance follows from this module alone.
"""
from collections import deque
from contextlib import ExitStack
import ctypes
from ctypes import wintypes
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import re
from select import select
import socket
import stat
import sys
import threading
import time
import types

HOST, PORT = "127.0.0.1", 18093
TRANSLATION_SECONDS = 570
STARTUP_SECONDS = 300
TRACE_RECORDS = 16384
TRACE_BYTES = 32 * 1024**2
MAX_EVENT = 1024**2
SINK_BYTES = 36 * 1024**2
CORE_SHA256 = "ced48052532214f63c62468261cd9dd0ebd64b62038fecb74ead1feb094fb508"
RECIPE_SHA256 = "9b87f6a61af2d572090c4f58a5035e72f5c4b054aef8afbd7e39d8a216352efb"
ENGINE = "madlad7-ct2-cpu-v2"
PROTOCOL = "madlad7b-ct2-translation/2"
PROFILE_ID = "madlad7-local-v2"
MODEL_ALIAS = "madlad7b-mt-bt-int8_float32-3a41f00-translation-v1"
MODEL = {"repository": "Nextcloud-AI/madlad400-7b-mt-bt-ct2-int8_float32",
         "revision": "3a41f00d28a9018ca7106a47c5bb789f1b237718",
         "bytes": 8312279065,
         "sha256": "028675a47ec8a287161d24c01a62796595124d48e9972eacba4b08150ef09ba5"}
RUNTIME = {"ctranslate2": "4.9.1", "sentencepiece": "0.2.3",
           "device": "cpu", "compute_type": "int8_float32",
           "intra_threads": 2, "inter_threads": 1}
SOURCE_PINS = {
    "madlad7_v2_core.py": {"bytes": 14097, "sha256": CORE_SHA256,
        "blob": "981f25b24890e91667d4529238a0a0dfc14e5276"},
    "madlad7_v2_backend.py": {"bytes": 14674,
        "sha256": "6ac0342e341e5fd006eeb4f72ad53cb3997ef7ddb52376ce6b8eacd7e3e8b1c6",
        "blob": "49558d4678f3c14fbea9b944dd8f43453fed1e19"},
    "wheel_admission.py": {"bytes": 39005,
        "sha256": "22a8e878c9f43423d812a4a69b0a3812c3632a3b75ae5d69e4a76bb7fbeccb62",
        "blob": "ac847a4319d2a62d86cfa328c3ef0ff1c9e25245"},
    "madlad7_owner_runtime.py": {"bytes": 67202,
        "sha256": "d89012a8582471cad729e9a5fea99f046ab1604a1e76366966b56ebfc09273e4",
        "blob": "eb5528cd94983d82c5143b076d7640231f61e96a"},
}
PHASES = frozenset(("lease_read", "lease_received", "source_admitted",
    "job_admitted", "listener_bound", "runtime_admitted", "parent_lease_started",
    "ready", "serving", "stopping", "runtime_after_audit", "source_after_audit",
    "stopped", "request_deadline", "request_disconnected", "active_parent_stop",
    "failed"))
STARTED = time.monotonic()


def phase(value):
    if value not in PHASES:
        raise ValueError("Unknown fixed owner phase.")
    sys.stderr.write("MADLAD7_V2_STARTUP phase=" + value
                     + " elapsed_ms=" + str(max(0, int((time.monotonic() - STARTED) * 1000))) + "\n")
    sys.stderr.flush()


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate runtime field.')
        result[key] = value
    return result


def decode(raw):
    return json.loads(raw.decode('utf-8', errors='strict'), object_pairs_hook=unique,
        parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Non-finite JSON.')))


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def regular(path, *, directory=False):
    path = Path(path).absolute()
    for item in (path, *path.parents):
        info = item.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise ValueError('Linked runtime path.')
    info = path.stat()
    if not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)):
        raise ValueError('Invalid runtime entry.')
    if not directory and info.st_nlink != 1:
        raise ValueError('Linked runtime file.')
    return info


def file_identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def held_reader(path):
    """Deny write/delete while native code uses the admitted Windows file."""
    regular(path)
    if os.name != 'nt':
        return Path(path).open('rb')
    import msvcrt
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                       ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    close = kernel.CloseHandle
    close.argtypes, close.restype = [wintypes.HANDLE], wintypes.BOOL
    handle = create(str(Path(path).absolute()), 0x80000000, 1, None, 3, 0x08000000, None)
    if handle == ctypes.c_void_p(-1).value:
        raise OSError('Cannot hold an admitted runtime file.')
    try:
        descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        close(handle)
        raise
    try:
        return os.fdopen(descriptor, 'rb')
    except BaseException:
        os.close(descriptor)
        raise


def hold_hash(held, path, expected, *, maximum, exact_size=None):
    before = regular(path)
    if before.st_size > maximum or (exact_size is not None and before.st_size != exact_size):
        raise ValueError('Runtime file size differs.')
    stream = held.enter_context(held_reader(path))
    opened = os.fstat(stream.fileno())
    if file_identity(opened) != file_identity(before):
        raise ValueError('Runtime changed before admission.')
    digest = hashlib.sha256()
    size = 0
    while True:
        block = stream.read(1024 * 1024)
        if not block:
            break
        size += len(block)
        if size > maximum:
            raise ValueError('Runtime file grew beyond its allowance.')
        digest.update(block)
    if (size != before.st_size or digest.hexdigest() != expected
            or file_identity(os.fstat(stream.fileno())) != file_identity(before)
            or file_identity(regular(path)) != file_identity(before)):
        raise ValueError('Runtime bytes changed.')
    stream.seek(0)
    return stream


def startup_line(stream):
    raw = stream.readline(1025)
    if not raw.endswith(b'\n') or len(raw) > 1024:
        raise ValueError('Invalid owner lease.')
    value = decode(raw)
    if (type(value) is not dict or set(value) != {'nonce', 'threads'}
            or type(value['nonce']) is not str or re.fullmatch('[0-9a-f]{32}', value['nonce']) is None
            or type(value['threads']) is not int or value['threads'] != 2):
        raise ValueError('Invalid owner startup settings.')
    return value


def require_owned_job():
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    current = kernel.GetCurrentProcess
    current.argtypes, current.restype = [], wintypes.HANDLE
    query = kernel.IsProcessInJob
    query.argtypes = [wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)]
    query.restype = wintypes.BOOL
    assigned = wintypes.BOOL()
    if not query(current(), None, ctypes.byref(assigned)) or not assigned.value:
        raise RuntimeError('The bridge requires its parent-owned Windows Job.')



def load_sources(directory, held):
    modules, sources = {}, {}
    for name, row in SOURCE_PINS.items():
        if (type(row["bytes"]) is not int or row["bytes"] <= 0
                or re.fullmatch("[0-9a-f]{64}", row["sha256"]) is None
                or re.fullmatch("[0-9a-f]{40}", row["blob"]) is None):
            raise ValueError("The installed runtime source is not yet bound.")
        path = directory / name
        stream = hold_hash(held, path, row["sha256"],
                           maximum=row["bytes"], exact_size=row["bytes"])
        raw = stream.read(row["bytes"] + 1)
        if (len(raw) != row["bytes"] or hashlib.sha1(
                b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest() != row["blob"]):
            raise ValueError("Source Git identity differs.")
        sources[name] = (path, stream, dict(row))
        if name == "wheel_admission.py":
            continue
        module = types.ModuleType("_madlad7_owner_" + name[:-3])
        module.__file__ = str(path)
        exec(compile(raw, str(path), "exec"), module.__dict__)
        modules[name] = module
    core = modules["madlad7_v2_core.py"]
    if (core.ENGINE != ENGINE or core.PROTOCOL != PROTOCOL
            or core.PROFILE_ID != PROFILE_ID or core.MODEL_ALIAS != MODEL_ALIAS
            or hashlib.sha256(encoded(core.RECIPE)).hexdigest() != RECIPE_SHA256):
        raise ValueError("The v2 source recipe differs.")
    return core, modules["madlad7_v2_backend.py"], modules["madlad7_owner_runtime.py"], sources


def audit_sources(sources):
    for path, stream, row in sources.values():
        before = regular(path)
        if file_identity(os.fstat(stream.fileno())) != file_identity(before):
            raise ValueError("Held source identity changed.")
        stream.seek(0)
        raw = stream.read(row["bytes"] + 1)
        if len(raw) != row["bytes"] or hashlib.sha256(raw).hexdigest() != row["sha256"]:
            raise ValueError("Held source bytes changed.")
        if file_identity(os.fstat(stream.fileno())) != file_identity(regular(path)):
            raise ValueError("Held source changed after auditing.")


def network_guard():
    def audit(event, args):
        if event in ("socket.connect", "socket.connect_ex", "socket.getaddrinfo",
                     "socket.sendto", "subprocess.Popen", "os.system",
                     "os.posix_spawn", "os.posix_spawnp"):
            raise PermissionError("The admitted owner works offline.")
        if event == "socket.bind" and args[1] != (HOST, PORT):
            raise PermissionError("Only the fixed v2 loopback endpoint is permitted.")
    sys.addaudithook(audit)


def admitted_identity(value, manifest_sha256):
    if (type(value) is not dict
            or value.get("schema") != "resonance-madlad7-owner-admitted-runtime/2"
            or value.get("admission") != "PASS"
            or value.get("manifest_sha256") != manifest_sha256):
        raise ValueError("The installed v2 runtime was not admitted.")
    exact = {"engine": ENGINE, "protocol": PROTOCOL, "profile_id": PROFILE_ID,
             "core_sha256": CORE_SHA256, "recipe_sha256": RECIPE_SHA256, "port": PORT}
    if any(value.get(key) != item for key, item in exact.items()):
        raise ValueError("The installed v2 runtime recipe differs.")
    for key, expected in (("model", MODEL), ("runtime", RUNTIME)):
        actual = value.get(key)
        if type(actual) is not dict or any(actual.get(name) != item for name, item in expected.items()):
            raise ValueError("The installed model or CPU identity differs.")
    return decode(encoded(value))


def health_identity(nonce, manifest_sha256):
    return {"schema": "resonance-madlad7-owner/2", "nonce": nonce,
        "manifest_sha256": manifest_sha256, "revision": MODEL_ALIAS,
        "engine": ENGINE, "protocol": PROTOCOL, "profile_id": PROFILE_ID,
        "core_sha256": CORE_SHA256, "recipe_sha256": RECIPE_SHA256,
        "port": PORT, "pid": os.getpid()}


class Tape:
    def __init__(self):
        self.rows, self.bytes, self.sequence, self.dropped = deque(), 0, 0, 0
        self.lock = threading.Lock()

    def add(self, event):
        if type(event) is not dict:
            raise ValueError("Only structured native observations are admitted.")
        with self.lock:
            sequence = self.sequence + 1
            raw = encoded({"sequence": sequence, "event": event})
            if len(raw) > MAX_EVENT:
                raise ValueError("A native observation exceeds its allowance.")
            self.sequence = sequence
            while self.rows and (len(self.rows) >= TRACE_RECORDS or self.bytes + len(raw) > TRACE_BYTES):
                old = self.rows.popleft()
                self.bytes -= len(old)
                self.dropped += 1
            self.rows.append(raw)
            self.bytes += len(raw)

    def snapshot(self):
        with self.lock:
            rows = list(self.rows)
            result = {"total_records": self.sequence, "retained_records": len(rows),
                "dropped_records": self.dropped, "retained_bytes": self.bytes,
                "event_limit": MAX_EVENT, "record_limit": TRACE_RECORDS, "byte_limit": TRACE_BYTES}
        result["records"] = [decode(raw) for raw in rows]
        return result


class BoundedInference:
    """The HTTP thread bounds a single CT2 thread; no unload while it is active."""
    def __init__(self, core, observed, tokenizer, translator, tape, stopping, fatal):
        self.core, self.observed = core, observed
        self.tokenizer, self.translator = tokenizer, translator
        self.tape, self.stopping, self.fatal = tape, stopping, fatal
        self.busy = False
        self.sequence = 0

    def infer(self, q, source, target, *, disconnected):
        if self.busy or self.stopping.is_set():
            raise RuntimeError("The admitted worker is not available.")
        self.sequence += 1
        index = self.sequence
        deadline = time.monotonic() + TRANSLATION_SECONDS
        done, abandoned = threading.Event(), threading.Event()
        box = {}

        def emit(event):
            self.tape.add({"request": index, "backend_event": event})

        def cancelled():
            if abandoned.is_set() or self.stopping.is_set() or disconnected():
                return True
            if time.monotonic() >= deadline:
                raise TimeoutError("The fixed outer request deadline expired.")
            return False

        def work():
            try:
                tokenizer = self.observed.ObservedTokenizer(self.tokenizer, emit)
                translator = self.observed.ObservedTranslator(self.translator, emit)
                selections = []
                def observe(event):
                    if event.get("phase") != "candidate_selection":
                        raise RuntimeError("Unexpected v2 selection observation.")
                    selections.append(event)
                    emit(event)
                result, source_tokens, output_tokens = self.core.infer(
                    tokenizer, translator, q, source, target, cancelled=cancelled, observe=observe)
                if (translator.scoring_calls != 8 * translator.calls
                        or len(selections) != translator.calls):
                    raise RuntimeError("Incomplete native generation/scoring evidence.")
                box["result"] = result
                box["counts"] = {"generation_calls": translator.calls,
                    "score_calls": translator.scoring_calls, "source_tokens": source_tokens,
                    "selected_output_tokens": output_tokens}
            except BaseException as error:
                box["error"] = error
            finally:
                done.set()

        self.tape.add({"phase": "request_begin", "request": index,
            "q": q, "source": source, "target": target, "format": "text",
            "source_sha256": hashlib.sha256(q.encode("utf-8")).hexdigest(),
            "deadline_seconds": TRANSLATION_SECONDS})
        thread = threading.Thread(target=work, name="madlad7-v2-inference", daemon=True)
        self.busy = True
        try:
            thread.start()
        except BaseException:
            self.busy = False
            raise
        while True:
            completed = done.wait(.05)
            reason = ("request_deadline" if time.monotonic() >= deadline else
                      "active_parent_stop" if self.stopping.is_set() else
                      "request_disconnected" if disconnected() else None)
            if reason is not None:
                abandoned.set()
                if not completed:
                    # Native execution is not cancellable in place. Terminating
                    # the owned process is the only honest bounded cleanup.
                    self.fatal(reason, native_active=True)
                    raise RuntimeError("Fatal process termination returned.")
                thread.join()
                self.busy = False
                if reason == "request_deadline":
                    self.fatal(reason, native_active=False)
                    raise RuntimeError("Fatal process termination returned.")
                raise InterruptedError("The native result was not accepted.")
            if completed:
                thread.join()
                self.busy = False
                break
        if "error" in box:
            raise box["error"]
        self.tape.add({"phase": "request_returned", "request": index,
            "translatedText": box["result"],
            "derivative_sha256": hashlib.sha256(box["result"].encode("utf-8")).hexdigest(),
            **box["counts"]})
        return box["result"]


class LoopbackServer(HTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.bind(self.server_address)
        self.server_address = self.socket.getsockname()
        self.server_name, self.server_port = HOST, self.server_address[1]

    def handle_error(self, request, client_address):
        # HTTPServer otherwise prints an unbounded exception traceback.
        raise RuntimeError("An unhandled owner request failed.") from None

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(15)
        return connection, address


def handler(core, service, identity, diagnostics):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_):
            pass

        def reply(self, status, value):
            raw = encoded(value)
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(raw)
            self.close_connection = True

        def disconnected(self):
            try:
                ready, _, _ = select([self.connection], [], [], 0)
                return bool(ready) and self.connection.recv(1, socket.MSG_PEEK) == b""
            except (OSError, ValueError):
                return True

        def do_GET(self):
            if self.headers.get("Origin") is not None:
                self.reply(403, {"error": "browser requests are not accepted"})
            elif self.path == "/diagnostics/" + identity["nonce"]:
                self.reply(200, diagnostics())
            elif service.stopping.is_set():
                self.reply(503, {"error": "the owned worker is stopping"})
            elif self.path == "/health/" + identity["nonce"]:
                self.reply(200, identity)
            elif self.path == "/languages":
                self.reply(200, core.CATALOG)
            else:
                self.reply(404, {"error": "unknown route"})

        def do_POST(self):
            if self.path != "/translate" or self.headers.get("Origin") is not None:
                self.reply(403, {"error": "request not permitted"})
                return
            try:
                lengths = self.headers.get_all("Content-Length") or []
                if (len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit()
                        or self.headers.get("Transfer-Encoding") is not None
                        or self.headers.get_content_type() != "application/json"):
                    raise ValueError("Invalid request framing.")
                size = int(lengths[0])
                if not 0 < size <= core.MAX_BODY:
                    raise ValueError("Invalid request size.")
                raw = self.rfile.read(size)
                if len(raw) != size:
                    raise ValueError("Incomplete request.")
                q, source, target = core.request(raw)
                if len(q) > 1000:
                    raise ValueError("The v2 outer source allowance is1000 characters.")
            except (ValueError, UnicodeError, OSError, RecursionError):
                self.reply(400, {"error": "invalid request"})
                return
            try:
                result = service.infer(q, source, target, disconnected=self.disconnected)
                self.reply(200, {"translatedText": result})
            except (InterruptedError, BrokenPipeError, ConnectionResetError):
                self.close_connection = True
            except (ValueError, RuntimeError, UnicodeError, OSError):
                self.reply(422, {"error": "the native translation was not accepted"})
    return Handler


def parent_lifetime(stream, stopping):
    # Start only after all native imports/model loading. The creation-time
    # parent Job owns the process even before this lease watcher is started.
    stream.read(1)
    stopping.set()


def write_sink(stream, value):
    raw = encoded(value)
    if len(raw) > SINK_BYTES:
        raise RuntimeError("The complete private native evidence exceeds its allowance.")
    stream.seek(0)
    if stream.write(raw) != len(raw):
        raise OSError("Short private native evidence write.")
    stream.truncate()
    stream.flush()
    os.fsync(stream.fileno())


def safe_type(error):
    name = type(error).__name__
    return name if name in {"ValueError", "RuntimeError", "OSError", "TimeoutError",
                            "InterruptedError", "KeyboardInterrupt", "SystemExit"} else "Exception"


def main():
    if (os.name != "nt" or sys.version_info[:3] != (3, 11, 18)
            or not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
            or len(sys.argv) != 3 or re.fullmatch("[0-9a-f]{64}", sys.argv[2]) is None):
        raise RuntimeError("Use the admitted direct installed CORE interpreter.")
    phase("lease_read")
    startup = startup_line(sys.stdin.buffer)
    phase("lease_received")
    payload = Path(sys.argv[1]).absolute()
    regular(payload, directory=True)
    directory = Path(__file__).absolute().parent
    temporary = Path(os.environ["TEMP"]).absolute()
    regular(temporary, directory=True)
    if temporary.is_relative_to(payload) or payload.is_relative_to(temporary):
        raise ValueError("Owned evidence and immutable payload must be separate.")
    state = {"startup_admission": "NOT_COMPLETED", "normal_runtime_after_audit": False,
             "normal_source_after_audit": False, "terminal_error_type": None,
             "forced_process_exit": False, "native_active_at_forced_exit": None,
             "parent_job_settlement": "CALLER_REQUIRED"}
    tape = Tape()
    stopping = threading.Event()
    runtime, admitted = None, None
    service = None
    with ExitStack() as held:
        sink = held.enter_context((temporary / "madlad7-v2-native-diagnostics.json").open("xb"))
        def diagnostics():
            return {"schema": "resonance-madlad7-native-diagnostics/2",
                "health": health_identity(startup["nonce"], sys.argv[2]),
                "model": MODEL, "runtime": RUNTIME,
                "runtime_admission": admitted, **state, "trace": tape.snapshot()}

        def fatal(reason, *, native_active):
            state.update(forced_process_exit=True, native_active_at_forced_exit=native_active,
                         terminal_error_type="TimeoutError" if reason == "request_deadline" else "InterruptedError",
                         normal_runtime_after_audit=False, normal_source_after_audit=False)
            try:
                tape.add({"phase": "forced_process_exit", "reason": reason,
                          "native_active": native_active, "normal_unload": False})
                write_sink(sink, diagnostics())
            finally:
                try:
                    phase(reason)
                finally:
                    # The parent retains/reaps its exact process handle and Job.
                    # Never run CT2 unload/finalization concurrently with work.
                    os._exit(1)

        try:
            core, observed, runtime, sources = load_sources(directory, held)
            phase("source_admitted")
            require_owned_job()
            phase("job_admitted")
            network_guard()
            with LoopbackServer((HOST, PORT), BaseHTTPRequestHandler) as server:
                phase("listener_bound")
                with runtime.admitted_runtime(payload, sys.argv[2], threads=2,
                        evidence=temporary / "runtime-context") as (sp, translator, observed_identity):
                    admitted = admitted_identity(observed_identity, sys.argv[2])
                    phase("runtime_admitted")
                    if time.monotonic() >= STARTED + STARTUP_SECONDS:
                        raise TimeoutError("The original startup deadline expired.")
                    threading.Thread(target=parent_lifetime,
                        args=(sys.stdin.buffer, stopping), name="madlad7-v2-parent-lease", daemon=True).start()
                    phase("parent_lease_started")
                    service = BoundedInference(core, observed, sp, translator, tape, stopping, fatal)
                    identity = health_identity(startup["nonce"], sys.argv[2])
                    server.RequestHandlerClass = handler(core, service, identity, diagnostics)
                    server.timeout = .2
                    state["startup_admission"] = "PASS"
                    phase("ready")
                    print(encoded(identity).decode("utf-8"), flush=True)
                    phase("serving")
                    try:
                        while not stopping.is_set():
                            server.handle_request()
                    finally:
                        # This fence runs before the runtime context can unload.
                        if service.busy:
                            fatal("active_parent_stop", native_active=True)
                    phase("stopping")
                state["normal_runtime_after_audit"] = True
                phase("runtime_after_audit")
            audit_sources(sources)
            state["normal_source_after_audit"] = True
            phase("source_after_audit")
        except BaseException as error:
            state["terminal_error_type"] = safe_type(error)
            raise
        finally:
            write_sink(sink, diagnostics())
    phase("stopped")


def entry_point():
    try:
        main()
    except BaseException:
        try:
            phase("failed")
        finally:
            # main already completed its available cleanup. Avoid CPython
            # finalization while an abandoned buffered-stdin daemon exists.
            os._exit(1)


if __name__ == "__main__":
    entry_point()
