"""Composed passive registry matches the actual selected-file gateway.

Requests stop before the ledger/credential/transport boundary. These checks
qualify metadata and mode admission, not a remote account or model execution.
"""
from contextlib import nullcontext
from dataclasses import replace
from io import BytesIO
import json
from types import SimpleNamespace

import pytest

from carr_library import providers
from carr_library import provider_capabilities as catalog
from carr_library import provider_media as media
from carr_library import provider_transcription as speech


def profile(capability, local=False):
    provider = 'elevenlabs' if capability == 'voice_clone' else 'openai-compatible'
    endpoint = ('https://api.elevenlabs.io/v1' if provider == 'elevenlabs' else
                'http://127.0.0.1:8080/v1' if local else 'https://example.com/v1')
    return providers.ProviderProfile('selected', 'Reviewed account', provider, endpoint,
        'selected-model', (capability,), local=local)


PROFILES = [profile('stt'), profile('stt', True), profile('ocr'),
            profile('ocr', True), profile('voice_clone')]


def request(capability):
    if capability == 'stt':
        return speech.TranscriptionRequest(b'public synthetic selected fixture', 'wav')
    if capability == 'voice_clone':
        return media.VoiceCloneRequest('Public synthetic sample',
            (media.VoiceSample('private-original-name.wav', 'audio/wav', b'public fixture'),), True)
    from PIL import Image
    image = BytesIO()
    Image.new('RGB', (1, 1), 'white').save(image, format='PNG')
    return media.OcrRequest('private-original-name.png', 'image/png', image.getvalue())


@pytest.mark.parametrize('selected', PROFILES, ids=lambda p: p.capabilities[0] + ('-local' if p.local else '-remote'))
def test_selected_media_passive_json_keeps_availability_and_quality_unknown(monkeypatch, selected):
    def forbidden(*args, **kwargs):
        raise AssertionError('Capability lookup attempted active work.')
    for name in ('ProfileStore', 'BudgetLedger', 'WindowsCredentialVault', 'DirectTransport'):
        monkeypatch.setattr(providers, name, forbidden)
    monkeypatch.setattr(providers.socket, 'getaddrinfo', forbidden)
    monkeypatch.setattr(speech.TranscriptionRequest, 'from_path', forbidden)
    monkeypatch.setattr(media.OcrRequest, 'from_path', forbidden)
    monkeypatch.setattr(media.VoiceCloneRequest, 'from_path', forbidden)
    selected = replace(selected, credential_ref='url-api-' + 'a' * 32)
    row, = catalog.profile_capabilities(selected)
    encoded = json.dumps(row, sort_keys=True, allow_nan=False)
    assert json.loads(encoded) == row
    assert row['capability'] == selected.capabilities[0] and row['profile_fingerprint'] == selected.fingerprint
    assert selected.credential_ref not in encoded and 'credential_ref' not in encoded
    assert row['schema'] == catalog.SCHEMA and row['version'] == 1
    assert not any(row['availability'].values()) and row['cost']['price'] is None
    assert row['authorization']['manifest_grants_permission'] is False
    assert row['languages']['supported'] is None and row['languages']['quality_verified'] is False
    assert row['execution']['automatic_retry'] is False and row['execution']['automatic_provider_fallback'] is False
    assert row['execution']['provider_cancel_endpoint'] is False
    assert 'uncertain' in row['execution']['cancellation_after_dispatch']
    row['operations'].clear()
    assert catalog.manifest_for(selected, selected.capabilities[0])['operations']


@pytest.mark.parametrize('selected', PROFILES, ids=lambda p: p.capabilities[0] + ('-local' if p.local else '-remote'))
def test_media_routes_wire_limits_and_schema_match_actual_gateway_before_reservation(monkeypatch, selected):
    capability = selected.capabilities[0]
    typed = request(capability)
    row = catalog.manifest_for(selected, capability)
    operation, = row['operations']
    captured = []
    def boundary(actual_profile, actual_request, approval, operation_id, estimate, route, raw, cancelled, *, content_type=None):
        captured.append((actual_profile, actual_request, route, raw, content_type))
        return b'no execution: reservation boundary observed'
    gateway = providers.ProviderGateway(SimpleNamespace(_operation_guard=lambda identity: nullcontext()), transport=object())
    monkeypatch.setattr(gateway, '_perform_reserved', boundary)
    approval = providers.JobApproval('review', selected.fingerprint, (typed.fingerprint(selected),),
        mode='LOCAL_ONLY' if selected.local else 'APPROVED_REMOTE', allow_loopback=selected.local, budget_micros=0)
    gateway.perform(selected, typed, approval=approval, operation_id='described-request', estimated_micros=0)
    actual_profile, actual_request, route, raw, content_type = captured.pop()
    assert not captured and actual_profile is selected and actual_request is typed
    assert route == operation['route'] and operation['method'] == 'POST'
    assert operation['request_schema']['validator'] == type(typed).__module__ + '.' + type(typed).__qualname__
    assert row['limits']['response_bytes'] == providers._response_budget(selected, route)
    assert len(raw) <= row['limits']['request_bytes'] and b'private-original-name' not in raw
    if capability == 'stt':
        assert typed.audio in raw and b'filename="audio.wav"' in raw
        assert content_type.startswith('multipart/form-data; boundary=resonance-upload-')
        assert b'name="response_format"\r\n\r\njson' in raw and b'name="stream"\r\n\r\nfalse' in raw
        assert row['limits']['request_bytes'] == speech.MAX_TRANSCRIPTION_REQUEST
        assert row['limits']['audio_bytes'] == speech.MAX_TRANSCRIPTION_AUDIO
        assert row['limits']['duration_seconds'] is None
        assert row['operations'][0]['request_schema']['constraints']['audio_container_or_duration_validated'] is False
    elif capability == 'ocr':
        body = json.loads(raw)
        assert content_type == 'application/json' and body['stream'] is False
        assert body['messages'][0]['content'][0]['text'] == row['parameters']['instruction']['fixed']
        assert row['limits']['image_bytes'] == media.MAX_OCR_IMAGE
        assert row['limits']['pixels'] == media.MAX_OCR_PIXELS
        assert row['limits']['dimension'] == media.MAX_OCR_DIMENSION
        assert row['limits']['total_seconds_by_operation']['extract-image-text'] == (
            providers.LOCAL_LLM_TOTAL_SECONDS if selected.local else 120)
    else:
        assert b'filename="sample-1.wav"' in raw and b'name="model"' not in raw
        assert row['limits']['audio_bytes'] == media.MAX_CLONE_AUDIO
        assert row['parameters']['maximum_files'] == 10 and row['parameters']['rights_confirmed']['required']
        assert row['voices']['verification_may_be_required'] and not row['voices']['usable_voice_verified']
        assert 'not sent' in row['parameters']['model']['selection']


