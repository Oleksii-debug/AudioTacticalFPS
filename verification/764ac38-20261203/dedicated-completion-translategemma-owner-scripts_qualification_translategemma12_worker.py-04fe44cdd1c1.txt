"""Owned stdlib bridge for the exact TranslateGemma12B GGUF and native CPU server.

The admitted parent starts this direct base-interpreter child in its creation-time
kill-on-close Windows Job. The native child inherits that Job without breakaway.
No model download, package import, prompt repair or inference retry occurs here.
"""
import collections
from contextlib import ExitStack
import ctypes
from ctypes import wintypes
import hashlib
import http.client
from http.server import BaseHTTPRequestHandler, HTTPServer
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
from select import select
import socket
import stat
import subprocess
import sys
import threading
import time

STARTED = time.monotonic()
STARTUP_SECONDS, TRANSLATION_SECONDS = 300, 570
HOST, PORT, NATIVE_PORT = '127.0.0.1', 18091, 18092
MAX_BODY = 128 * 1024
MAX_NATIVE_BODY = 2 * 1024 * 1024
TRACE_RECORDS, TRACE_BYTES = 512, 24 * 1024 * 1024
PHASES = frozenset(('lease_read', 'runtime_verify', 'runtime_verified',
    'model_verify', 'model_verified', 'capacity_admitted', 'listener_bound',
    'native_start', 'native_started', 'native_health', 'native_admitted',
    'ready', 'serving', 'stopping', 'stopped', 'failed'))


def phase(value):
    if value not in PHASES:
        raise ValueError('Invalid fixed startup phase.')
    elapsed = max(0, int((time.monotonic() - STARTED) * 1000))
    sys.stderr.write('TRANSLATEGEMMA12_STARTUP phase=' + value + ' elapsed_ms=' + str(elapsed) + '\n')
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


def verify(held, root, manifest_sha256):
    regular(root, directory=True)
    path = root / 'manifest.json'
    if regular(path).st_size > 1024 * 1024:
        raise ValueError('Runtime manifest exceeds its allowance.')
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != manifest_sha256:
        raise ValueError('Runtime manifest changed.')
    hold_hash(held, path, manifest_sha256, maximum=1024 * 1024)
    value = decode(raw)
    keys = {'schema', 'engine', 'revision', 'protocol', 'license_accepted',
            'trusted_weights', 'model', 'native', 'files'}
    if (type(value) is not dict or set(value) != keys or type(value['schema']) is not int
            or value['schema'] != 1 or value['license_accepted'] is not True
            or value['trusted_weights'] is not True):
        raise ValueError('Runtime manifest is not admitted.')
    files = value['files']
    if (type(files) is not dict or not 3 <= len(files) <= 4096
            or not {'worker.py', 'translategemma_core.py', 'native/llama-server.exe'} <= set(files)):
        raise ValueError('Incomplete runtime inventory.')
    folded = set()
    for name, digest in files.items():
        part = PurePosixPath(name) if type(name) is str else None
        if (part is None or part.is_absolute() or part.as_posix() != name
                or '\\' in name or ':' in name or any(p in ('', '.', '..') for p in part.parts)
                or name == 'manifest.json' or name.casefold() in folded
                or type(digest) is not str or re.fullmatch('[0-9a-f]{64}', digest) is None):
            raise ValueError('Invalid runtime inventory path.')
        folded.add(name.casefold())
    found, pending, entries, total = set(), [root], 0, 0
    while pending:
        parent = pending.pop()
        regular(parent, directory=True)
        for entry in parent.iterdir():
            entries += 1
            if entries > 8192:
                raise ValueError('Runtime inventory exceeds its allowance.')
            info = entry.lstat()
            if stat.S_ISDIR(info.st_mode):
                regular(entry, directory=True)
                pending.append(entry)
            elif entry != path:
                regular(entry)
                name = entry.relative_to(root).as_posix()
                if name not in files:
                    raise ValueError('Unexpected runtime file.')
                total += info.st_size
                if total > 512 * 1024 * 1024:
                    raise ValueError('Runtime byte inventory exceeds its allowance.')
                hold_hash(held, entry, files[name], maximum=256 * 1024 * 1024)
                found.add(name)
    if found != set(files):
        raise ValueError('Incomplete runtime inventory.')
    return value


