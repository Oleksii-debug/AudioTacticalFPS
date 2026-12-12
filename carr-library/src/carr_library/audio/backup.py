"""Streaming, verified local Audio Studio snapshots and separate-folder restore.

This covers a saved studio project, its recovery draft and known production
assets/checkpoints/results. It is not a library database or installed-model
backup. API profiles, credential references, executable helpers, quarantine
and arbitrary neighboring files are never collected.
"""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import tempfile
import time
import zipfile

from ..native_file_metadata import stream_change_time
from ..reader.narration_text import NarrationDraft, decode_json
from ..research.export_file import _filename
from .jobs import (check_cancelled, checked_directory, file_identity, project_lock,
                   publish_noreplace, _sync_directory, verified_reader, sha256_file, _replacement_identity,
                   _finish_owned_stage, _close_stage_resource)
from .media_conversion import _cancellation_queries
from .studio_document import document_output_settings


DEFAULT_BYTE_BUDGET = 1024 ** 4
DEFAULT_FILE_BUDGET = 1000000
MANIFEST_BUDGET = 64 * 1024 ** 2
BLOCK = 1024 * 1024
_HEX = r'[0-9a-f]{64}'


def _json(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + '\n').encode('utf-8')


def _budget(byte_budget, file_budget):
    if type(byte_budget) is not int or byte_budget <= 0 or type(file_budget) is not int or file_budget <= 0:
        raise ValueError('Snapshot byte and file budgets must be positive integers.')


def _local(path):
    raw = os.fspath(path)
    if not isinstance(raw, str) or not raw or raw.startswith(('\\\\', '//')) or '://' in raw:
        raise ValueError('Choose a local snapshot path.')
    result = Path(raw).absolute()
    for component in result.parts[1:]:
        _filename(component)
    return result


def _safe(path, *, directory=False):
    checked_directory(path if directory else path.parent)
    for parent in (*reversed(path.parents), path):
        info = parent.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise ValueError('Snapshot paths cannot contain links or Windows reparse points.')
        if parent != path and not stat.S_ISDIR(info.st_mode):
            raise ValueError('Snapshot parents must be regular directories.')
    info = path.lstat()
    if not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)):
        raise ValueError('Choose a regular snapshot file or directory.')
    if not directory and info.st_nlink != 1:
        raise ValueError('Snapshot files must not have hard links to other locations.')
    return info


def _allowed(name):
    if name in ('studio/project.json', 'studio/project.json.recovery.json'):
        return True
    if (name in ('audio/render-journal.json', 'audio/playback-queue.json', 'audio/legacy-playback-queue.json') or re.fullmatch('audio/plan-' + _HEX + r'\.json', name)
            or re.fullmatch(r'audio/publication-[0-9a-f]{32}\.json', name)
            or re.fullmatch('audio/clip-consolidation-' + _HEX + r'\.json', name)):
        return True
    # Input type and saved/recovery references are checked by input_assets().
    # Sound accepts portable filenames independently of their case or suffix.
    if re.fullmatch(r'audio/assets/[^/]+', name):
        return True
    if re.fullmatch('audio/cache/' + _HEX + r'\.(wav|json|mid|music\.json)', name):
        return True
    if re.fullmatch('audio/renders/' + _HEX + r'/[^/]+\.(wav|mp3|flac|ogg|opus|aac|m4a|m4b|aiff|wma|srt|vtt|lrc|json|ffmeta|mid)', name):
        return True
    return False


def _member(name):
    if (not isinstance(name, str) or not name or '\\' in name or name.startswith('/')
            or str(PurePosixPath(name)) != name or not _allowed(name)):
        raise ValueError('Unexpected or unsafe snapshot member.')
    for part in name.split('/'):
        _filename(part)
    return name


def _studio(payload):
    invalid = 'A saved local Audio Studio project is required for this snapshot.'
    document_output_settings(payload, invalid_message=invalid)
    if (not isinstance(payload['project_id'], str)
            or not re.fullmatch('[0-9a-f]{32}', payload['project_id'])):
        raise ValueError(invalid)
    for name in ('title', 'voice', 'language'):
        if not isinstance(payload[name], str) or not payload[name].strip():
            raise ValueError('The saved Audio Studio settings are invalid.')
    draft = NarrationDraft.from_dict(payload['draft'])
    reference = payload['source_reference']
    if reference is not None:
        if type(reference) is dict and reference.get('kind') == 'book-audio-part':
            from .book_plan import validate_reference as validate_book_reference
            validate_book_reference(reference, draft)
            return payload
        from .legacy_project import KIND as CANONICAL_STUDIO, validate_reference
        if type(reference) is dict and reference.get('kind') == CANONICAL_STUDIO:
            validate_reference(reference, draft)
            return payload
        from ..reader.narration import READING_REFERENCE_KIND, validate_reading_project_reference
        from .recording import REFERENCE_KIND as RECORDING_REFERENCE_KIND, validate_recording_reference
        if type(reference) is not dict or reference.get('kind') not in (
                'local-text', 'library-source-reading-copy', READING_REFERENCE_KIND, RECORDING_REFERENCE_KIND):
            raise ValueError('Unknown source-reference settings are not exported.')
        if reference['kind'] == RECORDING_REFERENCE_KIND:
            validate_recording_reference(reference, original_text=draft.source_text,
                                         source_id=draft.source_id)
            return payload
        if reference['kind'] == READING_REFERENCE_KIND:
            validate_reading_project_reference(reference, original_text=draft.source_text,
                                               source_id=draft.source_id)
            return payload
        allowed = ({'kind', 'filename', 'original_path', 'bytes_sha256'} if reference['kind'] == 'local-text'
                   else {'kind', 'workspace', 'edition', 'revision', 'pages', 'separator'})
        if set(reference) - allowed:
            raise ValueError('Unknown source-reference fields are not exported.')
    return payload


