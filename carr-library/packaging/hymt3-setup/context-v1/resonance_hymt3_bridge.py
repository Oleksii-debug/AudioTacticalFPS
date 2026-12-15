"""Owned Hy-MT3 bridge for the existing numeric-loopback translation provider.

This module uses the installed application owner. It never downloads, registers a
provider, imports a checkout, or writes source/translation text to a diagnostic log.
"""
from __future__ import annotations

from collections import deque
from contextlib import contextmanager
import ctypes
import http.client
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import select
import socket
import struct
import threading
import time

from carr_library.audio.capture_process import start_owned_process, stop_owned_process
from carr_library.audio import windows_job

HOST = '127.0.0.1'
CATALOG = [{'code': 'en', 'name': 'English', 'targets': ['uk']},
           {'code': 'uk', 'name': 'Ukrainian', 'targets': ['en']}]
MAX_BODY, MAX_SOURCE_CHARS = 65536, 5000
MAX_LOG, REQUEST_SECONDS, START_SECONDS = 256 * 1024, 600, 300
GIB = 1024**3


def require(value, message):
    if not value:
        raise ValueError(message)


class RequestError(ValueError):
    """A rejected client input has not started model generation."""


def source_request(protocol, raw):
    try:
        value = protocol.strict_json(raw, MAX_BODY)
        require(type(value) is dict and set(value) == {'q', 'source', 'target', 'format'},
                'An explicit text and direction request is required.')
        require(all(type(value[key]) is str for key in value), 'Text fields must be strings.')
        q, source, target = value['q'], value['source'], value['target']
        require(value['format'] == 'text' and source + '-' + target in ('en-uk', 'uk-en'),
                'Choose an explicit English/Ukrainian direction.')
        require(bool(q.strip()) and len(q) <= MAX_SOURCE_CHARS, 'Source text exceeds the allowance.')
        protocol.user_prompt(q, source + '-' + target)
        return q, source + '-' + target
    except (ValueError, UnicodeError, TypeError) as error:
        raise RequestError('The source text or explicit translation direction is invalid.') from error


def context_source_request(protocol, raw):
    """Reject implicit/missing context; never reinterpret an old request."""
    try:
        value = protocol.strict_json(raw, MAX_BODY)
        require(type(value) is dict and set(value) == {'q', 'source', 'target', 'format', 'background'},
                'An explicit context request is required.')
        require(all(type(value[key]) is str for key in value), 'Context fields must be strings.')
        q, source, target, background = (value[key] for key in ('q', 'source', 'target', 'background'))
        direction = source + '-' + target
        require(value['format'] == 'text' and direction in ('en-uk', 'uk-en')
                and bool(q.strip()) and len(q) <= MAX_SOURCE_CHARS, 'Invalid source or direction.')
        protocol.context_user_prompt(q, direction, background)
        return q, direction, background
    except (ValueError, UnicodeError, TypeError) as error:
        raise RequestError('The source, direction or explicit background is invalid.') from error


def terminology_source_request(protocol, raw):
    """Separate JSON route; ordinary background is never interpreted as terms."""
    try:
        value = protocol.strict_json(raw, MAX_BODY)
        require(type(value) is dict and set(value) == {'q', 'source', 'target', 'format', 'terms'},
                'An explicit terminology request is required.')
        q, source, target, fmt, pairs = (value[key] for key in ('q', 'source', 'target', 'format', 'terms'))
        require(all(type(item) is str for item in (q, source, target, fmt))
                and fmt == 'text' and bool(q.strip()) and len(q) <= MAX_SOURCE_CHARS
                and type(pairs) is list and all(type(pair) is list for pair in pairs),
                'Invalid terminology request fields.')
        terms = tuple(tuple(pair) for pair in pairs)
        direction = source + '-' + target
        protocol.terminology_user_prompt(q, direction, terms)
        return q, direction, terms
    except (ValueError, UnicodeError, TypeError) as error:
        raise RequestError('The source, direction or explicit terminology is invalid.') from error


