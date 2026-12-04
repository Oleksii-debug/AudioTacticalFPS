"""Own the fixed local Hy3 native family behind the typed translation gateway.

Only an explicitly registered runtime in this library can enter. Every input
reader and the full cooperative reservation stay owned through positive family
settlement. A saved receipt is evidence, never authority to execute its path.
"""
from contextlib import contextmanager
from dataclasses import asdict
from hashlib import sha256
import http.client
import json
import os
from pathlib import Path
import shutil
import socket
import sys
from time import monotonic, sleep
from uuid import uuid4

from .models import canonical
from . import translation_hymt3 as hy
from . import translation_hymt3_assets as assets
from . import translation_hymt3_evidence as evidence
from . import translation_hymt3_model as model
from ..audio import capture_process
from ..audio.capture_types import AudioCleanupPending
from ..audio.model_manifest import LocalModelManifest
from ..installation_lease import application_lease
from ..runtime_settings import EngineProfileStore

START_SECONDS = 600
INFERENCE_SECONDS = 10800
TOTAL_SECONDS = 14400
DISK_ALLOWANCE = 128 * 1024**2
MIN_FREE_BYTES = 256 * 1024**2
HOST, PORT = '127.0.0.1', 18095


def registered_binding(library_root, identity):
    """Read existing local registration and policy; do not hash/load a model."""
    root = assets.checked_directory(library_root)
    broker = assets.ResourceBroker.for_app(root)
    policy = broker.limits
    if policy.memory_bytes < assets.MIN_MEMORY_BYTES or policy.cpu_slots < assets.CPU_SLOTS:
        raise assets.ResourceUnavailable('Configure at least a 9 GiB cooperative pool and two CPU slots '
            'before selecting this local draft runtime; no policy was changed.')
    store = EngineProfileStore(root)
    profile = store.snapshot().profile(identity)
    value = hy.runtime_binding(asdict(profile))
    manifest = LocalModelManifest.load(profile.manifest_path, engine=hy.ENGINE,
                                       expected_sha256=profile.manifest_sha256)
    lock, raw = assets.fixed_lock()
    recipe = assets.read_small(assets.DATA / 'evaluation-recipes.json')
    assets.require_manifest(manifest, lock, raw, recipe, library_root=root)
    if store.snapshot().profile(identity) != profile:
        raise ValueError('The local translation registration changed during selection.')
    return value


@contextmanager
def _manifest_inputs(manifest, library_root, check, progress):
    with assets.bundled_inputs(cancelled=check) as (lock, raw, recipe, originals):
        rows = assets.require_manifest(manifest, lock, raw, recipe, library_root=library_root)
        info = assets.plain_file(manifest.path)
        all_rows = {**rows, manifest.path.name: {
            'bytes': info.st_size, 'sha256': manifest.manifest_sha256}}
        with assets.held_files(manifest.root, all_rows, cancelled=check, progress=progress) as streams:
            observed = model.inspect(streams['models/' + assets.MODEL_NAME],
                                     model.MODEL_BYTES, cancelled=check)
            # The caller cannot supply a detached observed JSON in place of the
            # authenticated, still-held model stream.
            plan = model.effective_tokens(observed)
            yield streams, observed, plan, rows


def inspect_manifest(manifest, *, library_root, cancelled=lambda: False):
    """Register exact fixed inputs without starting or importing native code."""
    with assets.reservation(library_root, cancelled=cancelled, label='inspect') as (check, reservation):
        with _manifest_inputs(manifest, library_root, check, lambda *args: None) as (_, observed, plan, rows):
            result = {'files': len(rows), 'bytes': sum(row['bytes'] for row in rows.values())}
            check()
    return result


def installed_origin():
    from ..installed_setup import _running_installation
    root, environment = _running_installation(
        'The fixed local machine-draft runtime requires the current installed Windows desktop.')
    expected = environment / 'Lib/site-packages/carr_library'
    for module in (sys.modules[__name__], hy, hy.wire, assets, evidence, model, model.inert, capture_process):
        path = Path(module.__file__).absolute()
        if not path.is_relative_to(expected):
            raise ValueError('The local translation owner loaded outside the current installed package.')
    return root, environment



