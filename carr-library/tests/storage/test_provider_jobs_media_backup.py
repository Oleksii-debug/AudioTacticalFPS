"""Canonical selected-media results use the one existing provider history.

Receives synthetic media/raw-output assertions from 2a1537b without its second
result store. The crash boundary reuses the real exit77 fixture from b09a0c31.
No vendor, native desktop, model, credential or restored grant is exercised.
"""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace
import wave

from PIL import Image
import pytest

from carr_library.application import LibraryApp
from carr_library import provider_jobs as jobs_module
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.provider_audio import ProviderAudioRequest, read_audio_samples
from carr_library.provider_history import ProviderHistory, result_names
from carr_library.provider_job_backup import DIRECTORY, state_paths
from carr_library.provider_jobs import ProviderJobs, ProviderStep, publish_artifact
from carr_library.provider_ocr import OcrRequest
from carr_library.providers import BudgetLedger, ProviderError, ProviderGateway, ProviderProfile
from carr_library.ui.api_connections import ConnectionsController
from tests.e2e.test_provider_jobs import (
    Vault, Transport, setup as prompt_setup,
    test_real_process_death_after_reservation_blocks_replay as original_exit77,
)


MEDIA = [('transcription', False), ('transcription', True),
         ('voice_cloning', False), ('ocr', False), ('ocr', True)]
TEXT = 'Synthetic retained text. Український оригінал & literal <data>.'


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    import socket
    def refuse(*args, **kwargs):
        pytest.fail('A passive media-history contract attempted network access.')
    monkeypatch.setattr(socket, 'getaddrinfo', refuse)
    monkeypatch.setattr(socket.socket, 'connect', refuse)


def selected_bytes(capability):
    stream = BytesIO()
    if capability == 'ocr':
        with Image.new('RGB', (4, 3), 'white') as image:
            image.save(stream, format='PNG')
    else:
        with wave.open(stream, 'wb') as sound:
            sound.setnchannels(1)
            sound.setsampwidth(2)
            sound.setframerate(16000)
            sound.writeframes(b'\0\1' * 1600)
    return stream.getvalue()


def accepted_response(capability, empty):
    if capability == 'transcription':
        value = {'text': '' if empty else TEXT}
    elif capability == 'ocr':
        value = {'choices': [{'finish_reason': 'stop', 'message': {
            'role': 'assistant', 'content': '' if empty else TEXT}}]}
    else:
        value = {'voice_id': 'synthetic-voice', 'requires_verification': True,
                 'library_voice_match': {'library_voice_id': 'synthetic-protected-match',
                                         'public_owner_id': 'synthetic-public-owner'}}
    # Formatting is intentional: retention must preserve the provider's exact
    # accepted bytes, not just decode and reserialize an equivalent object.
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8')


@pytest.fixture
def media(tmp_path):
    def make(capability, empty=False):
        root = tmp_path / 'library'
        root.mkdir()
        app = LibraryApp(root)
        workspace = app.create_workspace('Synthetic media history')
        app.add_text(workspace, 'Retained original', 'Exact source. Український оригінал.')
        vault, peer = Vault(), Transport()
        raw = accepted_response(capability, empty)
        peer.response = raw
        controller = ConnectionsController(root, vault=vault, transport=peer)
        provider = 'elevenlabs' if capability == 'voice_cloning' else 'openai-compatible'
        endpoint = ('https://api.elevenlabs.io/v1' if provider == 'elevenlabs'
                    else 'https://example.invalid/v1')
        profile = controller.store.save(ProviderProfile('selected', 'Synthetic selected account',
            provider, endpoint, 'instant-voice-cloning' if capability == 'voice_cloning'
            else 'synthetic-selected-model', (capability,)), secret='synthetic-key-not-a-vendor-key')
        source = tmp_path / ('PRIVATE-ORIGINAL.png' if capability == 'ocr' else 'PRIVATE-ORIGINAL.wav')
        original = selected_bytes(capability)
        source.write_bytes(original)
        request = (OcrRequest.from_path(source) if capability == 'ocr' else
                   ProviderAudioRequest(capability, read_audio_samples([source]), True,
                       name='Synthetic authorized voice' if capability == 'voice_cloning' else '',
                       language='uk' if capability == 'transcription' else ''))
        output = tmp_path / ('result.txt' if capability == 'ocr' else 'result.json')
        ledger = BudgetLedger(root / 'api-operations.sqlite')
        jobs = ProviderJobs(root, store=controller.store,
            gateway=ProviderGateway(ledger, vault=vault, transport=peer))
        artifact = ('' if empty else TEXT).encode('utf-8') if capability == 'ocr' else raw
        return SimpleNamespace(root=root, app=app, controller=controller, jobs=jobs, peer=peer,
            vault=vault, ledger=ledger, profile=profile, request=request, raw=raw, artifact=artifact,
            source=source, original=original, output=output, capability=capability)
    return make


