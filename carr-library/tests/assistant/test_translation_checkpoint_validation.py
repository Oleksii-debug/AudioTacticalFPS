"""Fresh exact checkpoint validation; no network, model, or timing threshold."""
from copy import deepcopy
from dataclasses import asdict
import json

import pytest

from carr_library.assistant import translation_qwen as qwen
from carr_library.assistant import translation_state as state
from carr_library.assistant.translation import translation_approval
from carr_library.assistant.translation_structure import capture_text
from carr_library.providers import ProviderProfile


SOURCE = ('# Heading\n\nRepeated QX-17.\n\nRepeated QX-17.\n\n'
          'Other source.\n\nRepeated QX-17.\n')


@pytest.fixture
def checkpoint(tmp_path):
    profile = ProviderProfile('qwen-checkpoint', 'Synthetic checkpoint',
        qwen.ADAPTER, 'http://127.0.0.1:18089', qwen.MODEL,
        ('translation',), local=True)
    structure = capture_text(SOURCE, markdown=True)
    approval = translation_approval(profile, SOURCE, 'en', 'uk', 0, structure=structure)
    value = {
        'schema': state.QWEN_SCHEMA, 'id': approval.job_id,
        'library_root': str(tmp_path), 'ledger_identity': [1, 2],
        'created': '2026-12-03T00:00:00+00:00',
        'updated': '2026-12-03T00:00:00+00:00',
        'status': 'complete', 'profile': json.loads(json.dumps(asdict(profile))),
        'title': 'Synthetic checkpoint', 'source_text': SOURCE,
        'source_sha256': state.text_hash(SOURCE),
        'source_language': 'en', 'target_language': 'uk',
        'language_catalog_sha256': 'c' * 64,
        'approval': json.loads(json.dumps(asdict(approval))),
        'glossary': '', 'structure': structure, 'pending': None,
    }
    parts, mask = state.job_parts(value)
    value['allocations'] = state.allocations(parts, 0, mask=mask)
    value['receipts'] = [
        {'index': index, 'source_sha256': state.text_hash(part), 'text': part,
         'translation_sha256': state.text_hash(part), 'detected_source': None,
         'operation_id': approval.job_id + '_' + str(index) if remote else None,
         'request_hash': state.translation_request(profile, part, 'en', 'uk').fingerprint(profile)
                         if remote else None,
         'response_sha256': state.text_hash('synthetic reply: ' + part) if remote else None}
        for index, (part, remote) in enumerate(zip(parts, mask))
    ]
    assert sum(mask) > len(set(part for part, remote in zip(parts, mask) if remote)) > 1
    assert any(not remote for remote in mask)
    assert state.validate_translation_job(value) is value
    return value


def observe_requests(monkeypatch):
    original = state.translation_request
    calls = []

    def observe(profile, part, source, target, **kwargs):
        calls.append(part)
        return original(profile, part, source, target, **kwargs)

    monkeypatch.setattr(state, 'translation_request', observe)
    return calls


def test_duplicate_chunks_compute_once_but_keep_all_ordered_receipts(checkpoint, monkeypatch):
    parts, mask = state.job_parts(checkpoint)
    expected = list(dict.fromkeys(part for part, remote in zip(parts, mask) if remote))
    before = deepcopy(checkpoint)
    calls = observe_requests(monkeypatch)
    assert state.validate_translation_job(checkpoint) is checkpoint
    assert calls == expected
    assert checkpoint == before
    assert len(checkpoint['approval']['request_hashes']) == sum(mask)
    assert len(checkpoint['receipts']) == len(parts)


def test_each_validation_recomputes_its_own_request_identities(checkpoint, monkeypatch):
    parts, mask = state.job_parts(checkpoint)
    expected = list(dict.fromkeys(part for part, remote in zip(parts, mask) if remote))
    calls = observe_requests(monkeypatch)
    assert state.validate_translation_job(checkpoint) is checkpoint
    assert calls == expected
    calls.clear()
    assert state.validate_translation_job(checkpoint) is checkpoint
    assert calls == expected


