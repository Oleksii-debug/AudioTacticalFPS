"""Versioned, bounded identity records projected from existing owner checkpoints.

No job store is created and no recorded source or output path is opened here.
Hashes describe saved metadata or declared content, not a fresh output verdict.
"""
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import math
import re

from ..audio.models import digest

_HASH = re.compile(r'[0-9a-f]{64}\Z')
_MAX_IDENTITIES = 1000


def _hash(value):
    if type(value) is not str or _HASH.fullmatch(value) is None:
        raise ValueError('Invalid saved operation content identity.')
    return value


def _count(value):
    if type(value) is not int or not 0 <= value <= 2**63 - 1:
        raise ValueError('Invalid saved operation byte count.')
    return value


def _check(cancelled):
    if cancelled():
        raise InterruptedError('Loading saved operation identities was cancelled.')


@dataclass(frozen=True)
class ContentIdentity:
    id: str
    sha256: str
    bytes: int | None = None


@dataclass(frozen=True)
class AdapterSelection:
    adapter_id: str
    selection_sha256: str | None = None
    model_id: str | None = None
    model_sha256: str | None = None
    runtime_sha256: str | None = None


@dataclass(frozen=True)
class OperationRecord:
    kind: str
    id: str
    parent_job_id: str | None
    workspace_id: str | None
    project_id: str | None
    state: str
    source_revision: str | None
    input_selection_sha256: str | None
    sources: tuple
    source_identity_count: int
    source_identities_omitted: int
    adapter: AdapterSelection
    settings_sha256: str | None
    budget: tuple
    artifacts: tuple
    artifact_identity_count: int
    artifact_identities_omitted: int
    checkpoint: str
    checkpoint_sha256: str
    supporting_checkpoints: tuple
    supporting_checkpoint_count: int
    supporting_checkpoints_omitted: int
    created: str | None
    updated: str | None
    error_category: str | None
    unavailable_fields: tuple
    verification: str = 'recorded_metadata_only'
    schema: str = 'carr-operation-record/1'
    checkpoint_encoding: str = 'file_bytes'
    request_sha256: str | None = None

    @property
    def key(self):
        return self.kind + ':' + self.id

    def to_dict(self):
        value = asdict(self)
        value['job_id'] = self.key
        value['budget'] = dict(self.budget)
        return value


def _inventory(rows, label, maximum, cancelled):
    retained, count, fingerprint = [], 0, sha256()
    for row in rows:
        _check(cancelled)
        if row is None:
            continue
        checksum, size = row
        _hash(checksum)
        if size is not None:
            _count(size)
        # Include every recorded identity in order, including omitted rows.
        fingerprint.update(json.dumps([checksum, size], separators=(',', ':')).encode('ascii') + b'\n')
        count += 1
        if len(retained) < maximum:
            retained.append(ContentIdentity(f'{label}-{count:06d}', checksum, size))
    return tuple(retained), count, count - len(retained), fingerprint.hexdigest() if count else None


def _budget(value, names):
    result = []
    for name in names:
        if name not in value:
            continue
        number = value[name]
        if type(number) not in (int, float) or number < 0 or not math.isfinite(number):
            raise ValueError('Invalid saved operation allowance.')
        result.append((name, number))
    return tuple(result)


def _source_rows(kind, data, supporting):
    if kind == 'asr':
        for row in data['inputs']:
            yield row['sha256'], row['bytes']
    elif kind == 'media':
        for row in supporting['definition']['inputs']:
            yield row['sha256'], row['bytes']
    elif kind == 'import':
        for row in data['rows']:
            manifest = row['manifest']
            if manifest is not None:
                yield manifest['sha256'], manifest['size']
    elif kind == 'document':
        manifest = data.get('expected_manifest')
        if manifest is not None:
            if type(manifest) is not dict or set(manifest) != {'sha256', 'mime', 'size'}:
                raise ValueError('Invalid saved document source identity.')
            yield manifest['sha256'], manifest['size']
    elif kind in ('studio', 'translation'):
        yield data['source_sha256'], None


