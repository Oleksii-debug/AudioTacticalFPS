"""Supervise the supplied local Whisper worker through its reviewed protocol.

There is no ASR implementation, model downloader, or remote fallback here.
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
                         publish_new, publish_noreplace, verified_reader, RenderCancelled,
                         _sync_directory)
from .audio.model_manifest import (LocalModelManifest, _read_json_snapshot, digest_file,
                                   local_path, offline_environment)
from .audio.models import canonical
from .ingest.writer_guard import exclusive_writer
from .transcription_receipt import PROTOCOL, validate_settings, verify_completion
from .transcription_state import (
    DIRECTORY, SCHEMA, MAX_INPUTS, MAX_ENTRIES, MAX_JOB_BYTES, MAX_JSON_BYTES,
    MAX_LOG_BYTES, EXTENSIONS, JOB_ID, check_cancelled, regular, relative_path,
    read_definition, validate_definition, content_hash, admit_input_path, validate_termination,
)

READING_COPY_MAX_BYTES = 8 * 1024**2


def reading_copy_eligible(row):
    """The editor's bounded admission; export remains independent of this limit."""
    return (row is not None and row.get('format') in ('txt', 'srt', 'vtt', 'json')
            and type(row.get('bytes')) is int and 0 <= row['bytes'] <= READING_COPY_MAX_BYTES)


_STATES = frozenset(('queued', 'verifying', 'running', 'paused', 'cancelled', 'failed', 'complete'))


_ARCHIVE_NAMES = ('job_config.json', 'job_status.json', 'execution.json',
                  'settings_live.json', 'logs/completion-v1.json')
_ARCHIVE_INTENT = '.archive-intent.json'
_ARCHIVE_INTENT_LIMIT = 65536


def _archive_owner(path):
    info = checked_directory(path).lstat()
    return info.st_dev, info.st_ino


def _archive_pair(value):
    if (type(value) is not list or len(value) != 2
            or any(type(item) is not int or item < 0 for item in value)
            or not value[1]):
        raise ValueError('Invalid transcription archival ownership.')
    return tuple(value)


def _archive_marker(job):
    """Read only the bounded local transaction; never adopt an archived runtime."""
    marker = job / _ARCHIVE_INTENT
    if not os.path.lexists(marker):
        return None
    before = file_identity(regular(marker))
    value, checksum = _read_json_snapshot(marker, max_bytes=_ARCHIVE_INTENT_LIMIT)
    if (file_identity(regular(marker)) != before
            or digest_file(marker, max_bytes=_ARCHIVE_INTENT_LIMIT) != checksum):
        raise ValueError('Transcription archival intent changed during admission.')
    if (type(value) is not dict or set(value) !=
            {'schema', 'target', 'target_owner', 'records', 'next_run_id'}
            or type(value['schema']) is not int or value['schema'] != 1
            or type(value['target']) is not str or not JOB_ID.fullmatch(value['target'])
            or (value['next_run_id'] is not None and
                (type(value['next_run_id']) is not str or not JOB_ID.fullmatch(value['next_run_id'])))
            or type(value['records']) is not list or not 1 <= len(value['records']) <= len(_ARCHIVE_NAMES)):
        raise ValueError('Invalid transcription archival intent.')
    _archive_pair(value['target_owner'])
    names = set()
    for row in value['records']:
        if (type(row) is not dict or set(row) != {'name', 'owner', 'parent', 'sha256'}
                or type(row['name']) is not str or row['name'] not in _ARCHIVE_NAMES
                or row['name'] in names):
            raise ValueError('Invalid transcription archival record.')
        names.add(row['name'])
        _archive_pair(row['owner'])
        _archive_pair(row['parent'])
        content_hash(row['sha256'])
    return value, before


def _clear_archive_marker(job, before):
    marker = job / _ARCHIVE_INTENT
    if file_identity(regular(marker)) != before:
        raise ValueError('Transcription archival intent changed before settlement.')
    marker.unlink()
    _sync_directory(job)


def _archive_record(path, row):
    info = regular(path)
    if ((info.st_dev, info.st_ino) != _archive_pair(row['owner'])
            or info.st_size > MAX_JSON_BYTES
            or digest_file(path, max_bytes=MAX_JSON_BYTES) != row['sha256']
            or file_identity(regular(path)) != file_identity(info)):
        raise ValueError('Transcription archival record identity or bytes changed.')
    return info


