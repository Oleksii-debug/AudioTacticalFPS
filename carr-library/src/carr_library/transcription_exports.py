"""Independent, new-only exports of already verified retained transcripts.

No runtime or original source path is opened. Publication is a single owned
directory move; the receipt records saved inference, never a new model run.
"""
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
import os
import shutil
import tempfile
from uuid import uuid4

from .audio import jobs
from .audio.model_manifest import digest_file, local_path
from .audio.paths import filename_component
from .backup_files import optional_present
from .operations import ResourceBroker, ResourceLease, ResourceRequest
from .transcription_state import DIRECTORY, MAX_JSON_BYTES, check_cancelled, content_hash, relative_path, regular

FORMATS = ('txt', 'srt', 'vtt', 'json')
SCHEMA = 'carr-transcription-export/1'


class PublishedExportError(OSError):
    """The complete directory was moved, but durability is not confirmed."""
    def __init__(self, destination):
        self.destination = Path(destination)
        super().__init__('The transcript export was published but its directory sync failed. '
                         'Keep the destination for verification; do not retry over it.')


def _directory_identity(path):
    info = jobs.checked_directory(path).stat()
    return info.st_dev, info.st_ino


def _verify_stage_inventory(stage, rows, identities, stopping):
    """Admit only the exact receipt and declared transcript tree, without following links."""
    expected = {(): {'files': True, 'transcription-export.json': False}, ('files',): {}}
    for row in rows:
        stopping()
        parts = ('files', *relative_path(row['path']).parts)
        for i, name in enumerate(parts):
            children = expected.setdefault(parts[:i], {})
            is_directory = i < len(parts) - 1
            if name in children and children[name] != is_directory:
                raise ValueError('The declared transcript export tree is ambiguous.')
            children[name] = is_directory
    for parts, children in expected.items():
        stopping()
        directory = jobs.checked_directory(stage.joinpath(*parts))
        remaining = set(children)
        with jobs._close_stage_resource(os.scandir(directory),
                                        label='Transcription export inventory',
                                        cleanup_failure_check=stopping) as entries:
            for entry in entries:
                stopping()
                if entry.name not in remaining:
                    raise ValueError('The staged transcription export contains an unexpected entry.')
                remaining.remove(entry.name)
                path = directory / entry.name
                if children[entry.name]:
                    jobs.checked_directory(path)
                else:
                    if jobs.file_identity(regular(path)) != identities[(*parts, entry.name)]:
                        raise ValueError('A staged transcription file changed before publication.')
        if remaining:
            raise ValueError('The staged transcription export is missing a declared entry.')
    stopping()


def _verify_stage_contents(stage, rows, identities, receipt_sha256, observed_cancelled):
    """Seal accepted bytes after the last caller observer, retaining owned Stop."""
    def stopping():
        check_cancelled(observed_cancelled)
        return False

    for row in rows:
        stopping()
        path = stage.joinpath('files', *relative_path(row['path']).parts)
        if (regular(path).st_size != row['bytes']
                or digest_file(path, max_bytes=row['bytes'], cancelled=observed_cancelled) != row['sha256']):
            raise ValueError('A staged transcript changed before publication.')
    raw = jobs.read_json_bytes(stage / 'transcription-export.json', limit=MAX_JSON_BYTES)
    if sha256(raw).hexdigest() != receipt_sha256:
        raise ValueError('The staged transcription receipt changed before publication.')
    # This second traversal calls only the owned-state reader, never external
    # UI/caller code after an already checked file or directory.
    _verify_stage_inventory(stage, rows, identities, stopping)


