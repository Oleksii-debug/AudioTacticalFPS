"""Allowlisted assistant checkpoints for the existing complete-library backup.

Call while holding the application writer and assistant state guards. The complete
backup also locks jobs, borrowing only its own live same-process/thread execution
guard. Only durable publications are captured, with original permissions/paths.
"""
import os
from pathlib import Path
import re
import stat

from ..backup_files import optional_present
from .state import read_bytes, regular
from .validation import decode_state_json, validate_state_document
from . import templates as _templates


DIRECTORY = 'state/assistant'
MAX_JOBS = 1000
MAX_JOB_BYTES = 64 * 1024 * 1024
MAX_CONTROL_BYTES = 1024
MAX_SNAPSHOT_BYTES = 64 * 1024 * 1024
MAX_TOTAL_SNAPSHOT_BYTES = MAX_SNAPSHOT_BYTES + _templates.MAX_COLLECTION_BYTES
_DOCUMENT = re.compile(r'([0-9a-f]{32})(\.control)?\.json')
_TRANSIENT = re.compile(r'(?:\.state\.lock|[0-9a-f]{32}\.lock|\.[0-9a-f]{32}(?:\.control)?\.json\.[0-9a-f]{32}\.tmp)')


def is_state_path(relative):
    return (_templates.is_state_path(relative) or
            isinstance(relative, str) and relative.startswith(DIRECTORY + '/')
            and _DOCUMENT.fullmatch(relative[len(DIRECTORY) + 1:]) is not None)


def state_limit(relative):
    if not is_state_path(relative):
        raise ValueError('Unsupported assistant backup sidecar.')
    if _templates.is_state_path(relative):
        return _templates.MAX_TEMPLATE_BYTES
    return MAX_CONTROL_BYTES if relative.endswith('.control.json') else MAX_JOB_BYTES


def _directory(path):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
        raise ValueError('Assistant state needs ordinary local directories.')


def state_paths(root, *, cancelled=lambda: False):
    """Return a bounded inventory; do not silently omit unknown committed files."""
    root = Path(root)
    folder = root
    for part in DIRECTORY.split('/'):
        folder = folder / part
        if not optional_present(folder):
            return ()
        _directory(folder)
    paths, jobs, controls, total, entries = [], set(), set(), 0, 0
    with os.scandir(folder) as children:
        for child in children:
            path = Path(child.path)
            if cancelled():
                raise InterruptedError('Assistant checkpoint snapshot cancelled.')
            entries += 1
            if entries > MAX_JOBS * 4 + 16:
                raise ValueError('Assistant checkpoint directory exceeds its entry budget.')
            if path.name == 'templates':
                _directory(path)
                paths.extend(_templates.state_paths(root, cancelled=cancelled))
                continue
            # A disposable-looking name never permits following a link or
            # ignoring a directory inside this private namespace.
            info = regular(path)
            if _TRANSIENT.fullmatch(path.name):
                continue
            match = _DOCUMENT.fullmatch(path.name)
            if match is None:
                raise ValueError('Unexpected file in the assistant checkpoint directory.')
            relative = path.relative_to(root).as_posix()
            if not 0 < info.st_size <= state_limit(relative):
                raise ValueError('Assistant checkpoint exceeds its file budget.')
            total += info.st_size
            (controls if match[2] else jobs).add(match[1])
            if len(jobs) > MAX_JOBS or len(controls) > MAX_JOBS or total > MAX_SNAPSHOT_BYTES:
                raise ValueError('Assistant checkpoints exceed their snapshot budget.')
            paths.append(path)
    if controls - jobs:
        raise ValueError('Assistant control checkpoint has no saved job.')
    return tuple(sorted(paths))


def _workspace(db, workspace):
    if not isinstance(workspace, str) or not db.execute(
            'SELECT 1 FROM workspace WHERE id=?', (workspace,)).fetchone():
        raise ValueError('Assistant checkpoint workspace disagrees with the backup database.')


def _edition(db, workspace, edition, *, revision=None, asset=None, work=None):
    if not isinstance(edition, str):
        raise ValueError('Invalid source edition in assistant checkpoint.')
    row = db.execute('SELECT asset, work FROM catalog_edition WHERE workspace=? AND id=?',
                     (workspace, edition)).fetchone()
    if row is None or (asset is not None and row[0] != asset) or (work is not None and row[1] != work):
        raise ValueError('Assistant source edition disagrees with its approved workspace.')
    if revision is not None and (not isinstance(revision, str) or not db.execute('''
            SELECT 1 FROM revision r JOIN sealed s ON s.revision=r.id
            WHERE r.workspace=? AND r.edition=? AND r.id=? AND r.asset=?''',
            (workspace, edition, revision, row[0])).fetchone()):
        raise ValueError('Assistant source revision disagrees with the backup database.')


def _rows(value, name):
    rows = value.get(name)
    if type(rows) is not list or any(type(row) is not dict for row in rows):
        raise ValueError('Invalid assistant source-result inventory.')
    return rows


