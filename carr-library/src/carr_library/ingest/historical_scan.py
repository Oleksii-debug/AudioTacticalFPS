"""Pure validation of released lexical scan evidence; never a traversal owner."""
from hashlib import sha256
import json
import os
from pathlib import PurePosixPath, PureWindowsPath
import re

from .historical_identity import HistoricalImportBudget

MAX_FILES = 5000
MAX_SCAN_ENTRIES = 20000
MAX_ROOTS = 256
MAX_DEPTH = 64
MAX_BATCHES = 1000
MAX_CURSOR_BYTES = 2 * 1024**2
MAX_PAGE_BYTES = 8 * 1024**2
_SCAN_SCHEMA = 'carr-import-scan/1'
_CURSOR_KEYS = {'schema', 'roots', 'recursive', 'root_index', 'stack',
                'visited', 'planned', 'complete'}
_FRAME_KEYS = {'path', 'root', 'depth', 'identity', 'after'}
_ID = re.compile(r'[0-9a-f]{32}\Z')
_HASH = re.compile(r'[0-9a-f]{64}\Z')
_REFERENCE = re.compile(r'batch:([0-9a-f]{32}):([0-9a-f]{32})\Z')
_SCAN_KEYS = {'version', 'session_id', 'page', 'previous', 'next', 'start_sha256',
              'cursor', 'reason', 'limits', 'review_required', 'classification_complete'}
_REASONS = {'complete', 'files', 'entries', 'time', 'bytes', 'cancelled', 'admission'}


def _key(path):
    text = os.fspath(path)
    return text.casefold(), text

def _scan_json(value):
    import json
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')

def scan_cursor_digest(value):
    from hashlib import sha256
    return sha256(_scan_json(validate_scan_cursor(value))).hexdigest()

def _absolute_source(value):
    if type(value) is not str or not value or len(value) > 32768 or '\x00' in value:
        raise ValueError('Invalid saved scan source path.')
    path = PureWindowsPath(value) if PureWindowsPath(value).is_absolute() else PurePosixPath(value)
    if not path.is_absolute() or '..' in path.parts:
        raise ValueError('Invalid saved scan source path.')
    return path

def validate_scan_cursor(value):
    """Pure bounded schema validation; never inspect a saved external path."""
    if (type(value) is not dict or set(value) != _CURSOR_KEYS
            or value['schema'] != _SCAN_SCHEMA or type(value['recursive']) is not bool
            or type(value['roots']) is not list or not 1 <= len(value['roots']) <= MAX_ROOTS
            or type(value['stack']) is not list or len(value['stack']) > MAX_DEPTH
            or type(value['root_index']) is not int
            or not 0 <= value['root_index'] <= len(value['roots'])
            or type(value['complete']) is not bool
            or any(type(value[name]) is not int or not 0 <= value[name] < 2**63
                   for name in ('visited', 'planned'))
            or value['planned'] > value['visited']):
        raise ValueError('Invalid bounded import scan cursor.')
    roots = [_absolute_source(path) for path in value['roots']]
    if (len({os.path.normcase(str(path)) for path in roots}) != len(roots)
            or roots != sorted(roots, key=_key)):
        raise ValueError('Saved scan roots are duplicated or not in their reviewed order.')
    previous = None
    for frame in value['stack']:
        if type(frame) is not dict or set(frame) != _FRAME_KEYS:
            raise ValueError('Invalid saved scan directory frame.')
        path, root = _absolute_source(frame['path']), _absolute_source(frame['root'])
        if (type(frame['depth']) is not int or not 0 <= frame['depth'] < MAX_DEPTH
                or type(frame['identity']) is not list or len(frame['identity']) != 7
                or any(type(number) is not int or abs(number) > 2**64 for number in frame['identity'])
                or frame['after'] is not None and (type(frame['after']) is not str
                    or not frame['after'] or len(frame['after']) > 32768
                    or frame['after'] in ('.', '..') or '/' in frame['after'] or '\x00' in frame['after']
                    or type(path)(frame['after']).name != frame['after'])
                or value['root_index'] == 0 or root != roots[value['root_index'] - 1]
                or not path.is_relative_to(root) or frame['depth'] != len(path.relative_to(root).parts)):
            raise ValueError('Saved scan frame lost its exact selected-root binding.')
        if previous is None:
            if path != root or frame['depth'] != 0:
                raise ValueError('Saved scan stack lost its selected root.')
        elif path.parent != _absolute_source(previous['path']) or frame['depth'] != previous['depth'] + 1:
            raise ValueError('Saved scan stack is not a direct directory ancestry.')
        previous = frame
    if value['complete'] != (value['root_index'] == len(roots) and not value['stack']):
        raise ValueError('Saved scan completion differs from its remaining traversal.')
    if len(_scan_json(value)) > MAX_CURSOR_BYTES:
        raise ValueError('Saved scan cursor exceeds its metadata byte allowance.')
    return value

def scan_page_limits(*, max_files=1000, max_entries=MAX_SCAN_ENTRIES,
                     timeout=60, max_bytes=4 * 1024**2):
    import math
    if (type(max_files) is not int or not 1 <= max_files <= MAX_FILES
            or type(max_entries) is not int or not 1 <= max_entries <= MAX_SCAN_ENTRIES
            or type(timeout) not in (int, float) or not math.isfinite(timeout) or not .05 <= timeout <= 600
            or type(max_bytes) is not int or not 1024 <= max_bytes <= MAX_PAGE_BYTES):
        raise ValueError('Choose bounded scan-page file, entry, time and metadata allowances.')
    return {'max_files': max_files, 'max_entries': max_entries,
            'timeout': float(timeout), 'max_bytes': max_bytes}

