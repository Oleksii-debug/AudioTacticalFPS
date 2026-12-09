"""Synthetic protocol contracts only; real model claims belong to the opt-in graph.

These tests exercise the new segment adapter through production supervision,
completion verification, typed backup and detached historical recovery before
the much larger public runtimes are acquired. The model peer below is fake.
"""
from hashlib import sha256
import json
from pathlib import Path
import shutil
from types import SimpleNamespace

import pytest

from carr_library import transcription_service
from carr_library.application import LibraryApp
from carr_library.library_backup import create_backup, restore_backup
from carr_library.providers import DirectTransport
from carr_library.transcription_service import TranscriptionService
from scripts.qualification.res12 import public_asr_worker as worker
from scripts.qualification.res12 import qualify_public_neural_graph as qualifier
from scripts.qualification.res12.qualify_public_neural_graph import output_inventory
from tests.loopback.test_translation_qwen_adapter import discovery, reply
from tests.test_transcription_service import prepared_environment, real_protocol_child

ROOT = Path(__file__).resolve().parents[3]
SYNTHETIC_DRIVER = '''
import importlib.metadata, runpy, sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
fake = ModuleType('faster_whisper')
class SyntheticModel:
    def __init__(self, path, **options):
        assert options == dict(device='cpu', compute_type='int8', cpu_threads=2,
                               num_workers=1, local_files_only=True)
    def transcribe(self, source, **options):
        assert options == dict(language='uk', task='transcribe', beam_size=1,
                               vad_filter=False, condition_on_previous_text=False)
        return iter([SimpleNamespace(start=0.25, end=1.5,
                    text=' Синтетичний контракт, без розпізнавання.')]), SimpleNamespace(language='uk', duration=2.0)
fake.WhisperModel = SyntheticModel
sys.modules['faster_whisper'] = fake
importlib.metadata.version = lambda name: '1.2.1'
runpy.run_path(str(Path(__file__).with_name('public_asr_worker.py')), run_name='__main__')
'''


def test_synthetic_adapter_receipt_survives_typed_detached_restore(
        prepared_environment, real_protocol_child, tmp_path, monkeypatch):
    settings = {'language': 'uk', 'vad_filter': False, 'condition_on_previous_text': False,
                'output_txt': True, 'output_srt': True, 'output_vtt': True, 'output_json': True}
    service, manifest_path, source, selected = prepared_environment(settings=settings)
    root = manifest_path.parent
    (root / 'worker.py').write_text(SYNTHETIC_DRIVER, encoding='utf-8')
    shutil.copyfile(Path(worker.__file__), root / 'public_asr_worker.py')
    shutil.copyfile(ROOT / 'scripts/supplied_asr_v43_bridge.py', root / 'public_receipt_helpers.py')
    (root / 'package-versions.json').write_text('{"faster-whisper":"1.2.1"}', encoding='utf-8')
    (root / 'native_probe.py').write_text(
        'def require_bundled_native_modules(*args, **kwargs): pass\n', encoding='utf-8')
    manifest = json.loads(manifest_path.read_bytes())
    manifest['files'] = {path.relative_to(root).as_posix(): sha256(path.read_bytes()).hexdigest()
                         for path in root.rglob('*') if path.is_file() and path != manifest_path}
    manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
    other = tmp_path / 'second.wav'
    other.write_bytes(b'Second synthetic protocol input, not decoded audio.')
    app = LibraryApp(service.library_root)
    workspace = app.create_workspace('Synthetic adapter contract')
    app.add_text(workspace, 'Original', 'An exact retained original.')
    identity = service.prepare([source, other], manifest_path, selected)
    before = service.run(identity, manifest_path, timeout=30)
    assert before['runtime_current_verified'] and before['input_count'] == 2 and before['output_count'] == 8
    definition = service.definition(identity)
    expected = output_inventory(before)
    backup = tmp_path / 'snapshot'
    checksum = create_backup(app, backup)
    destination = tmp_path / 'restored'
    restore_backup(backup, destination, checksum)
    app.root.rename(tmp_path / 'detached')
    source.unlink()
    other.unlink()
    def forbidden(*args, **kwargs):
        pytest.fail('A historical completion must not review or invoke the synthetic runtime')
    monkeypatch.setattr(transcription_service, 'review_runtime', forbidden)
    restored = TranscriptionService(destination)
    after = restored.completed(identity)
    assert after['historical'] is True and after['runtime_current_verified'] is False
    assert output_inventory(after) == expected
    proof = qualifier.asr_storage_evidence(definition, before, after, expected, output_inventory(after))
    assert proof['job_id'] == identity and proof['completion_before'] == proof['completion_after']
    assert proof['outputs_before'] == proof['outputs_after'] and len(proof['outputs_after']) == 8
    assert len(proof['retained_inputs']) == 2 and proof['private_supplied_worker'] == 'NOT_RUN'
    assert proof['before_runtime_current_verified'] is True
    assert proof['after_runtime_current_verified'] is False and proof['restored_historical'] is True
    assert str(tmp_path) not in json.dumps(proof) and 'source_provenance' not in proof
    assert 'job_root' not in proof['completion_before'] and 'results_root' not in proof['completion_after']
    for (kind, _), (name, _, _) in expected.items():
        if kind == 'txt':
            assert restored.reading_copy(identity, name).original_text == 'Синтетичний контракт, без розпізнавання.\n'
    # A byte change cannot be hidden behind the retained completed state.
    name = next(iter(expected.values()))[0]
    output = Path(after['results_root']) / name
    output.write_bytes(output.read_bytes() + b'changed')
    with pytest.raises(ValueError):
        restored.completed(identity)