@pytest.mark.parametrize('changed', ['profile', 'language', 'protocol', 'prompt', 'chunk'])
def test_previous_validation_cannot_authorize_changed_request(checkpoint, monkeypatch, changed):
    assert state.validate_translation_job(checkpoint) is checkpoint
    if changed == 'profile':
        checkpoint['profile']['name'] = 'Different reviewed account'
    elif changed == 'language':
        checkpoint['source_language'], checkpoint['target_language'] = 'uk', 'en'
    elif changed == 'protocol':
        monkeypatch.setattr(qwen, 'PROTOCOL', qwen.PROTOCOL + '-changed')
    elif changed == 'prompt':
        monkeypatch.setattr(qwen, '_SYSTEM', qwen._SYSTEM + ' Different prompt.')
    else:
        source = SOURCE.replace('Repeated QX-17.', 'Changed QX-18.', 1)
        checkpoint['source_text'] = source
        checkpoint['source_sha256'] = state.text_hash(source)
        checkpoint['structure'] = capture_text(source, markdown=True)
    before = deepcopy(checkpoint)
    with pytest.raises(ValueError, match='approval'):
        state.validate_translation_job(checkpoint)
    assert checkpoint == before


@pytest.mark.parametrize('changed', ['request', 'operation', 'source', 'literal-longer', 'literal-same-length'])
def test_reused_request_hash_never_skips_corrupt_retained_receipt(checkpoint, changed):
    parts, mask = state.job_parts(checkpoint)
    repeated = next(part for part, remote in zip(parts, mask) if remote
                    and sum(other == part and selected for other, selected in zip(parts, mask)) > 1)
    indexes = [index for index, (part, remote) in enumerate(zip(parts, mask))
               if remote and part == repeated]
    row = checkpoint['receipts'][indexes[0]]
    if changed == 'request':
        row['request_hash'] = 'f' * 64
    elif changed == 'operation':
        # Identical text/hash does not authorize the other duplicate's index.
        row['operation_id'] = checkpoint['id'] + '_' + str(indexes[-1])
    elif changed == 'source':
        row['source_sha256'] = 'e' * 64
    else:
        row = checkpoint['receipts'][next(index for index, remote in enumerate(mask) if not remote)]
        original = row['text']
        assert original
        row['text'] = (original + '!' if changed == 'literal-longer'
                       else '!' * len(original))
        assert row['text'] != original
        if changed == 'literal-same-length':
            assert len(row['text']) == len(original)
        row['translation_sha256'] = state.text_hash(row['text'])
    before = deepcopy(checkpoint)
    expected = 'preserved' if changed.startswith('literal-') else 'approved request|content check'
    with pytest.raises(ValueError, match=expected):
        state.validate_translation_job(checkpoint)
    assert checkpoint == before


def test_nonbuiltin_chunk_reaches_typed_admission_without_hash_or_equality_hooks(
        checkpoint, monkeypatch):
    observed = []

    class UntrustedText(str):
        def __hash__(self):
            observed.append('hash')
            raise AssertionError('Untrusted text hashing reached the memo.')

        def __eq__(self, other):
            observed.append('equality')
            raise AssertionError('Untrusted text equality reached the memo.')

    from carr_library.assistant import translation_structure

    original_parts = translation_structure.parts_mask_and_boundaries
    original_request = state.translation_request

    def substituted(*args, **kwargs):
        parts, mask, boundaries = original_parts(*args, **kwargs)
        first = next(index for index, remote in enumerate(mask) if remote)
        return tuple(UntrustedText(part) if index == first else part
                     for index, part in enumerate(parts)), mask, boundaries

    def admitted(*args, **kwargs):
        observed.append('typed-admission')
        return original_request(*args, **kwargs)

    monkeypatch.setattr(translation_structure, 'parts_mask_and_boundaries', substituted)
    monkeypatch.setattr(state, 'translation_request', admitted)
    with pytest.raises(ValueError, match='selected Qwen text'):
        state.validate_translation_job(checkpoint)
    assert observed == ['typed-admission']


@pytest.mark.parametrize('changed', ['omitted-duplicate', 'reordered'])
def test_approval_requires_complete_ordered_duplicate_hashes(checkpoint, changed):
    hashes = checkpoint['approval']['request_hashes']
    if changed == 'omitted-duplicate':
        duplicate = next(index for index, digest in enumerate(hashes) if digest in hashes[:index])
        del hashes[duplicate]
        checkpoint['approval']['max_calls'] = len(hashes)
    else:
        other = next(index for index, digest in enumerate(hashes) if digest != hashes[0])
        hashes[0], hashes[other] = hashes[other], hashes[0]
    with pytest.raises(ValueError, match='approval'):
        state.validate_translation_job(checkpoint)
