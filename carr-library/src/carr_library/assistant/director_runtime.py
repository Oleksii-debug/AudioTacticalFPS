"""Owned native Qwen lifecycle over the existing engine/provider registries.

A Windows TCP owner table binds readiness to this manager's live process.
An unrelated local service is never adopted or stopped. Plans still use the
ordinary provider ledger, review and typed executor.
"""
import ctypes
from functools import lru_cache
import hashlib
import http.client
import json
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time

from ..audio.capture_process import start_owned_process, stop_owned_process
from ..audio.jobs import checked_directory
from ..audio.model_manifest import offline_environment
from ..operations import ResourceBroker, ResourceRequest
from ..providers import ProfileStore, ProviderProfile
from ..runtime_settings import EngineProfileStore
from .director_assets import MODEL_ID, MODEL_REVISION, RUNTIME_REVISION
from .director_setup import ENGINE, MEMORY_BYTES, install, review_parameters

STARTUP_SECONDS = 240
MAX_HEALTH_BYTES = 64 * 1024
MAX_TABLE_BYTES = 4 * 1024 * 1024


class _TcpRow(ctypes.LittleEndianStructure):
    _fields_ = [(name, ctypes.c_uint32) for name in
                ('state', 'address', 'port', 'remote_address', 'remote_port', 'pid')]


class _TcpLayout(ctypes.LittleEndianStructure):
    _fields_ = [('count', ctypes.c_uint32), ('first', _TcpRow)]


def listener_owners(raw, port):
    """Decode documented DWORD geometry; preserve native structure alignment."""
    if type(raw) is not bytes or not 4 <= len(raw) <= MAX_TABLE_BYTES:
        raise ValueError('The Windows listener table exceeds its byte budget.')
    count = int.from_bytes(raw[:4], 'little')
    offset, stride = _TcpLayout.first.offset, ctypes.sizeof(_TcpRow)
    if count > 100000 or offset + count * stride > len(raw):
        raise ValueError('The Windows listener table is incomplete.')
    owners = []
    for index in range(count):
        start = offset + index * stride
        row = _TcpRow.from_buffer_copy(raw[start:start + stride])
        if row.state == 2 and socket.ntohs(row.port & 0xffff) == port:
            address = socket.inet_ntoa(row.address.to_bytes(4, 'little'))
            owners.append((address, row.pid))
    return tuple(owners)


@lru_cache(maxsize=1)
def _table_api():
    if sys.platform != 'win32':
        raise RuntimeError('The managed native director requires Windows.')
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    system_directory = kernel.GetSystemDirectoryW
    system_directory.argtypes = (wintypes.LPWSTR, wintypes.UINT)
    system_directory.restype = wintypes.UINT
    directory = ctypes.create_unicode_buffer(32768)
    length = system_directory(directory, len(directory))
    if not 0 < length < len(directory):
        raise OSError('The Windows system directory is unavailable.')
    library = ctypes.WinDLL(str(Path(directory.value) / 'iphlpapi.dll'),
                            use_last_error=True, winmode=0x00000800)
    query = library.GetExtendedTcpTable
    query.argtypes = (ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD),
                      wintypes.BOOL, wintypes.ULONG, ctypes.c_int, wintypes.ULONG)
    query.restype = wintypes.DWORD
    return query, library, kernel


def _owned_listener(port, pid):
    from ctypes import wintypes
    query, _, _ = _table_api()
    size = wintypes.DWORD(0)
    # AF_INET=2, TCP_TABLE_OWNER_PID_LISTENER=3. This is read-only inspection.
    result = query(None, ctypes.byref(size), False, 2, 3, 0)
    if result not in (0, 122):
        raise OSError(result, 'The Windows listener table could not be read.')
    for _ in range(3):
        if not 4 <= size.value <= MAX_TABLE_BYTES:
            raise ValueError('The Windows listener table exceeds its byte budget.')
        buffer = ctypes.create_string_buffer(size.value)
        result = query(buffer, ctypes.byref(size), False, 2, 3, 0)
        if result == 122:
            continue
        if result:
            raise OSError(result, 'The Windows listener table could not be read.')
        if not 4 <= size.value <= len(buffer):
            raise ValueError('The Windows listener table changed beyond its buffer.')
        return listener_owners(bytes(buffer[:size.value]), port) == (('127.0.0.1', pid),)
    raise RuntimeError('The Windows listener table changed repeatedly; retry.')


def runtime_environment(threads):
    """Keep OS discovery while removing llama.cpp native loader/CLI overrides."""
    environment = offline_environment()
    for key in tuple(environment):
        if key.upper().startswith(('LLAMA_', 'GGML_')):
            del environment[key]
    environment.update(OMP_NUM_THREADS=str(threads), OPENBLAS_NUM_THREADS='1',
                       MKL_NUM_THREADS=str(threads))
    return environment