@pytest.mark.parametrize('segments', [[], [SimpleNamespace(start=float('nan'), end=1, text='x')],
    [SimpleNamespace(start=0, end=float('inf'), text='x')],
    [SimpleNamespace(start=-1, end=1, text='x')], [SimpleNamespace(start=2, end=1, text='x')],
    [SimpleNamespace(start=0, end=1, text=' ')],
    [SimpleNamespace(start=1, end=2, text='x'), SimpleNamespace(start=0, end=1, text='y')]])
def test_invalid_or_empty_model_output_cannot_become_completion(segments):
    with pytest.raises(ValueError):
        worker.segment_rows(iter(segments))


def test_four_formats_keep_real_segment_text_and_timestamps():
    rows = worker.segment_rows(iter([SimpleNamespace(start=.125, end=2.75, text=' Збережена цитата. ')]))
    result = worker.formats(rows, {'engine': 'synthetic-format-contract'})
    assert result['txt'] == 'Збережена цитата.\n'.encode('utf-8')
    assert '00:00:00,125 --> 00:00:02,750' in result['srt'].decode('utf-8')
    assert result['vtt'].startswith(b'WEBVTT\n\n1\n00:00:00.125 --> 00:00:02.750')
    assert json.loads(result['json'])['segments'] == rows


def test_changed_retained_audio_is_refused_before_model_use(tmp_path):
    path = tmp_path / 'retained.wav'
    path.write_bytes(b'exact selected bytes')
    row = {'path': str(path), 'bytes': path.stat().st_size, 'sha256': worker.sha(path)}
    assert worker.verify_input(row) == path
    path.write_bytes(b'altered selected bytes')
    with pytest.raises(ValueError, match='retained audio'):
        worker.verify_input(row)


@pytest.fixture
def translation_exports(tmp_path, monkeypatch):
    """Real saved jobs and backup; explicitly synthetic replies and no socket."""
    def get(self, profile, route, headers, **options):
        assert route == '/v1/models' and not headers
        return json.dumps(discovery()).encode()

    def post(self, profile, route, payload, headers, **options):
        assert route == '/completion' and not headers
        return json.dumps(reply(json.loads(payload)), ensure_ascii=False).encode()

    monkeypatch.setattr(DirectTransport, 'get', get)
    monkeypatch.setattr(DirectTransport, 'post', post)
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Synthetic public graph provenance control')
    evidence = tmp_path / 'exports'
    evidence.mkdir()
    (identity, unfinished, complete, partial, hashes, historical_hashes, calls, count, _, _) = qualifier.actual_translation(
        app, workspace, {'endpoint': 'http://127.0.0.1:18089'}, 'direct', evidence)
    backup = tmp_path / 'snapshot'
    checksum = create_backup(app, backup)
    destination = tmp_path / 'restored'
    restore_backup(backup, destination, checksum)
    app.root.rename(tmp_path / 'detached')
    assert not (destination / 'api-connections.json').exists()
    assert not (destination / 'api-operations.sqlite').exists()

    def forbidden(*args, **kwargs):
        pytest.fail('A restored historical export must make zero provider calls')

    monkeypatch.setattr(DirectTransport, 'get', forbidden)
    monkeypatch.setattr(DirectTransport, 'post', forbidden)
    from carr_library.assistant.translation import TranslationService
    restored = TranslationService(destination)
    assert restored.jobs.load(identity) == complete and restored.jobs.load(unfinished) == partial
    assert restored.resume(identity)['status'] == 'complete'
    with pytest.raises(PermissionError, match='moved/restored'):
        restored.resume(unfinished)
    assert restored.gateway.ledger.report(identity) == []
    after = evidence / 'actual-translation-after'
    assert restored.export(identity, after)['status'] == 'complete'
    assert len(calls) == count == 3
    assert restored.jobs.load(identity) == complete and restored.jobs.load(unfinished) == partial
    return SimpleNamespace(before=evidence / 'actual-translation-before', after=after,
                           complete=complete, hashes=hashes, historical_hashes=historical_hashes)


