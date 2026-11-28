"""Saved identity records use actual owner metadata without reopening source media."""
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
from uuid import uuid4
import wave

import pytest

from tests.assistant.test_translation import ready

from carr_library.application import LibraryApp
from carr_library.assistant import AssistantService, Scope
from carr_library.audio.jobs import atomic_json, read_json
from carr_library.audio.models import digest
from carr_library.operations import OperationFacade, ResourceBroker, ResourceLimits
from carr_library.operations.models import ResourceStateError
from carr_library.operations.records import format_record
from carr_library.transcription_receipt import PROTOCOL, validate_settings

STAMP = '2026-11-27T00:00:00+00:00'


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_json(path, value)


def asr(app, *, complete=False):
    identity = uuid4().hex
    row = dict(path='inputs/root-0/private.wav', root='inputs/root-0',
               relative='private.wav', bytes=1, sha256=sha256(b'x').hexdigest())
    value = dict(schema='carr-supplied-transcription-job/1', id=identity,
        title='PRIVATE SOURCE TITLE', created=STAMP, settings=validate_settings({}),
        runtime_manifest_sha256='a' * 64, model_sha256='b' * 64, inputs=[row],
        source_provenance=[dict(row, path=str(app.root.parent / 'PRIVATE.wav'),
                               root=str(app.root.parent))])
    path = app.root / 'transcription-jobs' / identity / 'job.json'
    save(path, value)
    if complete:
        save(path.parent / 'execution.json', dict(schema=value['schema'], state='complete',
            run_id='c' * 32, exit_code=0, updated=STAMP))
    return identity, path, value


def completion(path, definition):
    payload = dict(run_id='c' * 32, job_root=str(path.parent), job_config_sha256='d' * 64,
        results_root=str(path.parent / 'results'), output_settings={
            key: definition['settings'][key] for key in
            ('output_mode', 'include_headers', 'output_txt', 'output_srt', 'output_vtt', 'output_json')},
        inputs=[dict(row, effective_settings=definition['settings'],
            model_sha256=definition['model_sha256'], runtime_sha256=definition['runtime_manifest_sha256'])
                for row in definition['inputs']],
        outputs=[dict(path='private.txt', format='txt', source_indexes=[0],
                      bytes=9, sha256=sha256(b'PRIVATE!\n').hexdigest())])
    envelope = dict(schema=PROTOCOL, payload=payload, sha256=digest(payload))
    saved = path.parent / 'logs/completion-v1.json'
    save(saved, envelope)
    return saved, envelope