@contextmanager
def source_readers(environment_path, *, cancelled=lambda: False):
    """Keep actual installed Python originals without using Git as runtime authority."""
    from .. import providers as provider_module
    from . import translation as service_module, translation_state as state_module
    from . import translation_hymt3_job as job_module
    package = environment_path / 'Lib/site-packages/carr_library'
    modules = (sys.modules[__name__], provider_module, service_module, state_module,
               job_module, hy, hy.wire, assets, evidence,
               model, model.inert, capture_process,
               sys.modules[LocalModelManifest.__module__],
               sys.modules[EngineProfileStore.__module__],
               sys.modules[assets.ResourceBroker.__module__])
    held, originals, primary = [], {}, None
    try:
        for module in modules:
            path = Path(module.__file__).absolute()
            if (not path.is_relative_to(package) or path.suffix != '.py'
                    or getattr(getattr(module, '__spec__', None), 'origin', None) != str(path)):
                raise ValueError('A translation helper is outside its actual installed source origin.')
            info = assets.plain_file(path)
            if not 0 < info.st_size <= 512 * 1024:
                raise ValueError('An installed translation helper exceeds its source byte allowance.')
            scope = assets.verified_reader(path)
            stream = scope.__enter__()
            held.append((scope, stream, path))
            raw = stream.read(info.st_size + 1)
            if len(raw) != info.st_size:
                raise ValueError('An installed translation helper changed while opening.')
            relative = path.relative_to(package).as_posix()
            originals[relative] = {'bytes': len(raw), 'sha256': sha256(raw).hexdigest()}
        if sum(row['bytes'] for row in originals.values()) > 2 * 1024**2:
            raise ValueError('Installed translation helper originals exceed their total allowance.')
        yield originals
    except BaseException as exc:
        primary = exc
    finally:
        for scope, stream, path in reversed(held):
            try:
                row = originals.get(path.relative_to(package).as_posix())
                if row is not None:
                    assets.hash_reader(stream, row, cancelled=cancelled)
            except BaseException as exc:
                primary = assets.retain(primary, exc, 'Final installed helper identity')
            try:
                scope.__exit__(None, None, None)
            except BaseException as exc:
                primary = assets.retain(primary, exc, 'Installed helper reader close')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)


def environment(work):
    allowed = {'systemroot', 'systemdrive', 'comspec', 'windir', 'path',
               'pathext', 'lang', 'lc_all'}
    result = capture_process.native_audio_environment({
        key: value for key, value in os.environ.items() if key.casefold() in allowed})
    result.update(TMPDIR=str(work), TEMP=str(work), TMP=str(work),
        HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
        OMP_NUM_THREADS='2', OPENBLAS_NUM_THREADS='1')
    return result


def server_command(manifest, token_plan):
    if token_plan.get('argv_overrides') != [model.EOM_OVERRIDE]:
        raise ValueError('Only the reviewed absent-EOM mapping is admitted.')
    return [str(manifest.asset('native/llama-server.exe')),
        '--model', str(manifest.asset('models/' + assets.MODEL_NAME)),
        '--alias', hy.MODEL, '--host', HOST, '--port', str(PORT),
        '--ctx-size', '2048', '--parallel', '1', '--threads', '2', '--threads-batch', '2',
        '--n-gpu-layers', '0', '--no-webui', '--override-tensor', '.*=CPU',
        '--batch-size', '128', '--ubatch-size', '64', '--no-context-shift',
        '--log-prefix', '--log-timestamps', '--log-verbosity', '1',
        '--override-kv', model.EOM_OVERRIDE]


def settle_pending(error):
    owner = error.cleanup_owner
    while True:
        try:
            if owner.quiescent_event.is_set():
                return
            try:
                capture_process.wait_for_cleanup(error)
            except BaseException as later:
                assets.retain(error, later, 'Pending native cleanup')
            if not owner.quiescent_event.is_set():
                owner.quiescent_event.wait(.1)
        except BaseException as later:
            assets.retain(error, later, 'Retained cleanup observation')


