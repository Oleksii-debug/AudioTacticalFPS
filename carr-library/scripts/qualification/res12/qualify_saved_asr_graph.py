"""Opt-in restoration of previously executed ASR jobs in the complete graph.

The caller supplies an independently pinned evidence archive.
No runtime, weights, credentials or original absolute input paths are opened.
This verifies saved actual results; it never claims fresh model inference.
Private archives and generated data must remain in their private audience.
The reviewed public fixture contains only generated speech and unchanged data.
"""
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import unicodedata
from zipfile import ZipFile

import pytest

from carr_library.audio.models import canonical
from carr_library.runtime_settings import EngineProfileStore
from carr_library.transcription_backup import is_state_path, state_paths, validate_state_tree
from carr_library.transcription_exports import export_results
from carr_library.transcription_service import TranscriptionService
from tests.storage.test_backup_unified_audio import combined
from tests.storage.test_res12_full_graph_crash_replay import (
    test_complete_graph_actual_ocr_render_and_crash as _existing_crash_graph,
)


MAX_ARCHIVE_BYTES = 64 * 1024**2
MAX_EXPANDED_BYTES = 256 * 1024**2
REPORT = 'evidence/private-product-qualification.json'
PUBLIC_REPORT = 'evidence/saved-product-qualification.json'
RECEIPT_FIELDS = ('protocol', 'run_id', 'completion_sha256', 'job_config_sha256',
                  'runtime_manifest_sha256', 'model_sha256', 'input_count',
                  'output_count', 'output_settings', 'outputs')


def digest(path):
    with Path(path).open('rb') as stream:
        return __import__('hashlib').file_digest(stream, 'sha256').hexdigest()