def _recover_archival(job, *, cancelled=lambda: False):
    """Settle an interrupted archival under the namespace and worker locks.

    Until the next run's verifying state is published, restore the previous
    live records. A durable new state is the explicit handoff to the new run.
    The intent is never included in a portable snapshot or used to launch ASR.
    """
    check_cancelled(cancelled)
    captured = _archive_marker(job)
    if captured is None:
        return False
    intent, marker_identity = captured
    target = checked_directory(job / 'history' / intent['target'])
    target_owner = _archive_pair(intent['target_owner'])
    if _archive_owner(target) != target_owner:
        raise ValueError('Transcription history directory changed during archival recovery.')
    rows = {row['name']: row for row in intent['records']}
    allowed = {Path(name).name for name in rows}
    with os.scandir(target) as children:
        for child in children:
            check_cancelled(cancelled)
            if child.name not in allowed:
                raise ValueError('Unexpected file in transcription archival target.')
    execution = job / 'execution.json'
    committed = False
    # A new verifying state may coexist only with a completely archived old
    # generation. It is not evidence that the worker ran or completed.
    if intent['next_run_id'] is not None and os.path.lexists(execution):
        old = rows.get('execution.json')
        info = regular(execution)
        if old is None or (info.st_dev, info.st_ino) != _archive_pair(old['owner']):
            state, _ = _read_json_snapshot(execution, max_bytes=65536)
            committed = (type(state) is dict
                         and set(state) == {'schema', 'state', 'run_id', 'exit_code', 'updated'}
                         and state['schema'] == SCHEMA and state['state'] == 'verifying'
                         and state['run_id'] == intent['next_run_id']
                         and state['exit_code'] is None and type(state['updated']) is str)
    pending = []
    # Preflight the complete bounded set before changing any path. An
    # unrelated live file, altered archive, or missing record is a conflict,
    # not permission to overwrite or infer a completed execution.
    for name in _ARCHIVE_NAMES:
        check_cancelled(cancelled)
        path = job / name
        archived = target / Path(name).name
        row = rows.get(name)
        live_present, archived_present = os.path.lexists(path), os.path.lexists(archived)
        if row is None:
            if archived_present or (live_present and not (committed and name == 'execution.json')):
                raise ValueError('Unexpected transcription record during archival recovery.')
            continue
        if _archive_owner(path.parent) != _archive_pair(row['parent']):
            raise ValueError('Transcription live directory changed during archival recovery.')
        if committed:
            if not archived_present or (live_present and name != 'execution.json'):
                raise ValueError('Incomplete prior generation at transcription handoff.')
            _archive_record(archived, row)
        else:
            if live_present == archived_present:
                raise ValueError('Conflicting or missing transcription archival record.')
            info = _archive_record(path if live_present else archived, row)
            if archived_present:
                pending.append((archived, path, row, info))
    if not committed:
        for archived, path, row, info in reversed(pending):
            check_cancelled(cancelled)
            if _archive_owner(target) != target_owner:
                raise ValueError('Transcription history changed before archival recovery.')
            publish_noreplace(archived, path,
                              expected_stage_identity=(*file_identity(info), info.st_mode, info.st_nlink),
                              expected_parent_identity=_archive_pair(row['parent']))
        for name, row in rows.items():
            _archive_record(job / name, row)
    _clear_archive_marker(job, marker_identity)
    if not committed:
        # The marker is cleared only after all old bytes are back. A crash
        # before this optional empty-directory cleanup leaves harmless history.
        target.rmdir()
    return committed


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
    manifest.verify(cancelled=cancelled, require_complete=True, require_unlinked=True)
    interpreter, worker = manifest.asset(declared['interpreter']), manifest.asset(declared['worker'])
    models = manifest.directory(declared['models_dir'])
    prefix = declared['models_dir'] + '/' + settings['model'] + '/'
    inventory = {name[len(prefix):]: checksum for name, checksum in manifest.files if name.startswith(prefix)}
    if not {'model.bin', 'config.json', 'tokenizer.json'} <= set(inventory):
        raise ValueError('The selected local Whisper model is incomplete.')
    model_sha256 = hashlib.sha256(canonical(inventory).encode('utf-8')).hexdigest()
    return ReviewedRuntime(manifest, interpreter, worker, models, model_sha256, settings)