def _read_exact_metadata(stream, size, *, cancelled, message):
    """Retain only admitted metadata bytes and poll Stop between bounded reads."""
    raw = bytearray()
    while len(raw) < size:
        check_cancelled(cancelled)
        block = stream.read(min(BLOCK, size - len(raw)))
        if not block or len(block) > size - len(raw):
            raise ValueError(message)
        raw.extend(block)
    check_cancelled(cancelled)
    if stream.read(1):
        raise ValueError(message)
    check_cancelled(cancelled)
    return raw


def _read_admitted_json(path, *, budget=MANIFEST_BUDGET, expected_identity=None, expected_sha256=None,
                        cancelled=lambda: False):
    check_cancelled(cancelled)
    info = _safe(path)
    identity = file_identity(info)
    if expected_identity is not None and identity != expected_identity:
        raise ValueError('Project metadata changed after snapshot admission.')
    if info.st_size > budget:
        raise ValueError('Project metadata exceeds the configured metadata budget.')
    with verified_reader(path, expected_identity=identity) as stream:
        raw = _read_exact_metadata(stream, info.st_size, cancelled=cancelled,
                                   message='Project metadata changed during snapshot reading.')
        # Keep the verified input lease through parsing and the final Stop probe.
        check_cancelled(cancelled)
        if file_identity(_safe(path)) != identity:
            raise ValueError('Project metadata changed during snapshot reading.')
        digest = hashlib.sha256(raw).hexdigest()
        if expected_sha256 is not None and digest != expected_sha256:
            raise ValueError('Snapshot metadata differs from its manifest checksum.')
        check_cancelled(cancelled)
        value = decode_json(raw.decode('utf-8'))
        check_cancelled(cancelled)
    if file_identity(_safe(path)) != identity:
        raise ValueError('Project metadata changed during snapshot reading.')
    return value, digest


def _read_json(path, *, budget=MANIFEST_BUDGET, expected_identity=None, expected_sha256=None,
               cancelled=lambda: False):
    return _read_admitted_json(path, budget=budget, expected_identity=expected_identity,
                               expected_sha256=expected_sha256, cancelled=cancelled)[0]


def _asset_references(project, *, file_budget, cancelled):
    """Read only sound directives, keeping unrelated unfinished edits portable."""
    from .asset_favorites import validate_favorites
    names = {row['clip']['asset'] for row in validate_favorites(project.get('asset_favorites', []))}
    if len(names) > file_budget:
        raise ValueError('Sound inputs exceed the snapshot file budget.')
    legacy_kind = 'narration' if project['source_reference'] is not None else 'script'
    if project.get('input_kind', legacy_kind) != 'script':
        return names
    from .models import Sound, Clip
    from .production import parse_script
    draft = NarrationDraft.from_dict(project['draft'])
    for line in draft.text.splitlines():
        check_cancelled(cancelled)
        line = line.strip()
        if not re.match(r'\[(?:sound|clip)(?:\s|\])', line):
            continue
        # The production parser and Sound model own quoting, names and controls.
        # An incomplete sound directive cannot silently discard an input file.
        plan = parse_script(line, voice=project['voice'], language=project['language'])
        names.update(event.asset for scene in plan.scenes for event in (*scene.events, *scene.clips)
                     if isinstance(event, (Sound, Clip)))
        if len(names) > file_budget:
            raise ValueError('Sound inputs exceed the snapshot file budget.')
    return names


def input_assets(project_file, project_dir, *, strict=False,
                 file_budget=DEFAULT_FILE_BUDGET, cancelled=lambda: False):
    """Return checked input WAVs regardless of generated-output inclusion.

    Referenced names come from both the saved script and recovery draft. Existing
    WAV-named inputs remain included; other neighboring files are not collected.
    Strict mode validates an archive's asset directory without allowing extras.
    """
    check_cancelled(cancelled)
    _budget(DEFAULT_BYTE_BUDGET, file_budget)
    project_file = Path(project_file)
    project = _studio(_read_json(project_file, cancelled=cancelled))
    recovery = project_file.with_name(project_file.name + '.recovery.json')
    value = None
    if recovery.exists() or recovery.is_symlink():
        value = _read_recovery(recovery, project, cancelled=cancelled)
    return _input_assets_from_projects(project, value, project_dir, strict=strict,
                                       file_budget=file_budget, cancelled=cancelled)


def _read_recovery(path, project, *, cancelled, expected_sha256=None):
    value = _read_json(path, cancelled=cancelled, expected_sha256=expected_sha256)
    return _validate_recovery(value, project)


def _validate_recovery(value, project):
    if (type(value) is not dict or set(value) != {'kind', 'version', 'project_id', 'base_sha256', 'project'}
            or value['kind'] != 'audio-studio-recovery' or type(value['version']) is not int
            or value['version'] != 1 or value['project_id'] != project['project_id']):
        raise ValueError('The recovery draft is invalid or belongs to another project.')
    recovered = _studio(value['project'])
    if recovered['project_id'] != project['project_id']:
        raise ValueError('The recovery draft belongs to another project.')
    return value