def start_media(s):
    review = s.jobs.review((ProviderStep(s.profile, s.request, s.output, 100),),
                          mode='APPROVED_REMOTE')
    job = s.jobs.submit(review, approved=True)
    return job, review.fingerprint


def assert_media_record(s, row):
    context, receipt = row['context'], row['receipt']
    assert row['state'] == 'complete' and receipt is not None
    assert context['profile']['provider'] == s.profile.provider
    assert context['profile']['model'] == s.profile.model
    assert context['profile']['fingerprint'] == s.profile.fingerprint
    assert context['request_hash'] == s.request.fingerprint(s.profile)
    assert context['request']['capability'] == s.capability
    assert context['request']['size_bytes'] == len(s.original)
    assert context['approval']['mode'] == 'APPROVED_REMOTE'
    assert context['estimate_micros'] == 100
    assert receipt['raw_sha256'] == sha256(s.raw).hexdigest()
    assert receipt['artifact_sha256'] == sha256(s.artifact).hexdigest()
    assert receipt['raw_size'] == len(s.raw) and receipt['artifact_size'] == len(s.artifact)
    assert receipt['billed_cost'] == 'unknown'
    raw_name, result_name = result_names(context['operation'])
    assert (s.root / DIRECTORY / raw_name).read_bytes() == s.raw
    assert (s.root / DIRECTORY / result_name).read_bytes() == s.artifact
    if s.capability == 'ocr':
        assert context['request']['data_sha256'] == sha256(s.original).hexdigest()
    if s.capability == 'voice_cloning':
        assert json.loads(s.raw)['requires_verification'] is True
        assert context['request']['rights_confirmed'] is True


def roundtrip(s, tmp_path, *, expected_state='complete'):
    before = {p.relative_to(s.root).as_posix(): p.read_bytes() for p in state_paths(s.root)}
    target = tmp_path / 'complete-media-backup'
    checksum = create_backup(s.app, target)
    manifest = verify_backup(target, checksum)
    members = {entry['path']: entry for entry in manifest['sidecars']
               if entry['path'].startswith(DIRECTORY + '/')}
    assert set(members) == set(before)
    for path, raw in before.items():
        assert members[path]['sha256'] == sha256(raw).hexdigest()
        assert (target / 'sidecars' / path).read_bytes() == raw
        assert b'synthetic-key-not-a-vendor-key' not in raw and b'url-api-' not in raw
    root = restore_backup(target, tmp_path / 'restored-media-library', checksum)
    assert not (root / 'api-connections.json').exists()
    assert not (root / 'api-operations.sqlite').exists()
    assert all((root / p).read_bytes() == raw for p, raw in before.items())
    history = ProviderHistory(root)
    rows = history.records()
    assert len(rows) == 1 and rows[0]['state'] == expected_state
    assert not rows[0]['original_ledger'] and not rows[0]['can_reconcile']
    assert rows[0]['context']['estimate_micros'] == 100
    operation = rows[0]['context']['operation']
    assert history.artifact(operation) == s.artifact
    recovered = tmp_path / 'offline-recovered-result'
    publish_artifact(root, recovered, history.artifact(operation))
    assert recovered.read_bytes() == s.artifact
    with pytest.raises(ProviderError, match='read-only'):
        history.reconcile_no_charge(operation, confirmed=True,
            expected_context_sha256=rows[0]['context_sha256'])
    second = tmp_path / 'media-rebackup'
    verify_backup(second, create_backup(LibraryApp(root), second))
    assert all((second / 'sidecars' / p).read_bytes() == raw for p, raw in before.items())
    assert len(s.peer.calls) == 1
    return root


@pytest.mark.parametrize('capability,empty', MEDIA)
def test_canonical_media_plan_raw_and_derivative_survive_full_restore_rebackup(media, tmp_path, capability, empty):
    s = media(capability, empty)
    job, digest = start_media(s)
    result = s.jobs.run(job, approved=True, expected_plan_sha256=digest)
    assert result['status'] == 'complete' and result['completed'] == 1
    assert s.output.read_bytes() == s.artifact and s.source.read_bytes() == s.original
    row, = s.jobs.history.records()
    assert_media_record(s, row)
    s.source.unlink()
    s.output.unlink()
    root = roundtrip(s, tmp_path)
    restored = ProviderJobs(root, gateway=ProviderGateway(BudgetLedger(root / 'api-operations.sqlite'),
                                                         transport=s.peer))
    with pytest.raises(ProviderError, match='moved or restored'):
        restored.run(job, approved=True, expected_plan_sha256=digest)
    assert len(s.peer.calls) == 1


