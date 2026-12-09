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
from carr_library import provider_audio as audio


def profile(capability, local=False):
    provider = 'elevenlabs' if capability == 'voice_cloning' else 'openai-compatible'
    endpoint = ('https://api.elevenlabs.io/v1' if provider == 'elevenlabs' else
                'http://127.0.0.1:8080/v1' if local else 'https://example.com/v1')
    return providers.ProviderProfile('selected', 'Reviewed account', provider, endpoint,
        audio.VOICE_CLONING_MODEL if capability == 'voice_cloning' else 'selected-model', (capability,), local=local)


PROFILES = [profile('transcription'), profile('transcription', True), profile('ocr'),
            profile('ocr', True), profile('voice_cloning')]


def request(capability):
    if capability in ('transcription', 'voice_cloning'):
        import wave
        stream = BytesIO()
        with wave.open(stream, 'wb') as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(16000)
            wav.writeframes(b'\x00\x00' * 160)
        sample = audio.AudioSample('sample-001.wav', stream.getvalue())
        return audio.ProviderAudioRequest(capability, (sample,), True,
            name='Public synthetic sample' if capability == 'voice_cloning' else '')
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
    monkeypatch.setattr(audio, 'read_audio_samples', forbidden)
    monkeypatch.setattr(media.OcrRequest, 'from_path', forbidden)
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
    if capability == 'transcription':
        assert typed.samples[0].data in raw and b'filename="sample-001.wav"' in raw
        assert content_type.startswith('multipart/form-data; boundary=carr-audio-')
        assert b'name="response_format"\r\n\r\njson' in raw
        assert row['limits']['request_bytes'] == audio.MAX_AUDIO_REQUEST
        assert row['limits']['audio_bytes'] == audio.MAX_AUDIO_BYTES
        assert row['limits']['duration_seconds']['minimum_exclusive'] == 0
        assert row['limits']['duration_seconds']['explicit_maximum'] is None
        assert row['parameters']['sample_rates'] == {'minimum': 8000, 'maximum': 192000}
        assert row['operations'][0]['request_schema']['constraints']['maximum_files'] == 1
        assert row['adapter_manifest'] == audio.audio_adapter_manifest()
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
        assert b'filename="sample-001.wav"' in raw and b'name="model"' not in raw
        assert row['limits']['audio_bytes'] == audio.MAX_AUDIO_BYTES
        assert row['parameters']['maximum_files'] == audio.MAX_AUDIO_FILES == 5
        assert row['operations'][0]['request_schema']['constraints']['rights_confirmed'] is True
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
    assert names == {'llm', 'tts', 'transcription', 'music', 'sound_effects', 'translation', 'ocr', 'voice_cloning'}
    assert len({row['provider'] for row in inventory}) == 6
    assert set(catalog.supported_capabilities()) == names
    assert not names & {'stt', 'voice_clone'}
    for capability in ('stt', 'voice_clone'):
        with pytest.raises(providers.ProviderError):
            profile(capability)


@pytest.mark.parametrize('local', [False, True])
def test_mixed_image_and_reasoning_profile_cannot_overstate_a_dedicated_contract(local):
    try:
        selected = replace(profile('ocr', local), capabilities=('llm', 'ocr'))
    except providers.ProviderError:
        # A dedicated-profile owner correctly refuses an inadmissible mixture.
        return
    rows = catalog.manifests_for_profile(selected)
    assert [row['capability'] for row in rows] == ['llm', 'ocr']
    assert rows[0]['limits']['response_bytes'] == providers._response_budget(selected, '/chat/completions')
    assert rows[0]['limits']['response_bytes'] == media.MAX_OCR_RESPONSE
    assert rows[1]['limits']['response_bytes'] == media.MAX_OCR_RESPONSE


def test_media_response_descriptions_do_not_turn_incomplete_text_or_clone_metadata_into_success():
    assert audio.decode_audio_response(request('transcription'), b'{"text":""}') == {'text': ''}
    with pytest.raises(audio.AudioRequestError):
        audio.decode_audio_response(request('transcription'), b'{"text":"part","finish_reason":"length"}')
    assert audio.decode_audio_response(request('voice_cloning'), b'{"voice_id":"selected-voice","requires_verification":true}')['requires_verification'] is True
    with pytest.raises(audio.AudioRequestError):
        audio.decode_audio_response(request('voice_cloning'), b'{"voice_id":"selected-voice"}')
    with pytest.raises(providers.ProviderError):
        media.decode_ocr_response(b'{"choices":[{"finish_reason":"length","message":{"content":"part"}}]}')
    with pytest.raises(audio.AudioRequestError):
        replace(request('voice_cloning'), rights_confirmed=False)