def _scan_asset_names(directory, required, *, strict, file_budget, cancelled):
    """Bound input enumeration before retaining names and preserve Stop on cleanup."""
    check_cancelled(cancelled)
    names = set(required)
    with _close_stage_resource(os.scandir(directory), label='Audio input inventory') as entries:
        for count, entry in enumerate(entries, 1):
            check_cancelled(cancelled)
            if count > file_budget:
                raise ValueError('Sound inputs exceed the snapshot file budget.')
            if entry.name.lower().endswith('.wav'):
                names.add(entry.name)
            elif strict and entry.name not in required:
                raise ValueError('An archived asset is not a referenced sound input.')
        check_cancelled(cancelled)
        if len(names) > file_budget:
            raise ValueError('Sound inputs exceed the snapshot file budget.')
    return names


def _input_assets_from_projects(project, recovery, project_dir, *, strict, file_budget, cancelled):
    """Use exactly the admitted saved/recovery payloads for all asset checks."""
    check_cancelled(cancelled)
    projects = [project]
    if recovery is not None:
        projects.append(recovery['project'])
    required = set()
    for payload in projects:
        reference = payload['source_reference']
        if reference is not None and reference.get('kind') == 'microphone-recording':
            # The original captured WAV remains portable even if a later
            # derivative removes its sound directive or changes input mode.
            required.add(reference['asset'])
        required.update(_asset_references(payload, file_budget=file_budget, cancelled=cancelled))
    if len(required) > file_budget:
        raise ValueError('Sound inputs exceed the snapshot file budget.')
    if project_dir is None:
        if required:
            raise ValueError('Choose the audio project folder to include its referenced sound inputs.')
        check_cancelled(cancelled)
        return {}
    from ..backup_files import optional_present
    from .clip_consolidation import retained_receipts
    consolidation = (retained_receipts(Path(project_dir), cancelled=cancelled)
                     if optional_present(project_dir) else {})
    for _, receipt in consolidation.values():
        required.update(row['audio']['asset'] for row in receipt['inputs'])
        required.add(receipt['output']['asset'])
    if len(required) + len(consolidation) > file_budget:
        raise ValueError('Sound inputs and provenance exceed the snapshot file budget.')
    from .legacy_playlist_state import provenance_assets
    # The historical queue uses InterruptedError in library recovery. Keep
    # the Audio Studio Stop contract at this existing adapter boundary.
    def playlist_cancelled():
        check_cancelled(cancelled)
        return False

    original_queue = provenance_assets(project_dir, project['project_id'], cancelled=playlist_cancelled)
    required.update(name.removeprefix('assets/') for name in original_queue if name.startswith('assets/'))
    from .playlist import inspect_queue
    queue = inspect_queue(project_dir, project['project_id'], cancelled=cancelled)
    if queue is not None:
        required.update(item.asset for item in queue.items)
    if len(required) + len(consolidation) > file_budget:
        raise ValueError('Playlist and sound inputs exceed the snapshot file budget.')
    directory = Path(project_dir) / 'assets'
    if not directory.exists() and not directory.is_symlink():
        if required:
            raise ValueError('A referenced sound input is missing from the project assets folder.')
        check_cancelled(cancelled)
        return {'audio/' + name: path for name, path in original_queue.items()}
    _safe(directory, directory=True)
    names = _scan_asset_names(directory, required, strict=strict,
                              file_budget=file_budget, cancelled=cancelled)
    from .ffmpeg import wav_info
    files, folded = {}, set()
    for name in sorted(names):
        check_cancelled(cancelled)
        member = _member('audio/assets/' + name)
        if name.casefold() in folded:
            raise ValueError('Sound input filenames collide on a case-insensitive filesystem.')
        folded.add(name.casefold())
        path = directory / name
        if not path.exists() and not path.is_symlink():
            raise ValueError('A referenced sound input is missing from the project assets folder.')
        _safe(path)
        wav_info(path)  # Same bounded PCM16 RIFF/RF64 validation as the renderer.
        files[member] = path
    from .recording import RecordingService, RecordingOptions, verify_recording_segments
    for payload in projects:
        reference = payload['source_reference']
        if reference is not None and reference.get('kind') == 'microphone-recording':
            receipt = reference['receipt']
            actual = RecordingService._audio(directory / reference['asset'],
                RecordingOptions(**receipt['limits']), cancelled)
            if actual != receipt['audio']:
                raise ValueError('The retained microphone input differs from its original receipt.')
            verify_recording_segments(directory / reference['asset'], receipt, cancelled=cancelled)
    files.update({'audio/' + name: path for name, (path, _) in consolidation.items()})
    files.update({'audio/' + name: path for name, path in original_queue.items()})
    check_cancelled(cancelled)
    return files


