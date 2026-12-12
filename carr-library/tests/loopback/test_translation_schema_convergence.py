"""Qwen and Hy histories share /6 and /7, but never a provider or partition."""
from copy import deepcopy
from hashlib import sha256
import json
from threading import Event

import pytest

from carr_library.application import LibraryApp
from carr_library.assistant.state import atomic_json
from carr_library.assistant.translation import TranslationService, translation_approval
from carr_library.assistant.translation_state import job_parts, split_text, validate_translation_job
from carr_library.assistant.translation_structure import capture_text, source_text
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.providers import translation_request
from tests.loopback.test_translation_qwen_adapter import local as qwen_local
from tests.loopback.test_translation_local_adapter import (
    local as libre_local, select_hymt, submit_hymt_version)


# These were the actual partitions at the pinned, unchanged ChatML wire budget:
# /5 cut after 1527 ASCII characters; the later Qwen /6 moved before QX-17.
# Keep the historical oracle independent of either production splitter.
QWEN_SOURCE = '.' * 1525 + 'QX-17' + '.' * 100
QWEN_OLD_PARTS = (QWEN_SOURCE[:1527], QWEN_SOURCE[1527:])
QWEN_NEW_PARTS = (QWEN_SOURCE[:1525], QWEN_SOURCE[1525:])
QWEN_URL_SOURCE = '!' * 1522 + 'https://example.test/path?item=QX-17#frag end'
QWEN_URL_OLD_PARTS = (QWEN_URL_SOURCE[:1527], QWEN_URL_SOURCE[1527:])


def historical_job(local, original, schema, parts, *, source='en', target='uk'):
    """Write a synthetic old-format envelope with its original exact approval.

    Common profile/ledger/catalog fields come from the actual current service.
    Only the historical version and known historical request partition differ;
    no accepted receipt is constructed or rewritten by this fixture.
    """
    document = capture_text(original, markdown=False)
    permit = translation_approval(local.profile, original, source, target, 0, structure=document)
    identity = local.service.submit(local.profile, original, source, target,
                                    approval=permit, structure=document)
    job = local.service.jobs.load(identity)
    assert not job['receipts'] and job['pending'] is None
    assert ''.join(parts) == original and all(part.strip() for part in parts)
    job['schema'] = schema
    job['approval']['request_hashes'] = [
        translation_request(local.profile, part, source, target).fingerprint(local.profile)
        for part in parts]
    job['approval']['max_calls'] = len(parts)
    job['allocations'] = [0] * len(parts)
    atomic_json(local.service.jobs.path(identity), job)
    return identity


def qwen_posts(local):
    result = []
    for method, _, body in local.state.calls:
        if method == 'POST':
            value = body['prompt'].split('<|im_start|>user\n', 1)[1].split('<|im_end|>\n', 1)[0]
            result.append(json.loads(value)['source_text'])
    return result


