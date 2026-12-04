"""Portable original owned-runtime bytes within a reserved translation job.

Final stdout/stderr are retained once. Earlier observations use exact prefix
ranges only after a byte comparison; a changed prefix retains both originals
and cannot describe a completed runtime. These are evidence, not permission to
start an archived model or a semantic-accuracy assertion.
"""
from hashlib import sha256
import base64
import json
import re
from pathlib import PurePosixPath, PureWindowsPath

from .models import canonical
from . import translation_hymt3 as hy

SCHEMA = 'carr-hymt3-owned-runtime-originals/1'
MAX_LOG_BYTES = 4 * 1024**2
MAX_OBSERVED_LOG_BYTES = MAX_LOG_BYTES + 1
MAX_METADATA_BYTES = 512 * 1024
MAX_READINESS_BYTES = 128 * 1024
MAX_RUNTIME_BYTES = 24 * 1024**2
RESERVATION_OVERHEAD = len(canonical({'originals': None, 'padding': ''}).encode('utf-8')) - 4
MAX_RECORD_BYTES = MAX_RUNTIME_BYTES - RESERVATION_OVERHEAD
KINDS = ('stdout', 'stderr')


def encoded(value):
    raw = canonical(value).encode('utf-8', errors='strict')
    if len(raw) > MAX_RECORD_BYTES:
        raise ValueError('The original runtime evidence exceeds its reserved job allowance.')
    return raw


def _hash(value):
    if type(value) is not str or not re.fullmatch('[0-9a-f]{64}', value):
        raise ValueError('Invalid original runtime byte digest.')


def original(raw, *, complete):
    if type(raw) is not bytes or len(raw) > MAX_OBSERVED_LOG_BYTES or type(complete) is not bool:
        raise ValueError('Invalid bounded original runtime bytes.')
    if complete and len(raw) > MAX_LOG_BYTES:
        raise ValueError('An over-limit runtime log cannot be described as complete.')
    return dict(bytes=len(raw), sha256=sha256(raw).hexdigest(),
                base64=base64.b64encode(raw).decode('ascii'), complete=complete)