def _artifact_rows(kind, data, supporting):
    if kind == 'assistant':
        for step in data['steps']:
            if step['status'] == 'complete':
                for artifact in step['result']['artifacts']:
                    yield artifact['sha256'], artifact['size']
    elif kind == 'translation':
        for receipt in data['receipts']:
            yield receipt['translation_sha256'], len(receipt['text'].encode('utf-8'))
    elif kind == 'recording':
        yield data['audio']['sha256'], data['audio']['size_bytes']
    elif kind == 'studio':
        complete = supporting.get('complete')
        if complete is not None:
            if (type(complete) is not dict or type(complete.get('schema_version')) is not int
                    or complete['schema_version'] != 1
                    or complete.get('status') != 'complete'
                    or complete.get('run_key') != data['run_key']
                    or complete.get('source_sha256') != data['source_sha256']
                    or type(complete.get('files')) is not list or len(complete['files']) > 100000):
                raise ValueError('The stored production receipt differs from its checkpoint.')
            _hash(complete.get('plan_sha256'))
            names = set()
            for row in complete['files']:
                if (type(row) is not dict or set(row) != {'name', 'size', 'sha256'}
                        or type(row['name']) is not str or not row['name'] or len(row['name']) > 255
                        or row['name'] in names or '/' in row['name'] or '\\' in row['name']
                        or row['name'] in ('.', '..')):
                    raise ValueError('Invalid recorded production artifact inventory.')
                names.add(row['name'])
                yield row['sha256'], row['size']
    elif kind == 'media':
        definition = supporting['definition']
        from ..audio.media_types import validate_receipt
        for row, receipt in supporting.get('media_receipts', ()):
            validate_receipt(receipt, definition, row)
            yield receipt['output']['sha256'], receipt['output']['bytes']
    elif kind == 'asr':
        envelope = supporting.get('completion')
        if envelope is not None:
            from ..transcription_receipt import PROTOCOL, OUTPUT_SETTINGS_KEYS, validate_settings
            if (type(envelope) is not dict or set(envelope) != {'schema', 'payload', 'sha256'}
                    or envelope['schema'] != PROTOCOL or type(envelope['payload']) is not dict
                    or envelope['sha256'] != digest(envelope['payload'])):
                raise ValueError('Invalid stored transcription completion envelope.')
            payload, execution = envelope['payload'], supporting.get('execution')
            if (type(execution) is not dict or payload.get('run_id') != execution['run_id']
                    or type(payload.get('inputs')) is not list
                    or len(payload['inputs']) != len(data['inputs'])
                    or type(payload.get('outputs')) is not list or not 1 <= len(payload['outputs']) <= 4000):
                raise ValueError('The stored transcription receipt belongs to another execution.')
            expected_output = {key: data['settings'][key] for key in OUTPUT_SETTINGS_KEYS}
            if (type(payload.get('output_settings')) is not dict
                    or set(payload['output_settings']) != set(OUTPUT_SETTINGS_KEYS)
                    or digest(payload['output_settings']) != digest(expected_output)):
                raise ValueError('The stored transcription receipt has different output settings.')
            for row, original in zip(payload['inputs'], data['inputs']):
                if (type(row) is not dict or row.get('sha256') != original['sha256']
                        or type(row.get('bytes')) is not int or row['bytes'] != original['bytes']
                        or row.get('model_sha256') != data['model_sha256']
                        or row.get('runtime_sha256') != data['runtime_manifest_sha256']
                        or validate_settings(row.get('effective_settings')) != data['settings']):
                    raise ValueError('The stored transcription receipt has different input identities.')
            for row in payload['outputs']:
                if type(row) is not dict or not {'sha256', 'bytes'} <= set(row):
                    raise ValueError('Invalid stored transcription output identity.')
                yield row['sha256'], row['bytes']