def load_core(root, manifest):
    spec = importlib.util.spec_from_file_location('translategemma_core', root / 'translategemma_core.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if (manifest['engine'] != module.ENGINE or manifest['revision'] != module.REVISION
            or manifest['protocol'] != module.PROTOCOL or manifest['model'] != module.MODEL
            or manifest['native'] != module.NATIVE
            or hashlib.sha256(module.CHAT_TEMPLATE.encode('utf-8')).hexdigest()
                != module.CHAT_TEMPLATE_SHA256):
        raise ValueError('The explicit engine identity changed.')
    return module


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


def parent_lifetime():
    sys.stdin.buffer.read(1)
    os._exit(0)


def windows_capacity():
    if os.name != 'nt':
        raise RuntimeError('The delivered worker requires Windows.')
    class Memory(ctypes.Structure):
        _fields_ = [('length', wintypes.DWORD), ('load', wintypes.DWORD)] + [
            (name, ctypes.c_ulonglong) for name in ('total', 'available', 'page_total',
                'page_available', 'virtual_total', 'virtual_available', 'extended')]
    value = Memory()
    value.length = ctypes.sizeof(value)
    query = ctypes.WinDLL('kernel32', use_last_error=True).GlobalMemoryStatusEx
    query.argtypes, query.restype = [ctypes.POINTER(Memory)], wintypes.BOOL
    if not query(ctypes.byref(value)):
        raise OSError('Cannot measure current memory.')
    minimum = 9660827392 + (3 * 1024 ** 3 // 2) + 2 * 1024 ** 3
    result = {'total_memory_bytes': value.total, 'available_memory_bytes': value.available,
              'available_commit_bytes': value.page_available, 'minimum_available_bytes': minimum,
              'kv_cache_estimate_bytes': 3 * 1024 ** 3 // 2,
              'additional_workspace_reserve_bytes': 2 * 1024 ** 3,
              'logical_cpu_count': os.cpu_count(), 'configured_native_threads': 2}
    if min(value.available, value.page_available) < minimum:
        raise RuntimeError('There is insufficient available memory for this fixed CPU model.')
    return result


def process_memory(pid):
    if os.name != 'nt' or type(pid) is not int or pid <= 0:
        raise ValueError('A real Windows process is required.')
    class Counters(ctypes.Structure):
        _fields_ = [('cb', wintypes.DWORD), ('faults', wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in ('peak_working', 'working', 'peak_paged',
                'paged', 'peak_nonpaged', 'nonpaged', 'commit', 'peak_commit', 'private')]
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    opener = kernel.OpenProcess
    opener.argtypes, opener.restype = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE
    close = kernel.CloseHandle
    close.argtypes, close.restype = [wintypes.HANDLE], wintypes.BOOL
    query = kernel.K32GetProcessMemoryInfo
    query.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    query.restype = wintypes.BOOL
    handle = opener(0x1000, False, pid)
    if not handle:
        raise OSError('Cannot observe the owned process.')
    try:
        value = Counters()
        value.cb = ctypes.sizeof(value)
        if not query(handle, ctypes.byref(value), value.cb):
            raise OSError('Cannot measure the owned process.')
        return {'pid': pid, 'peak_working_set_bytes': value.peak_working,
                'working_set_bytes': value.working, 'peak_commit_bytes': value.peak_commit,
                'private_commit_bytes': value.private}
    finally:
        if not close(handle):
            raise OSError('Cannot close the process observation handle.')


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


def native_command(core, root, model, threads):
    if type(threads) is not int or threads != 2:
        raise ValueError('The CPU thread recipe changed.')
    return [str(root / core.NATIVE['executable']), '--model', str(model),
        '--alias', core.REVISION, '--host', HOST, '--port', str(NATIVE_PORT),
        '--ctx-size', '4096', '--parallel', '1', '--threads', '2', '--threads-batch', '2',
        '--n-gpu-layers', '0', '--override-tensor', '.*=CPU',
        '--batch-size', '512', '--ubatch-size', '128', '--flash-attn', 'off',
        '--cache-type-k', 'f16', '--cache-type-v', 'f16',
        '--load-mode', 'mmap', '--no-repack', '--no-context-shift', '--no-cont-batching',
        '--no-slots', '--no-webui', '--no-ui-mcp-proxy', '--offline', '--jinja',
        '--no-warmup', '--log-disable']


def native_environment(root, nonce):
    result = {name: os.environ[name] for name in ('SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP')
              if name in os.environ}
    result['PATH'] = str(root / 'native')
    result['LLAMA_API_KEY'] = nonce
    result['HF_HUB_OFFLINE'] = '1'
    result['DO_NOT_TRACK'] = '1'
    return result


def network_guard(command, environment):
    allowed = tuple(command)
    command_line = subprocess.list2cmdline(command)
    def audit(event, args):
        if event in ('socket.connect', 'socket.connect_ex'):
            if args[1] != (HOST, NATIVE_PORT):
                raise PermissionError('Only the owned native endpoint is permitted.')
        elif event == 'socket.getaddrinfo':
            if args[0] != HOST or args[1] != NATIVE_PORT:
                raise PermissionError('Only numeric owned loopback is permitted.')
        elif event == 'socket.bind':
            if args[1] != (HOST, PORT):
                raise PermissionError('Only the selected bridge port is permitted.')
        elif event == 'subprocess.Popen':
            if (args[0] != allowed[0] or args[1] != command_line
                    or str(args[2]) != str(Path(allowed[0]).parent)
                    or args[3] != environment):
                raise PermissionError('Only the exact reviewed native command is permitted.')
        elif event in ('os.system', 'os.posix_spawn', 'os.posix_spawnp'):
            raise PermissionError('No other child command is permitted.')
    sys.addaudithook(audit)


class Tape:
    def __init__(self):
        self.rows, self.bytes, self.sequence, self.dropped = collections.deque(), 0, 0, 0
        self.lock = threading.Lock()
        self.polls = {'ready': 0, 'loading': 0, 'unavailable': 0}

    def add(self, method, route, request, status, response, *, complete=True, closed=True, error_type=None):
        # Only bodies and the fixed route enter this private ephemeral record.
        # Authorization headers and the internal key are never captured.
        try:
            response_text = response.decode('utf-8', errors='strict')
        except UnicodeError:
            response_text = None
        row = {'sequence': 0, 'method': method, 'route': route,
               'request_utf8': request.decode('utf-8'),
               'request_bytes': len(request), 'request_sha256': hashlib.sha256(request).hexdigest(),
               'status': status, 'response_complete': complete, 'connection_closed': closed,
               'error_type': error_type, 'response_utf8': response_text,
               'response_utf8_complete': response_text is not None,
               'response_bytes': len(response), 'response_sha256': hashlib.sha256(response).hexdigest()}
        with self.lock:
            self.sequence += 1
            row['sequence'] = self.sequence
            size = len(encoded(row))
            while self.rows and (len(self.rows) >= TRACE_RECORDS or self.bytes + size > TRACE_BYTES):
                _, removed = self.rows.popleft()
                self.bytes -= removed
                self.dropped += 1
            if size > TRACE_BYTES:
                self.dropped += 1
                return
            self.rows.append((row, size))
            self.bytes += size

    def snapshot(self):
        with self.lock:
            return {'records': [row for row, _ in self.rows], 'total_records': self.sequence,
                    'retained_records': len(self.rows), 'dropped_records': self.dropped,
                    'retained_bytes': self.bytes, 'readiness_polls': dict(self.polls),
                    'readiness_poll_bodies_retained': False}


class NativeHTTPError(RuntimeError):
    def __init__(self, status):
        self.status = status
        super().__init__('The owned native HTTP status is not accepted.')


class Native:
    def __init__(self, core, command, environment):
        self.core, self.command, self.environment = core, command, environment
        self.process, self.reader = None, None
        self.tail, self.tail_bytes, self.tail_dropped = collections.deque(), 0, 0
        self.tail_lock, self.abort_lock = threading.Lock(), threading.Lock()
        self.tape = Tape()
        self.failed = False
        self.memory = None
        self.reader_error = False
        self.cleanup_complete = False

    def start(self):
        require_owned_job()
        # No CREATE_BREAKAWAY_FROM_JOB: the parent Job owns this child at birth.
        self.process = subprocess.Popen(self.command, executable=self.command[0],
            cwd=Path(self.command[0]).parent,
            env=self.environment, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, close_fds=True, creationflags=subprocess.CREATE_NO_WINDOW)
        def drain():
            try:
                while True:
                    block = self.process.stdout.read(4096)
                    if not block:
                        return
                    with self.tail_lock:
                        self.tail.append(block)
                        self.tail_bytes += len(block)
                        while self.tail_bytes > 128 * 1024:
                            removed = len(self.tail.popleft())
                            self.tail_bytes -= removed
                            self.tail_dropped += removed
            except BaseException:
                self.reader_error = True
        self.reader = threading.Thread(target=drain, name='translategemma12-native-output', daemon=True)
        self.reader.start()

    def alive(self):
        return (not self.failed and self.process is not None
                and self.process.poll() is None and not self.reader_error)

    def stop(self):
        with self.abort_lock:
            if self.process is not None and self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=5)
            if self.reader is not None and self.reader.ident is not None:
                self.reader.join(timeout=5)
                if self.reader.is_alive():
                    raise RuntimeError('The stopped native output reader did not settle.')
            if self.process is not None and self.process.stdout is not None:
                self.process.stdout.close()
            self.cleanup_complete = True

    def sample(self):
        if self.process is not None and self.process.poll() is None:
            self.memory = process_memory(self.process.pid)
        return self.memory

    def _exchange(self, method, route, value, timeout, *, record=True):
        request = b'' if value is None else self.core.encoded(value)
        connection = http.client.HTTPConnection(HOST, NATIVE_PORT, timeout=timeout)
        status, raw, complete, error_type = None, b'', False, None
        try:
            headers = {'Authorization': 'Bearer ' + self.environment['LLAMA_API_KEY'],
                       'Accept': 'application/json', 'Connection': 'close'}
            if value is not None:
                headers['Content-Type'] = 'application/json'
            connection.request(method, route, body=None if value is None else request, headers=headers)
            response = connection.getresponse()
            status = response.status
            raw = response.read(MAX_NATIVE_BODY + 1)
            if len(raw) > MAX_NATIVE_BODY:
                raise ValueError('Native response exceeds its allowance.')
            complete = True
            if status != 200:
                raise NativeHTTPError(status)
            if (response.getheader('Content-Encoding') not in (None, 'identity')
                    or response.getheader('Content-Type', '').split(';', 1)[0] != 'application/json'):
                raise ValueError('The owned native response was not complete JSON.')
            return self.core.decode(raw)
        except BaseException as failure:
            error_type = type(failure).__name__
            if error_type not in {'ValueError', 'ProtocolError', 'NativeHTTPError', 'OSError',
                                  'TimeoutError', 'ConnectionResetError', 'ConnectionRefusedError',
                                  'RemoteDisconnected', 'IncompleteRead'}:
                error_type = 'Exception'
            raise
        finally:
            closed = False
            try:
                connection.close()
                closed = True
            finally:
                if record:
                    self.tape.add(method, route, request, status, raw,
                                  complete=complete, closed=closed, error_type=error_type)

    def wait_ready(self, deadline):
        while time.monotonic() < deadline:
            if not self.alive():
                raise RuntimeError('The owned native process exited during loading.')
            try:
                value = self._exchange('GET', '/health', None, 2, record=False)
                if value != {'status': 'ok'}:
                    raise ValueError('The native health response changed.')
                self.tape.polls['ready'] += 1
                self.sample()
                return
            except (OSError, http.client.HTTPException):
                self.tape.polls['unavailable'] += 1
            except NativeHTTPError as failure:
                if failure.status != 503:
                    raise
                # Only the actual model-loading status is retried. An unexpected
                # 200 body,401,redirect or other refusal ends startup immediately.
                self.tape.polls['loading'] += 1
            time.sleep(.2)
        raise TimeoutError('The owned native process did not become ready in time.')

    def call(self, method, route, value, *, deadline, cancelled=lambda: False):
        if (method, route) not in {('GET', '/props'), ('GET', '/v1/models'),
                ('POST', '/tokenize'), ('POST', '/apply-template'),
                ('POST', '/completion'), ('POST', '/detokenize')}:
            raise ValueError('Unreviewed native route.')
        if not self.alive() or cancelled() or time.monotonic() >= deadline:
            raise InterruptedError('Native work is no longer admitted.')
        result, error, done = [], [], threading.Event()
        def exchange():
            try:
                result.append(self._exchange(method, route, value,
                    min(TRANSLATION_SECONDS, max(.01, deadline - time.monotonic()))))
            except BaseException as failure:
                error.append(failure)
            finally:
                done.set()
        thread = threading.Thread(target=exchange, name='translategemma12-native-request', daemon=True)
        thread.start()
        try:
            while not done.wait(.1):
                if cancelled() or time.monotonic() >= deadline or not self.alive():
                    self.failed = True
                    # Ending this native process settles any pending model work;
                    # it is not silently reused or replayed after cancellation.
                    self.stop()
                    thread.join(timeout=5)
                    if thread.is_alive():
                        raise RuntimeError('The cancelled native request did not settle.')
                    raise InterruptedError('Native translation cancelled.')
            thread.join(timeout=5)
            if thread.is_alive():
                raise RuntimeError('The completed native reader did not settle.')
            if cancelled() or time.monotonic() >= deadline or not self.alive():
                self.failed = True
                self.stop()
                raise InterruptedError('Native translation cancelled.')
            self.sample()
            if error:
                raise error[0]
            return result[0]
        except BaseException:
            if not done.is_set():
                self.failed = True
                self.stop()
                thread.join(timeout=5)
            raise

    def report(self):
        self.sample()
        with self.tail_lock:
            tail = b''.join(self.tail)
        return {'native_pid': None if self.process is None else self.process.pid,
                'native_alive': self.alive(), 'native_memory': self.memory,
                'native_cleanup_complete': self.cleanup_complete,
                'native_log_tail_utf8': tail.decode('utf-8', errors='replace'),
                'native_log_tail_bytes': len(tail),
                'native_log_tail_truncated': self.tail_dropped != 0,
                'native_log_dropped_bytes': self.tail_dropped,
                'native_log_tail_sha256': hashlib.sha256(tail).hexdigest(),
                'native_reader_failed': self.reader_error, 'native_wire': self.tape.snapshot()}


class LoopbackServer(HTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        if os.name == 'nt':
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.bind(self.server_address)
        self.server_address = self.socket.getsockname()
        self.server_name, self.server_port = HOST, self.server_address[1]

    def service_actions(self):
        native = getattr(self, 'native', None)
        if native is not None and not native.alive():
            raise RuntimeError('The owned native process is no longer available.')

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(15)
        return connection, address


def handler(core, native, identity, frame, diagnostics):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def log_message(self, *_):
            pass

        def reply(self, status, value):
            raw = encoded(value)
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(raw)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Connection', 'close')
            self.end_headers()
            self.wfile.write(raw)
            self.close_connection = True

        def disconnected(self):
            try:
                ready, _, _ = select([self.connection], [], [], 0)
                return bool(ready) and self.connection.recv(1, socket.MSG_PEEK) == b''
            except OSError:
                return True

        def do_GET(self):
            if self.headers.get('Origin') is not None:
                self.reply(403, {'error': 'browser requests are not accepted'})
            elif self.path == '/diagnostics/' + identity['nonce']:
                self.reply(200, diagnostics())
            elif not native.alive():
                self.reply(503, {'error': 'the owned native process is unavailable'})
            elif self.path == '/health/' + identity['nonce']:
                self.reply(200, identity)
            elif self.path == '/languages':
                self.reply(200, core.CATALOG)
            else:
                self.reply(404, {'error': 'unknown route'})

        def do_POST(self):
            if self.path != '/translate' or self.headers.get('Origin') is not None:
                self.reply(403, {'error': 'request not permitted'})
                return
            try:
                lengths = self.headers.get_all('Content-Length') or []
                if (len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit()
                        or self.headers.get('Transfer-Encoding') is not None
                        or self.headers.get_content_type() != 'application/json'):
                    raise ValueError('Invalid request framing.')
                size = int(lengths[0])
                if not 0 < size <= MAX_BODY:
                    raise ValueError('Invalid request size.')
                raw = self.rfile.read(size)
                if len(raw) != size:
                    raise ValueError('Incomplete request.')
                value = core.decode(raw, MAX_BODY)
                if (type(value) is not dict or set(value) != {'q', 'source', 'target', 'format'}
                        or value['format'] != 'text'):
                    raise ValueError('The exact plain-text application wire is required.')
                value = {name: value[name] for name in ('q', 'source', 'target')}
                core.source_request(value)
            except (ValueError, UnicodeError, OSError, RecursionError):
                self.reply(400, {'error': 'invalid request'})
                return
            try:
                deadline = time.monotonic() + TRANSLATION_SECONDS
                def call(method, route, body):
                    return native.call(method, route, body, deadline=deadline,
                                       cancelled=self.disconnected)
                translated = core.translate(call, value, frame=frame,
                                            cancelled=self.disconnected)
                self.reply(200, {'translatedText': translated})
            except (InterruptedError, BrokenPipeError, ConnectionResetError):
                return
            except (ValueError, RuntimeError, UnicodeError, OSError, http.client.HTTPException):
                self.reply(422, {'error': 'the exact native translation was not accepted'})
    return Handler


def main():
    if (os.name != 'nt' or sys.version_info[:3] != (3, 11, 18) or len(sys.argv) != 4
            or re.fullmatch('[0-9a-f]{64}', sys.argv[2]) is None):
        raise RuntimeError('Use the admitted installed Windows runtime.')
    phase('lease_read')
    startup = startup_line(sys.stdin.buffer)
    root = Path(sys.argv[1]).absolute()
    model = Path(sys.argv[3]).absolute()
    regular(root, directory=True)
    regular(model)
    if model.is_relative_to(root):
        raise ValueError('The canonical model must remain outside the temporary runtime.')
    with ExitStack() as held:
        phase('runtime_verify')
        manifest = verify(held, root, sys.argv[2])
        core = load_core(root, manifest)
        phase('runtime_verified')
        phase('model_verify')
        hold_hash(held, model, core.MODEL['sha256'],
                  maximum=core.MODEL['bytes'], exact_size=core.MODEL['bytes'])
        phase('model_verified')
        capacity = windows_capacity()
        phase('capacity_admitted')
        command = native_command(core, root, model, startup['threads'])
        environment = native_environment(root, startup['nonce'])
        network_guard(command, environment)
        # Only stdlib is imported here; no pending native-library initialization
        # needs stdin. The parent Job has owned this worker since creation.
        threading.Thread(target=parent_lifetime, name='translategemma12-parent-lease', daemon=True).start()
        native = Native(core, command, environment)
        state = {'startup_admission': 'NOT_COMPLETED', 'terminal_error_type': None,
                 'cleanup_error_type': None,
                 'post_stop_sink_scope': 'BEST_EFFORT; parent Job force-stop can interrupt this file'}
        sink_path = root.parent / 'translategemma12-native-diagnostics.json'
        regular(root.parent, directory=True)
        # This exclusive file is in the parent's owned temporary directory, not
        # inside the immutable runtime or the user's retained model folder.
        sink = held.enter_context(sink_path.open('xb'))
        def diagnostics():
            return {'schema': 'resonance-translategemma12-native-diagnostics/1',
                'protocol': core.PROTOCOL, 'revision': core.REVISION,
                'manifest_sha256': sys.argv[2], 'model': core.MODEL, 'native': core.NATIVE,
                'capacity': capacity, 'worker_memory': process_memory(os.getpid()),
                **state, **native.report()}
        with LoopbackServer((HOST, PORT), BaseHTTPRequestHandler) as server:
            phase('listener_bound')
            try:
                phase('native_start')
                native.start()
                phase('native_started')
                native.wait_ready(STARTED + STARTUP_SECONDS)
                phase('native_health')
                def call(method, route, value):
                    return native.call(method, route, value,
                                       deadline=STARTED + STARTUP_SECONDS)
                frame, admitted = core.admit(call, model)
                state['startup_admission'] = 'PASS'
                state['native_admission'] = admitted
                state['frame_token_ids'] = {name: list(part) for name, part in frame._asdict().items()}
                phase('native_admitted')
                identity = {'schema': 'resonance-translategemma12-owner/1', 'nonce': startup['nonce'],
                    'manifest_sha256': sys.argv[2], 'revision': core.REVISION,
                    'protocol': core.PROTOCOL, 'port': PORT, 'pid': os.getpid()}
                server.RequestHandlerClass = handler(core, native, identity, frame, diagnostics)
                server.native = native
                phase('ready')
                print(json.dumps(identity, ensure_ascii=False, allow_nan=False), flush=True)
                phase('serving')
                server.serve_forever(poll_interval=.2)
            finally:
                failure_type = sys.exc_info()[0]
                if failure_type is not None:
                    name = failure_type.__name__
                    state['terminal_error_type'] = (name if name in {
                        'ValueError', 'ProtocolError', 'NativeHTTPError', 'OSError', 'TimeoutError',
                        'RuntimeError', 'InterruptedError', 'KeyboardInterrupt'} else 'Exception')
                try:
                    try:
                        phase('stopping')
                        native.sample()
                    finally:
                        native.stop()
                except BaseException as cleanup_error:
                    name = type(cleanup_error).__name__
                    state['cleanup_error_type'] = (name if name in {
                        'OSError', 'RuntimeError', 'TimeoutError', 'KeyboardInterrupt'} else 'Exception')
                    raise
                finally:
                    # This is optional failure evidence. The parent may force-stop
                    # the entire Job before this block runs or before the file is
                    # complete. Successful qualification uses the full live trace
                    # followed by the parent's independent Job settlement proof.
                    raw = encoded(diagnostics())
                    if len(raw) > TRACE_BYTES + 2 * 1024 * 1024:
                        raise RuntimeError('The private native evidence exceeds its allowance.')
                    sink.write(raw)
                    sink.flush()
                    os.fsync(sink.fileno())
                phase('stopped')


def entry_point():
    try:
        main()
    except BaseException:
        try:
            phase('failed')
            # Native bodies remain in private owned diagnostics, never public errors.
            print('{"error":"The reviewed local translator could not start."}', flush=True)
        except BaseException:
            pass
        # main() has unwound its native cleanup, listener and held-file contexts.
        # Its daemon lease reader may still hold the buffered stdin lock while
        # the parent pipe stays open; do not finalize Python around that reader.
        os._exit(1)


if __name__ == '__main__':
    entry_point()