def verify_translation_export(value):
    return qualifier.verify_restored_export(value.before, value.after, value.hashes, value.historical_hashes)


def test_real_ledger_free_restore_requires_explicit_checkpoint_only_evidence(translation_exports):
    assert verify_translation_export(translation_exports) is None
    before = json.loads((translation_exports.before / 'translation-provenance.json').read_bytes())
    after = json.loads((translation_exports.after / 'translation-provenance.json').read_bytes())
    assert before['decoded_receipt_evidence'] == ['ledger-bound', 'literal', 'literal', 'ledger-bound']
    assert after['decoded_receipt_evidence'] == ['checkpoint-only', 'literal', 'literal', 'checkpoint-only']
    assert before['files'] == after['files'] and len(after['files']) == 6
    assert translation_exports.hashes['translation-provenance.json'] != translation_exports.historical_hashes['translation-provenance.json']


@pytest.mark.parametrize('change', [
    'derivative', 'rehashed_derivative', 'missing_derivative', 'extra_file',
    'retained_ledger_claim', 'literal_claim', 'legacy_claim', 'missing_evidence',
    'extra_provenance', 'receipt_hash', 'source_identity', 'provider_identity',
    'authority', 'encoded_provenance', 'baseline_mutation',
])
def test_restore_oracle_rejects_changes_beyond_the_exact_evidence_transition(translation_exports, change):
    marker = translation_exports.after / 'translation-provenance.json'
    report = json.loads(marker.read_bytes())
    if change in ('derivative', 'rehashed_derivative'):
        changed = translation_exports.after / 'translated.txt'
        changed.write_bytes(changed.read_bytes() + b' changed')
        if change == 'rehashed_derivative':
            report['files'][changed.name] = sha256(changed.read_bytes()).hexdigest()
    elif change == 'missing_derivative':
        (translation_exports.after / 'structured-bilingual.html').unlink()
    elif change == 'extra_file':
        (translation_exports.after / 'unaccounted.txt').write_text('extra')
    elif change == 'retained_ledger_claim':
        report['decoded_receipt_evidence'][0] = 'ledger-bound'
    elif change == 'literal_claim':
        report['decoded_receipt_evidence'][1] = 'checkpoint-only'
    elif change == 'legacy_claim':
        report['decoded_receipt_evidence'][0] = 'legacy-checkpoint-only'
    elif change == 'missing_evidence':
        del report['decoded_receipt_evidence']
    elif change == 'extra_provenance':
        report['new_unqualified_claim'] = True
    elif change == 'receipt_hash':
        report['chunks'][0]['translation_sha256'] = '0' * 64
    elif change == 'source_identity':
        report['source_sha256'] = '0' * 64
    elif change == 'provider_identity':
        report['endpoint'] = 'http://127.0.0.1:18090'
    elif change == 'authority':
        report['quotation_authority'] = True
    elif change == 'baseline_mutation':
        baseline = translation_exports.before / 'original.txt'
        baseline.write_bytes(baseline.read_bytes() + b' changed')
    if change == 'encoded_provenance':
        marker.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    else:
        marker.write_text(json.dumps(report, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':'), allow_nan=False) + '\n', encoding='utf-8')
    with pytest.raises(AssertionError):
        verify_translation_export(translation_exports)
