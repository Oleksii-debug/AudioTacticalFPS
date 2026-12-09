"""Selected-image metadata extends the one installed passive registry."""
import json

import pytest

from carr_library import provider_capabilities as catalog
from carr_library import provider_media as media
from carr_library import providers


@pytest.mark.parametrize('local', [False, True])
def test_ocr_record_matches_enforced_image_transport_and_never_opens_service(local, monkeypatch):
    endpoint = 'http://127.0.0.1:8123/v1' if local else 'https://example.com/v1'
    profile = providers.ProviderProfile('image', 'Selected image account', 'openai-compatible',
        endpoint, 'selected-image-model', ('ocr',), credential_ref='url-api-' + 'a' * 32, local=local)
    def forbidden(*args, **kwargs):
        raise AssertionError('Inspecting an adapter must not probe a service or credential vault.')
    monkeypatch.setattr(providers.socket, 'getaddrinfo', forbidden)
    monkeypatch.setattr(providers.WindowsCredentialVault, 'get', forbidden)
    record = catalog.manifest_for(profile, 'ocr')
    operation, = record['operations']
    assert operation['route'] == '/chat/completions' and operation['method'] == 'POST'
    assert operation['request_schema']['validator'] == 'carr_library.provider_media.OcrRequest'
    assert operation['response']['empty_text_is_valid'] is True
    assert record['limits']['request_bytes'] == media.MAX_OCR_REQUEST
    assert record['limits']['response_bytes'] == providers._response_budget(profile, operation['route']) == media.MAX_OCR_RESPONSE
    assert record['limits']['image_bytes'] == media.MAX_OCR_IMAGE
    assert record['limits']['image_pixels'] == media.MAX_OCR_PIXELS
    assert record['limits']['total_seconds_by_operation']['extract-text'] == (600 if local else 120)
    assert record['authorization']['manifest_grants_permission'] is False
    assert record['availability']['service_contacted'] is False
    assert profile.credential_ref not in json.dumps(record)
    assert 'ocr' in catalog.supported_capabilities()
    record['limits']['image_bytes'] = 1
    assert catalog.manifest_for(profile, 'ocr')['limits']['image_bytes'] == media.MAX_OCR_IMAGE


def test_canonical_audio_records_remain_exact_adapter_owned_after_ocr_extension():
    from carr_library import provider_audio
    for provider, capability, model in (
            ('openai-compatible', 'transcription', 'user-selected-transcription-model'),
            ('elevenlabs', 'voice_cloning', provider_audio.VOICE_CLONING_MODEL)):
        endpoint = 'https://api.elevenlabs.io/v1' if provider == 'elevenlabs' else 'https://example.com/v1'
        profile = providers.ProviderProfile('audio', 'Selected audio account', provider,
            endpoint, model, (capability,))
        record = catalog.manifest_for(profile, capability)
        assert record['adapter_manifest'] == provider_audio.audio_adapter_manifest()
        assert record['operations'][0]['request_schema']['validator'] == 'carr_library.provider_audio.ProviderAudioRequest'
    assert not {'stt', 'voice_clone'} & set(catalog.supported_capabilities())