def export_results(service, identity, destination, *, formats=None, expected_completion_sha256=None, cancelled=lambda: False):
    """Copy exact accepted formats under current job/worker guards, in bounded blocks."""
    check_cancelled(cancelled)
    if expected_completion_sha256 is not None:
        content_hash(expected_completion_sha256)
    chosen = None
    if formats is not None:
        selected = []
        for value in formats:
            check_cancelled(cancelled)
            if type(value) is not str or value not in FORMATS or value in selected:
                raise ValueError('Choose distinct saved TXT, SRT, VTT or JSON formats.')
            selected.append(value)
        check_cancelled(cancelled)
        if not selected:
            raise ValueError('Choose distinct saved TXT, SRT, VTT or JSON formats.')
        chosen = tuple(selected)
    destination = local_path(destination, must_exist=False)
    filename_component(destination.name)
    parent = jobs.checked_directory(destination.parent)
    parent_identity = _directory_identity(parent)
    root = jobs.checked_directory(service.library_root)
    if destination.is_relative_to(root) or root.is_relative_to(destination):
        raise ValueError('Choose a new export directory outside the private library.')
    if optional_present(destination):
        raise FileExistsError('Choose a new export directory; existing files are never replaced.')
    job = service._job(identity)
    stage = None
    stage_identity = None
    published = False
    result = None
    warning = None

    def published_export_exists():
        if published or result is not None:
            return True
        if stage is None or stage_identity is None:
            return False
        try:
            return (not optional_present(stage)
                    and optional_present(destination)
                    and _directory_identity(destination) == stage_identity)
        except Exception:
            return False

    def note_published_export(error):
        note = 'The transcript export is already published; retain the destination and verify it before retrying.'
        if note not in getattr(error, '__notes__', ()):
            error.add_note(note)

    try:
        # Match the supervisor's namespace -> job -> standalone-worker lock order.
        with jobs.project_lock(root / DIRECTORY), jobs.project_lock(job), ExitStack() as guards:
            guards.enter_context(jobs.project_lock(job / 'logs', lock_name='.worker-v5.lock'))
            # Recover under the locks already owned here. completed() would
            # otherwise try to acquire these non-reentrant locks a second time.
            from .transcription_service import _recover_archival
            _recover_archival(job, cancelled=cancelled)
            summary = service.completed(identity, cancelled=cancelled)
            if (expected_completion_sha256 is not None and
                    summary['completion_sha256'] != expected_completion_sha256):
                raise ValueError('The reviewed transcription changed. Verify the current outputs first.')
            rows = [dict(row) for row in summary['outputs'] if chosen is None or row['format'] in chosen]
            if not rows:
                raise ValueError('The saved completion contains none of the selected formats.')
            if chosen is not None and any(format not in {row['format'] for row in rows} for format in chosen):
                raise ValueError('A selected format is absent; export only formats in this saved completion.')
            amount = sum(row['bytes'] for row in rows)
            request = ResourceRequest(cpu_slots=1, memory_bytes=64 * 1024**2,
                disk_path=parent, disk_bytes=amount + 16 * 1024**2)
            broker = ResourceBroker.for_app(root, cancelled=cancelled)
            with broker.reserve(request, operation_id='document:' + uuid4().hex,
                                cancelled=cancelled, timeout=60) as lease:
                def stopping():
                    check_cancelled(cancelled)
                    lease.checkpoint()
                    if _directory_identity(parent) != parent_identity:
                        raise ValueError('The selected export parent changed after review.')
                    if stage is not None and _directory_identity(stage) != stage_identity:
                        raise ValueError('The owned export stage changed before publication.')
                    return False
                stopping()
                if (_directory_identity(parent) != parent_identity or optional_present(destination)):
                    raise ValueError('The selected export destination changed before copying.')
                stage = Path(tempfile.mkdtemp(prefix='.transcription-export-', dir=parent))
                stage_identity = _directory_identity(stage)
                primary = None
                try:
                    staged_identities = {}
                    originals = jobs.checked_directory(summary['results_root'])
                    for row in rows:
                        stopping()
                        parts = relative_path(row['path']).parts
                        source = originals.joinpath(*parts)
                        captured = jobs.file_identity(regular(source))
                        target = stage.joinpath('files', *parts)
                        jobs.checked_directory(target.parent, create=True)
                        jobs.publish_new(source, target, expected_identity=captured, cancelled=stopping)
                        copied = jobs.file_identity(regular(target))
                        if (copied[2] != row['bytes']
                                or digest_file(target, max_bytes=row['bytes'], cancelled=stopping) != row['sha256']
                                or jobs.file_identity(regular(target)) != copied):
                            raise ValueError('A transcript changed after its completion was checked.')
                        staged_identities[('files', *parts)] = copied
                    receipt = dict(schema=SCHEMA, job_id=identity, protocol=summary['protocol'],
                        run_id=summary['run_id'], completion_sha256=summary['completion_sha256'],
                        job_config_sha256=summary['job_config_sha256'],
                        runtime_manifest_sha256=summary['runtime_manifest_sha256'],
                        model_sha256=summary['model_sha256'], historical=True,
                        runtime_current_verified=False, outputs=rows)
                    receipt_path = stage / 'transcription-export.json'
                    jobs.atomic_json(receipt_path, receipt)
                    staged_identities[('transcription-export.json',)] = jobs.file_identity(regular(receipt_path))
                    receipt_sha256 = sha256(jobs.read_json_bytes(receipt_path, limit=MAX_JSON_BYTES)).hexdigest()
                    # Recheck source receipt/owned bytes while holding the same native guards.
                    after = service.completed(identity, cancelled=stopping)
                    if any(after.get(key) != summary.get(key) for key in
                           ('run_id', 'completion_sha256', 'job_config_sha256', 'protocol',
                            'runtime_manifest_sha256', 'model_sha256', 'results_root', 'outputs')):
                        raise ValueError('The accepted transcription changed during export.')
                    # A source recheck may be long. Revalidate the actual stage,
                    # not just the retained originals, before committing it.
                    for row in rows:
                        stopping()
                        target = stage.joinpath('files', *relative_path(row['path']).parts)
                        jobs.checked_directory(target.parent)
                        if (regular(target).st_size != row['bytes']
                                or digest_file(target, max_bytes=row['bytes'], cancelled=stopping) != row['sha256']):
                            raise ValueError('A staged transcript changed before publication.')
                    stopping()
                    if jobs.read_json(stage / 'transcription-export.json', limit=MAX_JSON_BYTES) != receipt:
                        raise ValueError('The staged transcription receipt changed before publication.')
                    if _directory_identity(parent) != parent_identity:
                        raise ValueError('The selected export directory changed during copying.')
                    stopping()
                    # The shared publisher calls this again after its final sync.
                    # Do not publish unlisted files or directories with the receipt.
                    # Legacy injected leases keep their outer checkpoint checks;
                    # the ordinary typed lease can also poll pure owned state.
                    observed_cancelled = (lease.observed_cancelled if type(lease) is ResourceLease else lambda: False)

                    def publish_stopping():
                        stopping()
                        _verify_stage_inventory(stage, rows, staged_identities, stopping)
                        stopping()
                        _verify_stage_contents(stage, rows, staged_identities, receipt_sha256, observed_cancelled)
                        return False

                    try:
                        jobs.publish_noreplace(stage, destination, cancelled=publish_stopping)
                    except BaseException as error:
                        # The shared publisher documents a possible post-move fsync failure.
                        # A retained directory is reported explicitly, never deleted or called cancelled.
                        if (not optional_present(stage) and optional_present(destination)
                                and _directory_identity(destination) == stage_identity):
                            published = True
                            if not isinstance(error, Exception):
                                note_published_export(error)
                                raise
                            raise PublishedExportError(destination) from error
                        raise
                    published = True
                    result = dict(status='complete', path=str(destination), job_id=identity,
                        completion_sha256=summary['completion_sha256'], files=len(rows),
                        historical=True, runtime_current_verified=False)
                except BaseException as error:
                    primary = error
                    raise
                finally:
                    try:
                        if stage is not None and optional_present(stage):
                            if _directory_identity(stage) != stage_identity:
                                raise ValueError('The owned export stage was replaced; preserve it for inspection.')
                            shutil.rmtree(stage)
                    except Exception as cleanup_error:
                        if primary is not None:
                            primary.add_note('The transcript export stage cleanup also failed; '
                                             'preserve it for inspection (' + type(cleanup_error).__name__ + ').')
                        elif published:
                            warning = 'The export is complete; an owned temporary directory needs cleanup.'
                        else:
                            raise
    except Exception as error:
        if result is None:
            if published_export_exists():
                note_published_export(error)
            raise
        warning = 'The export is complete; resource or temporary-file cleanup needs attention.'
    except BaseException as error:
        if published_export_exists():
            note_published_export(error)
        raise
    if warning:
        result['cleanup_warning'] = warning
    return result