def _inventory(project_file, project_dir, *, include_cache, include_audio,
               file_budget=DEFAULT_FILE_BUDGET, cancelled=lambda: False, documents=None):
    check_cancelled(cancelled)
    files = {'studio/project.json': project_file}
    recovery = project_file.with_name(project_file.name + '.recovery.json')
    if recovery.exists() or recovery.is_symlink():
        files['studio/project.json.recovery.json'] = recovery
    if len(files) > file_budget:
        raise ValueError('The project exceeds the configured snapshot file budget.')
    if documents is None:
        files.update(input_assets(project_file, project_dir, file_budget=file_budget, cancelled=cancelled))
    else:
        project, draft = documents
        if ('studio/project.json.recovery.json' in files) != (draft is not None):
            raise ValueError('Recovery draft presence changed during snapshot admission.')
        files.update(_input_assets_from_projects(project, draft, project_dir, strict=False,
                                                file_budget=file_budget, cancelled=cancelled))
    check_cancelled(cancelled)
    if len(files) > file_budget:
        raise ValueError('The project exceeds the configured snapshot file budget.')
    if project_dir is None:
        return files
    # os.walk materializes every immediate entry before exposing a directory.
    # The permitted tree is at most two directories deep, so scan it directly
    # with at most three open iterators and cancellation before each entry.
    permitted = ({'cache'} if include_cache else set()) | ({'renders'} if include_audio else set())

    def scan(directory, relative):
        check_cancelled(cancelled)
        with _close_stage_resource(os.scandir(directory), label='Audio project inventory') as entries:
            for entry in entries:
                check_cancelled(cancelled)
                path = directory / entry.name
                child = relative / entry.name
                if entry.is_dir():
                    if (not relative.parts and entry.name in permitted
                            or relative.parts == ('renders',) and re.fullmatch(_HEX, entry.name)):
                        _safe(path, directory=True)
                        scan(path, child)
                    continue
                member = 'audio/' + child.as_posix()
                if _allowed(member):
                    if member not in files and len(files) >= file_budget:
                        raise ValueError('The project exceeds the configured snapshot file budget.')
                    _member(member)
                    _safe(path)
                    files[member] = path
            check_cancelled(cancelled)

    scan(project_dir, Path('.'))
    check_cancelled(cancelled)
    return files


@contextmanager
def _snapshot_lock(project_dir):
    if project_dir is None:
        yield
    else:
        with project_lock(project_dir):
            yield


def _verify_written_snapshot(stage, owner, records, raw_manifest, *, cancelled):
    """Re-read the completed ZIP, not the source bytes supplied to its writer."""
    check_cancelled(cancelled)
    info = _safe(stage)
    if (info.st_dev, info.st_ino) != owner:
        raise ValueError('Snapshot staging file changed ownership.')
    identity = _replacement_identity(info)
    expected = {record['path']: (record['size'], record['sha256']) for record in records}
    expected['manifest.json'] = (len(raw_manifest), hashlib.sha256(raw_manifest).hexdigest())
    with verified_reader(stage, expected_identity=file_identity(info)) as stream, \
            _close_stage_resource(zipfile.ZipFile(stream, 'r'), label='Verified snapshot ZIP') as archive:
        entries = archive.infolist()
        if len(entries) != len(expected) or {entry.filename for entry in entries} != set(expected):
            raise ValueError('Written snapshot inventory changed before publication.')
        for entry in entries:
            check_cancelled(cancelled)
            size, digest = expected[entry.filename]
            if (entry.file_size != size or entry.compress_type != zipfile.ZIP_STORED
                    or entry.orig_filename != entry.filename or entry.flag_bits & 1
                    or stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFREG)):
                raise ValueError('Written snapshot entry changed before publication.')
            checksum, remaining = hashlib.sha256(), size
            with _close_stage_resource(archive.open(entry, 'r'), label='Verified snapshot member') as incoming:
                while remaining:
                    check_cancelled(cancelled)
                    block = incoming.read(min(BLOCK, remaining))
                    if not block or len(block) > remaining:
                        raise ValueError('Written snapshot entry was truncated.')
                    checksum.update(block)
                    remaining -= len(block)
                check_cancelled(cancelled)
                if incoming.read(1) or checksum.hexdigest() != digest:
                    raise ValueError('Written snapshot entry failed SHA256 verification.')
    check_cancelled(cancelled)
    if _replacement_identity(_safe(stage)) != identity:
        raise ValueError('Snapshot staging file changed after verification.')
    return identity


