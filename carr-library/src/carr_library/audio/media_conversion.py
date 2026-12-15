"""Prepared local-media batches, independent originals and verified results.

The queue is data in the current library. Opening/restoring it never launches
FFmpeg; only an explicit run uses the current admitted processor and resources.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import os
from pathlib import Path
import shutil
import tempfile
from threading import Event
from types import MethodType
from uuid import uuid4

from ..backup_files import local_path, optional_present, regular
from ..ingest.writer_guard import exclusive_writer
from ..native_file_metadata import stream_change_time
from ..operations.broker import ResourceBroker
from ..operations.models import ResourceCancelled, ResourceRequest, ResourceStateError
from .capture_types import AudioBudget, AudioCancelled
from .jobs import (RenderCancelled, atomic_json, checked_directory, decode_json_bytes, file_identity, project_lock,
                   publish_new, publish_noreplace, read_json, verified_reader, _json_bytes, _sync_directory)
from . import media_worker
from .media_types import (ConversionAllowance, ConversionPreset, DIRECTORY, MAX_ITEMS, MAX_JOBS,
    MAX_METADATA_BYTES, MAX_RECEIPT_BYTES, MediaChoice, digest, identity, metadata_reserve, output_name, output_names, text, validate_control,
    validate_definition, validate_job, validate_presets, validate_receipt)


def _now():
    return datetime.now(timezone.utc).isoformat()


def _notify(callback, done, total, state):
    if callback is not None:
        try:
            callback(done, total, state)
        except Exception:
            # Progress is observation; it cannot replace the actual outcome.
            pass


def _cancellation_queries(cancelled, content_cancelled):
    """Keep arbitrary observers outside the final content-validation fence.

    ``content_cancelled`` is an explicit pure cancellation query: it may read
    stop/session state, but must not mutate media or library files. It remains
    responsive throughout final streaming reads. A direct, unmodified
    threading.Event.is_set is also safe without a separate query. Other legacy
    callbacks run before that fence; their side effects require the final
    content pass, so they cannot themselves be polled during it.
    """
    if content_cancelled is None:
        if (type(cancelled) is MethodType and type(cancelled.__self__) is Event
                and cancelled.__func__ is Event.is_set):
            content_cancelled = cancelled
        else:
            content_cancelled = lambda: False
    if not callable(content_cancelled):
        raise TypeError('Content cancellation must be a pure callable query.')
    return lambda: content_cancelled() or cancelled(), content_cancelled


def read_definition(job):
    job = local_path(job, exists=True)
    regular(job, directory=True)
    return validate_definition(read_json(job / 'definition.json', limit=MAX_METADATA_BYTES), job_id=job.name)


def _hash(path, expected, cancelled, *, observed=None):
    info = regular(path)
    if info.st_size != expected['bytes']:
        raise ValueError('A retained media file has changed size.')
    identity = file_identity(info)
    with verified_reader(path, expected_identity=identity) as stream:
        if media_worker.stream_hash(stream, cancelled) != expected['sha256']:
            raise ValueError('Retained media bytes differ from their verified checksum.')
        if observed is not None:
            observed.append((path, identity, stream_change_time(stream), expected['sha256']))
    return info


def _content_hash(stream, size, content_cancelled):
    """Read only the admitted length and one EOF byte, with pure Stop polls."""
    checksum, remaining = sha256(), size
    while remaining:
        media_worker.check(content_cancelled)
        block = stream.read(min(1024**2, remaining))
        media_worker.check(content_cancelled)
        if not block:
            raise ValueError('A verified media file changed before acceptance.')
        checksum.update(block)
        remaining -= len(block)
    media_worker.check(content_cancelled)
    trailing = stream.read(1)
    media_worker.check(content_cancelled)
    if trailing:
        raise ValueError('A verified media file changed before acceptance.')
    return checksum.hexdigest()


def _recheck_results(files, directories, *, content_cancelled):
    """Recheck the prefix after its last mutation-capable observer callback.

    Windows may preserve ordinary and native change times after a same-size
    write. Bind the final acceptance to content as well as file identity.
    Reopen one reader at a time, retaining only a digest per observed file and
    using fixed-size reads bounded by each admitted length. This final pass has
    no observer callbacks that could invalidate an earlier checked file. The
    separate pure cancellation query remains active between streamed blocks.
    """
    media_worker.check(content_cancelled)
    for path, (owner, names) in directories.items():
        media_worker.check(content_cancelled)
        if owner is None:
            if optional_present(path):
                raise ValueError('The verified media result inventory changed.')
            continue
        info = regular(local_path(path, exists=True), directory=True)
        if (info.st_dev, info.st_ino) != owner:
            raise ValueError('A verified media result directory changed.')
        with os.scandir(path) as entries:
            current = set()
            for count, entry in enumerate(entries, 1):
                if count > len(names) or entry.name not in names:
                    raise ValueError('The verified media result inventory changed.')
                current.add(entry.name)
        if current != names:
            raise ValueError('The verified media result inventory changed.')
    for path, identity, native_change, checksum in files:
        media_worker.check(content_cancelled)
        if file_identity(regular(path)) != identity:
            raise ValueError('A verified media file changed before acceptance.')
        with verified_reader(path, expected_identity=identity) as stream:
            if stream_change_time(stream) != native_change:
                raise ValueError('A verified media file changed before acceptance.')
            if _content_hash(stream, identity[2], content_cancelled) != checksum:
                raise ValueError('A verified media file digest changed before acceptance.')
        media_worker.check(content_cancelled)
    media_worker.check(content_cancelled)


def verified_results(job, definition, *, cancelled=lambda: False, content_cancelled=None,
                     verify_inputs=True, _observed=None):
    """Verify a retained prefix; use a pure content query for late Stop.

    See _cancellation_queries for the distinction from arbitrary observers.
    """
    cancelled, content_cancelled = _cancellation_queries(cancelled, content_cancelled)
    media_worker.check(cancelled)
    job = local_path(job, exists=True)
    results = job / 'results'
    expected = {f"{row['index']:06d}" for row in definition['inputs']}
    names = set()
    files, directories = [], {results: (None, names)}
    if optional_present(results):
        info = regular(results, directory=True)
        directories[results] = ((info.st_dev, info.st_ino), names)
        with os.scandir(results) as entries:
            for count, entry in enumerate(entries, 1):
                media_worker.check(cancelled)
                if count > len(expected) or entry.name not in expected:
                    raise ValueError('A media result directory contains an unregistered item.')
                regular(Path(entry.path), directory=True)
                names.add(entry.name)
    answer, missing, used = [], False, metadata_reserve(definition)
    for row in definition['inputs']:
        media_worker.check(cancelled)
        if verify_inputs:
            _hash(job / row['retained'], row, cancelled, observed=files)
        used += row['bytes']
        # Pending inputs already occupy durable storage, even without results.
        if used >= definition['allowance']['disk_bytes']:
            raise ValueError('Saved media exceeds its reviewed job disk allowance.')
        directory = results / f"{row['index']:06d}"
        if directory.name not in names:
            missing = True
            continue
        if missing:
            raise ValueError('A media batch has an unacknowledged gap in its ordered results.')
        info = regular(directory, directory=True)
        allowed_files = {'receipt.json', *output_names(row)}
        with os.scandir(directory) as entries:
            found = set()
            for count, entry in enumerate(entries, 1):
                if count > 2 or entry.name not in allowed_files:
                    raise ValueError('A completed media item contains an unregistered file.')
                regular(Path(entry.path))
                found.add(entry.name)
        if len(found) != 2 or 'receipt.json' not in found:
            raise ValueError('A completed media item is missing its audio or receipt.')
        directories[directory] = ((info.st_dev, info.st_ino), found)
        receipt_path = directory / 'receipt.json'
        receipt_identity = file_identity(regular(receipt_path))
        with verified_reader(receipt_path, expected_identity=receipt_identity) as stream:
            media_worker.check(content_cancelled)
            raw_receipt = stream.read(MAX_RECEIPT_BYTES + 1)
            media_worker.check(content_cancelled)
            if len(raw_receipt) > MAX_RECEIPT_BYTES:
                raise ValueError('Audio project manifest is too large.')
            receipt = validate_receipt(decode_json_bytes(raw_receipt), definition, row)
            files.append((receipt_path, receipt_identity, stream_change_time(stream),
                          sha256(raw_receipt).hexdigest()))
        media_worker.check(content_cancelled)
        if found != {'receipt.json', receipt['output']['path']}:
            raise ValueError('A completed media item differs from its verified receipt.')
        _hash(directory / receipt['output']['path'], receipt['output'], cancelled, observed=files)
        used += receipt['output']['bytes']
        if used >= definition['allowance']['disk_bytes']:
            raise ValueError('Saved media exceeds its reviewed job disk allowance.')
        answer.append(receipt)
    media_worker.check(cancelled)
    if _observed is not None:
        # The private service handoff exposes no result before its post-lock
        # recheck. Defer the full sweep until after its final caller callback.
        _observed.append((files, directories))
    else:
        # A later non-stopping observer can change an earlier accepted file.
        # No mutation-capable observers may follow this final content sweep.
        _recheck_results(files, directories, content_cancelled=content_cancelled)
    return tuple(answer)


class MediaConversionService:
    def __init__(self, library_root, *, ffmpeg=None, broker=None):
        self.library_root = local_path(library_root, exists=True)
        info = regular(self.library_root, directory=True)
        self._library_identity = (info.st_dev, info.st_ino)
        self.root = self.library_root / DIRECTORY
        self.ffmpeg = ffmpeg
        self._broker = broker

    def _current(self):
        info = regular(local_path(self.library_root, exists=True), directory=True)
        if (info.st_dev, info.st_ino) != self._library_identity:
            raise ValueError('The selected media library has changed; reopen the tool.')

    def _ensure(self):
        self._current()
        if not optional_present(self.root):
            self.root.mkdir(mode=0o700)
            _sync_directory(self.library_root)
        regular(local_path(self.root, root=self.library_root, exists=True), directory=True)

    def _job(self, job_id):
        self._current()
        return local_path(self.root / identity(job_id), root=self.library_root, exists=True)

    @contextmanager
    def _admission(self, operation_id, *, cancelled, cpu=1, disk=0, disk_path=None):
        self._current()
        broker = self._broker or ResourceBroker.for_app(self.library_root, cancelled=cancelled)
        if (broker.root != self.library_root / 'runtime/resources'
                or broker.policy_path != self.library_root / 'state/operations/resources.json'):
            raise ResourceStateError('The resource coordinator belongs to a different library.')
        self._broker = broker
        limits = broker.limits
        request = ResourceRequest(cpu_slots=cpu, memory_bytes=limits.memory_bytes,
                                  disk_bytes=disk, disk_path=disk_path)
        try:
            with broker.reserve(request, operation_id=operation_id, cancelled=cancelled, timeout=60) as lease:
                self._current()
                yield lease
        except ResourceCancelled as error:
            raise InterruptedError('Media processing stopped during resource admission.') from error

    def inspect(self, paths, *, cancelled=lambda: False, progress=None):
        if type(paths) not in (list, tuple) or not 1 <= len(paths) <= MAX_ITEMS:
            raise ValueError('Choose between one and 1000 explicit local media files.')
        paths = tuple(paths)
        if not 1 <= len(paths) <= MAX_ITEMS:
            raise ValueError('Choose between one and 1000 explicit local media files.')
        result = []
        with self._admission('media:inspect:' + uuid4().hex, cancelled=cancelled) as lease:
            def check():
                self._current()
                lease.checkpoint()
                return cancelled()
            for number, path in enumerate(paths, 1):
                media_worker.check(check)
                result.append(media_worker.inspect_file(path, self.ffmpeg, cancelled=check))
                _notify(progress, number, len(paths), 'Inspected local audio streams')
            media_worker.check(check)
        # Release settles the native reservation before an inspection is
        # delivered. Do not query the retired lease or return a stale library.
        media_worker.check(cancelled)
        self._current()
        return tuple(result)

    def inspect_metadata(self, source, *, budget=None, cancelled=lambda: False):
        """Read explicit tags/cover through this service's current admission."""
        from .media_metadata import inspect_metadata
        return inspect_metadata(self, source, budget=budget, cancelled=cancelled)

    def review_metadata(self, source, destination, changes, *, budget=None, cancelled=lambda: False):
        from .media_metadata import review_metadata
        return review_metadata(self, source, destination, changes, budget=budget, cancelled=cancelled)

    def publish_metadata(self, plan, *, cancelled=lambda: False, progress=None):
        from .media_metadata import publish_metadata
        return publish_metadata(self, plan, cancelled=cancelled, progress=progress)

    def prepare(self, choices, *, allowance=None, title='Media conversion', cancelled=lambda: False,
                progress=None, content_cancelled=None):
        cancelled, content_cancelled = _cancellation_queries(cancelled, content_cancelled)
        media_worker.check(cancelled)
        if type(choices) not in (tuple, list) or not 1 <= len(choices) <= MAX_ITEMS:
            raise ValueError('Inspect and explicitly select a stream for every media input.')
        choices = tuple(choices)
        if (not 1 <= len(choices) <= MAX_ITEMS
                or any(type(row) is not MediaChoice for row in choices)):
            raise ValueError('Inspect and explicitly select a stream for every media input.')
        allowance = allowance or ConversionAllowance()
        if type(allowance) is not ConversionAllowance:
            raise ValueError('Review a typed media resource allowance.')
        text(title, 'Media job title')
        total = sum(choice.source.bytes for choice in choices)
        if total >= allowance.disk_bytes:
            raise ValueError('Increase the job allowance to retain inputs and create verified outputs.')
        if len({row.source.processor for row in choices}) != 1:
            raise ValueError('Inspect all selected media with the same installed processor.')
        job_id = uuid4().hex
        media_worker.check(cancelled)
        with exclusive_writer(self.library_root):
            media_worker.check(cancelled)
            self._ensure()
            media_worker.check(cancelled)
            with project_lock(self.root, lock_name='.state.lock'):
                media_worker.check(cancelled)
                if len(self.jobs(cancelled=cancelled)) >= MAX_JOBS:
                    raise ValueError('The saved media job count is full.')
                media_worker.check(cancelled)
                observe_lease = True
                root_info = regular(self.root, directory=True)
                root_owner = (root_info.st_dev, root_info.st_ino)
                with self._admission('media:' + job_id,
                                     cancelled=lambda: cancelled() if observe_lease else content_cancelled(),
                                     disk=total, disk_path=self.root) as lease:
                    def check():
                        self._current()
                        lease.checkpoint()
                        return cancelled()

                    def content_check():
                        # The final streaming verification and publication may
                        # poll Stop, but never invoke a mutation-capable observer.
                        nonlocal observe_lease
                        observe_lease = False
                        try:
                            self._current()
                            lease.checkpoint()
                            return content_cancelled()
                        finally:
                            observe_lease = True

                    media_worker.check(check)
                    media_worker.preflight_vorbis_choices(choices, self.ffmpeg, cancelled=check)
                    media_worker.check(check)
                    stage = Path(tempfile.mkdtemp(prefix='.prepare-', dir=self.root))
                    stage_info = regular(stage, directory=True)
                    stage_owner = (stage_info.st_dev, stage_info.st_ino)
                    directories = {stage: (stage_owner, {'inputs', 'results', 'definition.json', 'job.json'})}
                    primary = None
                    try:
                        for folder in (stage / 'inputs', stage / 'results'):
                            folder.mkdir()
                            info = regular(folder, directory=True)
                            directories[folder] = ((info.st_dev, info.st_ino), set())
                        rows, observed = [], []
                        for number, choice in enumerate(choices, 1):
                            media_worker.check(check)
                            selected = choice.source
                            target = stage / f'inputs/{number:06d}.media'
                            publish_new(selected.path, target, expected_identity=selected.file_identity, cancelled=check)
                            actual = media_worker.inspect_file(target, self.ffmpeg, cancelled=check)
                            if (actual.sha256 != selected.sha256 or actual.bytes != selected.bytes
                                    or actual.container != selected.container or actual.has_video != selected.has_video
                                    or actual.streams != selected.streams or actual.processor != selected.processor):
                                raise ValueError('The copied media differs from the exact reviewed inspection.')
                            # Bind the inspected copy before notifying progress.
                            # Its known digest is rechecked once after the last
                            # observer, without retaining audio bytes in memory.
                            with verified_reader(target, expected_identity=actual.file_identity) as stream:
                                observed.append((target, actual.file_identity, stream_change_time(stream), actual.sha256))
                            directories[stage / 'inputs'][1].add(target.name)
                            rows.append(dict(index=number, name=Path(selected.path).name, origin=selected.path,
                                retained=f'inputs/{number:06d}.media', bytes=actual.bytes, sha256=actual.sha256,
                                container=actual.container, has_video=actual.has_video,
                                streams=[stream.to_dict() for stream in actual.streams],
                                stream_index=choice.stream_index, preset=choice.preset.to_dict()))
                            _notify(progress, number, len(choices), 'Retained the reviewed original')
                            # A progress callback may revoke preparation. Do not
                            # write the next input or manifests into a directory
                            # that no longer belongs to this preparation.
                            media_worker.check(check)
                            for folder, (owner, _) in directories.items():
                                info = regular(folder, directory=True)
                                if (info.st_dev, info.st_ino) != owner:
                                    raise ValueError('The preparation directory changed after review.')
                        processor = dict(zip(('ffmpeg_sha256', 'ffprobe_sha256'), choices[0].source.processor))
                        definition = validate_definition(dict(schema='carr-media-conversion/1', id=job_id,
                            title=title, created=_now(), processor=processor,
                            allowance=allowance.to_dict(), inputs=rows))
                        atomic_json(stage / 'definition.json', definition)
                        job_state = self._save(stage, definition, 'prepared', 0, None, 'Prepared; no conversion has started')
                        for name, value in (('definition.json', definition), ('job.json', job_state)):
                            raw = _json_bytes(value)
                            _hash(stage / name, {'bytes': len(raw), 'sha256': sha256(raw).hexdigest()},
                                  content_check, observed=observed)
                        _sync_directory(stage / 'inputs')
                        _sync_directory(stage / 'results')
                        media_worker.check(check)
                        _recheck_results(observed, directories, content_cancelled=content_check)
                        publish_noreplace(stage, self.root / job_id, cancelled=content_check,
                                          expected_parent_identity=root_owner)
                    except BaseException as error:
                        primary = error
                        raise
                    finally:
                        # A progress/Stop observer may replace a nested input or
                        # result directory while the outer stage remains ours.
                        # Do not recursively delete that replacement on failure.
                        try:
                            if optional_present(stage):
                                try:
                                    owned = all(
                                        (info.st_dev, info.st_ino) == owner
                                        for folder, (owner, _) in directories.items()
                                        for info in (regular(folder, directory=True),)
                                    )
                                except (OSError, ValueError):
                                    owned = False
                                if owned:
                                    shutil.rmtree(stage)
                        except OSError as cleanup:
                            if primary is None:
                                raise
                            primary.add_note(f'Media preparation cleanup also failed (errno={cleanup.errno}); an owned temporary directory may remain.')
        return job_id

    def _save(self, job, definition, status, count, run_id, message):
        state = validate_job(dict(schema='carr-media-job/1', id=definition['id'],
            definition_sha256=digest(definition), status=status, completed=count,
            total=len(definition['inputs']), updated=_now(), run_id=run_id, message=message), definition)
        atomic_json(job / 'job.json', state)
        return state

    def definition(self, job_id):
        return read_definition(self._job(job_id))

    def jobs(self, *, cancelled=lambda: False):
        media_worker.check(cancelled)
        self._current()
        if not optional_present(self.root):
            self._current()
            media_worker.check(cancelled)
            return ()
        regular(self.root, directory=True)
        answer = []
        with os.scandir(self.root) as entries:
            for count, entry in enumerate(entries, 1):
                media_worker.check(cancelled)
                if count > MAX_JOBS * 2 + 105:
                    raise ValueError('The media namespace exceeds its entry allowance.')
                if entry.name.startswith('.') or entry.name == 'presets.json':
                    continue  # Strict snapshot validation checks transient names separately.
                job_id = identity(entry.name)
                job = self._job(job_id)
                definition = read_definition(job)
                state = validate_job(read_json(job / 'job.json', limit=MAX_METADATA_BYTES), definition)
                answer.append(dict(id=job_id, title=definition['title'], inputs=state['total'],
                                   completed=state['completed'], status=state['status']))
                if len(answer) > MAX_JOBS:
                    raise ValueError('The media job count exceeds its allowance.')
        result = tuple(sorted(answer, key=lambda value: value['id']))
        self._current()
        media_worker.check(cancelled)
        return result

    def control(self, job_id, action):
        if action not in ('pause', 'cancel'):
            raise ValueError('Choose Pause or Stop for the current media run.')
        job = self._job(job_id)
        with project_lock(job, lock_name='.control.lock'):
            definition = read_definition(job)
            state = validate_job(read_json(job / 'job.json', limit=MAX_METADATA_BYTES), definition)
            if state['status'] != 'running' or state['run_id'] is None:
                raise ValueError('The selected media job has no active run to stop.')
            value = validate_control(dict(schema='carr-media-control/1', id=job_id,
                                          run_id=state['run_id'], action=action), job_id)
            atomic_json(job / 'control.json', value)

    def run(self, job_id, *, cancelled=lambda: False, content_cancelled=None, progress=None,
            pause_requested=lambda: False):
        cancelled, content_cancelled = _cancellation_queries(cancelled, content_cancelled)
        job = self._job(job_id)
        with project_lock(job):
            definition = read_definition(job)
            state = validate_job(read_json(job / 'job.json', limit=MAX_METADATA_BYTES), definition)
            allowance = ConversionAllowance.from_dict(definition['allowance'])
            if not optional_present(job / 'results'):
                (job / 'results').mkdir()
                _sync_directory(job)
            regular(job / 'results', directory=True)
            run_id, requested = uuid4().hex, [None]
            count = state['completed']
            self._save(job, definition, 'running', count, run_id, 'Waiting for shared resources')
            def stopped(*, observe=True):
                self._current()
                if (cancelled if observe else content_cancelled)():
                    requested[0] = 'cancel'
                    return True
                if optional_present(job / 'control.json'):
                    control = validate_control(read_json(job / 'control.json'), job_id)
                    if control['run_id'] == run_id:
                        requested[0] = control['action']
                        return True
                # The owning caller can latch Pause before this run has
                # acquired its job lock or published its new run_id. Never
                # write that intent into another run's durable control file.
                if pause_requested():
                    requested[0] = 'pause'
                    return True
                return False
            try:
                remaining = allowance.disk_bytes - sum(row['bytes'] for row in definition['inputs']) - metadata_reserve(definition)
                # Retained outputs already occupy the selected disk. Verify the
                # prefix under a read-only resource lease before discounting it.
                # A crash can publish a receipt before updating the job counter.
                reviewed = None
                with os.scandir(job / 'results') as entries:
                    has_results = next(entries, None) is not None
                if has_results or state['completed']:
                    with self._admission('media:' + job_id, cancelled=stopped,
                                         cpu=allowance.threads) as review_lease:
                        def review_check():
                            review_lease.checkpoint()
                            return stopped()
                        reviewed = verified_results(job, definition, cancelled=review_check,
                            content_cancelled=lambda: stopped(observe=False))
                        if len(reviewed) < state['completed']:
                            raise ValueError('A previously acknowledged media output is missing.')
                    remaining -= sum(row['output']['bytes'] for row in reviewed)
                    if len(reviewed) == len(definition['inputs']):
                        remaining = 0  # No new audio allocation is needed.
                observe_lease = True
                with self._admission('media:' + job_id,
                                     cancelled=lambda: stopped(observe=observe_lease), cpu=allowance.threads,
                                     disk=remaining, disk_path=job if remaining else None) as lease:
                    def check():
                        lease.checkpoint()
                        return stopped()
                    completed = verified_results(job, definition, cancelled=check,
                        content_cancelled=lambda: stopped(observe=False))
                    if reviewed is not None and completed != reviewed:
                        raise ValueError('The verified media result inventory changed.')
                    if len(completed) < state['completed']:
                        raise ValueError('A previously acknowledged media output is missing.')
                    count = len(completed)
                    # Also retry a parent-directory sync after a post-move
                    # failure; matching bytes alone are not durable success.
                    _sync_directory(job / 'results')
                    used = metadata_reserve(definition) + sum(row['bytes'] for row in definition['inputs'])
                    used += sum(row['output']['bytes'] for row in completed)
                    for row in definition['inputs'][count:]:
                        media_worker.check(check)
                        ConversionPreset.from_dict(row['preset']).validate_encoder()
                        _notify(progress, count, len(definition['inputs']), 'Converting the selected audio stream')
                        if allowance.disk_bytes - used < 4096:
                            raise ValueError('The remaining job disk allowance cannot hold another verified result.')
                        budget = AudioBudget(timeout=allowance.timeout_seconds,
                            max_output_bytes=allowance.disk_bytes - used, threads=allowance.threads,
                            max_log_bytes=1024**2, max_alloc_bytes=64 * 1024**2, max_staging_files=4)
                        result_parent = regular(job / 'results', directory=True)
                        result_parent_identity = (result_parent.st_dev, result_parent.st_ino)
                        stage = Path(tempfile.mkdtemp(prefix='.work-', dir=job))
                        stage_info = regular(stage, directory=True)
                        stage_owner = (stage_info.st_dev, stage_info.st_ino)
                        primary = None
                        try:
                            output = media_worker.convert_item(job, definition, row, stage, self.ffmpeg,
                                cancelled=check, budget=budget)
                            receipt = validate_receipt(dict(schema='carr-media-output/1', job=job_id,
                                definition_sha256=digest(definition), index=row['index'],
                                source={name: row[name] for name in ('name', 'bytes', 'sha256')},
                                stream_index=row['stream_index'], preset=row['preset'],
                                processor=definition['processor'], output=output), definition, row)
                            receipt_path = stage / 'receipt.json'
                            atomic_json(receipt_path, receipt)
                            observed = []
                            _hash(stage / output['path'], output, check, observed=observed)
                            raw = _json_bytes(receipt)

                            def content_check():
                                # ResourceLease.checkpoint also polls its admission
                                # callback. Keep that poll pure while retaining
                                # ownership, timeout and cancellation enforcement.
                                nonlocal observe_lease
                                observe_lease = False
                                try:
                                    lease.checkpoint()
                                    return stopped(observe=False)
                                finally:
                                    observe_lease = True

                            _hash(receipt_path, {'bytes': len(raw), 'sha256': sha256(raw).hexdigest()},
                                  content_check, observed=observed)
                            media_worker.check(check)
                            # Like export, bind the entire staged result after its
                            # last mutation-capable observer and before publication.
                            _recheck_results(observed, {stage: (stage_owner,
                                {output['path'], 'receipt.json'})}, content_cancelled=content_check)
                            publish_noreplace(stage, job / 'results' / f"{row['index']:06d}",
                                cancelled=content_check, expected_parent_identity=result_parent_identity)
                            count += 1
                            used += output['bytes']
                            self._save(job, definition, 'running', count, run_id, 'Verified an audio result')
                            _notify(progress, count, len(definition['inputs']), 'Verified an audio result')
                        except BaseException as error:
                            primary = error
                            raise
                        finally:
                            try:
                                if optional_present(stage):
                                    info = stage.lstat()
                                    if (info.st_dev, info.st_ino) == stage_owner:
                                        shutil.rmtree(stage)
                            except OSError as cleanup:
                                if primary is None:
                                    raise
                                primary.add_note(f'Media conversion cleanup also failed (errno={cleanup.errno}); an owned temporary directory may remain.')
                    # A stop arriving after the last publication cannot erase
                    # or falsely report failure for the completed batch.
                    self._save(job, definition, 'complete', count, run_id, 'All results verified')
                    return dict(id=job_id, status='complete', completed=count, total=count)
            except (Exception, KeyboardInterrupt, SystemExit) as error:
                cancelled_run = requested[0] is not None or isinstance(error, (InterruptedError, AudioCancelled, RenderCancelled))
                status = ('paused' if requested[0] == 'pause' else 'cancelled') if cancelled_run else 'failed'
                try:
                    self._save(job, definition, status, count, run_id,
                               'Stopped; completed results retained' if cancelled_run else 'Failed; completed results retained')
                except Exception as settlement_error:
                    # Preserve the worker/publication failure when a full disk
                    # also prevents recording its terminal state. Resume checks
                    # durable receipts, including a result published before its
                    # job counter, rather than trusting this failed save.
                    error.add_note('Could not settle media checkpoint: ' + type(settlement_error).__name__)
                else:
                    if cancelled_run:
                        raise InterruptedError('Media job stopped; Resume reuses verified completed items.') from error
                raise

    def verify(self, job_id, *, cancelled=lambda: False, content_cancelled=None):
        cancelled, content_cancelled = _cancellation_queries(cancelled, content_cancelled)
        media_worker.check(cancelled)
        job = self._job(job_id)
        observed = []
        with project_lock(job):
            media_worker.check(cancelled)
            self._current()
            definition = read_definition(job)
            state = validate_job(read_json(job / 'job.json', limit=MAX_METADATA_BYTES), definition)
            results = verified_results(job, definition, cancelled=cancelled,
                                       content_cancelled=content_cancelled, _observed=observed)
            if state['completed'] > len(results) or state['status'] == 'complete' and len(results) != state['total']:
                raise ValueError('The media checkpoint has an incomplete verified result inventory.')
            summary = dict(id=job_id, status=state['status'], completed=len(results), total=state['total'],
                        outputs=[dict(index=row['index'], **row['output']) for row in results])
        self._current()
        media_worker.check(cancelled)
        # Preserve Stop after inventory verification and lock cleanup. Its last
        # observer may change accepted files, so recheck the same observations
        # after it returns, without another observer callback.
        for files, directories in observed:
            _recheck_results(files, directories, content_cancelled=content_cancelled)
        return summary

    def presets(self):
        self._current()
        path = self.root / 'presets.json'
        if not optional_present(path):
            return {}
        return validate_presets(read_json(path, limit=MAX_METADATA_BYTES))['presets']

    def save_preset(self, name, preset):
        text(name, 'Media preset name', 80)
        if type(preset) is not ConversionPreset:
            raise ValueError('Save a typed media preset.')
        preset.validate_encoder()
        with exclusive_writer(self.library_root):
            self._ensure()
            with project_lock(self.root, lock_name='.state.lock'):
                values = self.presets()
                if name in values:
                    raise FileExistsError('Choose a new preset name; saved settings are not overwritten.')
                values[name] = preset.to_dict()
                atomic_json(self.root / 'presets.json', validate_presets(dict(schema='carr-media-presets/1', presets=values)))

    def export(self, job_id, destination, *, cancelled=lambda: False, content_cancelled=None,
               parent_identity=None):
        cancelled, content_cancelled = _cancellation_queries(cancelled, content_cancelled)
        media_worker.check(cancelled)
        job = self._job(job_id)
        media_worker.check(cancelled)
        destination = local_path(destination)
        parent = checked_directory(destination.parent)
        if destination.is_relative_to(self.library_root):
            raise ValueError('Choose a new output folder outside the private library.')
        if optional_present(destination):
            raise FileExistsError('Choose an absent output folder; existing exports are never replaced.')
        before = regular(parent, directory=True)
        if parent_identity is not None:
            if (type(parent_identity) is not tuple or len(parent_identity) != 2
                    or any(type(value) is not int for value in parent_identity)
                    or parent_identity != (before.st_dev, before.st_ino)):
                raise ValueError('The reviewed export parent changed; choose it again.')
        media_worker.check(cancelled)
        with project_lock(job):
            media_worker.check(cancelled)
            self._current()
            media_worker.check(cancelled)
            definition = read_definition(job)
            results = verified_results(job, definition, cancelled=cancelled,
                                       content_cancelled=content_cancelled)
            media_worker.check(cancelled)
            if len(results) != len(definition['inputs']):
                raise ValueError('Finish the media batch before exporting its complete results.')
            stage = Path(tempfile.mkdtemp(prefix='.media-export-', dir=parent))
            stage_info = regular(stage, directory=True)
            stage_owner = (stage_info.st_dev, stage_info.st_ino)
            primary = None
            try:
                observed, names = [], {'media-export.json'}
                for row, receipt in zip(definition['inputs'], results):
                    media_worker.check(cancelled)
                    source = job / 'results' / f"{row['index']:06d}" / receipt['output']['path']
                    target = stage / source.name
                    publish_new(source, target, cancelled=cancelled)
                    _hash(target, receipt['output'], cancelled, observed=observed)
                    names.add(target.name)
                    media_worker.check(cancelled)
                # Original absolute source paths stay private in definition.json.
                manifest = dict(schema='carr-media-export/1', job=job_id,
                    definition_sha256=digest(definition), outputs=list(results))
                manifest_path = stage / 'media-export.json'
                atomic_json(manifest_path, manifest)
                raw = _json_bytes(manifest)
                _hash(manifest_path, {'bytes': len(raw), 'sha256': sha256(raw).hexdigest()},
                      content_cancelled, observed=observed)
                media_worker.check(cancelled)
                after = regular(parent, directory=True)
                if (after.st_dev, after.st_ino) != (before.st_dev, before.st_ino):
                    raise ValueError('The selected export parent changed; choose it again.')
                self._current()
                media_worker.check(cancelled)
                # No mutation-capable observer may follow the final byte fence.
                _recheck_results(observed, {stage: (stage_owner, names)},
                                 content_cancelled=content_cancelled)
                publish_noreplace(stage, destination, cancelled=content_cancelled,
                                  expected_parent_identity=(before.st_dev, before.st_ino))
            except BaseException as error:
                primary = error
                raise
            finally:
                try:
                    if optional_present(stage):
                        info = stage.lstat()
                        if (info.st_dev, info.st_ino) == stage_owner:
                            shutil.rmtree(stage)
                except OSError as cleanup:
                    if primary is None:
                        raise
                    primary.add_note(f'Media export cleanup also failed (errno={cleanup.errno}); an owned temporary directory may remain.')
        return destination
