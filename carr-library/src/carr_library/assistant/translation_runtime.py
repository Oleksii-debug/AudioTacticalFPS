"""Owned local translation using the existing engine registry and provider gateway.

Registration is machine-local. Portable jobs retain the profile/manifest
identity but cannot configure an executable. Every actual request re-admits the
complete runtime, owns its child family and authenticates the very TCP
connection used by the existing DirectTransport before sending source text.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import hmac
import http.client
import json
import os
from pathlib import Path
import tempfile
import time
from uuid import uuid4

from ..audio.capture_process import start_owned_process, stop_owned_process
from ..audio.model_manifest import LocalModelManifest, ModelManifestError, offline_environment
from ..providers import DirectTransport, LOCAL_TRANSLATION_PROVIDER, ProviderError, ProviderProfile
from ..runtime_settings import EngineProfileStore

ENGINE = 'opus-mt'
PROTOCOL = 'carr-opus-mt/1'
PROFILE_PREFIX = 'local-opus-'
MAX_LOG_BYTES = 1024 * 1024
START_SECONDS = 15
MODEL_REVISIONS = {
    'en-uk': '708be1d372fe4c358a352f404e6dc9ca0126ba48',
    'uk-en': '09a40f722d6d8b76aaad6fe51a06c914622a13d1',
}


@dataclass(frozen=True)
class Runtime:
    manifest: LocalModelManifest
    interpreter: Path
    en_uk: Path
    uk_en: Path
    port: int


def validate_runtime(manifest):
    """Inspect the strict reviewed declaration without executing/importing it."""
    if (not isinstance(manifest, LocalModelManifest) or manifest.engine != ENGINE
            or not manifest.license_accepted or not manifest.trusted_weights):
        raise ModelManifestError('Review and accept the exact local translation runtime before use.')
    settings = manifest.settings
    required = {'protocol', 'interpreter', 'en_uk', 'uk_en', 'port', 'revisions'}
    if (set(settings) != required or settings['protocol'] != PROTOCOL
            or type(settings['port']) is not int or not 1024 <= settings['port'] <= 65535
            or settings['revisions'] != MODEL_REVISIONS):
        raise ModelManifestError('The reviewed OPUS-MT runtime declaration is incomplete or unsupported.')
    interpreter = manifest.asset(settings['interpreter'])
    models = []
    for name in ('en_uk', 'uk_en'):
        root = manifest.directory(settings[name])
        prefix = settings[name] + '/'
        listed = {path[len(prefix):] for path, _ in manifest.files if path.startswith(prefix)}
        common = {'model.bin', 'config.json', 'source.spm', 'target.spm'}
        separate = {'source_vocabulary.json', 'target_vocabulary.json'}
        if (not common <= listed
                or not ({'shared_vocabulary.json'} <= listed or separate <= listed)
                or 'shared_vocabulary.json' in listed and bool(separate & listed)):
            raise ModelManifestError('The complete converted Marian model and both tokenizers are required.')
        models.append(root)
    if (models[0] == models[1] or models[0].is_relative_to(models[1])
            or models[1].is_relative_to(models[0])):
        raise ModelManifestError('The two translation directions require distinct model installations.')
    return Runtime(manifest, interpreter, *models, settings['port'])


def provider_profile(registration, manifest):
    runtime = validate_runtime(manifest)
    return ProviderProfile(
        PROFILE_PREFIX + registration.id, registration.name, LOCAL_TRANSLATION_PROVIDER,
        f'http://127.0.0.1:{runtime.port}', 'opus-mt:' + manifest.manifest_sha256,
        ('translation',), local=True)


def registered_profiles(library_root):
    """List reviewed identities only; no server, inference or network at read."""
    store = EngineProfileStore(library_root)
    result = []
    for registration in store.snapshot().profiles:
        if registration.engine == ENGINE and registration.enabled:
            try:
                manifest = LocalModelManifest.load(
                    registration.manifest_path, engine=ENGINE,
                    expected_sha256=registration.manifest_sha256)
                result.append(provider_profile(registration, manifest))
            except (OSError, ValueError):
                # A missing/changed local model stays unselectable. Its saved
                # registration remains visible for Recheck in engine settings;
                # unrelated valid translator connections remain available.
                continue
    return tuple(result)


class _AuthenticatedTransport(DirectTransport):
    def __init__(self, *, port, secret, alive):
        self.port, self.secret, self.alive = port, secret, alive

    def _connect(self, address, port, timeout):
        if address != '127.0.0.1' or port != self.port:
            raise ProviderError('The owned translator endpoint changed before transmission.')
        self.alive()
        connection = http.client.HTTPConnection(address, port, timeout=min(timeout, 5))
        try:
            connection.connect()
            # Never reconnect to a different listener after this proof.
            connection.auto_open = 0
            challenge = uuid4().hex
            client_proof = hmac.new(bytes.fromhex(self.secret),
                                    b'client:' + challenge.encode('ascii'),
                                    hashlib.sha256).hexdigest()
            connection.request('GET', '/identity?challenge=' + challenge + '&proof=' + client_proof,
                               headers={'Host': f'127.0.0.1:{port}', 'Connection': 'keep-alive'})
            response = connection.getresponse()
            lengths = response.headers.get_all('Content-Length') or []
            if (response.status != 200 or response.will_close
                    or response.headers.get_content_type() != 'application/json'
                    or len(lengths) != 1 or not lengths[0].isdigit()
                    or not 1 <= int(lengths[0]) <= 128
                    or response.getheader('Transfer-Encoding') is not None
                    or response.getheader('Content-Encoding') is not None):
                raise ProviderError('The local listener did not prove the owned translation process.')
            raw = response.read(129)
            if len(raw) != int(lengths[0]) or len(raw) > 128:
                raise ProviderError('The owned translator returned an invalid identity response.')
            from .translation_worker import unique
            value = json.loads(raw.decode('utf-8'), object_pairs_hook=unique)
            expected = hmac.new(bytes.fromhex(self.secret), b'server:' + challenge.encode('ascii'),
                                hashlib.sha256).hexdigest()
            if (type(value) is not dict or set(value) != {'proof'}
                    or type(value['proof']) is not str
                    or not hmac.compare_digest(value['proof'], expected)
                    or connection.sock is None):
                raise ProviderError('The local listener did not prove the owned translation process.')
            response.close()
            self.alive()
            return connection
        except BaseException:
            connection.close()
            raise


class ManagedTranslationTransport:
    """A narrow owned-worker boundary; other configured providers are unchanged."""
    def __init__(self, library_root, *, transport=None, broker=None):
        self.store = EngineProfileStore(library_root)
        self.transport = transport or DirectTransport()
        self.broker = broker

    def _registration(self, profile, *, cancelled):
        if cancelled():
            raise InterruptedError('Local translation cancelled before runtime admission.')
        identity = profile.id.removeprefix(PROFILE_PREFIX)
        registration = self.store.snapshot().profile(identity)
        reviewed = self.store.admit(identity, engine=ENGINE, cancelled=cancelled)
        runtime = validate_runtime(reviewed.manifest)
        if provider_profile(registration, reviewed.manifest) != profile:
            raise ProviderError('The selected local translator changed; review its current registration.')
        # ProfileStore's normal review does not require every file to be unlinked.
        reviewed.manifest.verify(cancelled=cancelled, require_complete=True, require_unlinked=True)
        if self.store.snapshot().profile(identity) != registration:
            raise ProviderError('The local translator registration changed during admission.')
        return registration, runtime

    @contextmanager
    def _worker(self, profile, *, cancelled):
        from ..operations import ResourceBroker, ResourceRequest
        registration, runtime = self._registration(profile, cancelled=cancelled)
        broker = self.broker or ResourceBroker.for_app(self.store.library_root, cancelled=cancelled)
        if (broker.root != self.store.library_root / 'runtime/resources'
                or broker.policy_path != self.store.library_root / 'state/operations/resources.json'):
            raise ValueError('The resource coordinator belongs to another library directory.')
        threads = min(4, broker.limits.cpu_slots)
        # Conservative declared allowance, not a measured host/model peak.
        with tempfile.TemporaryDirectory(prefix='resonance-translation-') as temporary:
            work = Path(temporary)
            request = ResourceRequest(cpu_slots=threads, memory_bytes=2 * 1024**3,
                                      disk_bytes=4 * MAX_LOG_BYTES, disk_path=work,
                                      devices=(f'translation-loopback:127.0.0.1:{runtime.port}',))
            with broker.reserve(request, operation_id='translation-model:' + uuid4().hex,
                                cancelled=cancelled, timeout=60):
                current, readmitted = self._registration(profile, cancelled=cancelled)
                if current != registration:
                    raise ProviderError('The local translator registration changed while waiting for resources.')
                # Launch exactly the runtime inspected after admission wait.
                runtime = readmitted
                secret = uuid4().hex
                command = [str(runtime.interpreter), '-I', '-B', '-X', 'utf8',
                           str(Path(__file__).with_name('translation_worker.py')),
                           '--en-uk', str(runtime.en_uk), '--uk-en', str(runtime.uk_en),
                           '--port', str(runtime.port), '--threads', str(threads),
                           '--ready-token-stdin']
                environment = offline_environment()
                for key in tuple(environment):
                    if key.upper() == 'HIP_PATH' or key.upper().startswith(('PYTHON', 'LD_', 'DYLD_')):
                        environment.pop(key)
                environment.update(OMP_NUM_THREADS=str(threads), MKL_NUM_THREADS=str(threads),
                                   OPENBLAS_NUM_THREADS=str(threads),
                                   TMPDIR=str(work), TEMP=str(work), TMP=str(work))
                # Independent read handle: seeking the parent's readiness view
                # must not move the inherited child writer's file offset.
                ready_path = work / 'ready.jsonl'
                owner_path = work / 'owner-input'
                with owner_path.open('xb') as writer:
                    writer.write((secret + '\n').encode('ascii'))
                    writer.flush()
                    os.fsync(writer.fileno())
                with (ready_path.open('x+b') as output, ready_path.open('rb') as incoming,
                      tempfile.TemporaryFile(dir=work) as errors, owner_path.open('rb') as owner_input):
                    process = start_owned_process(command, cwd=work, env=environment,
                                                  stdin_file=owner_input, stdout=output, stderr=errors)
                    def alive():
                        if cancelled():
                            raise InterruptedError('Local translation cancelled.')
                        if (os.fstat(output.fileno()).st_size > 256
                                or os.fstat(errors.fileno()).st_size > MAX_LOG_BYTES):
                            raise ProviderError('The local translator exceeded its diagnostic allowance.')
                        if process.poll() is not None:
                            raise ProviderError('The owned translator stopped before completing its request.')
                    try:
                        deadline = time.monotonic() + START_SECONDS
                        while True:
                            alive()
                            incoming.seek(0)
                            ready = incoming.read(257)
                            if ready.endswith(b'\n'):
                                break
                            if time.monotonic() >= deadline:
                                raise ProviderError('The owned translator did not become ready in time.')
                            time.sleep(.03)
                        from .translation_worker import unique
                        value = json.loads(ready.decode('utf-8'), object_pairs_hook=unique)
                        if value != {'ready': secret, 'port': runtime.port}:
                            raise ProviderError('The owned translator returned an invalid readiness identity.')
                        yield _AuthenticatedTransport(port=runtime.port, secret=secret, alive=alive), alive
                        alive()
                        # Refuse results after a runtime or registration change.
                        current, _ = self._registration(profile, cancelled=cancelled)
                        if current != registration:
                            raise ProviderError('The local translator changed before result acceptance.')
                    finally:
                        stop_owned_process(process)

    def _call(self, method, profile, route, payload, headers, *, cancelled,
              credential_expires_at=None):
        if not profile.id.startswith(PROFILE_PREFIX):
            if method == 'GET':
                return self.transport.get(profile, route, headers, cancelled=cancelled,
                                          credential_expires_at=credential_expires_at)
            return self.transport.post(profile, route, payload, headers, cancelled=cancelled,
                                       credential_expires_at=credential_expires_at)
        if (profile.provider != LOCAL_TRANSLATION_PROVIDER or not profile.local
                or headers or credential_expires_at is not None):
            raise ProviderError('Owned local translation cannot carry external credentials.')
        if route != ('/languages' if method == 'GET' else '/translate'):
            raise ProviderError('Unsupported owned translation operation.')
        with self._worker(profile, cancelled=cancelled) as (transport, alive):
            def stopped():
                alive()
                return False
            if method == 'GET':
                return transport.get(profile, route, headers, cancelled=stopped)
            return transport.post(profile, route, payload, headers, cancelled=stopped)

    def get(self, profile, route, headers, *, cancelled=lambda: False, credential_expires_at=None):
        return self._call('GET', profile, route, None, headers, cancelled=cancelled,
                          credential_expires_at=credential_expires_at)

    def post(self, profile, route, payload, headers, *, cancelled=lambda: False, credential_expires_at=None):
        return self._call('POST', profile, route, payload, headers, cancelled=cancelled,
                          credential_expires_at=credential_expires_at)