def provider_profile(profile, manifest):
    return ProviderProfile(id='qwen-' + profile.id, name=profile.name,
        provider='openai-compatible',
        endpoint='http://127.0.0.1:' + str(manifest.settings['port']) + '/v1',
        model=MODEL_ID, capabilities=('llm',), local=True)


class ManagedDirector:
    def __init__(self, library_root, *, engines=None, providers=None, broker=None):
        self.root = checked_directory(library_root)
        info = self.root.stat()
        self._root_identity = info.st_dev, info.st_ino
        self.engines = engines or EngineProfileStore(self.root)
        self.providers = providers or ProfileStore(self.root / 'api-connections.json')
        if (self.engines.library_root != self.root
                or Path(self.providers.path).absolute() != self.root / 'api-connections.json'):
            raise ValueError('The local director belongs to the selected library.')
        self.broker = broker
        self._lock, self._stop_requested = threading.RLock(), threading.Event()
        self._process = self._reservation = self._identity = self._profile_id = None
        self._cleanup_thread = None
        self._cleanup_lock = threading.Lock()

    def _scope(self):
        info = checked_directory(self.root).stat()
        if (info.st_dev, info.st_ino) != self._root_identity:
            raise ValueError('The selected library directory changed.')

    @property
    def running(self):
        process = self._process
        return process is not None and process.poll() is None

    def profiles(self):
        self._scope()
        return tuple(row for row in self.engines.snapshot().profiles if row.engine == ENGINE)

    def register(self, manifest_path, *, cancelled=lambda: False):
        self._scope()
        reviewed = self.engines.inspect(manifest_path, engine=ENGINE, cancelled=cancelled)
        manifest = reviewed.manifest
        existing = self.engines.snapshot().profiles
        same = next((row for row in existing if row.engine == ENGINE
                     and row.manifest_path == str(manifest.path)
                     and row.manifest_sha256 == manifest.manifest_sha256), None)
        if same is not None:
            name = same.name
        else:
            name = 'Qwen local director'
            names = {row.name.casefold() for row in existing}
            if name.casefold() in names:
                binding = str(manifest.path) + '\n' + manifest.manifest_sha256
                name += ' ' + hashlib.sha256(binding.encode('utf-8')).hexdigest()[:12]
                suffix = 2
                candidate = name
                while candidate.casefold() in names:
                    candidate = name + ' (' + str(suffix) + ')'
                    suffix += 1
                name = candidate
        profile = self.engines.register(manifest_path, name=name,
            expected_sha256=reviewed.manifest.manifest_sha256, cancelled=cancelled)
        self._connection(profile, reviewed.manifest, create=True)
        return profile

    def setup(self, destination, approved_plan, *, approved=False,
              cancelled=lambda: False, progress=lambda *_: None):
        self._scope()
        manifest = install(self.root, destination, approved_plan, approved=approved,
                           cancelled=cancelled, progress=progress)
        return self.register(manifest, cancelled=cancelled)

    def _connection(self, profile, manifest, *, create=False):
        expected = provider_profile(profile, manifest)
        current = next((item for item in self.providers.profiles() if item.id == expected.id), None)
        if current is not None and current.fingerprint != expected.fingerprint:
            raise ValueError('The managed director connection changed. Review it in AI/API connections.')
        if current is None:
            if not create:
                raise ValueError('The managed director connection is missing. Register the reviewed runtime again.')
            self.providers.save(expected)
        return expected

    def start(self, profile_id, *, cancelled=lambda: False):
        with self._lock:
            self._scope()
            if sys.platform != 'win32':
                raise RuntimeError('The managed native director requires Windows.')
            with self._cleanup_lock:
                if self._cleanup_thread is not None and self._cleanup_thread.is_alive():
                    raise ValueError('Wait for the owned local director to finish stopping before restarting.')
                self._stop_requested.clear()
            if self._process is not None:
                if self.running and self._profile_id == profile_id:
                    return self.health()
                if self.running:
                    raise ValueError('Stop the active local director before choosing another runtime.')
                self._stop_locked()
            def stopped():
                return self._stop_requested.is_set() or cancelled()
            reviewed = self.engines.admit(profile_id, engine=ENGINE, cancelled=stopped)
            manifest = reviewed.manifest
            settings = review_parameters(manifest, cancelled=stopped)
            profile = self.engines.snapshot().profile(profile_id)
            self._connection(profile, manifest)
            broker = self.broker or ResourceBroker.for_app(self.root, cancelled=stopped)
            if (broker.root != self.root / 'runtime/resources'
                    or broker.policy_path != self.root / 'state/operations/resources.json'):
                raise ValueError('The director resource coordinator belongs to another library.')
            if broker.limits.memory_bytes < MEMORY_BYTES:
                raise ValueError('The local director needs an explicit 8 GiB memory allowance in Operations resource settings.')
            threads = max(1, min(2, broker.limits.cpu_slots - 1))
            request = ResourceRequest(cpu_slots=threads, memory_bytes=MEMORY_BYTES,
                                      devices=('tcp:127.0.0.1:' + str(settings['port']),))
            reservation = broker.reserve(request, operation_id='director-runtime:' + profile_id,
                                         cancelled=stopped, timeout=0)
            reservation.__enter__()
            self._reservation = reservation
            try:
                if stopped():
                    raise InterruptedError('Local director startup was cancelled.')
                environment = runtime_environment(threads)
                process = start_owned_process([
                    settings['server'], '--host', '127.0.0.1', '--port', str(settings['port']),
                    '--model', settings['model'], '--alias', MODEL_ID, '--ctx-size', '4096',
                    '--threads', str(threads), '--n-gpu-layers', '0', '--temp', '0',
                    '--seed', '42', '--n-predict', '512', '--parallel', '1'],
                    cwd=Path(settings['server']).parent, env=environment,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self._process, self._profile_id = process, profile_id
                self._identity = {'port': settings['port'], 'pid': process.pid,
                                  'manifest_sha256': manifest.manifest_sha256}
                deadline = time.monotonic() + STARTUP_SECONDS
                while True:
                    if stopped():
                        raise InterruptedError('Local director startup was cancelled.')
                    if process.poll() is not None:
                        raise RuntimeError('The reviewed local director could not start. Check the selected port, CPU and runtime files.')
                    if time.monotonic() >= deadline:
                        raise TimeoutError('The local director did not become ready within its startup allowance.')
                    try:
                        result = self.health()
                    except (OSError, ValueError, http.client.HTTPException):
                        self._stop_requested.wait(.1)
                        continue
                    if stopped():
                        raise InterruptedError('Local director startup was cancelled.')
                    return result
            except BaseException:
                self._stop_locked()
                raise

    def health(self):
        with self._lock:
            self._scope()
            if not self.running or self._identity is None:
                raise ValueError('The managed local director is stopped.')
            expected = self._identity
            if not _owned_listener(expected['port'], expected['pid']):
                raise ValueError('The selected local port does not belong to the owned director process.')
            documents = {}
            for path in ('/health', '/v1/models'):
                connection = http.client.HTTPConnection('127.0.0.1', expected['port'], timeout=2)
                try:
                    connection.request('GET', path)
                    response = connection.getresponse()
                    raw = response.read(MAX_HEALTH_BYTES + 1)
                    if response.status != 200 or len(raw) > MAX_HEALTH_BYTES:
                        raise ValueError('The owned local director is not ready.')
                    documents[path] = json.loads(raw)
                finally:
                    connection.close()
            models = documents['/v1/models']
            if (documents['/health'] != {'status': 'ok'} or type(models) is not dict
                    or type(models.get('data')) is not list or len(models['data']) != 1
                    or type(models['data'][0]) is not dict or models['data'][0].get('id') != MODEL_ID
                    or not self.running or not _owned_listener(expected['port'], expected['pid'])):
                raise ValueError('The owned local director model or process identity changed.')
            return {'status': 'running',
                    'endpoint': 'http://127.0.0.1:' + str(expected['port']) + '/v1',
                    'profile_id': self._profile_id, 'manifest_sha256': expected['manifest_sha256'],
                    'revision': MODEL_REVISION, 'runtime_revision': RUNTIME_REVISION}

    def _stop_locked(self):
        process = self._process
        if process is not None:
            # Retain the reservation and process handle until the existing
            # owned-family implementation confirms native cleanup.
            stop_owned_process(process)
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream is not None:
                    stream.close()
            self._process = self._profile_id = self._identity = None
        if self._reservation is not None:
            reservation, self._reservation = self._reservation, None
            reservation.__exit__(None, None, None)

    def stop(self):
        self._stop_requested.set()
        with self._lock:
            self._stop_locked()
        return {'status': 'stopped'}

    def close(self):
        """Close owned native work off the GUI thread, retaining its owner."""
        # Serialize the short thread handoff, never the native startup/health
        # lock. A queued old cleanup must finish before another owned start.
        with self._cleanup_lock:
            self._stop_requested.set()
            if self._cleanup_thread is not None and self._cleanup_thread.is_alive():
                return self._cleanup_thread
            worker = threading.Thread(target=self.stop, name='local-director-cleanup', daemon=False)
            self._cleanup_thread = worker
            worker.start()
            return worker