def _json(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('Duplicate evidence JSON key.')
            result[key] = value
        return result
    return json.loads(raw.decode('utf-8'), object_pairs_hook=unique)


def _archive_members(archive):
    rows = archive.infolist()
    if not 1 <= len(rows) <= 10000 or sum(row.file_size for row in rows) > MAX_EXPANDED_BYTES:
        raise ValueError('Evidence archive exceeds its member or byte allowance.')
    names, aliases = {}, set()
    for row in rows:
        path = PurePosixPath(row.filename)
        mode = row.external_attr >> 16
        if (row.is_dir() or not row.filename or path.is_absolute()
                or path.as_posix() != row.filename or '..' in path.parts
                or '\\' in row.filename or ':' in row.filename
                or mode and stat.S_IFMT(mode) not in (0, stat.S_IFREG)):
            raise ValueError('Evidence archive requires ordinary relative file members.')
        alias = unicodedata.normalize('NFC', row.filename).casefold()
        if alias in aliases or row.filename in names:
            raise ValueError('Evidence archive contains duplicate member aliases.')
        aliases.add(alias)
        names[row.filename] = row
    return names


def _producer_report(archive, names):
    def document(name):
        if name not in names or names[name].file_size > 1024**2:
            raise ValueError('The pinned producer qualification report is absent or unbounded.')
        return _json(archive.read(names[name]))
    reports = [name for name in (PUBLIC_REPORT, REPORT) if name in names]
    if reports:
        if len(reports) != 1:
            raise ValueError('The archive has ambiguous producer qualification reports.')
        return document(reports[0])
    # The existing product smoke matrix is another durable producer format.
    # Verify its own recorded report hashes; never manufacture new job receipts.
    qualification = document('qualification.json')
    matrix = document('matrix/matrix.json')
    if (qualification.get('status') != 'PASS' or qualification.get('exit') != 0
            or any(qualification.get(key) is not True for key in (
                'source_unchanged', 'installed_unchanged', 'runtime_unchanged', 'fixtures_unchanged'))
            or qualification.get('matrix') != matrix
            or matrix.get('schema') != 'res07-product-smoke-matrix/1'
            or matrix.get('status') != 'PASS'
            or matrix.get('mode_order') != ['en', 'uk', 'auto', 'multilingual']
            or set(matrix.get('cases', {})) != set(matrix['mode_order'])):
        raise ValueError('The archived product smoke matrix is not a verified execution.')
    results = []
    for mode in matrix['mode_order']:
        reference = matrix['cases'][mode]
        name = 'matrix/' + mode + '/report.json'
        row = document(name)
        if (reference.get('report') != mode + '/report.json'
                or sha256(archive.read(names[name])).hexdigest() != reference.get('report_sha256')
                or reference.get('status') != 'PASS' or row.get('status') != 'PASS'
                or row.get('schema') != 'res07-product-smoke/1' or row.get('mode') != mode
                or row.get('runtime_manifest_sha256') != matrix['runtime_manifest_sha256']
                or row.get('expected_runtime_manifest_sha256') != matrix['runtime_manifest_sha256']
                or row.get('fixture_manifest_sha256') != matrix['fixture_manifest_sha256']
                or row.get('export_completion_sha256') != row.get('completion_sha256')
                or reference.get('exported_files') != row.get('exported_files')
                or not isinstance(row.get('inputs'), list) or not row['inputs']):
            raise ValueError('An archived matrix case differs from its producer receipt.')
        results.append(dict(row, language=mode, inputs=len(row['inputs']),
                            definition_sha256=row['job_definition_sha256'],
                            archive_prefix='matrix/' + mode + '/library/'))
    return dict(schema='resonance-private-asr-product-qualification/1', status='PASS',
                source_commit=qualification.get('source_commit'),
                runtime_manifest_sha256=matrix['runtime_manifest_sha256'],
                actual_inferences=sum(row['inputs'] for row in results),
                exported_files=sum(row['exported_files'] for row in results), results=results)


def receive_saved_jobs(archive_path, expected_sha256, library):
    """Copy only the pinned archive's managed ASR data without changing bytes."""
    archive_path, library = Path(archive_path), Path(library)
    info = archive_path.lstat()
    if (not re.fullmatch('[0-9a-f]{64}', expected_sha256)
            or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or not 1 <= info.st_size <= MAX_ARCHIVE_BYTES
            or digest(archive_path) != expected_sha256):
        raise ValueError('Evidence archive differs from its independently reviewed identity.')
    with ZipFile(archive_path) as archive:
        names = _archive_members(archive)
        report = _producer_report(archive, names)
        if (report.get('schema') not in ('resonance-private-asr-product-qualification/1',
                                         'resonance-saved-asr-product-qualification/1')
                or report.get('status') != 'PASS'
                or not re.fullmatch('[0-9a-f]{40}', report.get('source_commit', ''))
                or not re.fullmatch('[0-9a-f]{64}', report.get('runtime_manifest_sha256', ''))):
            raise ValueError('The archived producer did not record accepted execution.')
        results = report.get('results')
        if not isinstance(results, list) or not 1 <= len(results) <= 10:
            raise ValueError('The archived execution inventory is invalid.')
        selected, summaries, seen = {}, {}, set()
        for row in results:
            identity, language = row.get('job_id', ''), row.get('language', '')
            if (not re.fullmatch('[0-9a-f]{32}', identity) or identity in seen
                    or language not in ('en', 'uk', 'auto', 'multilingual') or row.get('status') != 'PASS'):
                raise ValueError('The archived managed execution identity is invalid.')
            seen.add(identity)
            suffix = '/transcription-jobs/' + identity + '/job.json'
            definitions = [name for name in names
                           if name.startswith(row.get('archive_prefix', 'evidence/product-' + language + '/'))
                           and name.endswith(suffix)]
            if len(definitions) != 1:
                raise ValueError('The archived execution has no unique retained definition.')
            prefix = definitions[0][:-len('transcription-jobs/' + identity + '/job.json')]
            job_prefix = prefix + 'transcription-jobs/' + identity + '/'
            for name in names:
                if name.startswith(job_prefix):
                    relative = name[len(prefix):]
                    if is_state_path(relative):
                        if relative in selected:
                            raise ValueError('The selected jobs overlap.')
                        selected[relative] = name
            summaries[identity] = row
        if any((library / 'transcription-jobs' / identity).exists() for identity in seen):
            raise FileExistsError('Retained ASR jobs must be received into a new namespace.')
        for relative, name in sorted(selected.items()):
            target = library.joinpath(*PurePosixPath(relative).parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(names[name]) as source, target.open('xb') as destination:
                shutil.copyfileobj(source, destination, 1024 * 1024)
            if target.stat().st_size != names[name].file_size:
                raise ValueError('The archived ASR member was not copied completely.')
    validate_state_tree(None, library)
    service = TranscriptionService(library)
    receipts = {}
    for identity, row in summaries.items():
        definition, summary = service.definition(identity), service.completed(identity)
        if (sha256(canonical(definition).encode('utf-8')).hexdigest() != row['definition_sha256']
                or summary['completion_sha256'] != row['completion_sha256']
                or summary['input_count'] != row['inputs']
                or summary['output_count'] != row['exported_files']
                or summary['runtime_manifest_sha256'] != report['runtime_manifest_sha256']
                or summary['historical'] is not True
                or summary['runtime_current_verified'] is not False):
            raise ValueError('The received job differs from the original actual execution.')
        if any(key in row and summary[key] != row[key] for key in ('run_id', 'model_sha256')):
            raise ValueError('The received execution identity differs from its producer.')
        if 'published_outputs' in row and summary['outputs'] != row['published_outputs']:
            raise ValueError('The received output inventory differs from its producer.')
        receipts[identity] = {key: summary[key] for key in RECEIPT_FIELDS}
    if (sum(row['input_count'] for row in receipts.values()) != report.get('actual_inferences')
            or sum(row['output_count'] for row in receipts.values()) != report.get('exported_files')):
        raise ValueError('The aggregate received execution inventory differs from its producer.')
    preserved = {path.relative_to(library).as_posix(): digest(path)
                 for path in state_paths(library)
                 if path.relative_to(library).parts[1] in seen}
    if set(preserved) != set(selected) or digest(archive_path) != expected_sha256:
        raise ValueError('The archived data inventory changed during receipt validation.')
    return dict(producer_sha=report['source_commit'], receipts=receipts, hashes=preserved,
                archive_sha256=expected_sha256)


def verify_received_jobs(root, expected, export_root, *, permitted_profile_ids=()):
    """Use ordinary retained completion, reading and export services only."""
    root, export_root = Path(root), Path(export_root)
    if {name: digest(root / name) for name in expected['hashes']} != expected['hashes']:
        raise ValueError('The restored ASR graph did not preserve its original bytes.')
    store = EngineProfileStore(root)
    if (tuple(sorted(profile.id for profile in store.snapshot().profiles))
            != tuple(sorted(permitted_profile_ids))
            or store.path.exists() != bool(permitted_profile_ids)):
        raise ValueError('A restoration unexpectedly activated a model/runtime profile.')
    service = TranscriptionService(root)
    export_root.mkdir()
    exports = {}
    for identity, receipt in expected['receipts'].items():
        summary = service.completed(identity)
        if {key: summary[key] for key in RECEIPT_FIELDS} != receipt:
            raise ValueError('The restored ASR completion differs from the accepted execution.')
        destination = export_root / identity
        result = export_results(service, identity, destination,
                                formats=('txt', 'srt', 'vtt', 'json'))
        if (result['status'] != 'complete' or result['files'] != receipt['output_count']
                or result['historical'] is not True
                or result['runtime_current_verified'] is not False):
            raise ValueError('The restored ASR export was not exact historical data.')
        opened_formats = set()
        for row in receipt['outputs']:
            path = destination / 'files' / row['path']
            if digest(path) != row['sha256'] or path.stat().st_size != row['bytes']:
                raise ValueError('The restored ASR export bytes differ from actual accepted output.')
            if row['format'] not in opened_formats:
                reading = service.reading_copy(identity, row['path'])
                if not reading:
                    raise ValueError('The ordinary reading-copy route did not open a saved transcript.')
                opened_formats.add(row['format'])
        if opened_formats != {'txt', 'srt', 'vtt', 'json'}:
            raise ValueError('The original execution did not retain all four reading formats.')
        exports[identity] = {p.relative_to(destination).as_posix(): digest(p)
                             for p in destination.rglob('*') if p.is_file()}
    if {name: digest(root / name) for name in expected['hashes']} != expected['hashes']:
        raise ValueError('Reading or export changed the accepted ASR data.')
    return exports


@pytest.mark.parametrize('boundary,route', [('claim', 'direct'), ('database', 'protected')])
def test_archived_actual_asr_in_complete_crash_graph(combined, tmp_path, monkeypatch,
                                                     boundary, route):
    app, *_ = combined
    archive = Path(os.environ['CARR_RES12_SAVED_ASR_ARCHIVE']).resolve(strict=True)
    expected = receive_saved_jobs(archive, os.environ['CARR_RES12_SAVED_ASR_SHA256'], app.root)
    before = verify_received_jobs(app.root, expected, tmp_path / 'asr-before')
    _existing_crash_graph(combined, tmp_path, monkeypatch, boundary, route)
    assert not app.root.exists()
    target = tmp_path / 'new-library'
    from carr_library import transcription_service
    def forbidden(*args, **kwargs):
        pytest.fail('A retained ASR restore/read/export must not admit or launch a worker.')
    with monkeypatch.context() as patch:
        patch.setattr(transcription_service, 'review_runtime', forbidden)
        patch.setattr(TranscriptionService, 'run', forbidden)
        after = verify_received_jobs(target, expected, tmp_path / 'asr-after')
    assert after == before
    assert digest(archive) == expected['archive_sha256']
    print('SAVED_ASR_COMPLETE_GRAPH: ' + json.dumps({
        'route': route, 'boundary': boundary, 'producer_sha': expected['producer_sha'],
        'archive_sha256': expected['archive_sha256'],
        'saved_jobs': len(expected['receipts']),
        'saved_actual_inputs': sum(row['input_count'] for row in expected['receipts'].values()),
        'saved_exact_outputs': sum(row['output_count'] for row in expected['receipts'].values()),
        'preserved_files': len(expected['hashes']), 'restored_asr_calls': 0,
        'actual_ocr_and_encoded_audio': 'PASS', 'exact_bytes_and_exports': 'PASS',
        'original_detached': 'PASS', 'credential_and_runtime_activation': 'REFUSED',
        'fresh_asr_inference': 'NOT_RUN', 'translation_inference': 'NOT_RUN',
        'neural_voice_inference': 'NOT_RUN', 'native_nvda': 'NOT_RUN',
    }, ensure_ascii=True), flush=True)
