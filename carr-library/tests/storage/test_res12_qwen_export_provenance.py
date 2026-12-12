"""Real checkpoint/backup/export lifecycle with explicitly synthetic Qwen replies.

No model or socket is used. Challenge the graph qualifier with rehashed
derivatives and forged evidence labels after the real ledger-free restore.
"""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library import library_backup
from carr_library.application import LibraryApp
from carr_library.assistant.translation import TranslationService
from carr_library.providers import DirectTransport
from tests.loopback.test_translation_qwen_adapter import discovery, reply


@pytest.fixture
def exports(tmp_path, monkeypatch):
    path = (Path(__file__).resolve().parents[2] / 'scripts' / 'qualification' /
            'res12' / 'qualify_qwen_piper_graph.py')
    spec = importlib.util.spec_from_file_location('res12_qwen_provenance_under_test', path)
    qualifier = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(qualifier)

    def get(self, profile, route, headers, **options):
        assert route == '/v1/models' and not headers
        return json.dumps(discovery()).encode()

    def post(self, profile, route, payload, headers, **options):
        assert route == '/completion' and not headers
        return json.dumps(reply(json.loads(payload)), ensure_ascii=False).encode()

    monkeypatch.setattr(DirectTransport, 'get', get)
    monkeypatch.setattr(DirectTransport, 'post', post)
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Source-only provenance control')
    evidence = tmp_path / 'exports'
    evidence.mkdir()
    record = qualifier.actual_translation(app, workspace, 'direct', evidence)
    backup = tmp_path / 'backup'
    archive_hash = library_backup.create_backup(app, backup)
    restored_root = tmp_path / 'restored'
    library_backup.restore_backup(backup, restored_root, archive_hash)
    app.root.rename(tmp_path / 'detached-original')
    assert not (restored_root / 'api-connections.json').exists()
    assert not (restored_root / 'api-operations.sqlite').exists()

    def forbidden(*args, **kwargs):
        pytest.fail('A restored historical export must make zero provider calls')

    monkeypatch.setattr(DirectTransport, 'get', forbidden)
    monkeypatch.setattr(DirectTransport, 'post', forbidden)
    restored = TranslationService(restored_root)
    assert restored.jobs.load(record['identity']) == record['complete']
    assert restored.jobs.load(record['unfinished']) == record['partial']
    assert restored.resume(record['identity'])['status'] == 'complete'
    with pytest.raises(PermissionError, match='moved/restored'):
        restored.resume(record['unfinished'])
    assert restored.gateway.ledger.report(record['identity']) == []
    after = evidence / 'after'
    assert restored.export(record['identity'], after)['status'] == 'complete'
    assert len(record['observed'].calls) == record['calls_before_restore'] == 4
    return SimpleNamespace(qualifier=qualifier, record=record, before=evidence / 'before', after=after)


def verify(value):
    return value.qualifier.verify_restored_export(
        value.before, value.after, value.record['complete'], value.record['hashes'])


def test_real_ledger_free_restore_requires_explicit_checkpoint_only_evidence(exports):
    proof = verify(exports)
    assert proof['status'] == 'PASS' and not proof['provider_ledger_restored']
    assert proof['before_evidence'] == ['ledger-bound', 'literal', 'literal', 'ledger-bound']
    assert proof['after_evidence'] == ['checkpoint-only', 'literal', 'literal', 'checkpoint-only']
    assert proof['before_sha256'] != proof['after_sha256']
    assert len(proof['unchanged_files']) == 6


@pytest.mark.parametrize('change', [
    'derivative', 'rehashed_derivative', 'missing_derivative', 'extra_file',
    'retained_ledger_claim', 'literal_claim', 'legacy_claim', 'missing_evidence',
    'extra_provenance', 'receipt_hash', 'source_identity', 'provider_identity',
    'authority', 'encoded_provenance', 'baseline_mutation',
])
def test_restore_oracle_rejects_changes_beyond_the_exact_evidence_transition(exports, change):
    marker = exports.after / 'translation-provenance.json'
    report = json.loads(marker.read_bytes())
    if change in ('derivative', 'rehashed_derivative'):
        changed = exports.after / 'translated.txt'
        changed.write_bytes(changed.read_bytes() + b' changed')
        if change == 'rehashed_derivative':
            report['files'][changed.name] = sha256(changed.read_bytes()).hexdigest()
    elif change == 'missing_derivative':
        (exports.after / 'structured-bilingual.html').unlink()
    elif change == 'extra_file':
        (exports.after / 'unaccounted.txt').write_text('extra')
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
        baseline = exports.before / 'original.txt'
        baseline.write_bytes(baseline.read_bytes() + b' changed')
    if change == 'encoded_provenance':
        marker.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    else:
        marker.write_text(json.dumps(report, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':'), allow_nan=False) + '\n', encoding='utf-8')
    with pytest.raises(AssertionError):
        verify(exports)