def project_record(view, data, supporting, *, checkpoint_sha256, supporting_checksums=(),
                   maximum_identities=256, cancelled=lambda: False):
    """Project validated owner metadata, explicitly retaining absent information."""
    if type(maximum_identities) is not int or not 1 <= maximum_identities <= _MAX_IDENTITIES:
        raise ValueError('Choose from 1 through 1000 displayed content identities.')
    _check(cancelled)
    kind = view.kind
    sources, source_count, source_omitted, source_selection = _inventory(
        _source_rows(kind, data, supporting), 'source', maximum_identities, cancelled)
    artifacts, artifact_count, artifact_omitted, _ = _inventory(
        _artifact_rows(kind, data, supporting), 'artifact', maximum_identities, cancelled)
    settings, allowance, model, model_hash, runtime_hash, selected = None, (), None, None, None, None
    adapters = {'assistant': 'carr-typed-tools/1', 'asr': 'supplied-whisper-v43-hardened-1',
        'document': 'carr-document-import', 'import': 'carr-import-batches',
        'studio': 'carr-audio-production', 'recording': 'ffmpeg-dshow-capture',
        'media': 'ffmpeg-media-conversion'}
    adapter_id = adapters.get(kind)
    if kind == 'assistant':
        settings, selected = data['plan_sha256'], data['plan_sha256']
        allowance = _budget(data['plan']['scope'], ('max_steps', 'max_files', 'max_seconds', 'max_bytes'))
    elif kind == 'asr':
        settings = digest(data['settings'])
        model, model_hash, runtime_hash = (data['settings']['model'], data['model_sha256'],
                                          data['runtime_manifest_sha256'])
        selected = digest({'runtime_manifest_sha256': runtime_hash, 'model_sha256': model_hash})
    elif kind == 'translation':
        profile = data['profile']
        adapter_id, model = profile['provider'], profile['model']
        selected = data['approval']['profile_fingerprint']
        settings = digest({'source_language': data['source_language'],
            'target_language': data['target_language'], 'model': model,
            'glossary': data.get('glossary', ''), 'profile_fingerprint': selected})
        allowance = _budget(data['approval'], ('budget_micros', 'max_calls', 'max_request_bytes', 'max_response_bytes'))
        if 'currency' in data['approval']:
            allowance += (('currency', data['approval']['currency']),)
    elif kind in ('document', 'import'):
        from ..ingest.publication_identity import validate_configuration
        validate_configuration(data['config'])
        settings = digest({'config': data['config'], 'source_profile': data.get('source_profile'),
                           'recursive': data.get('recursive')})
        selected, model = settings, data['config']['languages']
        allowance = (('ocr_page_timeout_seconds', data['config']['timeout']),
                     ('ocr_maximum_pixels', data['config']['max_pixels']))
        if kind == 'document' and data.get('source_profile') is not None:
            from ..ingest.source_profiles import profile_from_value
            profile = profile_from_value(data['source_profile'])
            allowance += (('maximum_bytes', profile.maximum_bytes), ('maximum_timeout_seconds', profile.maximum_timeout))
    elif kind == 'studio':
        settings = selected = data['run_key']
    elif kind == 'recording':
        settings = digest(data['limits'])
        runtime_hash = data['ffmpeg_sha256']
        selected = digest({'ffmpeg_sha256': runtime_hash, 'device_id': data['source']['device_id']})
        allowance = _budget(data['limits'], ('max_seconds', 'max_bytes'))
    elif kind == 'media':
        definition = supporting['definition']
        settings = digest([{'stream_index': row['stream_index'], 'preset': row['preset']}
                           for row in definition['inputs']])
        runtime_hash = definition['processor']['ffmpeg_sha256']
        selected = digest(definition['processor'])
        allowance = _budget(definition['allowance'], ('disk_bytes', 'timeout_seconds', 'threads'))
    if adapter_id is None:
        raise ValueError('This owner has no shared operation projection.')
    for value in (settings, selected, model_hash, runtime_hash):
        if value is not None:
            _hash(value)
    # Missing legacy metadata is visible; no parent, timestamp or exception text is invented.
    from .facade import _stamp
    created_value = data.get('created') or supporting.get('definition', {}).get('created')
    created = _stamp(created_value) if created_value is not None else None
    revision = data.get('source_sha256')
    if revision is not None:
        _hash(revision)
    unavailable = tuple(name for name, available in (
        ('parent_job_id', False), ('source_revision', revision is not None),
        ('source_identities', bool(source_count)), ('model_id', model is not None),
        ('model_sha256', model_hash is not None), ('runtime_sha256', runtime_hash is not None),
        ('budget', bool(allowance)), ('artifact_identities', bool(artifact_count)),
        ('created', bool(created)), ('updated', bool(view.updated))) if not available)
    categories = {'failed': 'execution_failed', 'timed_out': 'deadline_exceeded',
                  'conflict': 'conflict', 'attention': 'review_required', 'quarantined': 'review_required'}
    _check(cancelled)
    return OperationRecord(kind, view.id, None, view.workspace,
        view.id if kind == 'studio' else None, view.status, revision, source_selection,
        sources, source_count, source_omitted, AdapterSelection(adapter_id, selected, model, model_hash, runtime_hash),
        settings, allowance, artifacts, artifact_count, artifact_omitted, view.checkpoint,
        _hash(checkpoint_sha256), tuple(supporting_checksums[:maximum_identities]),
        len(supporting_checksums), max(0, len(supporting_checksums) - maximum_identities),
        created, view.updated or None,
        categories.get(view.status), unavailable)