@pytest.mark.parametrize('selected', PROFILES, ids=lambda p: p.capabilities[0] + ('-local' if p.local else '-remote'))
@pytest.mark.parametrize('mode', ['LOCAL_ONLY', 'APPROVED_REMOTE', 'HYBRID'])
def test_declared_modes_match_real_composed_gateway_admission(monkeypatch, selected, mode):
    typed = request(selected.capabilities[0])
    captured = []
    gateway = providers.ProviderGateway(SimpleNamespace(_operation_guard=lambda identity: nullcontext()), transport=object())
    def boundary(*args, **kwargs):
        captured.append(True)
        return b'no execution'
    monkeypatch.setattr(gateway, '_perform_reserved', boundary)
    approval = providers.JobApproval('mode-review', selected.fingerprint, (typed.fingerprint(selected),),
        mode=mode, allow_loopback=selected.local, budget_micros=0)
    allowed = mode in catalog.manifest_for(selected, selected.capabilities[0])['authorization']['allowed_modes']
    if allowed:
        gateway.perform(selected, typed, approval=approval, operation_id='mode-review', estimated_micros=0)
        assert captured == [True]
    else:
        with pytest.raises(providers.ProviderError):
            gateway.perform(selected, typed, approval=approval, operation_id='mode-review', estimated_micros=0)
        assert not captured


def test_inventory_uses_eight_real_capability_names_and_six_adapter_ids():
    inventory = catalog.provider_capability_manifest()['adapters']
    names = {row['capability'] for row in inventory}
    assert names == {'llm', 'tts', 'stt', 'music', 'sound_effects', 'translation', 'ocr', 'voice_clone'}
    assert len({row['provider'] for row in inventory}) == 6
    assert set(catalog.supported_capabilities()) == names
    assert not names & {'transcription', 'voice_cloning'}
    for capability in ('transcription', 'voice_cloning'):
        with pytest.raises(providers.ProviderError):
            profile(capability)


@pytest.mark.parametrize('local', [False, True])
def test_mixed_image_and_reasoning_profile_reports_actual_shared_response_budget(local):
    selected = replace(profile('ocr', local), capabilities=('llm', 'ocr', 'stt'))
    rows = catalog.manifests_for_profile(selected)
    assert [row['capability'] for row in rows] == ['llm', 'ocr', 'stt']
    assert rows[0]['limits']['response_bytes'] == providers._response_budget(selected, '/chat/completions')
    assert rows[0]['limits']['response_bytes'] == media.MAX_OCR_RESPONSE
    assert rows[1]['limits']['response_bytes'] == media.MAX_OCR_RESPONSE


def test_media_response_descriptions_do_not_turn_incomplete_text_or_clone_metadata_into_success():
    assert speech.decode_transcription_response(b'{"text":""}') == ''
    with pytest.raises(providers.ProviderError):
        speech.decode_transcription_response(b'{"text":"part","finish_reason":"length"}')
    assert media.decode_voice_clone_response(b'{"voice_id":"selected-voice","requires_verification":true}')['requires_verification'] is True
    with pytest.raises(providers.ProviderError):
        media.decode_voice_clone_response(b'{"voice_id":"selected-voice"}')
    with pytest.raises(providers.ProviderError):
        media.decode_ocr_response(b'{"choices":[{"finish_reason":"length","message":{"content":"part"}}]}')
    with pytest.raises(providers.ProviderError):
        media.VoiceCloneRequest('No permission', (media.VoiceSample('fixture.wav', 'audio/wav', b'fixture'),), False)