def restore_without_authority(local, complete, queued, target):
    before = {identity: local.service.jobs.path(identity).read_bytes() for identity in (complete, queued)}
    baseline = target / 'baseline-export'
    local.service.export(complete, baseline)
    exports = {path.name: path.read_bytes() for path in baseline.iterdir()}
    backup, restored_root = target / 'backup', target / 'restored'
    checksum = create_backup(local.app, backup)
    verify_backup(backup, checksum)
    restore_backup(backup, restored_root, checksum)
    for identity, raw in before.items():
        assert (restored_root / 'state/translation' / (identity + '.json')).read_bytes() == raw
    assert not (restored_root / 'api-connections.json').exists()
    assert not (restored_root / 'api-operations.sqlite').exists()
    restored = TranslationService(restored_root)
    calls = deepcopy(local.state.calls)
    assert restored.jobs.load(complete) == json.loads(before[complete])
    assert restored.jobs.load(queued) == json.loads(before[queued])
    output = target / 'restored-export'
    assert restored.export(complete, output)['status'] == 'complete'
    restored_exports = {path.name: path.read_bytes() for path in output.iterdir()}
    assert restored_exports.keys() == exports.keys()
    marker = 'translation-provenance.json'
    for name in exports.keys() - {marker}:
        assert restored_exports[name] == exports[name]
    # Receiver exports distinguish live ledger evidence from restored receipts.
    # Preserve every derivative byte and allow only this exact evidence change;
    # a restored library must never claim that the original ledger was copied.
    original_report = json.loads(exports[marker])
    receipts = json.loads(before[complete])['receipts']
    assert original_report['decoded_receipt_evidence'] == [
        'literal' if row['operation_id'] is None else 'ledger-bound'
        for row in receipts]
    expected_report = deepcopy(original_report)
    expected_report['decoded_receipt_evidence'] = [
        'literal' if row['operation_id'] is None else
        'checkpoint-only' if 'decoded_sha256' in row else 'legacy-checkpoint-only'
        for row in receipts]
    assert restored_exports[marker] == (json.dumps(expected_report, ensure_ascii=False,
        sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')
    with pytest.raises(PermissionError, match='moved/restored'):
        restored.resume(queued)
    assert local.state.calls == calls
    assert (restored_root / 'state/translation' / (queued + '.json')).read_bytes() == before[queued]
    rebackup = target / 'rebackup'
    verify_backup(rebackup, create_backup(LibraryApp(restored_root), rebackup))


@pytest.mark.parametrize('schema,original,parts', [
    ('carr-translation-job/5', QWEN_SOURCE, QWEN_OLD_PARTS),
    ('carr-translation-job/6', QWEN_SOURCE, QWEN_NEW_PARTS),
    ('carr-translation-job/7', QWEN_SOURCE, QWEN_NEW_PARTS),
    ('carr-translation-job/6', QWEN_URL_SOURCE, QWEN_URL_OLD_PARTS),
    ('carr-translation-job/7', QWEN_URL_SOURCE, QWEN_URL_OLD_PARTS),
], ids=['qwen-original-v5', 'qwen-shared-v6', 'qwen-shared-v7',
        'qwen-url-boundary-v6', 'qwen-url-boundary-v7'])
@pytest.mark.parametrize('source,target', [('en', 'uk'), ('uk', 'en')])
def test_historical_qwen_partition_survives_resume_export_and_backup(
        qwen_local, tmp_path, schema, original, parts, source, target):
    local = qwen_local
    identity = historical_job(local, original, schema, parts, source=source, target=target)
    before = local.service.jobs.path(identity).read_bytes()
    initial = local.service.jobs.load(identity)
    assert local.service.jobs.path(identity).read_bytes() == before
    assert initial['schema'] == schema and job_parts(initial) == (parts, (True, True))
    assert not qwen_posts(local)
    stopped = Event()
    assert local.service.resume(identity, cancelled=stopped.is_set,
        progress=lambda *args: stopped.set() if qwen_posts(local) else None)['status'] == 'paused'
    paused = local.service.jobs.load(identity)
    accepted = deepcopy(paused['receipts'])
    assert len(accepted) == 1 and qwen_posts(local) == list(parts[:1])
    paused_bytes = local.service.jobs.path(identity).read_bytes()
    reopened = TranslationService(local.app.root)
    assert reopened.jobs.load(identity) == paused
    assert reopened.jobs.path(identity).read_bytes() == paused_bytes
    assert reopened.resume(identity)['status'] == 'complete'
    complete = reopened.jobs.load(identity)
    assert complete['schema'] == schema
    assert complete['profile'] == initial['profile']
    assert complete['approval'] == initial['approval']
    assert complete['structure'] == initial['structure']
    assert complete['receipts'][:len(accepted)] == accepted
    assert [row['operation_id'] for row in complete['receipts']] == [identity + '_0', identity + '_1']
    assert qwen_posts(local) == list(parts)
    completed_bytes = reopened.jobs.path(identity).read_bytes()
    assert reopened.resume(identity)['status'] == 'complete'
    assert reopened.jobs.path(identity).read_bytes() == completed_bytes
    assert qwen_posts(local) == list(parts)
    output = tmp_path / 'historical-export'
    reopened.export(identity, output)
    assert (output / 'original.txt').read_bytes() == original.encode()
    assert (output / 'translated.txt').read_bytes() == original.encode()
    queued = historical_job(local, original, schema, parts, source=source, target=target)
    restore_without_authority(local, identity, queued, tmp_path)
    assert qwen_posts(local) == list(parts)


@pytest.mark.parametrize('source,target', [('en', 'uk'), ('uk', 'en')])
def test_new_qwen_jobs_use_unshared_schema_and_intact_identifier(qwen_local, source, target):
    local = qwen_local
    approval = translation_approval(local.profile, QWEN_SOURCE, source, target, 0)
    identity = local.service.submit(local.profile, QWEN_SOURCE, source, target, approval=approval)
    job = local.service.jobs.load(identity)
    assert job['schema'] == 'carr-translation-job/8'
    assert job_parts(job) == (QWEN_NEW_PARTS, (True, True))
    assert local.service.resume(identity)['status'] == 'complete'
    assert qwen_posts(local) == list(QWEN_NEW_PARTS)
    assert sum('QX-17' in part for part in qwen_posts(local)) == 1


@pytest.mark.parametrize('schema', [
    'carr-translation-job/6', 'carr-translation-job/7', 'carr-translation-job/8'])
@pytest.mark.parametrize('damage', ['local-provider', 'hymt-profile', 'model', 'old-partition'])
def test_shared_schema_does_not_rebind_historical_qwen_approval(qwen_local, schema, damage):
    local = qwen_local
    identity = historical_job(local, QWEN_SOURCE, schema, QWEN_NEW_PARTS)
    original = local.service.jobs.path(identity).read_bytes()
    job = local.service.jobs.load(identity)
    if damage == 'local-provider':
        job['profile']['provider'] = 'libretranslate-local'
    elif damage == 'hymt-profile':
        job['profile']['provider'] = 'libretranslate-local'
        job['profile']['model'] = 'hy-mt3-7b-q8_0-llama-cpu-1'
    elif damage == 'model':
        job['profile']['model'] = 'another-qwen-model'
    else:
        job['schema'] = 'carr-translation-job/5'
    if schema == 'carr-translation-job/8' and damage in ('local-provider', 'hymt-profile'):
        # Partition consumers must reject /8 provider rebinding even before
        # checkpoint/profile validation; /8 never shares the Hy fallback.
        with pytest.raises(ValueError, match='checkpoint version'):
            job_parts(job)
    with pytest.raises(ValueError):
        validate_translation_job(job)
    assert local.service.jobs.path(identity).read_bytes() == original
    assert not qwen_posts(local)


def test_historical_hymt_v4_keeps_wide_requests_and_restore_bytes(libre_local, tmp_path):
    local = libre_local
    select_hymt(local)
    original = 'Historical Hy request and receipt boundaries. ' * 150
    parts = split_text(original)
    assert len(parts) == 2 and max(len(part.encode()) for part in parts) > 4400
    identity = historical_job(local, original, 'carr-translation-job/4', parts)
    initial = local.service.jobs.load(identity)
    assert job_parts(initial) == (parts, (True, True))
    stopped = Event()
    def posts():
        return [row[2]['q'] for row in local.state.calls if row[0] == 'POST']
    assert local.service.resume(identity, cancelled=stopped.is_set,
        progress=lambda *args: stopped.set() if posts() else None)['status'] == 'paused'
    accepted = deepcopy(local.service.jobs.load(identity)['receipts'])
    reopened = TranslationService(local.app.root, gateway=local.service.gateway, profiles=local.service.profiles)
    assert reopened.resume(identity)['status'] == 'complete'
    completed = reopened.jobs.load(identity)
    assert completed['schema'] == initial['schema'] == 'carr-translation-job/4'
    assert completed['approval'] == initial['approval'] and completed['profile'] == initial['profile']
    assert completed['receipts'][:len(accepted)] == accepted and posts() == list(parts)
    queued = historical_job(local, original, 'carr-translation-job/4', parts)
    restore_without_authority(local, identity, queued, tmp_path)
    assert posts() == list(parts)


@pytest.mark.parametrize('schema', [
    'carr-translation-job/5', 'carr-translation-job/6', 'carr-translation-job/7'])
def test_historical_qwen_backup_still_checks_database_lineage(qwen_local, tmp_path, schema):
    from tests.storage.test_translation_structure_backup import selection
    local = qwen_local
    app, _, _, document = selection(local.service)
    original = source_text(document)
    approval = translation_approval(local.profile, original, 'en', 'uk', 0, structure=document)
    identity = local.service.submit(local.profile, original, 'en', 'uk', approval=approval, structure=document)
    job = local.service.jobs.load(identity)
    job['schema'] = schema
    job['structure']['documents'][0]['context']['source_metadata']['author'] = 'Invented historical author'
    validate_translation_job(job)
    atomic_json(local.service.jobs.path(identity), job)
    before = local.service.jobs.path(identity).read_bytes()
    target = tmp_path / 'refused-backup'
    with pytest.raises(ValueError, match='source|metadata'):
        create_backup(app, target)
    assert not target.exists() and not qwen_posts(local)
    assert sha256(local.service.jobs.path(identity).read_bytes()).digest() == sha256(before).digest()


@pytest.mark.parametrize('published_schema', ['carr-translation-job/6', 'carr-translation-job/7'])
@pytest.mark.parametrize('unsupported_schema', ['carr-translation-job/5', 'carr-translation-job/8'])
def test_published_hymt_history_refuses_qwen_only_and_unknown_versions(
        libre_local, monkeypatch, published_schema, unsupported_schema):
    local = libre_local
    select_hymt(local)
    original = 'Exact published Hy history. ' * 60
    permit = translation_approval(local.profile, original, 'en', 'uk', 0)
    identity = submit_hymt_version(monkeypatch, published_schema, local.service.submit,
        local.profile, original, 'en', 'uk', approval=permit)
    before = local.service.jobs.path(identity).read_bytes()
    job = local.service.jobs.load(identity)
    assert job['schema'] == published_schema
    job['schema'] = unsupported_schema
    with pytest.raises(ValueError):
        validate_translation_job(job)
    assert local.service.jobs.path(identity).read_bytes() == before
    assert not any(call[0] == 'POST' for call in local.state.calls)


@pytest.mark.parametrize('schema', [
    'carr-translation-job/4', 'carr-translation-job/5', 'carr-translation-job/8'])
def test_hymt_specific_splitter_refuses_other_checkpoint_policies(schema):
    from carr_library.assistant.translation_state import HYMT_MODEL, profile_splitter
    with pytest.raises(ValueError, match='checkpoint version'):
        profile_splitter('libretranslate-local', HYMT_MODEL, schema=schema)


def test_checkpoint_validation_partitions_each_section_once(qwen_local, monkeypatch):
    """Do not redo the exact expensive Qwen partition merely to find seams."""
    from carr_library.assistant import translation_structure as structure_module
    from carr_library.assistant.translation_state import job_section_boundaries, job_splitter

    first = capture_text('# Title\r\n\r\n' + ('A sentence about QX-17 and A_B-09. ' * 60)
                         + '\n\n```text\n<|im_start|> literal\n```\n', markdown=True)
    second = capture_text('## Другий\nТочний текст.\n\nTail.', markdown=True)
    document = {'schema': first['schema'], 'documents': first['documents'] + second['documents']}
    original = source_text(document)
    permit = translation_approval(qwen_local.profile, original, 'en', 'uk', 0,
                                  structure=document)
    identity = qwen_local.service.submit(qwen_local.profile, original, 'en', 'uk',
                                        approval=permit, structure=document)
    job = qwen_local.service.jobs.load(identity)
    expected_parts, expected_mask = job_parts(job)
    expected_boundaries = job_section_boundaries(job)
    sections = [section['text'] for item in document['documents']
                for section in item['sections']]
    assert ''.join(expected_parts) == original and sum(expected_mask) > 2
    assert len(expected_boundaries) == len(sections) + 1
    split = structure_module.section_parts
    seen = []

    def observe(section, *, splitter=None):
        seen.append(section['text'])
        return split(section, splitter=splitter)

    monkeypatch.setattr(structure_module, 'section_parts', observe)
    assert validate_translation_job(job) is job
    assert seen == sections, 'each section must be partitioned exactly once per checkpoint validation'
    monkeypatch.setattr(structure_module, 'section_parts', split)
    assert structure_module.parts_mask_and_boundaries(
        original, document, splitter=job_splitter(job)
    ) == (expected_parts, expected_mask, expected_boundaries)
    parts, mask, boundaries = structure_module.parts_mask_and_boundaries(
        'One exact QX-17.', splitter=job_splitter(job))
    assert ''.join(parts) == 'One exact QX-17.' and all(mask) and not boundaries