@pytest.mark.parametrize('capability,empty', MEDIA)
def test_ordinary_controller_uses_same_history_before_ocr_txt_conversion(media, tmp_path, capability, empty):
    s = media(capability, empty)
    _, policy = s.controller.preferences.task(capability, override=s.profile, mode='APPROVED_REMOTE')
    receipt = s.controller.run(s.profile, s.request, s.output, approved=True,
                              estimate_micros=100, task_policy=policy)
    assert s.output.read_bytes() == s.artifact
    rows = s.jobs.history.records()
    assert len(rows) == 1, 'The ordinary controller did not retain its completed operation in the shared history.'
    assert rows[0]['context']['operation'] == receipt['operation']
    assert rows[0]['context']['plan'] is None
    assert_media_record(s, rows[0])
    if capability == 'ocr':
        assert receipt['ocr_result']['text'].encode('utf-8') == s.artifact
    s.source.unlink()
    s.output.unlink()
    roundtrip(s, tmp_path)


@pytest.mark.parametrize('capability', ['transcription', 'voice_cloning', 'ocr'])
def test_completed_media_export_failure_retains_one_raw_result_without_resend(media, tmp_path, monkeypatch, capability):
    s = media(capability)
    job, digest = start_media(s)
    def failed_export(*args, **kwargs):
        raise OSError('synthetic selected-output publication failure')
    monkeypatch.setattr(jobs_module, 'publish_artifact', failed_export)
    with pytest.raises(OSError, match='selected-output publication'):
        s.jobs.run(job, approved=True, expected_plan_sha256=digest)
    assert not s.output.exists() and len(s.peer.calls) == 1
    assert s.ledger.report(job + '_0')[0]['state'] == 'complete'
    row, = s.jobs.history.records()
    assert_media_record(s, row)
    # Restore/open must use the private accepted bytes, not retry an already
    # completed provider call or depend on the failed external destination.
    roundtrip(s, tmp_path)


def test_existing_real_exit77_reservation_remains_unresolved_after_full_restore(prompt_setup, tmp_path):
    s = prompt_setup
    app = LibraryApp(s.root)
    workspace = app.create_workspace('Interrupted provider task')
    app.add_text(workspace, 'Retained original', 'Exact source retained after interruption.')
    original_exit77(s)
    original_rows = s.jobs.history.records()
    row, = original_rows
    operation, job = row['context']['operation'], row['context']['plan']
    assert row['state'] == 'reserved' and row['receipt'] is None
    target = tmp_path / 'interrupted-provider-backup'
    checksum = create_backup(app, target)
    verify_backup(target, checksum)
    restored_root = restore_backup(target, tmp_path / 'restored-interrupted-provider', checksum)
    assert not (restored_root / 'api-connections.json').exists()
    assert not (restored_root / 'api-operations.sqlite').exists()
    recovered = ProviderJobs(restored_root)
    restored_row, = recovered.history.records()
    assert restored_row['context'] == row['context']
    assert restored_row['context_sha256'] == row['context_sha256']
    assert restored_row['state'] == 'reserved', 'The backup lost the original unresolved reserved operation.'
    assert restored_row['receipt'] is None
    assert not restored_row['original_ledger'] and not restored_row['can_reconcile']
    assert recovered.summaries()[0]['billed_cost'] == 'unknown'
    with pytest.raises(ProviderError, match='No verified retained output'):
        recovered.history.artifact(operation)
    with pytest.raises(ProviderError, match='read-only'):
        recovered.history.reconcile_no_charge(operation, confirmed=True,
            expected_context_sha256=restored_row['context_sha256'])
    original_plan, _ = s.jobs.load(job)
    from carr_library.provider_jobs import ProviderReview
    from carr_library.security._files import json_bytes
    with pytest.raises(ProviderError, match='moved or restored'):
        recovered.run(job, approved=True, expected_plan_sha256=ProviderReview(json_bytes(original_plan)).fingerprint)
    second = tmp_path / 'interrupted-provider-rebackup'
    second_checksum = create_backup(LibraryApp(restored_root), second)
    verify_backup(second, second_checksum)
    third_root = restore_backup(second, tmp_path / 'twice-restored-interrupted-provider', second_checksum)
    twice_row, = ProviderHistory(third_root).records()
    assert twice_row['state'] == 'reserved' and twice_row['receipt'] is None
    assert not twice_row['original_ledger'] and not twice_row['can_reconcile']
    assert not s.transport.calls