def read_log(path):
    """Read available bounded bytes; preserve a read error across close failure."""
    stream, primary, raw, complete = None, None, bytearray(), False
    try:
        assets.plain_file(path)
        stream = Path(path).open('rb')
        while len(raw) <= evidence.MAX_LOG_BYTES:
            block = stream.read(min(65536, evidence.MAX_OBSERVED_LOG_BYTES - len(raw)))
            if not block:
                complete = True
                break
            raw.extend(block)
            if len(raw) == evidence.MAX_OBSERVED_LOG_BYTES:
                break
        if len(raw) > evidence.MAX_LOG_BYTES:
            raise ValueError('The owned runtime log exceeded its original 4 MiB cap.')
    except BaseException as exc:
        primary = exc
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as exc:
                primary = assets.retain(primary, exc, 'Runtime log reader close')
    value = None if stream is None else evidence.original(bytes(raw),
        complete=complete and len(raw) <= evidence.MAX_LOG_BYTES)
    return value, primary



def held_log_original(stream):
    """Read the final original from its retained writer descriptor after settlement."""
    primary, raw, complete = None, bytearray(), False
    try:
        stream.seek(0)
        while len(raw) <= evidence.MAX_LOG_BYTES:
            block = stream.read(min(65536, evidence.MAX_OBSERVED_LOG_BYTES - len(raw)))
            if not block:
                complete = True
                break
            raw.extend(block)
            if len(raw) == evidence.MAX_OBSERVED_LOG_BYTES:
                break
        if len(raw) > evidence.MAX_LOG_BYTES:
            raise ValueError('The owned runtime log exceeded its original 4 MiB cap.')
    except BaseException as exc:
        primary = exc
    return evidence.original(bytes(raw), complete=complete and len(raw) <= evidence.MAX_LOG_BYTES), primary


def _readiness(route, check):
    connection, response, primary = None, None, None
    raw, complete = bytearray(), False
    deadline = monotonic() + 1
    def remaining():
        check()
        left = deadline - monotonic()
        if left <= 0:
            raise TimeoutError('Owned server readiness exchange exceeded one second.')
        return left
    try:
        connection = http.client.HTTPConnection(HOST, PORT, timeout=remaining())
        connection.connect()
        transport = connection.sock
        if transport is None:
            raise RuntimeError('Owned readiness connection has no transport.')
        transport.settimeout(remaining())
        connection.request('GET', route, headers={'Accept-Encoding': 'identity'})
        transport.settimeout(remaining())
        response = connection.getresponse()
        remaining()
        if response.status != 200:
            raise RuntimeError('Owned readiness response is not ready: ' + str(response.status))
        while len(raw) <= evidence.MAX_READINESS_BYTES:
            left = remaining()
            if not response.isclosed():
                transport.settimeout(left)
            block = response.read1(min(16384, evidence.MAX_READINESS_BYTES + 1 - len(raw)))
            raw.extend(block)  # preserve actually received bytes even after a late read
            remaining()
            if not block:
                if response.length is not None and response.length != 0:
                    raise OSError('Owned readiness ended before its declared body was complete.')
                complete = True
                break
            if len(raw) == evidence.MAX_READINESS_BYTES + 1:
                raise ValueError('Owned readiness response exceeded its unchanged byte cap.')
    except BaseException as exc:
        primary = exc
    finally:
        for resource in (response, connection):
            if resource is not None:
                try:
                    resource.close()
                except BaseException as exc:
                    primary = assets.retain(primary, exc, 'Readiness transport close')
        try:
            remaining()
        except BaseException as exc:
            primary = assets.retain(primary, exc, 'Final readiness deadline')
    return evidence.original(bytes(raw), complete=complete), primary