class LocalServer(HTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def reserve_backend():
    reservation = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            reservation.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        reservation.bind((HOST, 0))
        return reservation
    except BaseException:
        reservation.close()
        raise


def listener_pids(port):
    api = ctypes.WinDLL('iphlpapi', use_last_error=True)
    function = api.GetExtendedTcpTable
    function.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32),
                         ctypes.c_int, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    function.restype = ctypes.c_uint32
    size = ctypes.c_uint32()
    code = function(None, ctypes.byref(size), False, 2, 3, 0)
    require(code in (0, 122) and 4 <= size.value <= 4 * 1024**2, 'TCP ownership table bound.')
    for attempt in range(3):
        raw = ctypes.create_string_buffer(size.value)
        code = function(raw, ctypes.byref(size), False, 2, 3, 0)
        if code != 122:
            break
        require(size.value <= 4 * 1024**2, 'TCP ownership table exceeds its bound.')
    require(code == 0, 'Cannot observe actual listener ownership.')
    data = raw.raw[:size.value]
    count = struct.unpack_from('<I', data)[0]
    require(count <= 100000 and 4 + count * 24 <= len(data), 'Invalid TCP ownership table.')
    pids = set()
    for index in range(count):
        state, local, local_port, remote, remote_port, pid = struct.unpack_from('<6I', data, 4 + index * 24)
        if state == 2 and socket.ntohs(local_port & 0xffff) == port:
            address = socket.inet_ntoa(struct.pack('<I', local))
            require(address == HOST, 'A non-loopback listener occupies the selected port.')
            pids.add(pid)
    return pids


def cpu_mask():
    api = ctypes.WinDLL('kernel32', use_last_error=True)
    api.GetCurrentProcess.restype = ctypes.c_void_p
    api.GetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t),
                                          ctypes.POINTER(ctypes.c_size_t)]
    api.GetProcessAffinityMask.restype = ctypes.c_int
    process, system = ctypes.c_size_t(), ctypes.c_size_t()
    require(api.GetProcessAffinityMask(api.GetCurrentProcess(), ctypes.byref(process),
                                       ctypes.byref(system)), 'Cannot read native CPU allowance.')
    bits = [1 << index for index in range(64) if process.value & (1 << index)]
    require(len(bits) >= 2, 'This local model profile requires two available CPU cores.')
    return bits[0] | bits[1]



def memory_capacity():
    class Memory(ctypes.Structure):
        _fields_ = [('length', ctypes.c_uint32), ('load', ctypes.c_uint32),
                    ('total_physical', ctypes.c_uint64), ('available_physical', ctypes.c_uint64),
                    ('total_pagefile', ctypes.c_uint64), ('available_pagefile', ctypes.c_uint64),
                    ('total_virtual', ctypes.c_uint64), ('available_virtual', ctypes.c_uint64),
                    ('available_extended', ctypes.c_uint64)]
    value = Memory()
    value.length = ctypes.sizeof(value)
    api = ctypes.WinDLL('kernel32', use_last_error=True)
    api.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(Memory)]
    api.GlobalMemoryStatusEx.restype = ctypes.c_int
    require(api.GlobalMemoryStatusEx(ctypes.byref(value)),
            'Cannot observe actual available memory before starting the model.')
    require(value.available_physical >= 10 * GIB,
            'This 7B CPU profile needs at least 10 GiB of available RAM. Close other large applications and retry.')
    return {'available_memory_bytes': value.available_physical, 'minimum_memory_bytes': 10 * GIB}

def native_limits(process):
    mask = cpu_mask()
    limits = windows_job._ExtendedLimits()
    limits.BasicLimitInformation.LimitFlags = 0x2000 | 0x0200 | 0x0010 | 0x0008
    limits.BasicLimitInformation.Affinity = mask
    limits.BasicLimitInformation.ActiveProcessLimit = 1
    limits.JobMemoryLimit = 12 * GIB
    require(process._api.SetInformationJobObject(process._job, 9, ctypes.byref(limits),
            ctypes.sizeof(limits)), 'Cannot apply the native resource bounds.')
    observed = windows_job._ExtendedLimits()
    require(process._api.QueryInformationJobObject(process._job, 9, ctypes.byref(observed),
            ctypes.sizeof(observed), None), 'Cannot read native resource bounds.')
    require(observed.BasicLimitInformation.LimitFlags == limits.BasicLimitInformation.LimitFlags
            and observed.BasicLimitInformation.Affinity == mask
            and observed.BasicLimitInformation.ActiveProcessLimit == 1
            and observed.JobMemoryLimit == 12 * GIB, 'Native resource bounds changed.')
    return {'cpu_affinity': mask, 'job_memory_bytes': 12 * GIB, 'active_process_limit': 1}


