from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import pytest
from carr_library import providers
from carr_library.audio.engines import Voice
from carr_library.provider_capabilities import capability_record, voice_capability_record


def test_source_bound_manifest_does_not_claim_model_attestation():
    profile = providers.ProviderProfile('local', 'Local', 'openai-compatible',
        'http://127.0.0.1:8123/v1', 'selected-model', ('llm',), local=True)
    record = capability_record(profile, 'llm')
    assert record['implementation_sha256'] == sha256(Path(providers.__file__).read_bytes()).hexdigest()
    assert record['model_id'] == profile.model and 'does not attest' in record['model_identity']
    assert record['languages'] is None and record['cost']['billed_cost'].startswith('unknown')
    changed = capability_record(replace(profile, model='different'), 'llm')
    assert changed['profile_fingerprint'] != record['profile_fingerprint']
    assert changed['implementation_sha256'] == record['implementation_sha256']


@pytest.mark.parametrize('capability,minimum,maximum', [('music',3,600), ('sound_effects',1,30)])
def test_duration_contract_matches_actual_admission(capability, minimum, maximum):
    profile = providers.ProviderProfile('audio','Audio','elevenlabs','https://api.elevenlabs.io/v1','model',(capability,))
    record = capability_record(profile, capability)
    assert record['limits']['minimum_seconds'] == minimum and record['limits']['maximum_seconds'] == maximum
    for value in (minimum, maximum):
        providers.ProviderRequest(capability, 'Explicit prompt', duration_seconds=value)
    for value in (minimum-1, maximum+1):
        with pytest.raises(providers.ProviderError):
            providers.ProviderRequest(capability, 'Explicit prompt', duration_seconds=value)
    assert not record['streaming'] and not record['job_polling'] and not record['remote_job_cancellation']


@pytest.mark.parametrize('engine,schema', [('piper','local-speech-2'), ('dordiai-voices','dordiai-speech-3')])
def test_local_voice_reuses_exact_installed_declarations_without_discovery(engine, schema):
    voice = Voice(engine+':voice','Reviewed voice',('uk-UA','en-US'),engine,
        controls=('rate',),license='Exact fixture terms',revision='reviewed-revision')
    record = voice_capability_record(voice)
    assert record['languages'] == ['uk-UA','en-US'] and record['controls'] == ['rate']
    assert record['rights'] == voice.license and record['voice_revision'] == voice.revision
    assert record['request_schema'] == schema and 'not listening acceptance' in record['qualification']


@pytest.mark.parametrize('provider,request_type,endpoint,model', [
    ('google-translation-v2',providers.GoogleTranslationRequest,providers.GOOGLE_TRANSLATION_ENDPOINT,'nmt'),
    ('libretranslate-local',providers.LocalTranslationRequest,'http://127.0.0.1:8123','reviewed-runtime')])
def test_translation_character_and_response_contract_matches_admission(provider,request_type,endpoint,model):
    profile = providers.ProviderProfile('translation','Translation',provider,endpoint,model,
        ('translation',),local=provider=='libretranslate-local')
    record = capability_record(profile,'translation')
    assert record['limits']['max_response_bytes'] == providers.MAX_TRANSLATION_RESPONSE
    assert 'max_text_utf8_bytes' not in record['limits']
    bound = record['limits']['max_text_characters']
    request_type('я'*bound,'en','uk')
    with pytest.raises(providers.ProviderError):
        request_type('я'*(bound+1),'en','uk')


def test_stt_uses_actual_typed_audio_contract_and_implementation():
    from carr_library import provider_stt
    profile = providers.ProviderProfile('stt','Recognition',provider_stt.PROVIDER,
        provider_stt.ENDPOINT,provider_stt.MODEL,('stt',))
    record = capability_record(profile,'stt')
    assert record['request_schema'] == provider_stt.PROTOCOL
    assert record['limits']['max_audio_bytes'] == provider_stt.MAX_INPUT_BYTES
    assert record['limits']['max_response_bytes'] == provider_stt.MAX_RESPONSE_BYTES
    assert record['input_formats'] == sorted(provider_stt.SUFFIXES) and record['privacy'] == provider_stt.RETENTION
    assert record['implementation_files']['provider_stt.py'] == sha256(Path(provider_stt.__file__).read_bytes()).hexdigest()
    with pytest.raises(providers.ProviderError):
        providers.ProviderRequest('stt','Text cannot substitute a reviewed recording')