def _copy(value):
    return json.loads(json.dumps(value, ensure_ascii=False, allow_nan=False))

def page_id(session_id, index):
    if (type(session_id) is not str or not _ID.fullmatch(session_id)
            or type(index) is not int or index < 0):
        raise ValueError('Invalid import scan page identity.')
    return session_id if index == 0 else sha256(
        ('carr-import-page/1:' + session_id + ':' + str(index)).encode('ascii')).hexdigest()[:32]

def reference(value):
    return _REFERENCE.fullmatch(value) if type(value) is str else None

def batch_shape(record, legacy_keys):
    return (type(record) is dict and type(record.get('version')) is int
            and (record['version'] == 1 and set(record) == legacy_keys
                 or record['version'] == 2 and set(record) == legacy_keys | {'scan'}
                 or record['version'] == 3 and set(record) == legacy_keys | {'scan', 'import_budget'}))

def validate_scan_metadata(record):
    """Validate data only, including after backup restore; never open scan roots."""
    if record['version'] == 1:
        return
    if record['version'] == 3:
        HistoricalImportBudget.from_dict(record['import_budget'])
    scan = record.get('scan')
    if (type(scan) is not dict or set(scan) != _SCAN_KEYS
            or type(scan['version']) is not int or scan['version'] != 1
            or type(scan['session_id']) is not str or not _ID.fullmatch(scan['session_id'])
            or type(scan['page']) is not int or not 0 <= scan['page'] < MAX_BATCHES
            or type(scan['start_sha256']) is not str or not _HASH.fullmatch(scan['start_sha256'])
            or type(scan['review_required']) is not bool
            or type(scan['classification_complete']) is not bool
            or type(scan['reason']) is not str or scan['reason'] not in _REASONS
            or type(scan['limits']) is not dict or set(scan['limits']) != {
                'max_files', 'max_entries', 'timeout', 'max_bytes'}):
        raise ValueError('Invalid bounded import scan page metadata.')
    limits = scan_page_limits(**scan['limits'])
    if limits != scan['limits'] or len(record['rows']) > limits['max_files']:
        raise ValueError('Import scan page differs from its saved resource allowances.')
    cursor = validate_scan_cursor(scan['cursor'])
    if cursor['recursive'] != record['recursive'] or record['batch_id'] != page_id(scan['session_id'], scan['page']):
        raise ValueError('Import scan page lost its exact queue or recursion binding.')
    previous = None if scan['page'] == 0 else page_id(scan['session_id'], scan['page'] - 1)
    following = None if cursor['complete'] else page_id(scan['session_id'], scan['page'] + 1)
    if scan['previous'] != previous or scan['next'] != following:
        raise ValueError('Import scan page predecessor/continuation identities disagree.')
    if cursor['complete'] != (scan['reason'] == 'complete'):
        raise ValueError('Import scan completion differs from its traversal.')
    if scan['page'] == 0:
        initial = dict(_copy(cursor), root_index=0, stack=[], visited=0, planned=0, complete=False)
        if scan['start_sha256'] != scan_cursor_digest(initial) or cursor['planned'] != len(record['rows']):
            raise ValueError('First import scan page lost its initial selection.')
    for row in record['rows']:
        duplicate = row.get('duplicate_of')
        target = reference(duplicate)
        if isinstance(duplicate, str) and duplicate.startswith('batch:'):
            if target is None or row['manifest'] is None:
                raise ValueError('Invalid exact cross-page duplicate reference.')

def validate_scan_link(parent, child):
    validate_scan_metadata(parent)
    validate_scan_metadata(child)
    if parent['version'] not in (2, 3) or child['version'] != parent['version']:
        raise ValueError('Import continuation needs two pages from the same saved scan.')
    before, after = parent['scan'], child['scan']
    if (after['previous'] != parent['batch_id'] or before['next'] != child['batch_id']
            or after['session_id'] != before['session_id'] or after['page'] != before['page'] + 1
            or after['start_sha256'] != scan_cursor_digest(before['cursor'])
            or any(child[key] != parent[key] for key in
                   ('workspace', 'data_dir', 'collections', 'recursive', 'config'))
            or child.get('import_budget') != parent.get('import_budget')
            or after['cursor']['roots'] != before['cursor']['roots']
            or after['cursor']['visited'] < before['cursor']['visited']
            or after['cursor']['planned'] != before['cursor']['planned'] + len(child['rows'])):
        raise ValueError('Import continuation differs from its preceding saved page.')

def validate_scan_relations(batches):
    """Pure backup relation check; row references never grant external reads."""
    for batch in batches.values():
        if batch['version'] not in (2, 3):
            continue
        validate_scan_metadata(batch)
        scan = batch['scan']
        if scan['previous'] is not None:
            parent = batches.get(scan['previous'])
            if parent is None:
                raise ValueError('A scan continuation is missing its preceding page.')
            validate_scan_link(parent, batch)
        for row in batch['rows']:
            target = reference(row['duplicate_of'])
            if target is None:
                continue
            prior = batches.get(target[1])
            if (prior is None or prior['version'] not in (2, 3)
                    or prior['scan']['session_id'] != scan['session_id']
                    or prior['scan']['page'] >= scan['page']
                    or any(prior[key] != batch[key] for key in
                           ('workspace', 'data_dir', 'collections', 'recursive', 'config'))
                    or prior.get('import_budget') != batch.get('import_budget')):
                raise ValueError('Cross-page duplicate belongs to another scan or scope.')
            original = next((item for item in prior['rows'] if item['row_id'] == target[2]), None)
            if original is None or original['manifest'] is None or original['manifest'] != row['manifest']:
                raise ValueError('Cross-page duplicate lost its exact planned original.')