def child_environment(native, temporary):
    allowed = {'systemroot', 'windir', 'systemdrive', 'comspec', 'number_of_processors',
               'processor_architecture', 'processor_identifier'}
    result = {key: value for key, value in os.environ.items() if key.casefold() in allowed}
    system = Path(os.environ.get('SystemRoot', r'C:\Windows'))
    result.update(PATH=str(native) + os.pathsep + str(system / 'System32'),
        TEMP=str(temporary), TMP=str(temporary), OMP_NUM_THREADS='2',
        OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1',
        HF_HUB_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1')
    return result


def server_command(protocol, executable, model, port):
    require(type(port) is int and 1024 <= port <= 65535, 'Invalid private local port.')
    return [str(executable), '--model', str(model), '--alias', protocol.ALIAS,
            '--host', HOST, '--port', str(port), '--ctx-size', str(protocol.CONTEXT),
            '--predict', str(protocol.MAX_OUTPUT), '--parallel', '1', '--threads', '2',
            '--threads-batch', '2', '--batch-size', '128', '--ubatch-size', '128',
            '--n-gpu-layers', '0', '--fit', 'off', '--load-mode', 'mmap',
            '--no-repack', '--no-context-shift', '--no-ui', '--jinja']


def client_disconnected(connection):
    readable, _, exceptional = select.select([connection], [], [connection], 0)
    if exceptional:
        return True
    if readable:
        # This single-request HTTP/1.0 connection has no further request bytes.
        # EOF is cancellation; pipelining is also refused.
        connection.recv(1, socket.MSG_PEEK)
        return True
    return False


class NativeSession:
    def __init__(self, protocol, executable, model, temporary, port, cancelled):
        self.protocol, self.port, self.cancelled = protocol, port, cancelled
        self.model = Path(model).resolve(strict=True)
        self.process = None
        self.cleanup_lock, self.state_lock = threading.Lock(), threading.Lock()
        self.output, self.output_bytes, self.failure = deque(), 0, None
        self.readers, self.closed = [], False
        try:
            self.capacity = memory_capacity()
            self.process = start_owned_process(
                server_command(protocol, executable, model, port), cwd=temporary,
                env=child_environment(executable.parent, temporary))
            self.limits = native_limits(self.process)
            for stream in (self.process.stdout, self.process.stderr):
                thread = threading.Thread(target=self._drain, args=(stream,), daemon=True)
                self.readers.append(thread)
                thread.start()
        except BaseException as error:
            try:
                self.close()
            except BaseException as cleanup:
                error.add_note('Native initialization cleanup also failed: ' + type(cleanup).__name__)
            raise

    def _drain(self, stream):
        try:
            while True:
                block = stream.read1(8192) if hasattr(stream, 'read1') else stream.read(8192)
                if not block:
                    return
                with self.state_lock:
                    self.output.append(block)
                    self.output_bytes += len(block)
                    while self.output_bytes > MAX_LOG:
                        self.output_bytes -= len(self.output.popleft())
        except Exception as error:
            with self.state_lock:
                if self.failure is None:
                    self.failure = RuntimeError('Cannot read the owned native output.')
                    self.failure.__cause__ = error

    def settle(self):
        with self.cleanup_lock:
            if self.process is not None:
                stop_owned_process(self.process)

    def abort(self, error):
        with self.state_lock:
            if self.failure is None:
                self.failure = error
        self.settle()

    def live(self):
        if self.cancelled():
            raise InterruptedError('The local translator was stopped.')
        with self.state_lock:
            error = self.failure
        if error is not None:
            raise error
        if self.closed or self.process is None or self.process.poll() is not None:
            raise RuntimeError('The owned native translator is no longer running.')

    def own_listener(self):
        self.live()
        require(listener_pids(self.port) == {self.process.pid},
                'The native endpoint is not owned by this exact child.')

    @contextmanager
    def operation(self, seconds, client=None):
        """One joined monitor per request; a late close cannot cancel a later request."""
        done = threading.Event()
        deadline = time.monotonic() + seconds
        cleanup_errors = []

        def watch():
            while not done.wait(.05):
                try:
                    self.live()
                    if time.monotonic() >= deadline:
                        raise TimeoutError('The local translation exceeded its time allowance.')
                    if client is not None and client_disconnected(client):
                        raise InterruptedError('The requesting client disconnected; translation was stopped.')
                except BaseException as error:
                    try:
                        self.abort(error)
                    except BaseException as cleanup:
                        cleanup_errors.append(cleanup)
                    return

        observer = threading.Thread(target=watch, name='local-translation-request', daemon=True)
        observer.start()
        primary = None
        try:
            self.live()
            yield deadline
            self.live()
        except BaseException as error:
            primary = error
        finally:
            done.set()
            observer.join(timeout=10)
            if observer.is_alive():
                cleanup_errors.append(RuntimeError('The current request observer did not settle.'))
            if cleanup_errors:
                if primary is None:
                    primary = cleanup_errors[0]
                else:
                    primary.add_note('Native request cleanup also failed: ' +
                                     ', '.join(type(error).__name__ for error in cleanup_errors))
        # The observer may have entered abort just before done was set. Its
        # final state is authoritative only after join has completed.
        if primary is None:
            try:
                self.live()
            except BaseException as error:
                primary = error
        if primary is not None:
            raise primary.with_traceback(primary.__traceback__)

    def request(self, route, body, deadline):
        self.own_listener()
        require(route in ('/props', '/apply-template', '/tokenize', '/completion'), 'Unexpected native route.')
        raw = None if body is None else self.protocol.json_bytes(body)
        require(raw is None or len(raw) <= self.protocol.MAX_JSON, 'Native request exceeds its byte allowance.')
        remaining = deadline - time.monotonic()
        require(remaining > 0, 'Native request deadline exceeded.')
        connection = http.client.HTTPConnection(HOST, self.port, timeout=remaining)
        try:
            connection.request('GET' if body is None else 'POST', route, body=raw, headers={
                'Content-Type': 'application/json', 'Accept': 'application/json', 'Connection': 'close'})
            response = connection.getresponse()
            require(response.status == 200
                    and response.getheader('Content-Encoding') in (None, 'identity')
                    and response.getheader('Content-Type', '').split(';', 1)[0].strip() == 'application/json',
                    'The native translator did not return a complete JSON success.')
            length = response.getheader('Content-Length')
            if length is not None:
                require(length.isdecimal() and 0 < int(length) <= self.protocol.MAX_JSON,
                        'Native response length exceeds its allowance.')
            parts, count = [], 0
            while True:
                remaining = deadline - time.monotonic()
                require(remaining > 0, 'Native request deadline exceeded.')
                if connection.sock is not None:
                    connection.sock.settimeout(remaining)
                block = response.read1(min(65536, self.protocol.MAX_JSON + 1 - count))
                if not block:
                    break
                count += len(block)
                require(count <= self.protocol.MAX_JSON, 'Native JSON response exceeds its allowance.')
                parts.append(block)
            raw = b''.join(parts)
        finally:
            connection.close()
        self.own_listener()
        return self.protocol.strict_json(raw)

    def ready(self):
        with self.operation(START_SECONDS) as deadline:
            while time.monotonic() < deadline:
                self.live()
                pids = listener_pids(self.port)
                require(not pids or pids == {self.process.pid}, 'Another process captured the private port.')
                if pids:
                    connection = http.client.HTTPConnection(HOST, self.port, timeout=2)
                    try:
                        connection.request('GET', '/health', headers={'Connection': 'close'})
                        response = connection.getresponse()
                        raw = response.read(16385)
                        require(len(raw) <= 16384, 'Native health response exceeds its allowance.')
                        if response.status == 200:
                            require(self.protocol.strict_json(raw, 16384) == {'status': 'ok'},
                                    'The native readiness schema changed.')
                            self.own_listener()
                            props = self.request('/props', None, deadline)
                            require(type(props) is dict and props.get('total_slots') == 1
                                    and props.get('model_alias') == self.protocol.ALIAS
                                    and props.get('is_sleeping') is False
                                    and props.get('default_generation_settings', {}).get('n_ctx') == self.protocol.CONTEXT
                                    and Path(props.get('model_path', '')).resolve(strict=True) == self.model
                                    and type(props.get('chat_template')) is str and bool(props['chat_template']),
                                    'The actual native model/context/template binding differs.')
                            return
                        require(response.status == 503, 'Unexpected native loading response.')
                    except (ConnectionRefusedError, ConnectionResetError, socket.timeout):
                        pass
                    finally:
                        connection.close()
                time.sleep(.1)
        raise TimeoutError('The local model did not become ready.')

    def translate(self, source, direction, client, *, background=None, terms=None):
        with self.operation(REQUEST_SECONDS, client) as deadline:
            if terms is not None:
                require(background is None, 'Choose one explicit translation mode.')
                template = self.request('/apply-template',
                    self.protocol.terminology_template_request(source, direction, terms), deadline)
                prompt = self.protocol.rendered_terminology_prompt(template, source, direction, terms)
            elif background is None:
                template = self.request('/apply-template',
                                        self.protocol.template_request(source, direction), deadline)
                prompt = self.protocol.rendered_prompt(template, source, direction)
            else:
                template = self.request('/apply-template',
                    self.protocol.context_template_request(source, direction, background), deadline)
                prompt = self.protocol.rendered_context_prompt(template, source, direction, background)
            tokenized = self.request('/tokenize',
                {'content': prompt, 'add_special': True, 'parse_special': True, 'with_pieces': False}, deadline)
            if (type(tokenized) is dict and set(tokenized) == {'tokens'}
                    and type(tokenized['tokens']) is list
                    and len(tokenized['tokens']) > self.protocol.CONTEXT - self.protocol.MAX_OUTPUT
                    and all(type(item) is int and 0 <= item < 2**31 for item in tokenized['tokens'])):
                raise RequestError('This source is too long for the complete translation context.')
            ids = self.protocol.token_ids(tokenized)
            value = self.request('/completion', self.protocol.completion_request(ids), deadline)
            return self.protocol.complete_response(value, ids)

    def close(self):
        first = None
        self.closed = True
        try:
            self.settle()
            if self.process is not None:
                require(getattr(self.process, '_carr_family_quiescent', False),
                        'The owned native process family did not settle.')
        except BaseException as error:
            first = error
        finally:
            for thread in self.readers:
                if thread.ident is not None:
                    thread.join(timeout=5)
                    if thread.is_alive() and first is None:
                        first = RuntimeError('A native output reader did not settle.')
            if self.process is not None:
                for stream in (self.process.stdout, self.process.stderr):
                    try:
                        stream.close()
                    except BaseException as error:
                        if first is None:
                            first = error
        if first is not None:
            raise first.with_traceback(first.__traceback__)


def handler(protocol):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.0'
        server_version = 'ResonanceLocalTranslator'
        sys_version = ''

        def setup(self):
            super().setup()
            self.connection.settimeout(15)

        def log_message(self, format, *args):
            pass  # No user source, translation, header or URL logging.

        def _headers(self):
            expected_host = HOST + ':' + str(self.server.server_port)
            require(self.client_address[0] == HOST
                    and self.headers.get_all('Host') == [expected_host]
                    and self.headers.get('Origin') is None
                    and self.headers.get('Transfer-Encoding') is None
                    and self.headers.get('Content-Encoding') in (None, 'identity')
                    and len(list(self.headers.items())) <= 32
                    and sum(len(k) + len(v) for k, v in self.headers.items()) <= 16384,
                    'Only the explicit numeric-loopback client is accepted.')

        def _json(self, status, value):
            raw = protocol.json_bytes(value)
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(raw)))
            self.send_header('Connection', 'close')
            self.end_headers()
            self.wfile.write(raw)
            self.close_connection = True

        def do_GET(self):
            try:
                self._headers()
                require(self.path == '/languages' and not self.headers.get('Content-Length'),
                        'Unknown local translator route.')
                self.server.native.own_listener()
                self._json(200, CATALOG)
            except (ValueError, OSError):
                self._json(400, {'error': 'The local translator request is invalid.'})

        def do_POST(self):
            try:
                self._headers()
                require(self.path in ('/translate', protocol.CONTEXT_ROUTE, protocol.TERMINOLOGY_ROUTE)
                        and self.headers.get('Content-Type', '').split(';', 1)[0].strip() == 'application/json',
                        'An explicit JSON translation request is required.')
                lengths = self.headers.get_all('Content-Length')
                require(lengths is not None and len(lengths) == 1 and lengths[0].isdecimal(),
                        'One complete request body is required.')
                count = int(lengths[0])
                require(0 < count <= MAX_BODY, 'The client request exceeds its byte allowance.')
                raw = self.rfile.read(count)
                require(len(raw) == count, 'The client request is incomplete.')
                background = terms = None
                if self.path == protocol.TERMINOLOGY_ROUTE:
                    source, direction, terms = terminology_source_request(protocol, raw)
                elif self.path == protocol.CONTEXT_ROUTE:
                    source, direction, background = context_source_request(protocol, raw)
                else:
                    source, direction = source_request(protocol, raw)
            except (ValueError, UnicodeError, OSError):
                self._json(400, {'error': 'The source text or explicit translation direction is invalid.'})
                return
            try:
                if terms is not None:
                    translated = self.server.native.translate(source, direction, self.connection, terms=terms)
                elif background is None:
                    translated = self.server.native.translate(source, direction, self.connection)
                else:
                    translated = self.server.native.translate(source, direction, self.connection, background=background)
            except RequestError:
                self._json(400, {'error': 'Reduce the source fragment to fit the complete model context.'})
                return
            except Exception as error:
                self.server.failure = error
                try:
                    self._json(503, {'error': 'The owned local translator stopped. Start it again from Tools.'})
                except OSError:
                    pass
                return
            try:
                self._json(200, {'translatedText': translated})
            except OSError:
                pass  # The completed result is not delivered to a disconnected client.

    return Handler