def validate_sources(db, record):
    """Check committed source identities; unexecuted requests stay requests.

    Archived workspaces and sealed historical revisions remain valid history.
    This never substitutes the active revision or promotes a saved result to a
    newly verified quotation. External inputs/outputs are not opened here.
    """
    workspace = record['workspace']
    if workspace is not None:
        _workspace(db, workspace)
    for step, checkpoint in zip(record['plan']['steps'], record['steps']):
        result = checkpoint['result']
        if result is None:
            continue
        tool = step['tool']
        if tool in ('topic.list', 'topic.create', 'topic.export'):
            from .topic_tools import validate_sources as validate_topic_sources
            validate_topic_sources(db, workspace, tool, result)
        elif tool == 'library.create':
            if result.get('workspace') != workspace or workspace is None:
                raise ValueError('Created-library result disagrees with its checkpoint.')
        elif tool == 'library.list':
            scoped = record['plan']['scope']['workspace_id']
            for row in _rows(result, 'libraries'):
                _workspace(db, row.get('id'))
                if scoped is not None and row['id'] != scoped:
                    raise ValueError('Assistant listed a library outside its approved scope.')
        elif tool == 'library.catalog':
            for row in _rows(result, 'books'):
                _edition(db, workspace, row.get('edition_id'), asset=row.get('asset'), work=row.get('work_id'))
        elif tool == 'library.search':
            for row in _rows(result, 'results'):
                if row.get('workspace') != workspace or not isinstance(row.get('revision'), str):
                    raise ValueError('Assistant search result is outside its approved source scope.')
                _edition(db, workspace, row.get('edition_id'), revision=row['revision'])
        elif tool.startswith('library.import'):
            editions = result.get('editions')
            if type(editions) is not list or result.get('batch_id') != checkpoint['intent'].get('batch'):
                raise ValueError('Assistant import result disagrees with its saved intent.')
            for edition in editions:
                _edition(db, workspace, edition)
        elif tool == 'reader.page':
            from ..citations.anchors import digest
            from ..reader.reading_state import ReadingLocation
            page = result.get('page')
            if (type(page) is not dict or result.get('quotation_authority') is not False
                    or type(page.get('location')) is not dict):
                raise ValueError('Invalid assistant reading result.')
            try:
                location = ReadingLocation(**page['location'])
            except (ValueError, TypeError) as error:
                raise ValueError('Invalid assistant reading location.') from error
            args = step['arguments']
            if (location.workspace != workspace or location.edition != args['edition']
                    or location.revision != args['revision'] or page.get('ordinal') != args['page']
                    or type(page.get('raw_text')) is not str or type(page.get('verified')) is not bool):
                raise ValueError('Assistant reading result changed its approved source.')
            _edition(db, workspace, location.edition, revision=location.revision,
                     asset=location.asset_sha256)
            row = db.execute('SELECT ordinal,physical,digest,raw FROM page WHERE revision=? AND ordinal=?',
                             (location.revision, page['ordinal'])).fetchone()
            metadata = db.execute('SELECT author,title,volume,edition_label FROM source_metadata '
                'WHERE workspace=? AND edition=? AND revision=?',
                (workspace, location.edition, location.revision)).fetchone()
            expected_metadata = None if metadata is None else dict(zip(
                ('author', 'title', 'volume', 'edition'), metadata))
            if (row is None or row[2] != location.text_sha256 or row[3] != page['raw_text']
                    or digest(page['raw_text']) != location.text_sha256
                    or location.kind != ('physical_page' if row[1] is not None else 'logical_segment')
                    or location.index != (row[1] if row[1] is not None else row[0])
                    or page.get('metadata') != expected_metadata):
                raise ValueError('Assistant reading bytes differ from their sealed historical source.')
        elif tool == 'evidence.search':
            if result.get('quotation_authority') is not False:
                raise ValueError('Assistant evidence discovery cannot grant quotation authority.')
            for hit in _rows(result, 'hits'):
                source = hit.get('source')
                if (type(source) is not dict or source.get('workspace') != workspace
                        or not isinstance(source.get('revision'), str)
                        or not isinstance(source.get('asset_sha256'), str)):
                    raise ValueError('Assistant evidence result is outside its approved source scope.')
                _edition(db, workspace, source.get('edition_id'), revision=source.get('revision'),
                         asset=source.get('asset_sha256'))
                saved = db.execute('SELECT checksum FROM research_evidence '
                    'WHERE workspace=? AND topic=? AND id=?',
                    (workspace, hit.get('topic'), hit.get('evidence'))).fetchone()
                if saved is None or saved[0] != hit.get('checksum'):
                    raise ValueError('Assistant evidence identity differs from its authenticated saved notebook entry.')
        elif tool == 'library.extract':
            if result.get('reading_copy') is not True or not isinstance(result.get('source_revision'), str):
                raise ValueError('Invalid assistant reading-copy source result.')
            _edition(db, workspace, step['arguments']['edition'], revision=result['source_revision'])


def validate_state_tree(db, root, *, cancelled=lambda: False):
    """Validate one document at a time; return no external file capabilities."""
    root = Path(root)
    template_names = set()
    for path in state_paths(root, cancelled=cancelled):
        relative = path.relative_to(root).as_posix()
        raw = read_bytes(path, maximum=state_limit(relative))
        if _templates.is_state_path(relative):
            value = _templates.validate_saved_template(relative, decode_state_json(raw))
            if value.name.casefold() in template_names:
                raise ValueError('Saved workflow templates must have distinct names.')
            template_names.add(value.name.casefold())
            continue
        value = validate_state_document(path.name, raw)
        if not path.name.endswith('.control.json'):
            validate_sources(db, value)
            from .models import Step
            from .transcription_tools import validate_retained_checkpoint
            for step, checkpoint in zip(value['plan']['steps'], value['steps']):
                if step['tool'] == 'audio.transcribe':
                    validate_retained_checkpoint(root, Step(step['tool'], step['arguments']),
                        value['plan']['scope'], checkpoint['intent'], cancelled=cancelled)