def backup_project(project_file, destination, *, project_dir=None, include_cache=True,
                   include_audio=True, byte_budget=DEFAULT_BYTE_BUDGET,
                   file_budget=DEFAULT_FILE_BUDGET, cancelled=lambda: False,
                   on_status=lambda message: None, content_cancelled=None):
    """Publish a new ZIP64 snapshot of an idle project; never overwrite a file.

    A pure content_cancelled query keeps final streaming verification responsive
    without invoking mutation-capable observers after source contents settle.
    """
    cancelled, content_cancelled = _cancellation_queries(cancelled, content_cancelled)
    _budget(byte_budget, file_budget)
    if type(include_cache) is not bool or type(include_audio) is not bool:
        raise ValueError('Choose whether to include cached chunks and rendered outputs.')
    source, target = _local(project_file), _local(destination)
    _safe(source)
    _safe(target.parent, directory=True)
    if target.exists() or target.is_symlink():
        raise FileExistsError('Choose a new snapshot filename.')
    root = _local(project_dir) if project_dir is not None else None
    if root is not None:
        _safe(root, directory=True)
        if target.is_relative_to(root):
            raise ValueError('Save the snapshot outside its audio source folder.')
    if target == source:
        raise ValueError('The snapshot cannot replace its project source.')
    with _snapshot_lock(root):
        check_cancelled(cancelled)
        project_identity = file_identity(_safe(source))
        value, project_digest = _read_admitted_json(source, expected_identity=project_identity,
                                                    cancelled=cancelled)
        project = _studio(value)
        admitted = {'studio/project.json': (project_identity, project_digest)}
        recovery = source.with_name(source.name + '.recovery.json')
        draft = None
        if recovery.exists() or recovery.is_symlink():
            recovery_identity = file_identity(_safe(recovery))
            value, recovery_digest = _read_admitted_json(recovery, expected_identity=recovery_identity,
                                                          cancelled=cancelled)
            draft = _validate_recovery(value, project)
            admitted['studio/project.json.recovery.json'] = (recovery_identity, recovery_digest)
        documents = (project, draft)
        if (isinstance(project.get('source_reference'), dict)
                and project['source_reference'].get('kind') == 'book-audio-part'):
            raise ValueError('Use complete library backup for a source-bound book batch; its retained plan and original belong together.')
        paths = _inventory(source, root, include_cache=include_cache, include_audio=include_audio,
                           file_budget=file_budget, cancelled=cancelled, documents=documents)
        if len(paths) > file_budget:
            raise ValueError('The project exceeds the configured snapshot file budget.')
        before = {}
        for name, path in paths.items():
            check_cancelled(cancelled)
            before[name] = file_identity(_safe(path))
        if any(before.get(name) != identity for name, (identity, _) in admitted.items()):
            raise ValueError('The project or recovery metadata changed during snapshot admission.')
        total = sum(info[2] for info in before.values())
        if total > byte_budget:
            raise ValueError('The project exceeds the configured snapshot byte budget.')
        # ZIP_STORED keeps memory bounded and avoids spending hours compressing
        # already compressed audio. Its space requirement is predictable.
        if shutil.disk_usage(target.parent).free < total + len(paths) * 1024 + 1024 * 1024:
            raise OSError('There is not enough free space for this project snapshot.')
        parent_identity = file_identity(_safe(target.parent, directory=True))[:2]
        fd, temporary = tempfile.mkstemp(prefix='.audio-snapshot-', dir=target.parent)
        stage = Path(temporary)
        records = []
        native_stamps = {}
        owner = None
        primary = None
        try:
            # Keep ownership of the ZIP descriptor if wrapping the stream fails.
            with _close_stage_resource(fd, label='Staging descriptor', close=os.close):
                info = os.fstat(fd)
                owner = (info.st_dev, info.st_ino)
                with _close_stage_resource(os.fdopen(fd, 'w+b', closefd=False),
                        label='Staging stream') as staged_stream:
                    with _close_stage_resource(
                        zipfile.ZipFile(staged_stream, 'w', compression=zipfile.ZIP_STORED, allowZip64=True),
                        label='Snapshot archive') as archive:
                        for number, (name, path) in enumerate(sorted(paths.items()), 1):
                            check_cancelled(cancelled)
                            checksum, size = hashlib.sha256(), 0
                            with verified_reader(path, expected_identity=before[name]) as original, \
                                    _close_stage_resource(archive.open(name, 'w', force_zip64=True),
                                                          label='Snapshot member') as output:
                                if file_identity(os.fstat(original.fileno())) != before[name]:
                                    raise ValueError('A source file changed before the snapshot was read.')
                                native_before = stream_change_time(original)
                                while block := original.read(BLOCK):
                                    check_cancelled(cancelled)
                                    size += len(block)
                                    if size > before[name][2]:
                                        raise ValueError('A source file grew while the snapshot was being made.')
                                    checksum.update(block)
                                    output.write(block)
                                if (stream_change_time(original) != native_before
                                        or file_identity(os.fstat(original.fileno())) != before[name]):
                                    raise ValueError('A source file changed while the snapshot was being made.')
                            if size != before[name][2] or file_identity(_safe(path)) != before[name]:
                                raise ValueError('A source file changed while the snapshot was being made.')
                            digest = checksum.hexdigest()
                            if name in admitted and digest != admitted[name][1]:
                                raise ValueError('Snapshot metadata bytes changed after admission.')
                            # Ordinary Windows stat uses creation time. Retain the native
                            # change stamp from the verified copy for non-metadata members.
                            if native_before is not None and name not in admitted:
                                native_stamps[name] = native_before
                            records.append({'path': name, 'size': size, 'sha256': digest})
                            on_status(f'Snapshot: saved {number} of {len(paths)} files.')
                        current = _inventory(source, root, include_cache=include_cache, include_audio=include_audio,
                                             file_budget=file_budget, cancelled=cancelled, documents=documents)
                        if set(current) != set(paths):
                            raise ValueError('The project changed during its snapshot. Try again while it is idle.')
                        for name in paths:
                            check_cancelled(cancelled)
                            if file_identity(_safe(current[name])) != before[name]:
                                raise ValueError('The project changed during its snapshot. Try again while it is idle.')
                            if name in native_stamps:
                                with verified_reader(current[name], expected_identity=before[name]) as original:
                                    if stream_change_time(original) != native_stamps[name]:
                                        raise ValueError('A source file changed after it was read for the snapshot.')
                        for name, (identity, digest) in admitted.items():
                            if sha256_file(current[name], expected_identity=identity, cancelled=cancelled) != digest:
                                raise ValueError('Snapshot metadata bytes changed during the copy.')
                        check_cancelled(cancelled)
                        manifest = {'kind': 'audio-studio-snapshot', 'version': 1, 'project_id': project['project_id'],
                                    'files': records, 'total_bytes': total, 'include_cache': include_cache,
                                    'include_audio': include_audio,
                                    'limitations': ['Audio Studio project only; not a full research-library backup.',
                                        'API profiles, credentials, executable helpers and installed voice/music models are excluded.',
                                        'Only completed/cache files are copied. Interrupted working scratch files are excluded.']}
                        raw_manifest = _json(manifest)
                        if len(raw_manifest) > MANIFEST_BUDGET:
                            raise ValueError('Snapshot manifest exceeds its metadata budget.')
                        # Write manifest through the same owned-member close boundary.
                        info = zipfile.ZipInfo('manifest.json', date_time=time.localtime()[:6])
                        info.compress_type = zipfile.ZIP_STORED
                        info.external_attr = 0o600 << 16
                        info.file_size = len(raw_manifest)
                        with _close_stage_resource(archive.open(info, 'w'),
                                                   label='Snapshot manifest') as output:
                            output.write(raw_manifest)
            identity = _verify_written_snapshot(stage, owner, records, raw_manifest, cancelled=cancelled)
            # Finish ZIP closing/readback and the last mutation-capable Stop
            # callback before settling source contents. Native timestamps can
            # coincide after a real write, so re-read the copied receipts with
            # the existing bounded reader, one source handle at a time.
            check_cancelled(cancelled)
            current = _inventory(source, root, include_cache=include_cache, include_audio=include_audio,
                                 file_budget=file_budget, cancelled=content_cancelled, documents=documents)
            if set(current) != set(paths):
                raise ValueError('The project changed during its snapshot. Try again while it is idle.')
            for record in records:
                name = record['path']
                if sha256_file(current[name], expected_identity=before[name],
                               expected_change_time=native_stamps.get(name),
                               cancelled=content_cancelled) != record['sha256']:
                    raise ValueError('A source file changed after it was read for the snapshot.')
            if file_identity(_safe(target.parent, directory=True))[:2] != parent_identity:
                raise ValueError('The snapshot destination folder changed.')
            # Only the pure Stop query may run after source contents settle.
            publish_noreplace(stage, target, cancelled=content_cancelled,
                              expected_stage_identity=identity, expected_parent_identity=parent_identity)
            return {'snapshot': str(target), 'files': len(records), 'bytes': total,
                    'project_id': project['project_id'], 'limitations': manifest['limitations']}
        except BaseException as error:
            primary = error
            raise
        finally:
            _finish_owned_stage(stage, owner, parent_identity, primary)