def serve(protocol, executable, model, temporary, *, port, cancelled, on_ready, identity):
    require(type(port) is int and 1024 <= port <= 65535, 'Choose one explicit stable local port.')
    native, primary = None, None
    try:
        with LocalServer((HOST, port), handler(protocol)) as server, reserve_backend() as reservation:
            server.timeout, server.failure = .2, None
            backend_port = reservation.getsockname()[1]
            require(backend_port != port, 'Private and public endpoints must differ.')
            reservation.close()
            native = NativeSession(protocol, executable, model, temporary, backend_port, cancelled)
            server.native = native
            native.ready()
            require(listener_pids(port) == {os.getpid()}, 'The bridge endpoint is not owned by this process.')
            native.own_listener()
            on_ready({**identity, 'endpoint': 'http://' + HOST + ':' + str(port),
                      'bridge_pid': os.getpid(), 'native_pid': native.process.pid,
                      'api_weight_attestation': False})
            while not cancelled():
                native.live()
                server.handle_request()
                if server.failure is not None:
                    raise server.failure
    except BaseException as error:
        primary = error
    finally:
        if native is not None:
            try:
                native.close()
            except BaseException as cleanup:
                if primary is None:
                    primary = cleanup
                else:
                    primary.add_note('Owned translator cleanup also failed: ' + type(cleanup).__name__)
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return {'status': 'STOPPED', 'owned_family_stopped': True, 'registered': False}
