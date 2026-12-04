"""Complete portable originals/cap contracts; no native model execution."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import runpy

import pytest

from carr_library.assistant.models import canonical
from carr_library.assistant import translation_hymt3 as hy
from carr_library.assistant import translation_hymt3_evidence as evidence

SUPPORT = runpy.run_path(str(Path(__file__).with_name('_hymt3_fixture.py')))
binding, closed_record = SUPPORT['binding'], SUPPORT['closed_record']


def initial(root):
    return evidence.initial('b' * 32, binding(root), str(root / 'runtime/hymt3' / ('b' * 32)))


def test_full_pending_runtime_envelope_is_exactly_24m_and_rejects_shrunk_padding(tmp_path):
    record = initial(tmp_path)
    padded = evidence.padded(record)
    raw = canonical(padded).encode('utf-8')
    assert len(raw) == 24 * 1024**2
    assert len(canonical({'originals': None, 'padding': ''}).encode('utf-8')) - len(b'null') == 27
    assert evidence.validate_padding(json.loads(raw)) == padded
    changed = deepcopy(padded)
    changed['padding'] = changed['padding'][:-1]
    with pytest.raises(ValueError):
        evidence.validate_padding(changed)
    changed['padding'] += 'X'
    with pytest.raises(ValueError):
        evidence.validate_padding(changed)
    assert record['evidence_directory'].endswith('b' * 32)


def test_exact_binary_final_logs_and_prior_prefixes_roundtrip_without_utf8_loss(tmp_path):
    record = closed_record(tmp_path)
    stderr = evidence.bytes_from(record['streams']['stderr'])
    assert b'\xff\x00' in stderr
    with pytest.raises(UnicodeDecodeError):
        stderr.decode('utf-8', errors='strict')
    for kind in ('stdout', 'stderr'):
        early = evidence.snapshot(record, kind)
        final = evidence.bytes_from(record['streams'][kind])
        assert final.startswith(early)
        assert record['before'][kind] == {'kind': 'prefix', 'bytes': len(early),
            'sha256': sha256(early).hexdigest(), 'complete': True}
        assert 'base64' not in record['before'][kind]
    restored = json.loads(canonical(record))
    assert evidence.validate(restored) == record
    assert evidence.bytes_from(restored['streams']['stderr']) == stderr


def test_prefix_change_preserves_both_originals_and_cannot_claim_complete(tmp_path):
    before = {'stdout': evidence.original(b'old\0\xff', complete=True),
              'stderr': evidence.original(b'original roles\n', complete=True)}
    final = {'stdout': evidence.original(b'new\0\xff', complete=True),
             'stderr': evidence.original(b'original roles\nmore', complete=True)}
    result = evidence.completed(initial(tmp_path), metadata={}, before=before, final=final,
        failure='OSError')
    assert result['status'] == 'FAILED' and result['failure'] == 'OSError'
    assert result['before']['stdout']['kind'] == 'separate'
    assert evidence.snapshot(result, 'stdout') == b'old\0\xff'
    assert evidence.bytes_from(result['streams']['stdout']) == b'new\0\xff'
    assert result['before']['stderr']['kind'] == 'prefix'


@pytest.mark.parametrize('field,value', [
    ('bytes', True), ('bytes', 1), ('sha256', '0' * 64),
    ('base64', '!!!!'), ('complete', 1)])
def test_raw_log_shape_and_digest_mutations_are_refused(field, value):
    row = evidence.original(b'actual\xff', complete=True)
    row[field] = value
    with pytest.raises(ValueError):
        evidence.bytes_from(row)


@pytest.mark.parametrize('change', ['prefix_hash', 'prefix_count', 'role', 'duplicate_role'])
def test_saved_prefix_and_actual_loaded_role_mutations_refuse_completion(tmp_path, change):
    record = closed_record(tmp_path)
    if change == 'prefix_hash':
        record['before']['stderr']['sha256'] = '0' * 64
    elif change == 'prefix_count':
        record['before']['stderr']['bytes'] += 1
    else:
        raw = evidence.bytes_from(record['streams']['stderr'])
        raw = (raw.replace(b"EOM token = 127967", b"EOM token = 127966")
               if change == 'role' else raw + b"print_info: EOS token = 127960 '<|eos|>'\n")
        record['streams']['stderr'] = evidence.original(raw, complete=True)
    with pytest.raises(ValueError):
        evidence.validate(record)


@pytest.mark.parametrize('failure,status', [
    (None, 'COMPLETE'), ('InterruptedError', 'STOPPED'),
    ('ResourceCancelled', 'STOPPED'), ('OSError', 'CLOSED_WITH_CALLER_FAILURE')])
def test_fully_closed_caller_failure_and_stop_keep_original_runtime_authority(tmp_path, failure, status):
    record = closed_record(tmp_path, failure=failure)
    assert record['status'] == status and record['failure'] == failure
    assert all(record['metadata'][key] is True for key in (
        'owned_family_settled', 'assets_rechecked', 'input_readers_closed', 'source_readers_closed'))
    assert record['metadata']['cleanup_errors'] == []
    assert evidence.validate(record) is record


@pytest.mark.parametrize('field', [
    'owned_family_settled', 'assets_rechecked', 'input_readers_closed', 'source_readers_closed'])
def test_complete_status_requires_each_positive_lifetime_observation(tmp_path, field):
    record = closed_record(tmp_path)
    record['metadata'][field] = False
    with pytest.raises(ValueError):
        evidence.validate(record)


def test_cleanup_error_or_absent_original_cannot_be_hidden_by_complete_status(tmp_path):
    original = closed_record(tmp_path)
    for transform in (lambda row: row['metadata']['cleanup_errors'].append('OSError'),
                      lambda row: row['streams'].__setitem__('stdout', None),
                      lambda row: row['readiness'].__setitem__('models', None)):
        row = deepcopy(original)
        transform(row)
        with pytest.raises(ValueError):
            evidence.validate(row)


def test_real_4m_log_cap_preserves_one_rejected_sentinel_and_never_calls_it_complete():
    raw = b'x' * (4 * 1024**2 + 1)
    row = evidence.original(raw, complete=False)
    assert evidence.bytes_from(row) == raw and row['complete'] is False
    with pytest.raises(ValueError):
        evidence.original(raw, complete=True)
    with pytest.raises(ValueError):
        evidence.original(raw + b'x', complete=False)


def test_maximum_separate_logs_stay_within_unchanged_runtime_reservation(tmp_path):
    limit = evidence.MAX_LOG_BYTES
    before = {kind: evidence.original(bytes([65 + index]) * limit, complete=True)
              for index, kind in enumerate(evidence.KINDS)}
    final = {kind: evidence.original(bytes([67 + index]) * limit, complete=True)
             for index, kind in enumerate(evidence.KINDS)}
    result = evidence.completed(initial(tmp_path), metadata={'detail': 'x' * (512 * 1024 - 32)},
        before=before, final=final, failure='ValueError')
    assert result['status'] == 'FAILED'
    assert all(result['before'][kind]['kind'] == 'separate' for kind in evidence.KINDS)
    assert len(evidence.encoded(result)) + evidence.RESERVATION_OVERHEAD <= 24 * 1024**2
    with pytest.raises(ValueError):
        evidence.completed(initial(tmp_path), metadata={'detail': 'x' * (512 * 1024)},
            before=before, final=final, failure='ValueError')


@pytest.mark.parametrize('directory', ['relative', 'https://example.test/owned', '//server/share',
                                      '/tmp/../outside', '/tmp/\0bad'])
def test_pending_original_names_only_an_explicit_safe_local_evidence_location(tmp_path, directory):
    record = initial(tmp_path)
    record['evidence_directory'] = directory
    with pytest.raises(ValueError):
        evidence.validate(record)


def test_historical_evidence_validation_never_opens_its_original_paths(tmp_path, monkeypatch):
    record = closed_record(tmp_path)
    monkeypatch.setattr(Path, 'open', lambda *a, **k: pytest.fail('Historical receipt opened a local path.'))
    assert evidence.validate(json.loads(canonical(record))) == record