def format_record(record):
    value = record.to_dict()
    lines = ['Saved operation identities', 'Recorded metadata; source and output bytes have not been reverified.',
        f"Operation: {value['job_id']}", f"Recorded state: {record.state}",
        f"Workspace: {record.workspace_id or 'not recorded'}",
        f"Project: {record.project_id or 'not recorded'}",
        f"Parent operation: {record.parent_job_id or 'not recorded'}",
        f"Adapter: {record.adapter.adapter_id}", f"Model: {record.adapter.model_id or 'not recorded'}",
        f"Adapter selection SHA-256: {record.adapter.selection_sha256 or 'not recorded'}",
        f"Model SHA-256: {record.adapter.model_sha256 or 'not recorded'}",
        f"Runtime SHA-256: {record.adapter.runtime_sha256 or 'not recorded'}",
        f"Input source revision: {record.source_revision or 'not recorded'}",
        f"Input selection SHA-256: {record.input_selection_sha256 or 'not recorded'}",
        f"Settings SHA-256: {record.settings_sha256 or 'not recorded'}",
        f"Checkpoint: {record.checkpoint}", f"Checkpoint SHA-256: {record.checkpoint_sha256}",
        f"Checkpoint digest content: {record.checkpoint_encoding}",
        f"Provider request SHA-256: {record.request_sha256 or 'not recorded'}",
        f"Created: {record.created or 'not recorded'}", f"Updated: {record.updated or 'not recorded'}",
        f"Error category: {record.error_category or 'none recorded'}", '',
        'Saved allowance: ' + (json.dumps(dict(record.budget), ensure_ascii=False, sort_keys=True)
                              if record.budget else 'not recorded')]
    for label, rows, total, omitted in (
            ('Sources', record.sources, record.source_identity_count, record.source_identities_omitted),
            ('Artifacts', record.artifacts, record.artifact_identity_count, record.artifact_identities_omitted)):
        lines.extend(('', f'{label}: {total} recorded; {len(rows)} shown; {omitted} omitted.'))
        for row in rows:
            lines.append(f'{row.id}: SHA-256 {row.sha256}; bytes {row.bytes if row.bytes is not None else "not recorded"}.')
    lines.extend(('', f'Supporting checkpoints: {record.supporting_checkpoint_count} recorded; '
                  f'{len(record.supporting_checkpoints)} shown; {record.supporting_checkpoints_omitted} omitted.'))
    for name, checksum in record.supporting_checkpoints:
        lines.append(f'{name}: SHA-256 {checksum}.')
    lines.extend(('', 'Unavailable fields: ' + ', '.join(record.unavailable_fields),
                  'Verify or resume through the original workflow. This view grants no new approval.'))
    return '\n'.join(lines)