def selected_inputs(sources, *, cancelled=lambda: False):
    """Capture explicit local selections without links, aliases or unbounded scans."""
    check_cancelled(cancelled)
    if isinstance(sources, (str, bytes, os.PathLike)):
        raise ValueError('Choose a sequence of local files or folders.')
    bounded = []
    for source in sources:
        check_cancelled(cancelled)
        if len(bounded) >= MAX_INPUTS:
            raise ValueError('Choose one to 1,000 local files or folders.')
        bounded.append(source)
    if not bounded:
        raise ValueError('Choose one to 1,000 local files or folders.')
    sources = bounded
    selected, aliases, total, entries = [], set(), 0, 0
    roots, owned_aliases, directories = {}, set(), {}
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
                    check_cancelled(cancelled)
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
            owned_root = roots.setdefault(str(root), 'inputs/root-' + str(len(roots)))
            admit_input_path(relative_path(owned_root + '/' + relative), owned_aliases, directories)
            selected.append((path, root, relative, info.st_size, file_identity(info)))
    check_cancelled(cancelled)
    if not selected:
        raise ValueError('No supported audio or video files were found in the selected folders.')
    return tuple(selected)


def _observed_progress(status, run_id, input_count, last_status):
    """Project only typed, monotonic observations; never certify worker success."""
    if (type(status) is not dict or status.get('run_id') != run_id
            or status.get('protocol') != PROTOCOL):
        return None
    done, total, state = status.get('done'), status.get('total'), status.get('state')
    if (type(done) is not int or type(total) is not int
            or not 0 <= done <= total == input_count or type(state) is not str):
        return None
    if state in ('completed', 'завершено'):
        if done != total:
            return None
        state = 'verifying'
    elif state not in ('running', 'processing', 'paused'):
        return None
    pair = done, total, state
    if last_status is not None and (pair == last_status or done < last_status[0]):
        return None
    return pair


