"""Owned local translator lifecycle over existing engine/provider registries.

The saved provider endpoint and fingerprint stay stable across server restarts.
No translation, language discovery, job approval or ledger entry is created by
setup/start/health. Only the owned process can be stopped; PIDs are not authority.
"""
import http.client
import hashlib
import json
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
from uuid import uuid4

from ..audio.capture_process import start_owned_process, stop_owned_process
from ..audio.jobs import checked_directory
from ..audio.model_manifest import offline_environment
from ..operations import ResourceBroker, ResourceRequest
from ..providers import ProfileStore, ProviderProfile, LOCAL_TRANSLATION_PROVIDER
from ..runtime_settings import EngineProfileStore
from .translation_assets import MODEL_REVISION
from .translation_setup import ENGINE, MEMORY_BYTES, install, review_parameters

STARTUP_SECONDS = 180
MAX_READY_BYTES = 2048


def provider_profile(profile, manifest):
    return ProviderProfile(id='madlad-' + profile.id,
        name=profile.name, provider=LOCAL_TRANSLATION_PROVIDER,
        endpoint='http://127.0.0.1:' + str(manifest.settings['port']),
        model='madlad400-3b-mt-ct2-int8@' + MODEL_REVISION[:12],
        capabilities=('translation',), local=True)


class ManagedTranslation:
    def __init__(self, library_root, *, engines=None, providers=None, broker=None):
        self.root = checked_directory(library_root)
        info = self.root.stat()
        self._root_identity = info.st_dev, info.st_ino
        self.engines = engines or EngineProfileStore(self.root)
        self.providers = providers or ProfileStore(self.root / 'api-connections.json')
        if (self.engines.library_root != self.root
                or Path(self.providers.path).absolute() != self.root / 'api-connections.json'):
            raise ValueError('The local translator belongs to the selected library.')
        self.broker = broker
        self._lock, self._stop_requested = threading.RLock(), threading.Event()
        self._process = self._reservation = self._identity = self._profile_id = None
        self._cleanup_thread = None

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
            name = 'MADLAD English / Ukrainian'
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
            raise ValueError('The managed translation connection changed. Review it in AI/API connections.')
        if current is None:
            if not create:
                raise ValueError('The managed translation connection is missing. Register the reviewed runtime again.')
            self.providers.save(expected)
        return expected

    def start(self, profile_id, *, cancelled=lambda: False):
        with self._lock:
            self._scope()
            if self._process is not None:
                if self.running and self._profile_id == profile_id:
                    return self.health()
                if self.running:
                    raise ValueError('Stop the active local translator before choosing another runtime.')
                self._stop_locked()
            self._stop_requested.clear()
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
                raise ValueError('The translator resource coordinator belongs to another library.')
            threads = min(4, broker.limits.cpu_slots)
            request = ResourceRequest(cpu_slots=threads, memory_bytes=MEMORY_BYTES,
                                      devices=('tcp:127.0.0.1:' + str(settings['port']),))
            reservation = broker.reserve(request, operation_id='translation-runtime:' + profile_id,
                                         cancelled=stopped, timeout=0)
            reservation.__enter__()
            self._reservation = reservation
            try:
                if stopped():
                    raise InterruptedError('Local translator startup was cancelled.')
                environment = offline_environment()
                environment.update(PYTHONDONTWRITEBYTECODE='1', OMP_NUM_THREADS=str(threads),
                                   OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS=str(threads))
                process = start_owned_process([settings['worker_interpreter'], '-I', '-S', '-B',
                    str(manifest.asset('worker.py')), str(manifest.root), manifest.manifest_sha256],
                    cwd=manifest.root, env=environment, stdin_pipe=True,
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                self._process, self._profile_id = process, profile_id
                nonce = uuid4().hex
                expected = {'schema': 'carr-managed-translator/1', 'nonce': nonce,
                            'manifest_sha256': manifest.manifest_sha256,
                            'revision': MODEL_REVISION, 'port': settings['port'], 'pid': process.pid}
                process.stdin.write(json.dumps({'nonce': nonce, 'threads': threads}).encode() + b'\n')
                process.stdin.flush()
                received = queue.Queue(maxsize=1)
                def ready():
                    try:
                        raw = process.stdout.readline(MAX_READY_BYTES + 1)
                        received.put(raw)
                    except (OSError, ValueError):
                        received.put(b'')
                reader = threading.Thread(target=ready, name='local-translator-startup', daemon=True)
                reader.start()
                deadline = time.monotonic() + STARTUP_SECONDS
                while True:
                    if stopped():
                        raise InterruptedError('Local translator startup was cancelled.')
                    if time.monotonic() >= deadline:
                        raise TimeoutError('The local translator did not become ready within its startup allowance.')
                    try:
                        raw = received.get(timeout=.1)
                        break
                    except queue.Empty:
                        if process.poll() is not None:
                            raise RuntimeError('The reviewed local translator could not start. Check the runtime files and native dependencies.')
                if (len(raw) > MAX_READY_BYTES or not raw.endswith(b'\n')
                        or json.loads(raw) != expected or process.poll() is not None):
                    raise RuntimeError('The local translator did not return its exact owned startup identity.')
                self._identity = expected
                if stopped():
                    raise InterruptedError('Local translator startup was cancelled.')
                result = self.health()
                if stopped():
                    raise InterruptedError('Local translator startup was cancelled.')
                return result
            except BaseException:
                self._stop_locked()
                raise

    def health(self):
        with self._lock:
            self._scope()
            if not self.running or self._identity is None:
                raise ValueError('The managed local translator is stopped.')
            expected = self._identity
            connection = http.client.HTTPConnection('127.0.0.1', expected['port'], timeout=2)
            try:
                connection.request('GET', '/health/' + expected['nonce'])
                response = connection.getresponse()
                raw = response.read(MAX_READY_BYTES + 1)
                if (response.status != 200 or len(raw) > MAX_READY_BYTES
                        or json.loads(raw) != expected or not self.running):
                    raise ValueError('The managed local translator health identity changed.')
            finally:
                connection.close()
            return {'status': 'running', 'endpoint': 'http://127.0.0.1:' + str(expected['port']),
                    'profile_id': self._profile_id, 'manifest_sha256': expected['manifest_sha256'],
                    'revision': MODEL_REVISION, 'quality': 'professional-quality-failed'}

    def _stop_locked(self):
        process = self._process
        if process is not None:
            # Retain the reservation and process handle until the existing
            # owned-family implementation confirms native cleanup.
            stop_owned_process(process)
            for stream in (process.stdin, process.stdout):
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
        self._stop_requested.set()
        # Never wait for the startup/health lock on the native UI thread.
        # Concurrent close requests may enqueue a second idempotent stop.
        if self._cleanup_thread is not None and self._cleanup_thread.is_alive():
            return self._cleanup_thread
        worker = threading.Thread(target=self.stop, name='local-translator-cleanup', daemon=False)
        self._cleanup_thread = worker
        worker.start()
        return worker
