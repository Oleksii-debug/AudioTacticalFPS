"""The offline capability declaration must describe each admitted profile."""
import json

import pytest

from carr_library.provider_capabilities import SCHEMA, capability_manifest
from carr_library.providers import (
    ProviderProfile, ProviderError, GOOGLE_TRANSLATION_ENDPOINT,
    QWEN_TRANSLATION_PROVIDER, HYMT_CONTEXT_MODEL,
)
from carr_library.provider_media import MAX_OCR_IMAGE, MAX_CLONE_AUDIO
from carr_library.provider_transcription import MAX_TRANSCRIPTION_AUDIO


@pytest.mark.parametrize('provider,capability,route', [
    ('openai-compatible', 'llm', '/chat/completions'),
    ('openai-compatible', 'stt', '/audio/transcriptions'),
    ('openai-compatible', 'ocr', '/chat/completions'),
    ('elevenlabs', 'tts', '/text-to-speech/{voice_id}'),
    ('elevenlabs', 'music', '/music'),
    ('elevenlabs', 'sound_effects', '/sound-generation'),
    ('elevenlabs', 'voice_clone', '/voices/add'),
])
def test_each_installed_media_task_has_versioned_non_authorizing_description(provider, capability, route, monkeypatch):
    endpoint = 'https://api.elevenlabs.io/v1' if provider == 'elevenlabs' else 'https://example.com/v1'
    profile = ProviderProfile('account', 'Reviewed account', provider, endpoint, 'selected-model',
                              (capability,), credential_ref='url-api-' + 'a' * 32)
    import socket
    from carr_library import providers
    def forbidden(*args, **kwargs):
        raise AssertionError('Inspecting capabilities must not access the network or secret vault.')
    monkeypatch.setattr(socket, 'getaddrinfo', forbidden)
    monkeypatch.setattr(providers.WindowsCredentialVault, 'get', forbidden)
    result = capability_manifest(profile)
    assert result['schema'] == SCHEMA and result['profile_fingerprint'] == profile.fingerprint
    assert result['authority']['default_mode'] == 'LOCAL_ONLY'
    assert result['authority']['defaults_grant_permission'] is False
    assert result['authority']['import_grants_permission'] is False
    assert result['account_or_model_quality_verified'] is False
    assert result['accounting']['unknown_cost_requires_approval'] is True
    row, = result['capabilities']
    assert row['capability'] == capability and row['route'] == route
    assert not row['automatic_retry'] and not row['automatic_fallback']
    assert not row['streaming'] and not row['polling']
    assert row['documentation'] and all(url.startswith('https://') for url in row['documentation'])
    assert profile.credential_ref not in json.dumps(result)
    row['route'] = '/mutated-caller-copy'
    assert capability_manifest(profile)['capabilities'][0]['route'] == route


def test_file_limits_and_voice_verification_are_exposed_without_overclaim():
    stt = ProviderProfile('stt', 'Speech', 'openai-compatible', 'https://example.com/v1', 'user-model', ('stt',))
    ocr = ProviderProfile('ocr', 'Image', 'openai-compatible', 'https://example.com/v1', 'user-model', ('ocr',))
    clone = ProviderProfile('clone', 'Voice', 'elevenlabs', 'https://api.elevenlabs.io/v1', 'ivc', ('voice_clone',))
    assert capability_manifest(stt)['capabilities'][0]['app_selected_audio_bytes'] == MAX_TRANSCRIPTION_AUDIO
    assert capability_manifest(ocr)['capabilities'][0]['app_selected_image_bytes'] == MAX_OCR_IMAGE
    row = capability_manifest(clone)['capabilities'][0]
    assert row['app_selected_audio_bytes'] == MAX_CLONE_AUDIO
    assert row['speaker_consent_required'] is True
    assert 'requires_verification' in row['response'] and 'not sent' in row['model_selection']


def test_existing_translation_versions_and_local_context_remain_distinct():
    from carr_library.assistant.translation_qwen import MODEL
    profiles = [
        ProviderProfile('basic', 'Basic', 'google-translation-v2', GOOGLE_TRANSLATION_ENDPOINT, 'nmt', ('translation',)),
        ProviderProfile('advanced', 'Advanced', 'google-translation-v3',
                        'https://translation.googleapis.com/v3/projects/123456/locations/us-central1',
                        'general/nmt', ('translation',)),
        ProviderProfile('libre', 'Local', 'libretranslate-local', 'http://127.0.0.1:5000', 'local-model', ('translation',), local=True),
        ProviderProfile('context', 'Context', 'libretranslate-local', 'http://127.0.0.1:5001', HYMT_CONTEXT_MODEL, ('translation',), local=True),
        ProviderProfile('qwen', 'Qwen', QWEN_TRANSLATION_PROVIDER, 'http://127.0.0.1:5002', MODEL, ('translation',), local=True),
    ]
    rows = [capability_manifest(p)['capabilities'][0] for p in profiles]
    assert [r['route'] for r in rows] == ['profile endpoint', ':translateText', '/translate', '/translate', '/completion']
    assert 'optional_context_route' not in rows[2]
    assert rows[3]['optional_context_route'] == '/translate-context'
    assert rows[4]['discovery_route'] == '/v1/models'
    assert 'same-project glossary' in rows[1]['caller_parameters']


def test_unknown_untyped_profile_cannot_advertise_capabilities():
    with pytest.raises(ProviderError):
        capability_manifest({'capabilities': ['uninstalled-extension']})


def test_combined_remote_image_and_chat_account_describes_actual_transport_bound():
    from carr_library.provider_media import MAX_OCR_RESPONSE
    from carr_library.providers import _response_budget
    profile = ProviderProfile('combined', 'Image and chat', 'openai-compatible',
                              'https://example.com/v1', 'user-model', ('llm', 'ocr'))
    row = capability_manifest(profile)['capabilities'][0]
    assert row['capability'] == 'llm'
    assert row['app_response_bytes'] == _response_budget(profile, '/chat/completions') == MAX_OCR_RESPONSE
    assert row['app_total_seconds'] == 120
