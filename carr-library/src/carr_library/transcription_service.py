"""Supervise retained transcription through explicit local or remote routes.

There is no ASR implementation, model downloader, or automatic remote fallback.
Portable definitions retain source copies. Each execution binds a fresh run ID,
exact runtime, input hashes and completion receipt before accepting success.
"""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unicodedata
from uuid import uuid4

from .audio.jobs import (atomic_json, checked_directory, file_identity, project_lock,
                         publish_new, publish_noreplace, verified_reader)
from .audio.model_manifest import (LocalModelManifest, _read_json_snapshot, digest_file,
                                   local_path, offline_environment)
from .audio.models import canonical
from .ingest.writer_guard import exclusive_writer
from .transcription_receipt import PROTOCOL, validate_settings, verify_completion
from .transcription_state import (
    DIRECTORY, SCHEMA, MAX_INPUTS, MAX_ENTRIES, MAX_JOB_BYTES, MAX_JSON_BYTES,
    MAX_LOG_BYTES, EXTENSIONS, JOB_ID, check_cancelled, regular, relative_path,
    read_definition, validate_definition, content_hash,
)

_STATES = frozenset(('queued', 'verifying', 'running', 'paused', 'cancelled', 'failed', 'complete'))


def _now():
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class ReviewedRuntime:
    manifest: LocalModelManifest
    interpreter: Path
    worker: Path
    models: Path
    model_sha256: str
    settings: dict


def review_runtime(path, settings, *, expected_sha256=None, cancelled=lambda: False):
    """Reuse the existing complete local inventory and explicit acceptance flags."""
    settings = validate_settings(settings)
    manifest = LocalModelManifest.load(path, engine='supplied-whisper', expected_sha256=expected_sha256)
    declared = manifest.settings
    required = {'protocol', 'interpreter', 'worker', 'models_dir', 'model', 'languages'}
    optional = {'devices', 'compute_types', 'tasks'}
    if (set(declared) - required - optional or not required <= set(declared)
            or declared['protocol'] != PROTOCOL or declared['model'] != settings['model']):
        raise ValueError('The reviewed runtime does not declare the selected worker protocol and model.')
    for field, chosen, defaults in (
        ('languages', settings['language'], None), ('devices', settings['device'], ['cpu']),
        ('compute_types', settings['compute_type'], ['int8']), ('tasks', settings['task'], ['transcribe']),
    ):
        choices = declared.get(field, defaults)
        if (type(choices) is not list or not 1 <= len(choices) <= 200
                or any(type(value) is not str or not value or len(value) > 64 for value in choices)
                or len(set(choices)) != len(choices)
                or ((chosen != 'auto' or field != 'languages') and chosen not in choices)):
            raise ValueError('The reviewed transcription runtime does not support the selected ' + field + '.')
    manifest.verify(cancelled=cancelled, require_complete=True)
    interpreter, worker = manifest.asset(declared['interpreter']), manifest.asset(declared['worker'])
    models = manifest.directory(declared['models_dir'])
    prefix = declared['models_dir'] + '/' + settings['model'] + '/'
    inventory = {name[len(prefix):]: checksum for name, checksum in manifest.files if name.startswith(prefix)}
    if not {'model.bin', 'config.json', 'tokenizer.json'} <= set(inventory):
        raise ValueError('The selected local Whisper model is incomplete.')
    for name, _ in manifest.files:
        regular(manifest.asset(name))
    model_sha256 = hashlib.sha256(canonical(inventory).encode('utf-8')).hexdigest()
    return ReviewedRuntime(manifest, interpreter, worker, models, model_sha256, settings)


def selected_inputs(sources, *, cancelled=lambda: False):
    """Capture explicit local selections without links, aliases or unbounded scans."""
    sources = tuple(sources)
    if not sources or len(sources) > MAX_INPUTS:
        raise ValueError('Choose one to 1,000 local files or folders.')
    selected, aliases, total, entries = [], set(), 0, 0
    for source in sources:
        check_cancelled(cancelled)
        source = local_path(source)
        root = source if source.is_dir() else source.parent
        candidates = [source]
        while candidates:
            check_cancelled(cancelled)
            path = local_path(candidates.pop())
            entries += 1
            if entries > MAX_ENTRIES:
                raise ValueError('The transcription selection exceeds its directory-entry budget.')
            if path.is_dir():
                # Count while enumerating rather than allocating an unlimited list.
                children = []
                for child in path.iterdir():
                    if entries + len(candidates) + len(children) >= MAX_ENTRIES:
                        raise ValueError('The transcription selection exceeds its directory-entry budget.')
                    children.append(child)
                candidates.extend(sorted(children, key=lambda item: item.name, reverse=True))
                continue
            if path.suffix.lower() not in EXTENSIONS:
                if path == source:
                    raise ValueError('The selected file has no supported audio or video extension.')
                continue
            info = regular(path)
            alias = unicodedata.normalize('NFC', str(path)).casefold()
            if alias in aliases:
                raise ValueError('The selection contains overlapping or aliased audio files.')
            aliases.add(alias)
            total += info.st_size
            if not info.st_size or len(selected) >= MAX_INPUTS or total > MAX_JOB_BYTES:
                raise ValueError('Transcription inputs exceed their file/byte budget or contain an empty file.')
            relative = path.relative_to(root).as_posix()
            relative_path(relative)
            selected.append((path, root, relative, info.st_size, file_identity(info)))
    if not selected:
        raise ValueError('No supported audio or video files were found in the selected folders.')
    return tuple(selected)