def bytes_from(value):
    if (type(value) is not dict or set(value) != {'bytes', 'sha256', 'base64', 'complete'}
            or type(value['bytes']) is not int or not 0 <= value['bytes'] <= MAX_OBSERVED_LOG_BYTES
            or type(value['complete']) is not bool or type(value['base64']) is not str
            or len(value['base64']) != 4 * ((value['bytes'] + 2) // 3)
            or value['complete'] and value['bytes'] > MAX_LOG_BYTES):
        raise ValueError('Invalid retained runtime-log original.')
    _hash(value['sha256'])
    try:
        raw = base64.b64decode(value['base64'], validate=True)
    except (ValueError, TypeError) as exc:
        raise ValueError('Invalid runtime-log base64.') from exc
    if (len(raw) != value['bytes'] or sha256(raw).hexdigest() != value['sha256']
            or base64.b64encode(raw).decode('ascii') != value['base64']):
        raise ValueError('The retained runtime-log original changed.')
    return raw


def initial(identity, binding, evidence_directory):
    if type(identity) is not str or not re.fullmatch('[0-9a-f]{32}', identity):
        raise ValueError('Invalid owned-runtime attempt identity.')
    return {'schema': SCHEMA, 'id': identity, 'binding': hy.runtime_binding(binding),
            'evidence_directory': evidence_directory,
            'protocol': hy.wire.PROTOCOL, 'recipe': hy.wire.BASELINE_RECIPE,
            'status': 'PENDING', 'metadata': {}, 'streams': dict.fromkeys(KINDS),
            'before': dict.fromkeys(KINDS), 'readiness': {'health': None, 'models': None}, 'failure': None}


def completed(record, *, metadata, before, final, readiness=None, failure=None):
    """Record available originals even when a read, cap or prefix check failed."""
    validate(record)
    if record['status'] != 'PENDING':
        raise ValueError('Runtime originals can only settle their exact pending attempt once.')
    if type(metadata) is not dict or len(canonical(metadata).encode('utf-8')) > MAX_METADATA_BYTES:
        raise ValueError('The owned-runtime metadata exceeds its fixed allowance.')
    if type(before) is not dict or type(final) is not dict or set(before) != set(KINDS) or set(final) != set(KINDS):
        raise ValueError('Require both original owned standard streams.')
    result = json.loads(canonical(record))
    result['metadata'] = json.loads(canonical(metadata))
    result['readiness'] = json.loads(canonical(readiness or {'health': None, 'models': None}))
    problems = []
    if any(value is None or value.get('complete') is not True for value in result['readiness'].values()):
        problems.append('IncompleteReadinessOriginals')
    for kind in KINDS:
        last, early = final[kind], before[kind]
        result['streams'][kind] = None if last is None else json.loads(canonical(last))
        if last is not None:
            last_raw = bytes_from(last)
            if not last['complete']:
                problems.append('IncompleteFinalLog')
        else:
            last_raw = None
            problems.append('AbsentFinalLog')
        if early is None:
            result['before'][kind] = None
            problems.append('AbsentLoadedSnapshot')
        else:
            early_raw = bytes_from(early)
            if last_raw is not None and last_raw.startswith(early_raw):
                result['before'][kind] = {'kind': 'prefix', 'bytes': len(early_raw),
                    'sha256': sha256(early_raw).hexdigest(), 'complete': early['complete']}
            else:
                result['before'][kind] = {'kind': 'separate', 'original': json.loads(canonical(early))}
                problems.append('LoadedSnapshotPrefixChanged')
            if not early['complete']:
                problems.append('IncompleteLoadedSnapshot')
    if failure is not None and (type(failure) is not str or not re.fullmatch('[A-Za-z_][A-Za-z_0-9]{0,127}', failure)):
        raise ValueError('Retain only a bounded failure type in a runtime receipt.')
    result['failure'] = failure or (problems[0] if problems else None)
    closed = (not problems and metadata.get('cleanup_errors') == []
        and all(metadata.get(key) is True for key in
            ('assets_rechecked', 'input_readers_closed', 'source_readers_closed', 'owned_family_settled')))
    result['status'] = ('STOPPED' if closed and metadata.get('caller_failure') is True
                        and failure in ('InterruptedError', 'ResourceCancelled')
                        else 'CLOSED_WITH_CALLER_FAILURE' if closed and failure is not None
                        and metadata.get('caller_failure') is True
                        else 'FAILED' if result['failure'] is not None else 'COMPLETE')
    validate(result)
    return result


def snapshot(record, kind):
    if kind not in KINDS:
        raise ValueError('Unknown runtime standard stream.')
    row = record['before'][kind]
    if row is None:
        return None
    if row['kind'] == 'separate':
        return bytes_from(row['original'])
    final = bytes_from(record['streams'][kind])
    raw = final[:row['bytes']]
    if len(raw) != row['bytes'] or sha256(raw).hexdigest() != row['sha256']:
        raise ValueError('The earlier loaded-token byte range changed.')
    return raw


def validate(record):
    keys = {'schema', 'id', 'binding', 'evidence_directory', 'protocol', 'recipe', 'status',
            'metadata', 'streams', 'before', 'readiness', 'failure'}
    if (type(record) is not dict or set(record) != keys or record['schema'] != SCHEMA
            or type(record['id']) is not str or not re.fullmatch('[0-9a-f]{32}', record['id'])
            or record['protocol'] != hy.wire.PROTOCOL or record['recipe'] != hy.wire.BASELINE_RECIPE
            or record['status'] not in ('PENDING', 'COMPLETE', 'STOPPED', 'CLOSED_WITH_CALLER_FAILURE', 'FAILED')
            or type(record['metadata']) is not dict
            or len(canonical(record['metadata']).encode('utf-8')) > MAX_METADATA_BYTES):
        raise ValueError('Invalid portable owned-runtime evidence.')
    hy.runtime_binding(record['binding'])
    directory = record['evidence_directory']
    if (type(directory) is not str or not 0 < len(directory) <= 8192
            or '\x00' in directory or '://' in directory or directory.startswith(('\\\\', '//'))
            or not (PureWindowsPath(directory).is_absolute() or PurePosixPath(directory).is_absolute())
            or '..' in PureWindowsPath(directory).parts or '..' in PurePosixPath(directory).parts):
        raise ValueError('The owned runtime evidence directory is not an explicit local path.')
    directory.encode('utf-8', errors='strict')
    for name in ('before', 'streams'):
        if type(record[name]) is not dict or set(record[name]) != set(KINDS):
            raise ValueError('The runtime original-stream inventory changed.')
    if type(record['readiness']) is not dict or set(record['readiness']) != {'health', 'models'}:
        raise ValueError('Invalid original readiness-response inventory.')
    for value in record['readiness'].values():
        if value is not None:
            raw = bytes_from(value)
            if len(raw) > MAX_READINESS_BYTES + 1 or value['complete'] and len(raw) > MAX_READINESS_BYTES:
                raise ValueError('The original readiness response exceeds its fixed cap.')
    if record['failure'] is not None and (type(record['failure']) is not str
            or not re.fullmatch('[A-Za-z_][A-Za-z_0-9]{0,127}', record['failure'])):
        raise ValueError('Invalid runtime failure identity.')
    for kind in KINDS:
        final, early = record['streams'][kind], record['before'][kind]
        if final is not None:
            bytes_from(final)
        if early is not None:
            if type(early) is not dict or early.get('kind') not in ('prefix', 'separate'):
                raise ValueError('Invalid original loaded-token snapshot.')
            if early['kind'] == 'separate':
                if set(early) != {'kind', 'original'}:
                    raise ValueError('Invalid separately retained loaded-token snapshot.')
                bytes_from(early['original'])
            else:
                if (set(early) != {'kind', 'bytes', 'sha256', 'complete'}
                        or type(early['bytes']) is not int or not 0 <= early['bytes'] <= MAX_OBSERVED_LOG_BYTES
                        or type(early['complete']) is not bool or final is None
                        or early['complete'] and early['bytes'] > MAX_LOG_BYTES):
                    raise ValueError('Invalid loaded-token prefix range.')
                _hash(early['sha256'])
            snapshot(record, kind)
    if record['status'] == 'PENDING':
        if (record['metadata'] or record['failure'] is not None
                or any(value is not None for value in record['readiness'].values())
                or any(row is not None for field in ('streams', 'before') for row in record[field].values())):
            raise ValueError('A pending runtime reservation cannot invent process evidence.')
    elif record['status'] in ('COMPLETE', 'STOPPED', 'CLOSED_WITH_CALLER_FAILURE'):
        if ((record['status'] == 'COMPLETE' and record['failure'] is not None)
                or (record['status'] == 'STOPPED' and record['failure'] not in ('InterruptedError', 'ResourceCancelled'))
                or (record['status'] != 'COMPLETE' and (record['failure'] is None
                    or record['metadata'].get('caller_failure') is not True))
                or record['metadata'].get('cleanup_errors') != []
                or any(value is None or value['complete'] is not True for value in record['readiness'].values())
                or record['metadata'].get('owned_family_settled') is not True
                or record['metadata'].get('assets_rechecked') is not True
                or record['metadata'].get('input_readers_closed') is not True
                or record['metadata'].get('source_readers_closed') is not True
                or any(record['streams'][kind] is None or not record['streams'][kind]['complete']
                       or record['before'][kind] is None or record['before'][kind]['kind'] != 'prefix'
                       or not record['before'][kind]['complete'] for kind in KINDS)):
            raise ValueError('A complete runtime receipt needs all settled original bytes and input checks.')
        validate_loaded_originals(record)
    elif record['failure'] is None:
        raise ValueError('A failed runtime receipt must preserve its first failure type.')
    encoded(record)
    return record


def padded(record):
    """An exact serialized reservation, independent of current log byte count."""
    validate(record)
    return {'originals': json.loads(canonical(record)),
            'padding': '0' * (MAX_RECORD_BYTES - len(encoded(record)))}


def validate_padding(value):
    if type(value) is not dict or set(value) != {'originals', 'padding'}:
        raise ValueError('Invalid runtime evidence reservation.')
    validate(value['originals'])
    if (value['originals']['status'] != 'PENDING' or type(value['padding']) is not str
            or len(value['padding']) != MAX_RECORD_BYTES - len(encoded(value['originals']))
            or value['padding'].strip('0')):
        raise ValueError('The runtime evidence reservation was reduced or changed.')
    return value


def validate_loaded_originals(record):
    """Re-read portable before/after bytes; no historical path is opened."""
    from . import translation_hymt3_model as model
    from . import translation_hymt3_assets as assets
    metadata = record['metadata']
    if (metadata.get('model_sha256') != model.MODEL_SHA256
            or metadata.get('runtime_revision') != '25726898e855ec6dffba227f2233a63c57184036'
            or metadata.get('source_lock_sha256') != assets.LOCK_SHA256
            or metadata.get('recipe_sha256') != assets.RECIPE_SHA256
            or metadata.get('native_admitted') is not True):
        raise ValueError('The completed runtime identity differs from the fixed Hy3 family.')
    observed = model.admit(metadata.get('model_observation'))
    plan = model.effective_tokens(observed)
    if canonical(plan) != canonical(metadata.get('token_plan')):
        raise ValueError('The retained native token plan differs from its full admitted vocabulary.')
    before = snapshot(record, 'stderr') + b'\n' + snapshot(record, 'stdout')
    after = bytes_from(record['streams']['stderr']) + b'\n' + bytes_from(record['streams']['stdout'])
    if (model.loaded_tokens(before, plan) != metadata.get('loaded_before')
            or model.loaded_tokens(after, plan) != metadata.get('loaded_after')):
        raise ValueError('The raw loaded-role originals disagree with their retained observations.')
    if assets.decode(bytes_from(record['readiness']['health'])) != {'status': 'ok'}:
        raise ValueError('The original owned health declaration changed.')
    hy.wire.model_declaration(bytes_from(record['readiness']['models']))
    reservation = metadata.get('reservation')
    request = reservation.get('request') if type(reservation) is dict else None
    if (type(request) is not dict or type(request.get('memory_bytes')) is not int
            or request['memory_bytes'] < assets.MIN_MEMORY_BYTES
            or request.get('cpu_slots') != 2 or type(request['cpu_slots']) is not int
            or request.get('gpu_device') is not None or request.get('gpu_memory_bytes') != 0
            or reservation.get('planning_floor_bytes') != assets.MIN_MEMORY_BYTES):
        raise ValueError('The recorded native operation lacks its declared cooperative reservation.')
    return record