class RuntimeSession:
    def __init__(self, library_root, binding, *, identity=None, cancelled=lambda: False,
                 progress=lambda *args: None):
        self.root, self.root_identity = assets.directory_identity(library_root)
        self.binding = hy.runtime_binding(binding)
        self.identity = identity or uuid4().hex
        self.planned_folder = self.root / 'runtime' / 'hymt3' / self.identity
        self.originals = evidence.initial(self.identity, self.binding, str(self.planned_folder))
        self.cancelled, self.progress = cancelled, progress
        self.process, self.context, self.folder = None, None, None
        self.folder_identity = None
        self.settled = True
        self.adopted = False
        self._scope = None
        self._output_identities = {}
        self._wire_fallback_identity = None
        self._check_lease = None
        self._started = None
        self._inference_started = None
        self._settling = False
        self._metadata = {'owned_family_settled': True, 'assets_rechecked': False,
                          'input_readers_closed': False, 'native_admitted': False, 'cleanup_errors': [], 'caller_failure': False}
        self._before = dict.fromkeys(evidence.KINDS)
        self._readiness = {'health': None, 'models': None}

    def checkpoint(self):
        if not self._settling:
            assets.checkpoint(self.cancelled)
        assets.require_directory(self.root, self.root_identity)
        if self._started is not None and monotonic() - self._started >= TOTAL_SECONDS:
            raise TimeoutError('The owned translation operation exceeded 14400 seconds.')
        if not self._settling and self._inference_started is not None and monotonic() - self._inference_started >= INFERENCE_SECONDS:
            raise TimeoutError('The local draft inference phase exceeded 10800 seconds.')
        if self._check_lease is not None:
            self._check_lease(allow_stopped=self._settling)
        if asdict(EngineProfileStore(self.root).snapshot().profile(self.binding['id'])) != self.binding:
            raise PermissionError('The selected local runtime registration changed.')
        if self.process is not None and self.process.poll() is not None:
            raise RuntimeError('The owned local translator exited during the operation.')
        if self.folder is not None:
            assets.require_directory(self.folder, self.folder_identity)
            if shutil.disk_usage(self.folder).free < MIN_FREE_BYTES:
                raise OSError('The owned translation operation exhausted its disk reserve.')
            for kind in evidence.KINDS:
                path = self.folder / ('server.' + kind + '.log')
                if os.path.lexists(path):
                    info = assets.plain_file(path)
                    if kind in self._output_identities and (info.st_dev, info.st_ino) != self._output_identities[kind]:
                        raise ValueError('An owned output path was replaced while the native family was live.')
                    if info.st_size > evidence.MAX_LOG_BYTES:
                        raise ValueError('The owned runtime log exceeded its original 4 MiB cap.')
        return False

    def _cleanup_failure(self, error):
        name = type(error).__name__
        rows = self._metadata['cleanup_errors']
        if name not in rows and len(rows) < 32:
            rows.append(name)

    def _snapshot(self):
        rows, first = {}, None
        for kind in evidence.KINDS:
            row, error = read_log(self.folder / ('server.' + kind + '.log'))
            rows[kind] = row
            if error is not None:
                first = assets.retain(first, error, 'Original runtime snapshot')
        return rows, first

    def _await(self, token_plan):
        started = monotonic()
        witness = ('HTTP server is listening, hostname: ' + HOST + ', port: ' + str(PORT) + ',').encode('ascii')
        while True:
            self.checkpoint()
            if monotonic() - started >= START_SECONDS:
                raise TimeoutError('The owned translator exceeded its 600-second readiness allowance.')
            snapshots, error = self._snapshot()
            if error is not None:
                raise error.with_traceback(error.__traceback__)
            raw = b'\n'.join(evidence.bytes_from(snapshots[k]) for k in ('stderr', 'stdout'))
            if witness in raw:
                ready = True
                for name, route in (('health', '/health'), ('models', '/v1/models')):
                    row, error = _readiness(route, self.checkpoint)
                    self._readiness[name] = row
                    if error is not None:
                        if isinstance(error, (ConnectionError, TimeoutError)) or (
                                type(error) is RuntimeError and str(error) == 'Owned readiness response is not ready: 503'):
                            ready = False
                            break
                        raise error.with_traceback(error.__traceback__)
                if ready:
                    if assets.decode(evidence.bytes_from(self._readiness['health'])) != {'status': 'ok'}:
                        raise ValueError('The owned health response changed.')
                    hy.wire.model_declaration(evidence.bytes_from(self._readiness['models']))
                    self._before, error = self._snapshot()
                    if error is not None:
                        raise error.with_traceback(error.__traceback__)
                    raw = evidence.bytes_from(self._before['stderr']) + b'\n' + evidence.bytes_from(self._before['stdout'])
                    self._metadata['loaded_before'] = model.loaded_tokens(raw, token_plan)
                    self.checkpoint()
                    if monotonic() - started >= START_SECONDS:
                        raise TimeoutError('The owned translator exceeded its 600-second readiness allowance.')
                    return
            sleep(.1)

    @contextmanager
    def _run(self):
        scopes, outputs, primary, plan = [], [], None, None
        final = dict.fromkeys(evidence.KINDS)
        def enter(scope, label):
            value = scope.__enter__()
            scopes.append((label, scope))
            return value
        try:
            self._started = monotonic()
            self.checkpoint()
            program, environment_path = installed_origin()
            enter(application_lease(prefix=environment_path), 'application')
            if registered_binding(self.root, self.binding['id']) != self.binding:
                raise PermissionError('The registered local translation binding changed before launch.')
            check, reservation = enter(assets.reservation(self.root, cancelled=self.cancelled,
                disk_bytes=DISK_ALLOWANCE, disk_path=self.root, label='runtime'), 'reservation')
            self._check_lease = check
            self._metadata['reservation'] = reservation
            self._metadata['source_files'] = enter(source_readers(environment_path, cancelled=self.checkpoint), 'sources')
            self._metadata['application'] = {'root': str(program), 'prefix': str(environment_path),
                'python': str(Path(sys.executable).absolute())}
            manifest = LocalModelManifest.load(self.binding['manifest_path'], engine=hy.ENGINE,
                expected_sha256=self.binding['manifest_sha256'])
            if manifest.root.is_relative_to(program) or program.is_relative_to(manifest.root):
                raise ValueError('Keep the optional translation runtime outside the application.')
            streams, observed, plan, rows = enter(_manifest_inputs(
                manifest, self.root, self.checkpoint, self.progress), 'inputs')
            self._metadata.update(model_sha256=model.MODEL_SHA256,
                runtime_revision='25726898e855ec6dffba227f2233a63c57184036',
                source_lock_sha256=assets.LOCK_SHA256, recipe_sha256=assets.RECIPE_SHA256,
                header_sha256=observed['header_sha256'], model_observation=observed,
                vocabulary=hy.metadata_projection(observed), token_plan=plan,
                input_files=len(rows), input_bytes=sum(row['bytes'] for row in rows.values()))
            transient = assets.checked_directory(self.root / 'runtime' / 'hymt3', create=True)
            if len(tuple(transient.iterdir())) >= 64:
                raise OSError('Retained translation work needs review before another native attempt.')
            self.folder = transient / self.identity
            if self.folder != self.planned_folder:
                raise ValueError('The owned evidence location differs from its pre-launch intent.')
            self.folder.mkdir(mode=0o700)
            self.folder, self.folder_identity = assets.directory_identity(self.folder)
            # Refuse an occupied fixed endpoint; never adopt or terminate its owner.
            reservation_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            admission_error = None
            try:
                if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
                    reservation_socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                reservation_socket.bind((HOST, PORT))
                for kind in evidence.KINDS:
                    stream = (self.folder / ('server.' + kind + '.log')).open('x+b')
                    outputs.append((kind, stream))
                    info = os.fstat(stream.fileno())
                    self._output_identities[kind] = (info.st_dev, info.st_ino)
                argv = server_command(manifest, plan)
                self.checkpoint()
            except BaseException as exc:
                admission_error = exc
            finally:
                try:
                    reservation_socket.close()
                except BaseException as exc:
                    admission_error = assets.retain(admission_error, exc, 'Fixed-port reservation close')
            if admission_error is not None:
                raise admission_error.with_traceback(admission_error.__traceback__)
            self.settled = False
            self._metadata['owned_family_settled'] = False
            self.process = capture_process.start_owned_process(argv, cwd=self.folder,
                env=environment(self.folder), stdout=outputs[0][1], stderr=outputs[1][1])
            self._metadata.update(native_admitted=True, command=argv, pid=self.process.pid)
            self._await(plan)
            self._inference_started = monotonic()
            self.context = hy.GatewayContext(self.binding, observed, self.checkpoint)
            try:
                yield self.context
            except BaseException:
                self._metadata['caller_failure'] = True
                raise
        except BaseException as exc:
            primary = exc
        finally:
            if self.context is not None:
                try:
                    self.context.invalidate()
                except BaseException as exc:
                    self._cleanup_failure(exc)
                    primary = assets.retain(primary, exc, 'Gateway owner invalidation')
            if isinstance(primary, AudioCleanupPending):
                settle_pending(primary)
            if self.process is not None:
                while True:
                    try:
                        if getattr(self.process, '_carr_family_quiescent', False) is True:
                            break
                        if capture_process.stop_owned_process(self.process) is not True:
                            raise RuntimeError('Native cleanup did not confirm whole-family settlement.')
                        if getattr(self.process, '_carr_family_quiescent', False) is not True:
                            raise RuntimeError('The exact native family lacks positive settlement.')
                    except AudioCleanupPending as exc:
                        settle_pending(exc)
                        self._cleanup_failure(exc)
                        primary = assets.retain(primary, exc, 'Pending native translation cleanup')
                    except BaseException as exc:
                        self._cleanup_failure(exc)
                        primary = assets.retain(primary, exc, 'Owned translation cleanup')
            self.settled = True  # no process, or the exact whole-family predicate above
            self._metadata['owned_family_settled'] = True
            self._settling = True
            for kind, stream in reversed(outputs):
                try:
                    stream.flush()
                    os.fsync(stream.fileno())
                except BaseException as exc:
                    self._cleanup_failure(exc)
                    primary = assets.retain(primary, exc, 'Original runtime log durability')
                row, error = held_log_original(stream)
                final[kind] = row
                if error is not None:
                    self._cleanup_failure(error)
                    primary = assets.retain(primary, error, 'Held original runtime log')
                try:
                    info = assets.plain_file(self.folder / ('server.' + kind + '.log'))
                    if (info.st_dev, info.st_ino) != self._output_identities[kind]:
                        raise ValueError('An owned output path changed before original retention.')
                except BaseException as exc:
                    self._cleanup_failure(exc)
                    primary = assets.retain(primary, exc, 'Original runtime log path')
                try:
                    stream.close()
                except BaseException as exc:
                    self._cleanup_failure(exc)
                    primary = assets.retain(primary, exc, 'Original runtime log close')
            if plan is not None and all(final[k] is not None for k in evidence.KINDS):
                try:
                    raw = evidence.bytes_from(final['stderr']) + b'\n' + evidence.bytes_from(final['stdout'])
                    self._metadata['loaded_after'] = model.loaded_tokens(raw, plan)
                except BaseException as exc:
                    self._cleanup_failure(exc)
                    primary = assets.retain(primary, exc, 'Settled loaded-token observation')
            # Native polling is no longer part of the held-file final checks.
            self.process = None
            for label, scope in reversed(scopes):
                try:
                    scope.__exit__(None, None, None)
                    if label == 'inputs' and plan is not None:
                        self._metadata['assets_rechecked'] = True
                        self._metadata['input_readers_closed'] = True
                    if label == 'sources':
                        self._metadata['source_readers_closed'] = True
                except BaseException as exc:
                    self._cleanup_failure(exc)
                    primary = assets.retain(primary, exc, 'Owned input or reservation close')
            self._check_lease = None
            try:
                self.originals = evidence.completed(self.originals, metadata=self._metadata,
                    before=self._before, final=final, readiness=self._readiness,
                    failure=None if primary is None else type(primary).__name__)
                if self.originals['status'] != 'COMPLETE' and primary is None:
                    raise RuntimeError('The runtime original evidence did not complete its checks.')
            except BaseException as exc:
                primary = assets.retain(primary, exc, 'Portable runtime originals')
            if primary is not None and self.folder is not None:
                try:
                    primary.add_note('Owned runtime originals remain at: ' + str(self.folder))
                except BaseException:
                    pass
        if primary is not None:
            raise primary.with_traceback(primary.__traceback__)

    def __enter__(self):
        if self._scope is not None:
            raise ValueError('An owned runtime attempt cannot be entered twice.')
        self._scope = self._run()
        return self._scope.__enter__()

    def __exit__(self, *error):
        return self._scope.__exit__(*error)

    def retain_wire(self, journal, publish):
        """A failed job save leaves this bounded original in the owned folder."""
        if self.folder is None or self.settled or not callable(publish):
            raise ValueError('Only the live owned runtime can retain a new wire original.')
        # Retention cannot be cancelled after bytes were received; the next send
        # still requires the ordinary live-owner checkpoint.
        assets.require_directory(self.folder, self.folder_identity)
        raw = hy.encoded_journal(journal)
        path = self.folder / 'wire-pending.json'
        written = assets.write_original(path, raw, maximum=hy.MAX_JOURNAL_BYTES)
        self._wire_fallback_identity = written['file_identity']
        persisted = publish()
        if type(persisted) is not dict or hy.encoded_journal(persisted) != raw:
            raise ValueError('The persisted job did not read back the exact new wire original.')
        # Do not remove the fallback if atomic publication or its readback failed.
        assets.require_directory(self.folder, self.folder_identity)
        if (assets.file_identity(assets.plain_file(path)) != self._wire_fallback_identity
                or assets.read_small(path, maximum=hy.MAX_JOURNAL_BYTES) != raw
                or assets.file_identity(assets.plain_file(path)) != self._wire_fallback_identity):
            raise ValueError('The newly adopted wire fallback changed.')
        path.unlink()
        self._wire_fallback_identity = None

    def adopt(self, *, adopted_originals, wire_originals=None):
        """Require the exact record read back from the atomically adopted job."""
        if not self.settled or self.originals['status'] == 'PENDING':
            raise ValueError('Do not release runtime originals before positive settlement and adoption.')
        if evidence.encoded(evidence.validate(adopted_originals)) != evidence.encoded(self.originals):
            raise ValueError('The atomically adopted runtime originals do not match this owner.')
        if self.folder is not None:
            assets.require_directory(self.folder, self.folder_identity)
            actual = {item.name for item in self.folder.iterdir()}
            if not actual <= {'server.stdout.log', 'server.stderr.log', 'wire-pending.json'}:
                raise ValueError('The owned temporary evidence inventory changed.')
            if 'wire-pending.json' in actual:
                if type(wire_originals) is not dict:
                    raise ValueError('The retained wire fallback has no atomically adopted originals.')
                fallback = self.folder / 'wire-pending.json'
                if self._wire_fallback_identity is None or assets.file_identity(assets.plain_file(fallback)) != self._wire_fallback_identity:
                    raise ValueError('The retained wire fallback lost its original file identity.')
                raw = assets.read_small(fallback, maximum=hy.MAX_JOURNAL_BYTES)
                saved = assets.decode(raw)
                if hy.encoded_journal(saved) != raw:
                    raise ValueError('The temporary original wire journal changed its encoding.')
                # Internal phase/failure may advance during failure retention;
                # all exact request/response bodies and bindings must be identical.
                fields = hy.JOURNAL_FIELDS - {'phase', 'failure'}
                if (set(saved) != hy.JOURNAL_FIELDS or set(wire_originals) != hy.JOURNAL_FIELDS
                        or hy.canonical({k: saved[k] for k in fields})
                        != hy.canonical({k: wire_originals[k] for k in fields})):
                    raise ValueError('The retained fallback contains original wire bytes absent from the adopted job.')
            for kind in evidence.KINDS:
                path = self.folder / ('server.' + kind + '.log')
                if path.name not in actual:
                    if self.originals['streams'][kind] is not None:
                        raise ValueError('A temporary original disappeared before adoption.')
                    continue
                info = assets.plain_file(path)
                if (info.st_dev, info.st_ino) != self._output_identities.get(kind):
                    raise ValueError('A different file replaced the captured runtime original.')
                # An unread or over-cap file is never removed as if complete.
                current, error = read_log(path)
                if error is not None:
                    raise error.with_traceback(error.__traceback__)
                info = assets.plain_file(path)
                if (info.st_dev, info.st_ino) != self._output_identities.get(kind):
                    raise ValueError('The captured runtime original changed during adoption readback.')
                if current != self.originals['streams'][kind] or current is None:
                    raise ValueError('The temporary runtime originals changed before removal.')
            for name in sorted(actual):
                assets.require_directory(self.folder, self.folder_identity)
                path = self.folder / name
                if name in ('server.stdout.log', 'server.stderr.log'):
                    kind = 'stdout' if name == 'server.stdout.log' else 'stderr'
                    info = assets.plain_file(path)
                    if (info.st_dev, info.st_ino) != self._output_identities.get(kind):
                        raise ValueError('The captured runtime original changed before removal.')
                if name == 'wire-pending.json' and assets.file_identity(assets.plain_file(path)) != self._wire_fallback_identity:
                    raise ValueError('The retained wire fallback changed before removal.')
                path.unlink()
            self.folder.rmdir()
        self.adopted = True


def open_runtime(library_root, binding, *, identity=None, cancelled=lambda: False,
                 progress=lambda *args: None):
    return RuntimeSession(library_root, binding, identity=identity,
                          cancelled=cancelled, progress=progress)