def test_completed_assistant_record_binds_plan_exact_checkpoint_and_existing_budget(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Private workspace')
    service = AssistantService(app)
    identity = service.submit(service.preview('List books', Scope(workspace)))
    service.run(identity)
    path = app.root / 'state/assistant' / (identity + '.json')
    before = path.read_bytes()
    data = read_json(path, limit=64 * 1024**2)
    record = OperationFacade(app).record('assistant', identity, workspace=workspace)
    assert record.schema == 'carr-operation-record/1'
    assert record.key == 'assistant:' + identity and record.to_dict()['job_id'] == record.key
    assert record.state == 'complete' and record.workspace_id == workspace
    assert record.settings_sha256 == data['plan_sha256'] == record.adapter.selection_sha256
    assert record.checkpoint_sha256 == sha256(before).hexdigest()
    assert record.budget == tuple((key, data['plan']['scope'][key])
                                  for key in ('max_steps', 'max_files', 'max_seconds', 'max_bytes'))
    assert record.parent_job_id is None and 'parent_job_id' in record.unavailable_fields
    assert record.created and record.updated and record.verification == 'recorded_metadata_only'
    assert str(app.root) not in json.dumps(record.to_dict())
    assert path.read_bytes() == before and not (app.root / 'api-operations.sqlite').exists()


def test_batch_identities_are_bounded_but_whole_selection_hash_does_not_depend_on_display_limit(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Originals')
    sources = []
    for index in range(3):
        source = tmp_path / ('PRIVATE-' + str(index) + '.txt')
        source.write_text('Private original ' + str(index), encoding='utf-8')
        sources.append(source)
    planned = app.plan_import_batch(workspace, sources)
    for source in sources:
        source.unlink()
    facade = OperationFacade(app)
    small = facade.record('import', planned['batch_id'], maximum_identities=1)
    full = facade.record('import', planned['batch_id'], maximum_identities=1000)
    assert small.source_identity_count == full.source_identity_count == 3
    assert len(small.sources) == 1 and small.source_identities_omitted == 2
    assert len(full.sources) == 3 and full.source_identities_omitted == 0
    assert small.input_selection_sha256 == full.input_selection_sha256
    expected = {sha256(('Private original ' + str(i)).encode()).hexdigest() for i in range(3)}
    assert {row.sha256 for row in full.sources} == expected
    assert small.checkpoint_sha256 == full.checkpoint_sha256
    assert 'PRIVATE' not in json.dumps(full.to_dict())
    assert not (app.root / 'runtime').exists()


@pytest.mark.parametrize('profile_name,version', [('ordinary', 1), ('streamed', 2), ('large', 3), ('pdf', 3)])
def test_all_current_document_request_versions_are_readable_without_originals(tmp_path, profile_name, version):
    from carr_library.extract.page_ocr import Config
    from carr_library.ingest.source_profiles import LargeTextProfile, PdfProfile
    from carr_library.ingest.streamed_text import TextProfile
    from carr_library.ingest.worker import prepare_request
    profiles = dict(ordinary=None, streamed=TextProfile(), large=LargeTextProfile(), pdf=PdfProfile())
    profile = profiles[profile_name]
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Requests')
    source = tmp_path / ('PRIVATE.pdf' if profile_name == 'pdf' else 'PRIVATE.txt')
    metadata = dict(title='PRIVATE TITLE', authors=(), language=None, edition=None, volume=None,
                    collections=(), work_id=uuid4().hex, edition_id=uuid4().hex)
    manifest = dict(sha256='1' * 64, size=7, mime='application/pdf' if profile_name == 'pdf' else 'text/plain')
    request = prepare_request(app.root, workspace, source, metadata, Config(),
                              expected_manifest=manifest, source_profile=profile)
    assert request['version'] == version
    facade = OperationFacade(app)
    assert facade.get('document', request['request_id']).status == 'pending'
    record = facade.record('document', request['request_id'], workspace=workspace)
    assert record.state == 'pending' and record.sources[0].sha256 == manifest['sha256']
    assert record.sources[0].bytes == 7 and record.settings_sha256
    assert record.adapter.model_id == Config().languages
    assert record.created is None and 'created' in record.unavailable_fields
    if profile is not None:
        assert dict(record.budget)['maximum_bytes'] == profile.maximum_bytes
    assert not source.exists() and str(source) not in json.dumps(record.to_dict())
    assert not (app.root / 'runtime').exists()


def test_document_profile_cannot_change_saved_version_or_join_another_workspace(tmp_path):
    from carr_library.extract.page_ocr import Config
    from carr_library.ingest.source_profiles import LargeTextProfile
    from carr_library.ingest.worker import prepare_request
    app = LibraryApp(tmp_path / 'library')
    first, second = app.create_workspace('First'), app.create_workspace('Second')
    metadata = dict(title='Test', authors=(), language=None, edition=None, volume=None,
                    collections=(), work_id=uuid4().hex, edition_id=uuid4().hex)
    request = prepare_request(app.root, first, tmp_path / 'absent.txt', metadata, Config(),
                              source_profile=LargeTextProfile())
    facade = OperationFacade(app)
    with pytest.raises(PermissionError):
        facade.record('document', request['request_id'], workspace=second)
    path = app.root / 'import-requests' / (request['request_id'] + '.json')
    save(path, dict(request, version=2))
    with pytest.raises(ValueError, match='profile'):
        facade.record('document', request['request_id'])


def test_prepared_asr_records_engine_and_source_hashes_without_loading_runtime(tmp_path, monkeypatch):
    from carr_library.transcription_service import TranscriptionService
    app = LibraryApp(tmp_path / 'library')
    identity, path, data = asr(app)
    monkeypatch.setattr(TranscriptionService, '__init__',
        lambda *args, **kwargs: pytest.fail('A saved identity read constructed the transcription owner.'))
    record = OperationFacade(app).record('asr', identity)
    assert record.state == 'prepared' and record.sources[0].sha256 == sha256(b'x').hexdigest()
    assert record.adapter.model_id == data['settings']['model']
    assert record.adapter.model_sha256 == 'b' * 64 and record.adapter.runtime_sha256 == 'a' * 64
    assert record.settings_sha256 == digest(data['settings'])
    assert record.artifacts == () and 'artifact_identities' in record.unavailable_fields
    assert 'PRIVATE' not in json.dumps(record.to_dict())
    assert not (path.parent / 'inputs').exists() and not (app.root / 'runtime').exists()


def test_completed_asr_missing_receipt_is_explicit_and_matching_receipt_stays_metadata_only(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    identity, path, data = asr(app, complete=True)
    facade = OperationFacade(app)
    missing = facade.record('asr', identity)
    assert missing.state == 'complete' and missing.artifact_identity_count == 0
    assert 'artifact_identities' in missing.unavailable_fields
    receipt, envelope = completion(path, data)
    record = facade.record('asr', identity)
    assert record.artifact_identity_count == 1 and record.artifacts[0].bytes == 9
    assert record.artifacts[0].sha256 == envelope['payload']['outputs'][0]['sha256']
    assert dict(record.supporting_checkpoints)[receipt.relative_to(app.root).as_posix()] == sha256(receipt.read_bytes()).hexdigest()
    assert record.verification == 'recorded_metadata_only'
    assert not (path.parent / 'results').exists()
    assert 'PRIVATE' not in json.dumps(record.to_dict())


@pytest.mark.parametrize('change', ['digest', 'run', 'source', 'bytes_bool', 'model', 'output_hash', 'empty', 'settings', 'output_settings'])
def test_asr_receipt_cannot_claim_another_execution_or_invalid_content_identity(tmp_path, change):
    app = LibraryApp(tmp_path / 'library')
    identity, path, data = asr(app, complete=True)
    receipt, envelope = completion(path, data)
    payload = envelope['payload']
    if change == 'run':
        payload['run_id'] = 'd' * 32
    elif change == 'source':
        payload['inputs'][0]['sha256'] = 'f' * 64
    elif change == 'bytes_bool':
        payload['inputs'][0]['bytes'] = True
    elif change == 'model':
        payload['inputs'][0]['model_sha256'] = 'e' * 64
    elif change == 'output_hash':
        payload['outputs'][0]['sha256'] = 'not-a-content-hash'
    elif change == 'empty':
        payload['outputs'] = []
    elif change == 'settings':
        payload['inputs'][0]['effective_settings'] = dict(data['settings'], language='uk')
    elif change == 'output_settings':
        payload['output_settings']['output_srt'] = True
    envelope['sha256'] = '0' * 64 if change == 'digest' else digest(payload)
    save(receipt, envelope)
    with pytest.raises(ValueError):
        OperationFacade(app).record('asr', identity)


def test_translation_record_never_constructs_vault_or_reveals_approval_text(tmp_path, monkeypatch):
    import carr_library.providers as providers
    from carr_library.assistant.translation import translation_approval
    from carr_library.assistant.translation_state import allocations, split_text, validate_translation_job
    app = LibraryApp(tmp_path / 'library')
    profile = providers.ProviderProfile('synthetic-profile', 'PRIVATE PROFILE', 'google-translation-v2',
        providers.GOOGLE_TRANSLATION_ENDPOINT, 'nmt', ('translation',), credential_ref='url-api-' + '8' * 32)
    text = 'PRIVATE ORIGINAL TRANSLATION TEXT'
    approval = translation_approval(profile, text, 'en', 'uk', 1000)
    value = dict(schema='carr-translation-job/1', id=approval.job_id, library_root=str(app.root),
        ledger_identity=[1, 2], created=STAMP, updated=STAMP, status='queued',
        profile=json.loads(json.dumps(asdict(profile))), title='PRIVATE TITLE',
        source_text=text, source_sha256=sha256(text.encode()).hexdigest(),
        source_language='en', target_language='uk', language_catalog_sha256='3' * 64,
        approval=json.loads(json.dumps(asdict(approval))),
        allocations=allocations(split_text(text), approval.budget_micros), receipts=[], pending=None)
    validate_translation_job(value, identity=approval.job_id)
    save(app.root / 'state/translation' / (approval.job_id + '.json'), value)
    def forbidden(*args, **kwargs):
        pytest.fail('A saved identity read constructed provider or vault.')
    monkeypatch.setattr(providers.ProviderGateway, '__init__', forbidden)
    monkeypatch.setattr(providers.WindowsCredentialVault, '__init__', forbidden)
    record = OperationFacade(app).record('translation', approval.job_id)
    assert record.adapter.adapter_id == 'google-translation-v2' and record.adapter.model_id == 'nmt'
    assert record.adapter.selection_sha256 == approval.profile_fingerprint
    assert dict(record.budget)['budget_micros'] == 1000
    assert record.sources[0].sha256 == value['source_sha256']
    encoded = json.dumps(record.to_dict())
    assert 'PRIVATE' not in encoded and profile.credential_ref not in encoded and str(app.root) not in encoded
    assert not (app.root / 'api-operations.sqlite').exists()


def test_recording_record_exposes_pcm_identity_without_opening_audio_or_device(tmp_path, monkeypatch):
    from carr_library.audio.recording import RecordingOptions, RecordingService
    app = LibraryApp(tmp_path / 'library')
    identity = uuid4().hex
    value = dict(schema='carr-recording/1', id=identity, filename=identity + '.wav',
        title='PRIVATE recording', created=STAMP,
        source=dict(kind='microphone', backend='dshow', device_id='d' * 64, name='PRIVATE device'),
        ffmpeg_sha256='c' * 64, completion='device-ended',
        limits=asdict(RecordingOptions(max_seconds=1, sample_rate=24000)),
        audio=dict(sha256='a' * 64, size_bytes=46, sample_rate=24000, channels=1,
                   frames=1, sample_width=2, duration_seconds=1 / 24000))
    path = app.root / 'state/studio/recordings' / (identity + '.json')
    save(path, value)
    for name in ('_audio', '_runtime'):
        monkeypatch.setattr(RecordingService, name, lambda *a: pytest.fail('Opened recording runtime or PCM.'))
    record = OperationFacade(app).record('recording', identity)
    assert record.artifacts[0].sha256 == 'a' * 64 and record.artifacts[0].bytes == 46
    assert record.adapter.runtime_sha256 == 'c' * 64
    assert dict(record.budget)['max_seconds'] == 1 and 'PRIVATE' not in format_record(record)
    assert not (app.root / 'runtime').exists()


class Tone:
    def cache_identity(self, voice):
        return {'fixture': 'operation-record-synthetic-pcm-1', 'voice': voice}

    def synthesize(self, text, output, **kwargs):
        with wave.open(str(output), 'wb') as stream:
            stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
            stream.writeframes(struct.pack('<h', 3000) * 800)
        return output


def test_actual_completed_production_is_projected_without_reopening_sealed_audio(tmp_path, monkeypatch):
    from carr_library.audio import ffmpeg as audio
    from carr_library.audio.production import parse_script, render_project
    from carr_library.audio.runtime import resolve_ffmpeg
    app = LibraryApp(tmp_path / 'library')
    identity = uuid4().hex
    directory = app.root / 'audio-projects' / identity / 'audio'
    plan = parse_script('[output sample_rate=8000]\nNarrator: Private narration.\n[pause 0.1]')
    result = render_project(plan, directory, engine=Tone(), ffmpeg=resolve_ffmpeg())
    output = Path(result['output'])
    original = output.read_bytes()
    marker = read_json(result['manifest'], limit=16 * 1024**2)
    monkeypatch.setattr(audio, 'wav_info', lambda *a, **kw: pytest.fail('The view reopened PCM.'))
    record = OperationFacade(app).record('studio', identity)
    assert record.project_id == identity and record.state == 'complete'
    assert record.source_revision == plan.source_sha256
    assert {row.sha256 for row in record.artifacts} == {row['sha256'] for row in marker['files']}
    assert record.adapter.selection_sha256 == result['run_key']
    assert record.artifact_identity_count == len(marker['files'])
    assert output.read_bytes() == original and 'Private narration' not in format_record(record)


def test_actual_converted_media_records_original_and_output_identities_without_reverification(tmp_path, monkeypatch):
    from carr_library.audio import media_worker
    from carr_library.audio.media_conversion import MediaConversionService
    from carr_library.audio.media_types import ConversionAllowance, ConversionPreset, MediaChoice
    from carr_library.audio.runtime import resolve_ffmpeg
    app = LibraryApp(tmp_path / 'library')
    source = tmp_path / 'PRIVATE original.wav'
    Tone().synthesize('', source)
    before = source.read_bytes()
    broker = ResourceBroker.for_app(app.root, limits=ResourceLimits(cpu_slots=2,
        memory_bytes=1024**3, disk_bytes=256 * 1024**2, min_free_disk_bytes=0))
    service = MediaConversionService(app.root, ffmpeg=resolve_ffmpeg(), broker=broker)
    selected = service.inspect([source])[0]
    identity = service.prepare([MediaChoice(selected, selected.streams[0].index,
        ConversionPreset(sample_rate=24000, channels=1))],
        allowance=ConversionAllowance(disk_bytes=32 * 1024**2))
    service.run(identity)
    summary = service.verify(identity)
    monkeypatch.setattr(media_worker, 'inspect_file', lambda *a, **kw: pytest.fail('The view reinspected source media.'))
    monkeypatch.setattr(MediaConversionService, 'verify', lambda *a, **kw: pytest.fail('The view reverified output media.'))
    record = OperationFacade(app).record('media', identity)
    assert record.state == 'complete' and record.sources[0].sha256 == sha256(before).hexdigest()
    assert record.artifacts[0].sha256 == summary['outputs'][0]['sha256']
    assert dict(record.budget)['disk_bytes'] == 32 * 1024**2
    assert source.read_bytes() == before and 'PRIVATE' not in json.dumps(record.to_dict())
    assert broker.snapshot()['leases'] == []


@pytest.mark.parametrize('target', ['primary', 'execution'])
def test_read_refuses_primary_or_independently_changed_execution_snapshot(tmp_path, monkeypatch, target):
    import carr_library.audio.model_manifest as manifests
    app = LibraryApp(tmp_path / 'library')
    identity, path, data = asr(app, complete=True)
    completion(path, data)
    original = manifests._read_json_snapshot
    changed = [False]
    def race(selected, **kwargs):
        value = original(selected, **kwargs)
        if Path(selected).name == 'completion-v1.json' and not changed[0]:
            changed[0] = True
            if target == 'primary':
                save(path, dict(data, title='Changed source selection label'))
            else:
                execution = path.parent / 'execution.json'
                current = read_json(execution)
                save(execution, dict(current, updated='2026-11-27T00:00:01+00:00'))
        return value
    monkeypatch.setattr(manifests, '_read_json_snapshot', race)
    with pytest.raises(ResourceStateError, match='changed during inspection'):
        OperationFacade(app).record('asr', identity)
    assert changed == [True]


@pytest.mark.parametrize('maximum', [0, 1001, True, 1.5])
def test_display_budget_requires_bounded_integer_before_reading_any_checkpoint(tmp_path, maximum):
    app = LibraryApp(tmp_path / 'library')
    with pytest.raises(ValueError, match='1000'):
        OperationFacade(app).record('asr', uuid4().hex, maximum_identities=maximum)
    assert not (app.root / 'transcription-jobs').exists()


def test_cancel_alias_byte_budget_and_rebound_library_fail_without_job_mutation(tmp_path, monkeypatch):
    import carr_library.operations.facade as facade_module
    app = LibraryApp(tmp_path / 'library')
    identity, path, _ = asr(app)
    before = path.read_bytes()
    facade = OperationFacade(app)
    with pytest.raises(InterruptedError):
        facade.record('asr', identity, cancelled=lambda: True)
    monkeypatch.setattr(facade_module, '_MAX_METADATA_BYTES', 10)
    with pytest.raises(ResourceStateError, match='read budget'):
        facade.record('asr', identity)
    monkeypatch.setattr(facade_module, '_MAX_METADATA_BYTES', 256 * 1024**2)
    alias = tmp_path / 'alias.json'
    os.link(path, alias)
    with pytest.raises(ValueError):
        facade.record('asr', identity)
    alias.unlink()
    app.root = LibraryApp(tmp_path / 'other').root
    with pytest.raises(ResourceStateError, match='changed'):
        facade.record('asr', identity)
    assert path.read_bytes() == before


def test_identity_snapshot_rejects_duplicate_json_keys_instead_of_picking_a_value(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    identity, path, _ = asr(app)
    raw = path.read_text(encoding='utf-8').rstrip()
    path.write_text(raw[:-1] + ', "id": "' + identity + '"}\n', encoding='utf-8')
    with pytest.raises(ValueError):
        OperationFacade(app).record('asr', identity)


def test_completed_structured_translation_counts_literal_and_remote_parts(ready):
    from carr_library.assistant.translation import translation_approval
    from carr_library.assistant.translation_state import job_parts, split_text
    from carr_library.assistant.translation_structure import capture_text
    service, profile, vault, transport = ready
    source = '# Exact heading\r\n\r\nOriginal paragraph.\n\n' + chr(96) * 3 + 'python\npreserve(12)\n' + chr(96) * 3 + '\n## Next\nTail.'
    document = capture_text(source, title='Structured source', markdown=True)
    approval = translation_approval(profile, source, 'en', 'uk', 3_000_000, structure=document)
    identity = service.submit(profile, source, 'en', 'uk', approval=approval, structure=document)
    assert service.resume(identity)['status'] == 'complete'
    job = service.jobs.load(identity)
    parts, mask = job_parts(job)
    assert len(parts) > len(split_text(source)) and len(job['receipts']) == len(parts)
    app = LibraryApp(service.root)
    facade = OperationFacade(app)
    view = facade.get('translation', identity)
    assert view.completed == view.total == len(parts)
    before_calls = len(transport.calls)
    record = facade.record('translation', identity)
    assert record.state == 'complete' and record.artifact_identity_count == len(parts)
    assert len(transport.calls) == before_calls and source not in format_record(record)