def _archive_manifest(archive, *, byte_budget, file_budget, cancelled=lambda: False):
    check_cancelled(cancelled)
    infos = archive.infolist()
    if len(infos) > file_budget + 1:
        raise ValueError('The snapshot exceeds the configured file budget.')
    names, folded_names = set(), set()
    for info in infos:
        check_cancelled(cancelled)
        name = info.filename
        folded_name = name.casefold()
        if info.orig_filename != name or '\x00' in name or folded_name in folded_names:
            raise ValueError('The snapshot contains duplicate or ambiguous paths.')
        names.add(name)
        folded_names.add(folded_name)
        mode = (info.external_attr >> 16) & 0xFFFF
        if (info.is_dir() or info.flag_bits & 1 or (stat.S_IFMT(mode) not in (0, stat.S_IFREG))
                or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
            raise ValueError('Linked, encrypted or unsupported snapshot entries are not accepted.')
    if 'manifest.json' not in names:
        raise ValueError('The snapshot contains duplicate or ambiguous paths.')
    check_cancelled(cancelled)
    manifest_info = archive.getinfo('manifest.json')
    if manifest_info.file_size > MANIFEST_BUDGET:
        raise ValueError('Snapshot manifest exceeds its metadata budget.')
    with _close_stage_resource(archive.open(manifest_info), label='Restore manifest reader') as stream:
        raw = _read_exact_metadata(stream, manifest_info.file_size, cancelled=cancelled,
                                   message='Snapshot manifest size changed during reading.')
    check_cancelled(cancelled)
    value = decode_json(raw.decode('utf-8'))
    check_cancelled(cancelled)
    keys = {'kind', 'version', 'project_id', 'files', 'total_bytes', 'include_cache', 'include_audio', 'limitations'}
    if (type(value) is not dict or set(value) != keys or value['kind'] != 'audio-studio-snapshot'
            or type(value['version']) is not int or value['version'] != 1 or type(value['files']) is not list
            or type(value['total_bytes']) is not int or value['total_bytes'] < 0
            or type(value['include_cache']) is not bool or type(value['include_audio']) is not bool
            or not isinstance(value['project_id'], str) or not re.fullmatch('[0-9a-f]{32}', value['project_id'])
            or type(value['limitations']) is not list
            or len(value['files']) > file_budget):
        raise ValueError('Unsupported Audio Studio snapshot manifest.')
    for limitation in value['limitations']:
        check_cancelled(cancelled)
        if not isinstance(limitation, str):
            raise ValueError('Unsupported Audio Studio snapshot manifest.')
    if value['total_bytes'] > byte_budget:
        raise ValueError('Snapshot contents, byte budget or manifest do not agree.')
    expected, folded, total = {}, set(), 0
    for record in value['files']:
        check_cancelled(cancelled)
        if (type(record) is not dict or set(record) != {'path', 'size', 'sha256'}
                or type(record['size']) is not int or record['size'] < 0
                or not isinstance(record['sha256'], str) or not re.fullmatch(_HEX, record['sha256'])):
            raise ValueError('Invalid snapshot file record.')
        name = _member(record['path'])
        if ((name.startswith('audio/cache/') and not value['include_cache'])
                or (name.startswith('audio/renders/') and not value['include_audio'])):
            raise ValueError('Snapshot contents contradict its inclusion flags.')
        if name.casefold() in folded:
            raise ValueError('Duplicate snapshot file record.')
        folded.add(name.casefold())
        expected[name] = record
        total += record['size']
        if total > byte_budget or total > value['total_bytes']:
            raise ValueError('Snapshot contents, byte budget or manifest do not agree.')
    if (names != set(expected) | {'manifest.json'} or 'studio/project.json' not in expected
            or total != value['total_bytes']):
        raise ValueError('Snapshot contents, byte budget or manifest do not agree.')
    for name, record in expected.items():
        check_cancelled(cancelled)
        if archive.getinfo(name).file_size != record['size']:
            raise ValueError('Snapshot member size does not match its manifest.')
    check_cancelled(cancelled)
    return value, expected


def _verify_restore_tree(root, expected, *, cancelled):
    """Re-attest actual staged bytes and exact inventory, not just ZIP reads."""
    remaining = {'project/' + name: value for name, value in expected.items()}
    directories = {'project', 'project/audio'}  # Empty managed audio root is intentional.
    for name in remaining:
        check_cancelled(cancelled)
        directories.update(str(parent) for parent in PurePosixPath(name).parents if str(parent) != '.')
    # Flush only declared directories; never descend through unexpected entries.
    for name in sorted(directories, key=lambda value: value.count('/'), reverse=True):
        check_cancelled(cancelled)
        directory = root.joinpath(*name.split('/'))
        _safe(directory, directory=True)
        _sync_directory(directory)
    observed, pending = {}, [root]
    native_stamps = {}

    def native_stamp(path, identity):
        # Ordinary Windows stat uses creation time, not native change time.
        # Capture before hashing, then retain it through the final callbacks.
        if os.name == 'nt':
            with verified_reader(path, expected_identity=identity) as stream:
                return stream_change_time(stream)
        return None

    while pending:
        check_cancelled(cancelled)
        directory = pending.pop()
        observed[directory] = (True, _replacement_identity(_safe(directory, directory=True)))
        with _close_stage_resource(os.scandir(directory), label='Audio restore inventory') as entries:
            for entry in entries:
                check_cancelled(cancelled)
                path = Path(entry.path)
                name = path.relative_to(root).as_posix()
                if name in directories:
                    _safe(path, directory=True)
                    directories.remove(name)
                    pending.append(path)
                elif name in remaining:
                    size, digest = remaining.pop(name)
                    info = _safe(path)
                    native_stamps[path] = native_stamp(path, file_identity(info))
                    if (info.st_size != size or sha256_file(path, cancelled=cancelled,
                            expected_identity=file_identity(info)) != digest):
                        raise ValueError('Restored snapshot file differs from its expected checksum.')
                    observed[path] = (False, _replacement_identity(info))
                else:
                    raise ValueError('Restored snapshot contains an undeclared staging entry.')
    if remaining or directories:
        raise ValueError('Restored snapshot is missing a declared staging entry.')
    # Detect ordinary replacements or in-place changes while later entries were read.
    for path, (directory, admitted) in observed.items():
        check_cancelled(cancelled)
        if _replacement_identity(_safe(path, directory=directory)) != admitted:
            raise ValueError('Restored snapshot tree changed during verification.')
    children = {path: set() for path, (directory, _) in observed.items() if directory}
    for path in observed:
        if path != root:
            children[path.parent].add(path.name)

    def require_admitted_tree():
        # A later Stop callback can edit a file whose identity was already
        # checked. Do not dispatch callbacks inside this final metadata pass.
        for path, (directory, admitted) in observed.items():
            info = _safe(path, directory=directory)
            if _replacement_identity(info) != admitted:
                raise ValueError('Restored snapshot tree changed during verification.')
            if directory:
                # Directory timestamps can be restored by a late writer.
                # Compare exact immediate names, bounded by the admitted set.
                unseen = children[path].copy()
                with _close_stage_resource(os.scandir(path), label='Audio restore settlement') as entries:
                    for entry in entries:
                        if entry.name not in unseen:
                            raise ValueError('Restored snapshot tree changed during verification.')
                        unseen.remove(entry.name)
                if unseen:
                    raise ValueError('Restored snapshot tree changed during verification.')
            elif native_stamp(path, file_identity(info)) != native_stamps[path]:
                raise ValueError('Restored snapshot tree changed during verification.')

    require_admitted_tree()
    return observed[root][1], require_admitted_tree


def restore_project(snapshot, destination, *, byte_budget=DEFAULT_BYTE_BUDGET,
                    file_budget=DEFAULT_FILE_BUDGET, cancelled=lambda: False,
                    on_status=lambda message: None):
    """Verify every byte, then restore into a newly claimed destination folder.

    The destination contains one ``project`` directory published after complete
    verification. The saved output path and compatible recovery baseline are
    relocated; original hashes remain in ``restore-manifest.json``.
    """
    _budget(byte_budget, file_budget)
    source, target = _local(snapshot), _local(destination)
    source_identity = file_identity(_safe(source))
    _safe(target.parent, directory=True)
    if target.exists() or target.is_symlink():
        raise FileExistsError('Restore requires a new destination folder.')
    if source.is_relative_to(target):
        raise ValueError('The restore destination cannot contain its source snapshot.')
    parent_id = file_identity(_safe(target.parent, directory=True))[:2]
    check_cancelled(cancelled)
    with _close_stage_resource(tempfile.TemporaryDirectory(prefix='.audio-restore-', dir=target.parent),
                               label='Audio restore stage', close=lambda directory: directory.cleanup()) as directory:
        temporary = directory.name
        stage = Path(temporary) / 'project'
        stage.mkdir(mode=0o700)
        with verified_reader(source, expected_identity=source_identity) as snapshot_stream, \
                _close_stage_resource(zipfile.ZipFile(snapshot_stream, 'r'), label='Restore snapshot ZIP') as archive:
            manifest, records = _archive_manifest(archive, byte_budget=byte_budget, file_budget=file_budget,
                                                  cancelled=cancelled)
            if shutil.disk_usage(target.parent).free < manifest['total_bytes'] + 1024 * 1024:
                raise OSError('There is not enough free space to restore the project.')
            for number, (name, record) in enumerate(sorted(records.items()), 1):
                check_cancelled(cancelled)
                path = stage.joinpath(*name.split('/'))
                path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                checksum, size = hashlib.sha256(), 0
                with _close_stage_resource(archive.open(name), label='Restore member reader') as incoming, \
                        _close_stage_resource(path.open('xb'), label='Restore member writer') as output:
                    while block := incoming.read(BLOCK):
                        check_cancelled(cancelled)
                        size += len(block)
                        if size > record['size']:
                            raise ValueError('A snapshot member exceeded its declared size.')
                        checksum.update(block)
                        output.write(block)
                    output.flush()
                    os.fsync(output.fileno())
                if size != record['size'] or checksum.hexdigest() != record['sha256']:
                    raise ValueError('A snapshot file failed its SHA256 integrity check.')
                on_status(f'Restore: verified {number} of {len(records)} files.')
        project_path = stage / 'studio' / 'project.json'
        old_hash = records['studio/project.json']['sha256']
        project = _studio(_read_json(project_path, expected_sha256=old_hash, cancelled=cancelled))
        if project['project_id'] != manifest['project_id']:
            raise ValueError('The snapshot project identity does not match its manifest.')
        recovery = project_path.with_name(project_path.name + '.recovery.json')
        recovery_name = 'studio/project.json.recovery.json'
        value = None
        if recovery_name in records:
            value = _read_recovery(recovery, project, cancelled=cancelled,
                                   expected_sha256=records[recovery_name]['sha256'])
        elif recovery.exists() or recovery.is_symlink():
            raise ValueError('Unexpected recovery draft outside the snapshot manifest.')
        assets = _input_assets_from_projects(project, value, stage / 'audio', strict=True,
                                             file_budget=file_budget, cancelled=cancelled)
        from .clip_consolidation import is_receipt_name
        expected_inputs = {name for name in records if name.startswith('audio/assets/')
            or name == 'audio/legacy-playback-queue.json'
            or (name.startswith('audio/') and name.count('/') == 1
                and is_receipt_name(name[6:]))}
        if set(assets) != expected_inputs:
            raise ValueError('The snapshot sound inputs do not match its saved and recovery scripts.')
        output_root = target / 'project' / 'audio'
        (stage / 'audio').mkdir(exist_ok=True)
        expected = {name: (record['size'], record['sha256']) for name, record in records.items()}
        project['output_dir'] = str(output_root)
        relocated = _json(project)
        _safe(project_path)
        with _close_stage_resource(project_path.open('wb'), label='Restore relocated project') as stream:
            stream.write(relocated)
        expected['studio/project.json'] = (len(relocated), hashlib.sha256(relocated).hexdigest())
        recovery_relocated = False
        if value is not None:
            if value['base_sha256'] == old_hash:
                value['base_sha256'] = hashlib.sha256(relocated).hexdigest()
                value['project']['output_dir'] = str(output_root)
                recovery_bytes = _json(value)
                _safe(recovery)
                with _close_stage_resource(recovery.open('wb'), label='Restore relocated recovery') as stream:
                    stream.write(recovery_bytes)
                expected[recovery_name] = (len(recovery_bytes), hashlib.sha256(recovery_bytes).hexdigest())
                recovery_relocated = True
        restored_manifest = {'kind': 'audio-studio-restored-snapshot', 'version': 1,
                             'source_manifest': manifest, 'output_folder_relocated': True,
                             'recovery_relocated': recovery_relocated,
                             'project_sha256': hashlib.sha256(relocated).hexdigest()}
        receipt_path = stage / 'restore-manifest.json'
        receipt_bytes = _json(restored_manifest)
        with _close_stage_resource(receipt_path.open('xb'), label='Restore receipt writer') as receipt:
            receipt.write(receipt_bytes)
        expected['restore-manifest.json'] = (len(receipt_bytes), hashlib.sha256(receipt_bytes).hexdigest())
        changed_files = [project_path, receipt_path]
        if recovery_relocated:
            changed_files.append(recovery)
        for changed in changed_files:
            _safe(changed)
            # These are our newly written staging files, not original inputs.
            # Use update mode so Windows can durably flush the relocated state.
            with _close_stage_resource(changed.open('r+b'), label='Restore relocated file sync') as stream:
                os.fsync(stream.fileno())
        stage_identity, require_admitted_tree = _verify_restore_tree(
            Path(temporary), expected, cancelled=cancelled)

        def publication_cancelled():
            # Root identity alone cannot detect an edited nested file.
            check_cancelled(cancelled)
            require_admitted_tree()
            return False
        if file_identity(_safe(target.parent, directory=True))[:2] != parent_id:
            raise ValueError('The restore destination parent changed.')
        # The private temporary directory already contains the complete
        # project tree. Publish it in one no-replace move, avoiding an empty
        # destination left by a crash between reservation and publication.
        publish_noreplace(Path(temporary), target, cancelled=publication_cancelled,
                          expected_stage_identity=stage_identity, expected_parent_identity=parent_id)
    return {'directory': str(target / 'project'), 'project_file': str(target / 'project' / 'studio' / 'project.json'),
            'project_dir': str(output_root), 'files': len(records), 'bytes': manifest['total_bytes'],
            'recovery_relocated': recovery_relocated, 'limitations': manifest['limitations']}