class TranscriptionService:
    def __init__(self, library_root, *, broker=None):
        self.library_root = checked_directory(library_root)
        self.root = self.library_root / DIRECTORY
        self._broker = broker

    @contextmanager
    def _admission(self, identity, *, cancelled):
        from .operations import ResourceBroker, ResourceCancelled, ResourceStateError
        from .operations.admission import transcription_request
        job = self._job(identity)
        # The caller holds both existing project locks. A new Run clears only
        # old empty protocol controls; controls arriving during admission remain.
        for name in ('pause.flag', 'stop.flag'):
            path = job / name
            if os.path.lexists(path):
                if regular(path).st_size != 0:
                    raise ValueError('A transcription control must be an empty owned file.')
                path.unlink()
        def admission_cancelled():
            if cancelled():
                return True
            path = job / 'stop.flag'
            if os.path.lexists(path):
                if regular(path).st_size != 0:
                    raise ValueError('A transcription stop control is invalid.')
                return True
            return False
        try:
            broker = self._broker or ResourceBroker.for_app(self.library_root, cancelled=admission_cancelled)
            if (broker.root != self.library_root / 'runtime' / 'resources'
                    or broker.policy_path != self.library_root / 'state' / 'operations' / 'resources.json'):
                raise ResourceStateError('The resource coordinator belongs to another library directory.')
            self._broker = broker
            definition = self.definition(identity, verify_inputs=False, cancelled=cancelled)
            from .transcription_remote import JOB_SCHEMA, admission_request
            request = (admission_request(definition, job) if definition['schema'] == JOB_SCHEMA
                       else transcription_request(definition, job, broker.limits))
            with broker.reserve(request, operation_id='asr:' + identity,
                                cancelled=admission_cancelled, timeout=60) as lease:
                yield lease
        except ResourceCancelled as exc:
            raise InterruptedError('Transcription stopped while waiting for shared resources.') from exc


    def _job(self, identity):
        if type(identity) is not str or not JOB_ID.fullmatch(identity):
            raise ValueError('Invalid transcription job identity.')
        return checked_directory(self.root / identity)

    def definition(self, identity, *, verify_inputs=True, cancelled=lambda: False):
        job = self._job(identity)
        if verify_inputs:
            return read_definition(job, cancelled=cancelled)
        regular(job / 'job.json')
        value, _ = _read_json_snapshot(job / 'job.json', max_bytes=MAX_JSON_BYTES)
        return validate_definition(value, identity=identity)

    def prepare(self, sources, runtime_manifest, settings, *, title='Local transcription',
                expected_manifest_sha256=None, cancelled=lambda: False, job_id=None):
        # A workflow may preallocate an ID before preparation. It grants no
        # permission to adopt or overwrite an existing job.
        if job_id is not None and (type(job_id) is not str or not JOB_ID.fullmatch(job_id)):
            raise ValueError('A supplied transcription job identity must be 32 lowercase hex characters.')
        runtime = review_runtime(runtime_manifest, settings, expected_sha256=expected_manifest_sha256,
                                 cancelled=cancelled)
        selected = selected_inputs(sources, cancelled=cancelled)
        identity = uuid4().hex if job_id is None else job_id
        # Match complete-backup lock order. No partially published job is visible.
        with exclusive_writer(self.library_root), project_lock(self.root):
            from .backup_files import optional_present
            if optional_present(self.root / identity):
                raise FileExistsError('The selected transcription job identity already exists.')
            for count, _ in enumerate(self.root.iterdir(), 1):
                if count > MAX_INPUTS:
                    raise ValueError('The retained transcription job-count budget is full.')
            if shutil.disk_usage(self.root).free < sum(row[3] for row in selected) + sum(sorted((row[3] for row in selected), reverse=True)[:runtime.settings['parallel_files']]) + 32 * 1024**2:
                raise OSError('Not enough space to retain the selected transcription inputs.')
            stage = Path(tempfile.mkdtemp(prefix='.prepare-', dir=self.root))
            try:
                inputs, origins, roots = [], [], {}
                for path, source_root, relative, size, snapshot in selected:
                    check_cancelled(cancelled)
                    root = roots.setdefault(str(source_root), 'inputs/root-' + str(len(roots)))
                    owned = root + '/' + relative
                    target = stage.joinpath(*relative_path(owned).parts)
                    checked_directory(target.parent, create=True)
                    publish_new(path, target, cancelled=cancelled, expected_identity=snapshot)
                    checksum = digest_file(target, cancelled=cancelled, max_bytes=size)
                    inputs.append(dict(path=owned, root=root, relative=relative, bytes=size, sha256=checksum))
                    origins.append(dict(path=str(path), root=str(source_root), relative=relative, bytes=size, sha256=checksum))
                value = dict(schema=SCHEMA, id=identity, title=title, created=_now(),
                             settings=runtime.settings, runtime_manifest_sha256=runtime.manifest.manifest_sha256,
                             model_sha256=runtime.model_sha256, inputs=inputs, source_provenance=origins)
                validate_definition(value)
                atomic_json(stage / 'job.json', value)
                check_cancelled(cancelled)
                publish_noreplace(stage, self.root / identity)
            finally:
                if stage.exists():
                    shutil.rmtree(stage)
        return identity

    def remote_profiles(self):
        """List existing explicit profiles without retrieving a key or sending data."""
        from .transcription_remote import current_profiles
        return current_profiles(self.library_root)

    def prepare_remote(self, source, profile, *, language='auto', title='Reviewed remote transcription',
                       cancelled=lambda: False, job_id=None):
        from . import transcription_remote as remote
        remote.profile_for_transcription(profile)
        current = remote.current_profile(self.library_root, profile.id)
        if current.fingerprint != profile.fingerprint:
            raise ValueError('The selected remote profile changed before input retention.')
        if job_id is not None and (type(job_id) is not str or not JOB_ID.fullmatch(job_id)):
            raise ValueError('A transcription job identity must be 32 lowercase hex characters.')
        selected = selected_inputs((source,), cancelled=cancelled)
        if len(selected) != 1 or not Path(source).is_file():
            raise ValueError('Choose one explicit recording for each reviewed remote request.')
        path, source_root, relative, size, snapshot = selected[0]
        if path.suffix.lower() not in remote.SUFFIXES or size > remote.MAX_INPUT_BYTES:
            raise ValueError('Choose one supported recording of at most 24 MiB.')
        identity = uuid4().hex if job_id is None else job_id
        library_identity = remote.directory_identity(self.library_root)
        with exclusive_writer(self.library_root), project_lock(self.root):
            from .backup_files import optional_present
            if optional_present(self.root / identity):
                raise FileExistsError('The selected transcription job identity already exists.')
            for count, _ in enumerate(self.root.iterdir(), 1):
                if count > MAX_INPUTS:
                    raise ValueError('The retained transcription job-count budget is full.')
            if shutil.disk_usage(self.root).free < size + 64 * 1024**2:
                raise OSError('Not enough space to retain this recording and its bounded text results.')
            namespace_identity = remote.directory_identity(self.root)
            stage = Path(tempfile.mkdtemp(prefix='.prepare-', dir=self.root))
            stage_identity = remote.directory_identity(stage)
            def current_scope():
                check_cancelled(cancelled)
                if (remote.directory_identity(self.library_root) != library_identity
                        or remote.directory_identity(self.root) != namespace_identity
                        or remote.directory_identity(stage) != stage_identity
                        or remote.current_profile(self.library_root, profile.id).fingerprint != profile.fingerprint):
                    raise ValueError('The reviewed library, preparation stage or provider profile changed.')
                return False
            try:
                owned = 'inputs/root-0/' + relative
                target = stage.joinpath(*relative_path(owned).parts)
                checked_directory(target.parent, create=True)
                publish_new(path, target, cancelled=current_scope, expected_identity=snapshot)
                checksum = digest_file(target, cancelled=current_scope, max_bytes=size)
                request = remote.TranscriptionRequest(checksum, size, path.suffix.lower(), language)
                value = dict(schema=remote.JOB_SCHEMA, id=identity, title=title, created=_now(),
                    profile=remote.profile_snapshot(profile), request=request.payload(),
                    inputs=[dict(path=owned, root='inputs/root-0', relative=relative, bytes=size, sha256=checksum)],
                    source_provenance=[dict(path=str(path), root=str(source_root),
                                            relative=relative, bytes=size, sha256=checksum)])
                validate_definition(value)
                atomic_json(stage / 'job.json', value)
                current_scope()
                publish_noreplace(stage, self.root / identity, cancelled=current_scope)
            finally:
                if os.path.lexists(stage):
                    if (remote.directory_identity(self.root) != namespace_identity
                            or remote.directory_identity(stage) != stage_identity):
                        raise ValueError('The preparation scope changed; preserve its retained files for review.')
                    shutil.rmtree(stage)
        return identity

    def review_remote(self, identity, *, estimated_micros, cancelled=lambda: False):
        """Return an ephemeral review of current retained bytes and profile."""
        from . import transcription_remote as remote
        job = self._job(identity)
        with project_lock(self.root), project_lock(job):
            definition = read_definition(job, cancelled=cancelled)
            if definition['schema'] != remote.JOB_SCHEMA:
                raise ValueError('Select a prepared remote transcription job.')
            if os.path.lexists(job / 'remote-attempt.json'):
                raise ValueError('This job already has a recorded attempt. Recover retained text or review possible billing; do not resend it.')
            captured, request = remote.definition_binding(definition)
            profile = remote.current_profile(self.library_root, captured.id)
            if profile.fingerprint != captured.fingerprint:
                raise ValueError('The saved job differs from the current connected provider profile.')
            check_cancelled(cancelled)
            return remote.RemoteReview(identity, uuid4().hex, remote.fingerprint(definition),
                profile.fingerprint, request.fingerprint(profile), estimated_micros,
                int(time.time()) + remote.MAX_REVIEW_SECONDS,
                remote.directory_identity(self.library_root), remote.directory_identity(self.root),
                remote.directory_identity(job))

    def run_remote(self, identity, review, *, approved=False, cancelled=lambda: False):
        """One explicit upload through the current Gateway and native child owner."""
        import sys
        from dataclasses import asdict
        from . import transcription_remote as remote
        from .audio.capture_process import run_process, wait_for_cleanup
        from .audio.capture_types import AudioBudget, AudioCleanupPending
        if type(review) is not remote.RemoteReview or approved is not True or review.job_id != identity:
            raise ValueError('Explicit confirmation of this exact reviewed remote job is required.')
        remote.review_current(review.expires_at)
        job = self._job(identity)
        with project_lock(self.root), project_lock(job), project_lock(
                checked_directory(job / 'logs', create=True), lock_name='.worker-v5.lock'):
            if os.path.lexists(job / 'remote-attempt.json'):
                raise ValueError('A remote attempt is already recorded; automatic resubmission is refused.')
            definition = read_definition(job, cancelled=cancelled)
            if definition['schema'] != remote.JOB_SCHEMA:
                raise ValueError('Select a prepared remote transcription job.')
            captured, request = remote.definition_binding(definition)
            with self._admission(identity, cancelled=cancelled) as lease:
                def scope():
                    check_cancelled(cancelled)
                    lease.checkpoint()
                    if (remote.directory_identity(self.library_root) != review.library_identity
                            or remote.directory_identity(self.root) != review.namespace_identity
                            or remote.directory_identity(job) != review.job_identity
                            or remote.fingerprint(self.definition(identity, verify_inputs=False)) != review.definition_sha256
                            or remote.current_profile(self.library_root, captured.id).fingerprint != review.profile_fingerprint
                            or request.fingerprint(captured) != review.request_sha256):
                        raise ValueError('The exact reviewed library, job, audio request or provider changed.')
                    flag = job / 'stop.flag'
                    if os.path.lexists(flag):
                        if regular(flag).st_size != 0:
                            raise ValueError('The remote stop control is malformed.')
                        raise InterruptedError('The remote transcription stop was requested.')
                    return False
                scope()
                remote.review_current(review.expires_at)
                attempt = dict(schema=remote.ATTEMPT_SCHEMA, job_id=identity,
                    operation_id=review.operation_id, definition_sha256=review.definition_sha256,
                    profile_fingerprint=review.profile_fingerprint, request_sha256=review.request_sha256,
                    estimate_micros=review.estimate_micros, currency='USD',
                    approval_sha256=remote.fingerprint(asdict(review.approval())),
                    approved_utc=_now(), review_expires_at=review.expires_at)
                remote.validate_attempt(attempt, definition)
                remote.write_new(job / 'remote-attempt.json', remote.canonical(attempt) + b'\n', cancelled=scope)
                # The attempt is permanent before launch. Its data cannot restart a
                # request; the live review travels only in this private temporary.
                work = Path(tempfile.mkdtemp(prefix='.remote-call-', dir=job))
                work_identity = remote.directory_identity(work)
                try:
                    message = dict(schema='carr-remote-transcription-call/1', library_root=str(self.library_root),
                        library_identity=list(review.library_identity), namespace_identity=list(review.namespace_identity),
                        job_identity=list(review.job_identity), job_id=identity,
                        definition_sha256=review.definition_sha256, attempt_sha256=remote.fingerprint(attempt),
                        approval=asdict(review.approval()), review_expires_at=review.expires_at)
                    path = work / 'request.json'
                    raw = remote.canonical(message)
                    remote.write_new(path, raw, cancelled=scope)
                    package_root = Path(__file__).absolute().parent.parent
                    command = [sys.executable, '-I', '-B', '-X', 'utf8', '-c',
                        'import sys; sys.path.insert(0, ' + repr(str(package_root)) + '); '
                        'from carr_library.transcription_remote_worker import cli; raise SystemExit(cli())',
                        str(path), hashlib.sha256(raw).hexdigest()]
                    environment = {key: value for key, value in os.environ.items()
                                   if not key.upper().startswith(('PYTHON', 'PIP_'))
                                   and key.upper() not in ('VIRTUAL_ENV', '__PYVENV_LAUNCHER__',
                                       'HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'NO_PROXY',
                                       'SSLKEYLOGFILE', 'FFREPORT')}
                    scope()
                    try:
                        run_process(command, budget=AudioBudget(timeout=remote.MAX_CALL_SECONDS,
                            max_output_bytes=16 * 1024**2, max_log_bytes=65536, max_staging_files=32),
                            cancelled=scope, watch=(work, job / 'remote-call'), env=environment, cwd=work,
                            owned_tree=True)
                    except AudioCleanupPending as error:
                        # Keep the job locks, broker lease and request alive through
                        # actual native-family settlement before any temporary disposal.
                        wait_for_cleanup(error)
                        raise
                finally:
                    if os.path.lexists(work):
                        if (remote.directory_identity(job) != review.job_identity
                                or remote.directory_identity(work) != work_identity):
                            raise ValueError('The remote child request scope changed; preserve it for review.')
                        # Delete the short-lived approval after actual family settlement.
                        # Preserve returned paid data if its final publication failed.
                        request_path = work / 'request.json'
                        if os.path.lexists(request_path):
                            regular(request_path)
                            request_path.unlink()
                        if not os.path.lexists(work / 'call-data'):
                            shutil.rmtree(work)
                scope()
                return self._publish_remote(identity, definition, cancelled=scope, verify_ledger=True)

    def _publish_remote(self, identity, definition, *, cancelled, verify_ledger):
        """Local completion under existing namespace/job locks; never send a request."""
        from . import transcription_remote as remote
        from .transcription_backup import _walk
        from .providers import BudgetLedger
        job = self._job(identity)
        _, existing = remote.validate_retained(job, definition, _walk(job, cancelled=cancelled),
                                               cancelled=cancelled)
        if existing is not None:
            return remote.saved_summary(job, definition, cancelled=cancelled)
        attempt = remote.validate_attempt(remote.read_record(job / 'remote-attempt.json', maximum=65536), definition)
        raw = remote.read_response(job / 'remote-call/response.json', cancelled=cancelled)
        usage = remote.read_record(job / 'remote-call/usage.json', maximum=65536)
        complete = remote.completion_value(definition, attempt, raw, usage)
        if verify_ledger:
            ledger = BudgetLedger(self.library_root / 'api-operations.sqlite')
            rows = ledger.report(identity)
            if rows != [usage['operation']]:
                raise ValueError('The current provider ledger does not confirm this exact retained response.')
        outputs = remote.rendered_outputs(raw)
        results = checked_directory(job / 'results', create=True)
        target = results / 'remote-v1'
        if not os.path.lexists(target):
            stage = Path(tempfile.mkdtemp(prefix='.remote-text-', dir=results))
            stage_identity = remote.directory_identity(stage)
            try:
                for name, value in outputs.items():
                    remote.write_new(stage / name, value, cancelled=cancelled)
                publish_noreplace(stage, target, cancelled=cancelled)
            finally:
                if os.path.lexists(stage):
                    if remote.directory_identity(stage) != stage_identity:
                        raise ValueError('The remote text stage changed; preserve it for review.')
                    shutil.rmtree(stage)
        # Existing output directories are accepted only when every exact rendering
        # and the complete retained source/response/usage inventory still agree.
        remote.validate_retained(job, definition, _walk(job, cancelled=cancelled), cancelled=cancelled)
        remote.write_new(job / 'remote-completion.json', remote.canonical(complete) + b'\n', cancelled=cancelled)
        return remote.saved_summary(job, definition, cancelled=cancelled)

    def _recover_private_remote_call(self, identity, definition, *, cancelled):
        """Adopt one settled private response using its actual current usage row.

        This is local publication only. A private request or ambiguous stage is
        never interpreted as authority to launch, and a passive backup cannot
        invent the live ledger entry required for this interrupted handoff.
        """
        from . import transcription_remote as remote
        from .transcription_backup import _walk
        from .providers import BudgetLedger
        job = self._job(identity)
        files = _walk(job, cancelled=cancelled)
        candidates = [path for path in job.iterdir() if path.name.startswith('.remote-call-')]
        if not candidates:
            return
        if len(candidates) != 1:
            raise ValueError('Multiple private remote responses require explicit file review.')
        work = checked_directory(candidates[0])
        work_identity = remote.directory_identity(work)
        target = job / 'remote-call'
        if os.path.lexists(target):
            # A directory-sync error can follow the actual atomic move. Only
            # its now-empty private wrapper may be removed after full validation.
            if tuple(work.iterdir()):
                raise ValueError('A private remote response conflicts with an existing retained call.')
            remote.validate_retained(job, definition, files, cancelled=cancelled)
            check_cancelled(cancelled)
            if remote.directory_identity(work) != work_identity:
                raise ValueError('The private remote response wrapper changed.')
            work.rmdir()
            return
        if {path.name for path in work.iterdir()} != {'call-data'}:
            raise ValueError('A private response still has an approval or unknown data; preserve it for review.')
        stage = checked_directory(work / 'call-data')
        stage_identity = remote.directory_identity(stage)
        names = {path.name for path in stage.iterdir()}
        if names not in ({'response.json'}, {'response.json', 'usage.json'}):
            raise ValueError('The private response must contain only its response and optional exact usage record.')
        prefix = work.name + '/'
        ordinary = {name: row for name, row in files.items() if not name.startswith(prefix)}
        remote._validate_retained(job, definition, ordinary, cancelled=cancelled)
        attempt = remote.validate_attempt(remote.read_record(job / 'remote-attempt.json', maximum=65536), definition)
        raw = remote.read_response(stage / 'response.json', cancelled=cancelled)
        ledger_path = self.library_root / 'api-operations.sqlite'
        if not os.path.lexists(ledger_path):
            raise ValueError('The actual usage ledger is unavailable; preserve the returned data for review.')
        ledger_info = regular(ledger_path)
        ledger_identity = ledger_info.st_dev, ledger_info.st_ino
        ledger = BudgetLedger(ledger_path)
        rows = ledger.report(identity)
        if len(rows) != 1:
            raise ValueError('Local recovery requires the one actual completed usage row; never retry the request.')
        usage = dict(schema=remote.USAGE_SCHEMA, operation=rows[0], billing='actual provider charge unknown')
        remote.validate_usage(usage, attempt, hashlib.sha256(raw).hexdigest())
        remote.completion_value(definition, attempt, raw, usage)
        if 'usage.json' in names:
            if remote.read_record(stage / 'usage.json', maximum=65536) != usage:
                raise ValueError('The private usage record differs from the actual current ledger.')
        else:
            check_cancelled(cancelled)
            if (remote.directory_identity(work) != work_identity
                    or remote.directory_identity(stage) != stage_identity):
                raise ValueError('The private remote response directory changed.')
            remote.write_new(stage / 'usage.json', remote.canonical(usage) + b'\n', cancelled=cancelled)
        admitted = _walk(job, cancelled=cancelled)
        expected = set(ordinary) | {prefix + 'call-data/response.json', prefix + 'call-data/usage.json'}
        if set(admitted) != expected:
            raise ValueError('The private remote response inventory changed during recovery.')
        stamps = {name: (*file_identity(info), info.st_mode, info.st_nlink)
                  for name, (_, info) in admitted.items()}
        directories = {job, *job.parents, work, stage}
        for path, _ in admitted.values():
            directories.update(parent for parent in path.parents if parent == job or parent.is_relative_to(job))
        parents = {path: remote.directory_identity(path) for path in directories}

        def current():
            check_cancelled(cancelled)
            if (read_definition(job, cancelled=cancelled) != definition
                    or remote.read_record(job / 'remote-attempt.json', maximum=65536) != attempt
                    or remote.read_response(stage / 'response.json', cancelled=cancelled) != raw
                    or remote.read_record(stage / 'usage.json', maximum=65536) != usage
                    or ledger.report(identity) != rows
                    or {path.name for path in work.iterdir()} != {'call-data'}
                    or {path.name for path in stage.iterdir()} != {'response.json', 'usage.json'}):
                raise ValueError('The exact private response or current usage changed before publication.')
            check_cancelled(cancelled)
            # End with fresh identity checks after the last caller callback.
            # This finite walk cannot call that callback and replace an earlier file.
            fresh = _walk(job, cancelled=lambda: False)
            if set(fresh) != set(stamps):
                raise ValueError('The private remote recovery inventory changed.')
            for name, (path, _) in fresh.items():
                info = regular(path)
                if (*file_identity(info), info.st_mode, info.st_nlink) != stamps[name]:
                    raise ValueError('A private remote recovery file changed.')
            info = regular(ledger_path)
            if ((info.st_dev, info.st_ino) != ledger_identity
                    or any(remote.directory_identity(path) != value for path, value in parents.items())):
                raise ValueError('A private remote recovery directory or ledger changed.')
            return False

        current()
        # Current no-replace publication checks current() immediately before its
        # atomic move. A post-move error retains the call and empty wrapper for
        # the explicit next recovery; it cannot trigger another provider request.
        publish_noreplace(stage, target, cancelled=current)
        check_cancelled(cancelled)
        if remote.directory_identity(work) != work_identity or tuple(work.iterdir()):
            raise ValueError('The published response wrapper changed; preserve it for review.')
        work.rmdir()

    def recover_remote(self, identity, *, cancelled=lambda: False):
        """Explicit local recovery of retained data, including passive moved history."""
        from . import transcription_remote as remote
        job = self._job(identity)
        with project_lock(self.root), project_lock(job), project_lock(
                checked_directory(job / 'logs', create=True), lock_name='.worker-v5.lock'):
            definition = read_definition(job, cancelled=cancelled)
            if definition['schema'] != remote.JOB_SCHEMA:
                raise ValueError('Select a retained remote transcription job.')
            with self._admission(identity, cancelled=cancelled) as lease:
                library_identity = remote.directory_identity(self.library_root)
                namespace_identity = remote.directory_identity(self.root)
                job_identity = remote.directory_identity(job)
                def current():
                    check_cancelled(cancelled)
                    lease.checkpoint()
                    if (remote.directory_identity(self.library_root) != library_identity
                            or remote.directory_identity(self.root) != namespace_identity
                            or remote.directory_identity(job) != job_identity):
                        raise ValueError('The current remote recovery scope changed.')
                    return False
                self._recover_private_remote_call(identity, definition, cancelled=current)
                return self._publish_remote(identity, definition, cancelled=current, verify_ledger=False)

    def jobs(self, *, cancelled=lambda: False, remote=False):
        if type(remote) is not bool:
            raise ValueError('Choose the explicit local or remote job inventory.')
        from .transcription_remote import JOB_SCHEMA
        if not self.root.exists():
            return ()
        result = []
        for count, path in enumerate(checked_directory(self.root).iterdir(), 1):
            check_cancelled(cancelled)
            if count > MAX_INPUTS + 2:
                raise ValueError('The transcription job count exceeds its budget.')
            if JOB_ID.fullmatch(path.name):
                value = self.definition(path.name, verify_inputs=False)
                if (value['schema'] == JOB_SCHEMA) == remote:
                    result.append(dict(id=value['id'], title=value['title'], inputs=len(value['inputs'])))
        return tuple(sorted(result, key=lambda value: value['id']))

    def control(self, identity, action):
        job = self._job(identity)
        if action not in ('pause', 'resume', 'stop'):
            raise ValueError('Unknown transcription control.')
        from .transcription_remote import JOB_SCHEMA
        if self.definition(identity, verify_inputs=False)['schema'] == JOB_SCHEMA and action != 'stop':
            raise ValueError('A single remote request supports Stop; it cannot be paused or automatically resumed.')
        flag = job / ('stop.flag' if action == 'stop' else 'pause.flag')
        if flag.exists() or flag.is_symlink():
            regular(flag)
        if action == 'resume':
            flag.unlink(missing_ok=True)
        elif not flag.exists():
            with flag.open('xb') as stream:
                stream.flush()
                os.fsync(stream.fileno())

    def _state(self, job, state, run_id):
        if state not in _STATES:
            raise ValueError('Invalid transcription operation state.')
        atomic_json(job / 'execution.json', dict(schema=SCHEMA, state=state, run_id=run_id,
                                                 exit_code=0 if state == 'complete' else None, updated=_now()))

    def _archive_execution(self, job):
        """Retain old absolute bindings as history, including after a restore."""
        names = ('job_config.json', 'job_status.json', 'execution.json', 'settings_live.json', 'logs/completion-v1.json')
        paths = [(name, job / name) for name in names if os.path.lexists(job / name)]
        if not paths:
            return
        for _, path in paths:
            if regular(path).st_size > MAX_JSON_BYTES:
                raise ValueError('A previous execution record exceeds its archival budget.')
        target = checked_directory(job / 'history' / uuid4().hex, create=True)
        for name, path in paths:
            publish_noreplace(path, target / Path(name).name)

    def run(self, identity, runtime_manifest, *, cancelled=lambda: False, progress=None, timeout=24 * 3600,
            expected_definition_sha256=None):
        if expected_definition_sha256 is not None:
            content_hash(expected_definition_sha256)
        if type(timeout) not in (int, float) or not 1 <= timeout <= 7 * 24 * 3600:
            raise ValueError('Choose a transcription deadline between one second and seven days.')
        job = self._job(identity)
        with project_lock(self.root), project_lock(job), ExitStack() as preparation:
            # A separately launched supplied worker does not hold our render
            # locks. Protect its controls and execution records before any
            # preparation/admission mutation, using its existing byte-zero lock.
            logs = checked_directory(job / 'logs', create=True)
            preparation.enter_context(project_lock(logs, lock_name='.worker-v5.lock'))
            with self._admission(identity, cancelled=cancelled):
                definition = read_definition(job, cancelled=cancelled)
                if definition['schema'] != SCHEMA:
                    raise ValueError('Remote transcription needs its separately reviewed upload action.')
                if (expected_definition_sha256 is not None and
                        hashlib.sha256(canonical(definition).encode('utf-8')).hexdigest() != expected_definition_sha256):
                    raise ValueError('The prepared transcription definition differs from its reviewed workflow.')
                runtime = review_runtime(runtime_manifest, definition['settings'],
                                         expected_sha256=definition['runtime_manifest_sha256'], cancelled=cancelled)
                if runtime.model_sha256 != definition['model_sha256']:
                    raise ValueError('The selected transcription model no longer matches the job.')
                check_cancelled(cancelled)
                if shutil.disk_usage(job).free < sum(sorted((row['bytes'] for row in definition['inputs']), reverse=True)[:definition['settings']['parallel_files']]) + 32 * 1024**2:
                    raise OSError('Not enough space for the worker to capture the selected concurrent inputs and their results.')
                self._archive_execution(job)
                run_id = uuid4().hex
                self._state(job, 'verifying', run_id)
                inputs = [dict(row, path=str(job / row['path']), root=str(job / row['root']))
                          for row in definition['inputs']]
                results = checked_directory(job / 'results', create=True)
                checked_directory(job / 'logs', create=True)
                config = dict(run_id=run_id, job_name=definition['title'],
                              folders=list(dict.fromkeys(row['root'] for row in inputs)), inputs=inputs,
                              source_provenance=definition['source_provenance'], settings=definition['settings'],
                              results_root=str(results), models_dir=str(runtime.models),
                              runtime_manifest=str(runtime.manifest.path),
                              runtime_manifest_sha256=runtime.manifest.manifest_sha256)
                atomic_json(job / 'job_config.json', config)
                config_sha = digest_file(job / 'job_config.json', max_bytes=MAX_JSON_BYTES)
                check_cancelled(cancelled)
                environment = offline_environment()
                for name in ('PYTHONPATH', 'PYTHONHOME', 'PYTHONSTARTUP', 'PYTHONINSPECT'):
                    environment.pop(name, None)
                from .audio.capture_process import start_owned_process, stop_owned_process
                process, started, last_status = None, time.monotonic(), None
                self._state(job, 'running', run_id)
                with ExitStack() as execution:
                    output = execution.enter_context(tempfile.TemporaryFile())
                    try:
                        # Preparation and the supplied worker share its exact native lock.
                        # Release only at the launch boundary; the child owns execution.
                        preparation.close()
                        process = start_owned_process([str(runtime.interpreter), '-B', '-I', str(runtime.worker),
                                                       '--job-dir', str(job)], stdout=output, stderr=output,
                                                      cwd=job, env=environment)
                        execution.callback(stop_owned_process, process)
                        while True:
                            check_cancelled(cancelled)
                            if time.monotonic() - started >= timeout:
                                raise TimeoutError('The local transcription exceeded its selected time budget.')
                            if os.fstat(output.fileno()).st_size > MAX_LOG_BYTES:
                                raise RuntimeError('The transcription worker exceeded its diagnostic byte budget.')
                            status_path = job / 'job_status.json'
                            if status_path.exists():
                                # Progress is observational. An atomic status replacement
                                # can race its snapshot; the final completion read below
                                # remains strict and must validate the complete receipt.
                                try:
                                    status, _ = _read_json_snapshot(status_path, max_bytes=1024 * 1024)
                                except (OSError, ValueError):
                                    status = None
                                if (type(status) is dict and status.get('run_id') == run_id
                                        and status.get('protocol') == PROTOCOL):
                                    pair = status.get('done'), status.get('total'), status.get('state')
                                    if (pair != last_status and type(pair[0]) is int and type(pair[1]) is int
                                            and 0 <= pair[0] <= pair[1] == len(inputs)):
                                        if progress is not None:
                                            try:
                                                progress(pair[0], pair[1], str(pair[2])[:100])
                                            except Exception:
                                                # Observers cannot revoke accepted output.
                                                # Cancellation has its separate checked signal.
                                                pass
                                        last_status = pair
                            exit_code = process.poll()
                            if exit_code is not None:
                                break
                            time.sleep(.05)
                        # Finish the entire owned family before accepting a receipt.
                        stop_owned_process(process)
                        if exit_code == 130 and (job / 'stop.flag').exists():
                            if regular(job / 'stop.flag').st_size == 0:
                                raise InterruptedError('The supplied transcription worker acknowledged the requested stop.')
                        if exit_code != 0:
                            raise RuntimeError('The supplied transcription worker failed with exit code ' + str(exit_code) + '.')
                        status, _ = _read_json_snapshot(job / 'job_status.json', max_bytes=1024 * 1024)
                        verified = verify_completion(job, config, status, expected_config_sha256=config_sha,
                                                     expected_runtime_sha256=runtime.manifest.manifest_sha256,
                                                     expected_model_sha256=runtime.model_sha256, cancelled=cancelled)
                        if read_definition(job, cancelled=cancelled) != definition:
                            raise ValueError('The transcription job changed during execution.')
                        self._state(job, 'complete', run_id)
                        return verified
                    except BaseException as error:
                        try:
                            if process is not None and process.poll() is None:
                                self.control(identity, 'stop')
                        finally:
                            self._state(job, 'cancelled' if isinstance(error, InterruptedError) else 'failed', run_id)
                        raise

    def completed(self, identity, *, cancelled=lambda: False):
        """Read a saved accepted execution without activating its external runtime.

        The historical verifier opens only the current job's retained bytes.
        It does not grant launch permission or establish new ASR inference.
        """
        job = self._job(identity)
        definition = read_definition(job, cancelled=cancelled)
        from .transcription_backup import verify_saved_completion
        return verify_saved_completion(job, definition, cancelled=cancelled)

    def reading_copy(self, identity, output_relative, *, cancelled=lambda: False):
        """Use the existing reading-copy editor; preserve the accepted transcript."""
        verified = self.completed(identity, cancelled=cancelled)
        chosen = next((row for row in verified['outputs'] if row['path'] == output_relative), None)
        if chosen is None or chosen['format'] not in ('txt', 'srt', 'vtt', 'json') or chosen['bytes'] > 8 * 1024**2:
            raise ValueError('Choose a verified text output of at most 8 MiB for the reading editor.')
        check_cancelled(cancelled)
        path = Path(verified['results_root']).joinpath(*relative_path(chosen['path']).parts)
        with verified_reader(path) as stream:
            raw = stream.read(8 * 1024**2 + 1)
        if len(raw) != chosen['bytes'] or hashlib.sha256(raw).hexdigest() != chosen['sha256']:
            raise ValueError('The selected transcript changed before opening the editor.')
        from .reader.narration import new_project
        definition = self.definition(identity, verify_inputs=False)
        return new_project(raw.decode('utf-8-sig'), title=definition['title'][:170] + ' — reading copy',
                           original_path=str(path))