class TranscriptionService:
    def __init__(self, library_root, *, broker=None):
        self.library_root = checked_directory(library_root)
        self.root = self.library_root / DIRECTORY
        self._broker = broker

    @contextmanager
    def _admission(self, identity, *, cancelled, controls_ready=None):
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
        # Publish a new latched pause only after stale controls are removed,
        # while the worker and project locks are still held.
        if controls_ready is not None:
            controls_ready()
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
            definition = self.definition(identity, verify_inputs=False, cancelled=admission_cancelled)
            check_cancelled(admission_cancelled)
            request = transcription_request(definition, job, broker.limits)
            check_cancelled(admission_cancelled)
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
        check_cancelled(cancelled)
        job = self._job(identity)
        check_cancelled(cancelled)
        if verify_inputs:
            return read_definition(job, cancelled=cancelled)
        # The metadata-only route omits media hashing, not definition integrity.
        path = job / 'job.json'
        before = file_identity(regular(path))
        check_cancelled(cancelled)
        value, checksum = _read_json_snapshot(path, max_bytes=MAX_JSON_BYTES)
        check_cancelled(cancelled)
        current = file_identity(regular(path))
        check_cancelled(cancelled)
        if current != before:
            raise ValueError('The transcription definition changed during verification.')
        result = validate_definition(value, identity=identity, cancelled=cancelled)
        check_cancelled(cancelled)
        actual = digest_file(path, cancelled=cancelled, max_bytes=MAX_JSON_BYTES)
        check_cancelled(cancelled)
        if actual != checksum:
            raise ValueError('The transcription definition changed during verification.')
        current = file_identity(regular(path))
        check_cancelled(cancelled)
        if current != before:
            raise ValueError('The transcription definition changed during verification.')
        check_cancelled(cancelled)
        return result

    def media_batches(self, *, cancelled=lambda: False):
        from .transcription_media import list_media_batches
        return list_media_batches(self.library_root, cancelled=cancelled)

    def review_media_batch(self, job_id, *, cancelled=lambda: False):
        from .transcription_media import review_media_batch
        return review_media_batch(self.library_root, job_id, cancelled=cancelled)

    def prepare_media_batch(self, batch, runtime_manifest, settings, *, title='Local transcription',
                            expected_manifest_sha256=None, cancelled=lambda: False):
        from .transcription_media import MediaBatch
        if type(batch) is not MediaBatch:
            raise ValueError('Review an exact converted-audio batch first.')
        current = self.review_media_batch(batch.job, cancelled=cancelled)
        if current != batch:
            raise ValueError('The reviewed media conversion batch changed; select it again.')
        return self._prepare(tuple(track.path for track in current.tracks), runtime_manifest, settings,
            title=title, expected_manifest_sha256=expected_manifest_sha256, cancelled=cancelled,
            media_receipts={track.path: track.receipt() for track in current.tracks})

    def prepare(self, sources, runtime_manifest, settings, *, title='Local transcription',
                expected_manifest_sha256=None, cancelled=lambda: False, job_id=None,
                retained_job_id=None):
        return self._prepare(sources, runtime_manifest, settings, title=title,
            expected_manifest_sha256=expected_manifest_sha256, cancelled=cancelled,
            job_id=job_id, retained_job_id=retained_job_id)

    def _prepare(self, sources, runtime_manifest, settings, *, title, expected_manifest_sha256,
                 cancelled, job_id=None, retained_job_id=None, media_receipts=None):
        # A workflow may preallocate an ID before preparation. It grants no
        # permission to adopt or overwrite an existing job.
        if job_id is not None and (type(job_id) is not str or not JOB_ID.fullmatch(job_id)):
            raise ValueError('A supplied transcription job identity must be 32 lowercase hex characters.')
        runtime = review_runtime(runtime_manifest, settings, expected_sha256=expected_manifest_sha256,
                                 cancelled=cancelled)
        previous = None
        if retained_job_id is None:
            selected = selected_inputs(sources, cancelled=cancelled)
        else:
            if sources is not None:
                raise ValueError('Choose new sources or one retained transcription job, not both.')
            previous = self.definition(retained_job_id, cancelled=cancelled)
            job = self._job(retained_job_id)
            selected = []
            for row in previous['inputs']:
                check_cancelled(cancelled)
                path = job.joinpath(*relative_path(row['path']).parts)
                info = regular(path)
                if info.st_size != row['bytes']:
                    raise ValueError('A retained transcription input changed before copying.')
                selected.append((path, job / row['root'], row['relative'],
                                 row['bytes'], file_identity(info)))
        if media_receipts is not None and (previous is not None or
                set(media_receipts) != {row[0] for row in selected}):
            raise ValueError('The retained selection differs from the reviewed media batch.')
        identity = uuid4().hex if job_id is None else job_id
        # Match complete-backup lock order. No partially published job is visible.
        with exclusive_writer(self.library_root), project_lock(self.root):
            from .backup_files import optional_present
            if optional_present(self.root / identity):
                raise FileExistsError('The selected transcription job identity already exists.')
            for count, _ in enumerate(self.root.iterdir(), 1):
                check_cancelled(cancelled)
                if count > MAX_INPUTS:
                    raise ValueError('The retained transcription job-count budget is full.')
            if shutil.disk_usage(self.root).free < sum(row[3] for row in selected) + sum(sorted((row[3] for row in selected), reverse=True)[:runtime.settings['parallel_files']]) + 32 * 1024**2:
                raise OSError('Not enough space to retain the selected transcription inputs.')
            check_cancelled(cancelled)
            stage = Path(tempfile.mkdtemp(prefix='.prepare-', dir=self.root))
            try:
                inputs, origins, roots = [], [], {}
                for index, (path, source_root, relative, size, snapshot) in enumerate(selected):
                    check_cancelled(cancelled)
                    if previous is None:
                        root = roots.setdefault(str(source_root), 'inputs/root-' + str(len(roots)))
                        owned = root + '/' + relative
                    else:
                        root = previous['inputs'][index]['root']
                        owned = previous['inputs'][index]['path']
                    target = stage.joinpath(*relative_path(owned).parts)
                    checked_directory(target.parent, create=True)
                    publish_new(path, target, cancelled=cancelled, expected_identity=snapshot)
                    checksum = digest_file(target, cancelled=cancelled, max_bytes=size)
                    inputs.append(dict(path=owned, root=root, relative=relative, bytes=size, sha256=checksum))
                    if previous is None:
                        origin = dict(path=str(path), root=str(source_root), relative=relative,
                                      bytes=size, sha256=checksum)
                        if media_receipts is not None:
                            from .transcription_media import validate_media_provenance, verify_retained_pcm
                            receipt = media_receipts[path]
                            validate_media_provenance(receipt, inputs[-1])
                            verify_retained_pcm(target, receipt)
                            origin['media_conversion'] = receipt
                        origins.append(origin)
                    else:
                        if inputs[-1] != previous['inputs'][index]:
                            raise ValueError('A retained transcription input changed during copying.')
                        # Keep original provenance inert; never reopen historical paths.
                        origins.append(dict(previous['source_provenance'][index]))
                value = dict(schema=SCHEMA, id=identity, title=title, created=_now(),
                             settings=runtime.settings, runtime_manifest_sha256=runtime.manifest.manifest_sha256,
                             model_sha256=runtime.model_sha256, inputs=inputs, source_provenance=origins)
                validate_definition(value, cancelled=cancelled)
                check_cancelled(cancelled)
                atomic_json(stage / 'job.json', value, limit=MAX_JSON_BYTES)
                check_cancelled(cancelled)
                # Reuse the publisher's final pre-rename cancellation checks.
                publish_noreplace(stage, self.root / identity, cancelled=cancelled)
            except RenderCancelled as error:
                raise InterruptedError('Transcription preparation stopped before publication.') from error
            finally:
                if stage.exists():
                    shutil.rmtree(stage)
        return identity

    def jobs(self, *, cancelled=lambda: False):
        check_cancelled(cancelled)
        exists = self.root.exists()
        check_cancelled(cancelled)
        if not exists:
            return ()
        result = []
        directory = checked_directory(self.root)
        check_cancelled(cancelled)
        for count, path in enumerate(directory.iterdir(), 1):
            check_cancelled(cancelled)
            if count > MAX_INPUTS + 2:
                raise ValueError('The transcription job count exceeds its budget.')
            if JOB_ID.fullmatch(path.name):
                value = self.definition(path.name, verify_inputs=False, cancelled=cancelled)
                check_cancelled(cancelled)
                result.append(dict(id=value['id'], title=value['title'], inputs=len(value['inputs'])))
        check_cancelled(cancelled)
        return tuple(sorted(result, key=lambda value: value['id']))

    def control(self, identity, action):
        job = self._job(identity)
        if action not in ('pause', 'resume', 'stop'):
            raise ValueError('Unknown transcription control.')
        flag = job / ('stop.flag' if action == 'stop' else 'pause.flag')
        if os.path.lexists(flag) and regular(flag).st_size != 0:
            raise ValueError('A transcription control must be an empty owned file.')
        if action == 'resume':
            flag.unlink(missing_ok=True)
        elif not flag.exists():
            with flag.open('xb') as stream:
                stream.flush()
                os.fsync(stream.fileno())

    def _state(self, job, state, run_id, *, exit_code=None, termination=None):
        if state not in _STATES:
            raise ValueError('Invalid transcription operation state.')
        value = dict(schema=SCHEMA, state=state, run_id=run_id,
                     exit_code=0 if state == 'complete' else exit_code, updated=_now())
        if termination is not None:
            value['termination'] = validate_termination(termination, state=state, exit_code=exit_code)
        elif exit_code is not None:
            raise ValueError('An observed transcription exit needs its termination diagnostics.')
        atomic_json(job / 'execution.json', value)

    def _record_failed_run(self, job, run_id, error, *, phase='prelaunch', reason=None,
                           exit_code=None, exit_observation='unavailable'):
        # Failure to persist a terminal record (for example a full disk) must
        # not replace the original failure or falsely certify completion.
        try:
            if reason is None:
                reason = ('cancel_requested' if isinstance(error, (InterruptedError, KeyboardInterrupt))
                          else {'prelaunch': 'prelaunch_error', 'launch': 'launch_error',
                                'running': 'supervisor_error', 'finalizing': 'finalization_error'}[phase])
            state = 'cancelled' if reason in ('cancel_requested', 'worker_stopped') else 'failed'
            self._state(job, state, run_id, exit_code=exit_code,
                        termination=dict(phase=phase, reason=reason, exit_observation=exit_observation))
        except BaseException as state_error:
            error.add_note('Could not persist the terminal transcription state: ' + type(state_error).__name__)

    def _archive_execution(self, job, *, next_run_id=None):
        """Retain old bindings with a durable, bounded recovery intent."""
        paths = [(name, job / name) for name in _ARCHIVE_NAMES if os.path.lexists(job / name)]
        if not paths:
            return
        def owner(path):
            info = checked_directory(path).lstat()
            return info.st_dev, info.st_ino
        admitted = []
        for name, path in paths:
            info = regular(path)
            if info.st_size > MAX_JSON_BYTES:
                raise ValueError('A previous execution record exceeds its archival budget.')
            checksum = digest_file(path, max_bytes=MAX_JSON_BYTES)
            if file_identity(regular(path)) != file_identity(info):
                raise ValueError('A previous execution record changed before archival.')
            admitted.append((name, path, info, checksum, owner(path.parent)))
        target = checked_directory(job / 'history' / uuid4().hex, create=True)
        target_owner = owner(target)
        intent = dict(schema=1, target=target.name, target_owner=list(target_owner),
                      next_run_id=next_run_id,
                      records=[dict(name=name, owner=[info.st_dev, info.st_ino],
                                    parent=list(parent_owner), sha256=checksum)
                               for name, _, info, checksum, parent_owner in admitted])
        try:
            atomic_json(job / _ARCHIVE_INTENT, intent, create_only=True, limit=_ARCHIVE_INTENT_LIMIT)
        except BaseException as error:
            # Publication may raise after rename; retain a visible intent for
            # recovery, even though no old record has yet moved.
            if not os.path.lexists(job / _ARCHIVE_INTENT):
                try:
                    target.rmdir()
                except BaseException as cleanup_error:
                    error.add_note('Transcription archival preparation cleanup failed: ' + type(cleanup_error).__name__)
            raise
        attempted = []
        try:
            for name, path, info, checksum, parent_owner in admitted:
                archived = target / Path(name).name
                attempted.append((path, archived, info, checksum, parent_owner))
                publish_noreplace(path, archived,
                                  expected_stage_identity=(*file_identity(info), info.st_mode, info.st_nlink),
                                  expected_parent_identity=target_owner)
        except BaseException as error:
            for path, archived, info, checksum, parent_owner in reversed(attempted):
                try:
                    if owner(target) != target_owner:
                        raise ValueError('Transcription history directory changed during archival.')
                    if not os.path.lexists(archived):
                        continue
                    if os.path.lexists(path):
                        raise FileExistsError('A live transcription record already exists; archival copy retained.')
                    current = regular(archived)
                    if (current.st_dev, current.st_ino) != (info.st_dev, info.st_ino):
                        raise ValueError('Transcription archival ownership changed.')
                    if digest_file(archived, max_bytes=MAX_JSON_BYTES) != checksum:
                        raise ValueError('Transcription archival bytes changed.')
                    publish_noreplace(archived, path,
                                      expected_stage_identity=(*file_identity(current), current.st_mode, current.st_nlink),
                                      expected_parent_identity=parent_owner)
                except BaseException as rollback_error:
                    error.add_note('Transcription archival rollback also failed: ' + type(rollback_error).__name__)
            try:
                _recover_archival(job)
            except BaseException as cleanup_error:
                error.add_note('Transcription history retained after archival failure: ' + type(cleanup_error).__name__)
            raise
        if next_run_id is None:
            # Direct internal archival has no subsequent state transition.
            _, marker_identity = _archive_marker(job)
            _clear_archive_marker(job, marker_identity)

    def run(self, identity, runtime_manifest, *, cancelled=lambda: False, progress=None, timeout=24 * 3600,
            expected_definition_sha256=None, controls_ready=None):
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
            _recover_archival(job, cancelled=cancelled)
            with self._admission(identity, cancelled=cancelled, controls_ready=controls_ready) as lease:
                def check_resource_stop():
                    # Poll the lease's owned safety state without re-entering the
                    # admission callback: a user stop.flag remains the worker's
                    # cooperative stop protocol while the child is running.
                    if lease.observed_cancelled():
                        raise InterruptedError('The transcription resource safety stop was requested.')

                def run_cancelled():
                    check_resource_stop()
                    requested = cancelled()
                    check_resource_stop()
                    if type(requested) is not bool:
                        raise ValueError('The transcription cancellation state must be boolean.')
                    if requested:
                        return True
                    marker = job / 'stop.flag'
                    if os.path.lexists(marker):
                        if regular(marker).st_size != 0:
                            raise ValueError('The transcription stop control is invalid.')
                        return True
                    return False

                check_cancelled(run_cancelled)
                definition = read_definition(job, cancelled=run_cancelled)
                if (expected_definition_sha256 is not None and
                        hashlib.sha256(canonical(definition).encode('utf-8')).hexdigest() != expected_definition_sha256):
                    raise ValueError('The prepared transcription definition differs from its reviewed workflow.')
                runtime = review_runtime(runtime_manifest, definition['settings'],
                                         expected_sha256=definition['runtime_manifest_sha256'], cancelled=run_cancelled)
                if runtime.model_sha256 != definition['model_sha256']:
                    raise ValueError('The selected transcription model no longer matches the job.')
                check_cancelled(run_cancelled)
                if shutil.disk_usage(job).free < sum(sorted((row['bytes'] for row in definition['inputs']), reverse=True)[:definition['settings']['parallel_files']]) + 32 * 1024**2:
                    raise OSError('Not enough space for the worker to capture the selected concurrent inputs and their results.')
                check_cancelled(run_cancelled)
                run_id = uuid4().hex
                self._archive_execution(job, next_run_id=run_id)
                phase, reason = 'prelaunch', None
                exit_code, exit_observation = None, 'unavailable'
                try:
                    self._state(job, 'verifying', run_id)
                except BaseException as error:
                    if os.path.lexists(job / _ARCHIVE_INTENT):
                        try:
                            committed = _recover_archival(job)
                        except BaseException as recovery_error:
                            error.add_note('Transcription archival settlement failed: ' + type(recovery_error).__name__)
                            raise error
                        if not committed:
                            raise
                    self._record_failed_run(job, run_id, error)
                    raise
                # Do not publish a new config or launch while the old
                # generation's transaction remains unsettled.
                _recover_archival(job)
                try:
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
                    check_cancelled(run_cancelled)
                    environment = offline_environment()
                    for name in ('PYTHONPATH', 'PYTHONHOME', 'PYTHONSTARTUP', 'PYTHONINSPECT'):
                        environment.pop(name, None)
                    from .audio.capture_process import start_owned_process, stop_owned_process
                    process, started, last_status = None, time.monotonic(), None
                    check_cancelled(run_cancelled)
                    self._state(job, 'running', run_id)
                except BaseException as error:
                    self._record_failed_run(job, run_id, error)
                    raise
                with ExitStack() as execution:
                    try:
                        output = execution.enter_context(tempfile.TemporaryFile())
                        check_cancelled(run_cancelled)
                        # Preparation and the supplied worker share its exact native lock.
                        # Release only at the launch boundary; the child owns execution.
                        preparation.close()
                        check_cancelled(run_cancelled)
                        phase = 'launch'
                        # CreateProcessW reserves a trailing separator and a null
                        # in its MAX_PATH-sized current directory. The supplied
                        # worker reads and writes through the absolute --job-dir.
                        working_directory = job
                        if os.name == 'nt' and len(str(job).encode('utf-16-le')) // 2 >= 259:
                            working_directory = Path(job.anchor)
                        process = start_owned_process([str(runtime.interpreter), '-B', '-I', '-X', 'utf8', str(runtime.worker),
                                                       '--job-dir', str(job)], stdout=output, stderr=output,
                                                      cwd=working_directory, env=environment)
                        execution.callback(stop_owned_process, process)
                        phase = 'running'
                        while True:
                            check_resource_stop()
                            check_cancelled(cancelled)
                            check_resource_stop()
                            if time.monotonic() - started >= timeout:
                                reason = 'deadline_exceeded'
                                raise TimeoutError('The local transcription exceeded its selected time budget.')
                            if os.fstat(output.fileno()).st_size > MAX_LOG_BYTES:
                                reason = 'diagnostic_limit'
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
                                pair = _observed_progress(status, run_id, len(inputs), last_status)
                                if pair is not None:
                                    if progress is not None:
                                        try:
                                            progress(*pair)
                                        except Exception:
                                            # Observers cannot revoke accepted output.
                                            # Cancellation has its separate checked signal.
                                            pass
                                    last_status = pair
                            # Progress observers may take time; do not accept a
                            # terminal child after the lease has latched a fault.
                            check_resource_stop()
                            exit_code = process.poll()
                            if exit_code is not None:
                                exit_observation = 'before_cleanup'
                                break
                            time.sleep(.05)
                        if exit_code != 0:
                            reason = 'worker_exit'
                        # Finish the entire owned family before accepting a receipt.
                        stop_owned_process(process)
                        if exit_code == 130 and (job / 'stop.flag').exists():
                            if regular(job / 'stop.flag').st_size == 0:
                                reason = 'worker_stopped'
                                raise InterruptedError('The supplied transcription worker acknowledged the requested stop.')
                        if exit_code != 0:
                            raise RuntimeError('The supplied transcription worker failed with exit code ' + str(exit_code) + '.')
                        phase = 'finalizing'
                        # The child has exited, but the operation has not committed.
                        # Do not certify a changed runtime or model from an unchanged
                        # manifest alone. Reuse its exact complete inventory checker.
                        check_cancelled(run_cancelled)
                        runtime.manifest.verify(cancelled=run_cancelled,
                                                require_complete=True, require_unlinked=True)
                        check_cancelled(run_cancelled)
                        status, _ = _read_json_snapshot(job / 'job_status.json', max_bytes=1024 * 1024)
                        verified = verify_completion(job, config, status, expected_config_sha256=config_sha,
                                                     expected_runtime_sha256=runtime.manifest.manifest_sha256,
                                                     expected_model_sha256=runtime.model_sha256,
                                                     cancelled=run_cancelled)
                        if read_definition(job, cancelled=run_cancelled) != definition:
                            raise ValueError('The transcription job changed during execution.')
                        check_cancelled(run_cancelled)
                        self._state(job, 'complete', run_id)
                        return verified
                    except BaseException as error:
                        # Observe before requesting shutdown whenever possible.
                        # A timeout/cancellation can race a natural child exit;
                        # retain both facts without attributing a native cause.
                        if process is not None and exit_code is None:
                            try:
                                exit_code = process.poll()
                                if exit_code is not None:
                                    exit_observation = 'before_cleanup'
                            except BaseException as observation_error:
                                error.add_note('Could not observe the transcription exit before cleanup: '
                                               + type(observation_error).__name__)
                        try:
                            if process is not None and exit_code is None:
                                self.control(identity, 'stop')
                        except BaseException as control_error:
                            error.add_note('Could not persist the transcription stop request: '
                                           + type(control_error).__name__)
                        try:
                            # The owned-family cleanup remains synchronous. Close
                            # it before persisting the observed terminal result.
                            execution.close()
                        except BaseException as cleanup_error:
                            error.add_note('Transcription cleanup also raised: ' + type(cleanup_error).__name__)
                        if process is not None and exit_code is None:
                            try:
                                exit_code = process.poll()
                                if exit_code is not None:
                                    exit_observation = 'after_cleanup'
                            except BaseException as observation_error:
                                error.add_note('Could not observe the transcription exit after cleanup: '
                                               + type(observation_error).__name__)
                        self._record_failed_run(job, run_id, error, phase=phase, reason=reason,
                                                exit_code=exit_code, exit_observation=exit_observation)
                        raise

    def completed(self, identity, *, cancelled=lambda: False):
        """Read a saved accepted execution without activating its external runtime.

        The historical verifier opens only the current job's retained bytes.
        It does not grant launch permission or establish new ASR inference.
        """
        job = self._job(identity)
        from .transcription_backup import verify_saved_completion
        if os.path.lexists(job / _ARCHIVE_INTENT):
            with project_lock(self.root), project_lock(job), project_lock(job / 'logs', lock_name='.worker-v5.lock'):
                _recover_archival(job, cancelled=cancelled)
                definition = read_definition(job, cancelled=cancelled)
                return verify_saved_completion(job, definition, cancelled=cancelled)
        definition = read_definition(job, cancelled=cancelled)
        return verify_saved_completion(job, definition, cancelled=cancelled)

    def reading_copy(self, identity, output_relative, *, expected_completion_sha256=None, cancelled=lambda: False):
        """Use the existing reading-copy editor; preserve the accepted transcript."""
        check_cancelled(cancelled)
        if expected_completion_sha256 is not None:
            content_hash(expected_completion_sha256)
        job = self._job(identity)
        # Bind the reviewed generation through the copy, just as export and
        # subtitle review do. A concurrent rerun can otherwise replace the
        # completion between verification and reading byte-identical output.
        with project_lock(self.root), project_lock(job), project_lock(job / 'logs', lock_name='.worker-v5.lock'):
            _recover_archival(job, cancelled=cancelled)
            verified = self.completed(identity, cancelled=cancelled)
            if (expected_completion_sha256 is not None and
                    verified['completion_sha256'] != expected_completion_sha256):
                raise ValueError('The reviewed transcription changed. Verify the current outputs first.')
            check_cancelled(cancelled)
            chosen = next((row for row in verified['outputs'] if row['path'] == output_relative), None)
            if not reading_copy_eligible(chosen):
                raise ValueError('Choose a verified text output of at most 8 MiB for the reading editor.')
            check_cancelled(cancelled)
            path = Path(verified['results_root']).joinpath(*relative_path(chosen['path']).parts)
            with verified_reader(path) as stream:
                check_cancelled(cancelled)
                raw = stream.read(READING_COPY_MAX_BYTES + 1)
            check_cancelled(cancelled)
            if len(raw) != chosen['bytes'] or hashlib.sha256(raw).hexdigest() != chosen['sha256']:
                raise ValueError('The selected transcript changed before opening the editor.')
            check_cancelled(cancelled)
            text = raw.decode('utf-8-sig')
            check_cancelled(cancelled)
            from .reader.narration import new_project
            definition = self.definition(identity, verify_inputs=False, cancelled=cancelled)
            check_cancelled(cancelled)
            project = new_project(text, title=definition['title'][:170] + ' — reading copy',
                                  original_path=str(path))
            check_cancelled(cancelled)
            return project
