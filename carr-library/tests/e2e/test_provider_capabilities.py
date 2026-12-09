"""Passive capability records stay bound to the existing request/gateway owners.

No model, socket, OS credential or paid provider is used. Routing comparisons
stop at the existing gateway's reservation boundary; they are metadata contract
checks, not evidence that a remote provider or an optional model was executed.
"""
from contextlib import nullcontext
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import json
from types import SimpleNamespace

import pytest

from carr_library import provider_capabilities as catalog
from carr_library import providers
from carr_library.audio.engines import Voice
from carr_library.provider_capabilities import capability_record, voice_capability_record
from carr_library.assistant import translation_qwen


def profile(provider='openai-compatible', capability='llm', *, local=False, model=None):
    endpoint = 'http://127.0.0.1:8080/v1' if local else 'https://example.com/v1'
    if provider == 'elevenlabs':
        endpoint = 'https://api.elevenlabs.io/v1'
    elif provider == 'google-translation-v2':
        endpoint, model = providers.GOOGLE_TRANSLATION_ENDPOINT, 'nmt'
    elif provider == 'google-translation-v3':
        endpoint = 'https://translation.googleapis.com/v3/projects/123/locations/us-central1'
        model = 'general/nmt'
    elif provider in providers.LOCAL_TRANSLATION_PROVIDERS:
        local, endpoint = True, 'http://127.0.0.1:8080'
        if provider == providers.QWEN_TRANSLATION_PROVIDER:
            model = translation_qwen.MODEL
    return providers.ProviderProfile('selected', 'Selected account', provider,
        endpoint, model or 'selected-model', (capability,), local=local)


PROFILES = [
    profile(), profile(local=True),
    *(profile('elevenlabs', item) for item in ('tts', 'music', 'sound_effects')),
    *(profile(item, 'translation') for item in providers.TRANSLATION_PROVIDERS),
    profile(providers.LOCAL_TRANSLATION_PROVIDER, 'translation', model=providers.HYMT_CONTEXT_MODEL),
]


@pytest.mark.parametrize('selected', PROFILES, ids=lambda item: item.provider + '-' + item.model + ('-local' if item.local else '-remote'))
def test_current_adapter_records_are_json_private_fresh_and_not_authority(selected):
    selected = (replace(selected, credential_ref='url-api-' + 'a' * 32)
                if selected.provider not in providers.LOCAL_TRANSLATION_PROVIDERS else selected)
    record = catalog.manifest_for(selected, selected.capabilities[0])
    encoded = json.dumps(record, ensure_ascii=False, sort_keys=True, allow_nan=False)
    assert json.loads(encoded) == record
    assert record['schema'] == 'carr-provider-capability/1' and record['version'] == 1
    assert record['profile_id'] == selected.id and record['profile_fingerprint'] == selected.fingerprint
    assert record['provider'] == selected.provider and record['model'] == selected.model
    assert 'credential_ref' not in encoded and 'url-api-' not in encoded
    assert record['authorization']['manifest_grants_permission'] is False
    assert record['availability'] == {'service_contacted': False, 'credentials_tested': False,
        'model_files_verified': False, 'live_vendor_execution_verified': False}
    assert record['cost']['price'] is None and record['cost']['free_service_claim'] is False
    for unsupported in ('response_streaming', 'provider_job_polling', 'automatic_retry',
                        'automatic_provider_fallback', 'provider_idempotency_key', 'provider_cancel_endpoint'):
        assert record['execution'][unsupported] is False
    record['authorization']['allowed_modes'].clear()
    record['operations'][0]['request_schema']['fields'][0]['name'] = 'tampered'
    assert json.dumps(catalog.manifest_for(selected, selected.capabilities[0]),
                      ensure_ascii=False, sort_keys=True, allow_nan=False) == encoded


@pytest.mark.parametrize('version', [False, True, 0, 2, '1', 1.0, None, [], {}])
def test_unknown_or_ambiguous_manifest_versions_are_refused(version):
    for call in (lambda: catalog.manifest_for(profile(), 'llm', version=version),
                 lambda: catalog.manifests_for_profile(profile(), version=version),
                 lambda: catalog.supported_capabilities(version=version),
                 lambda: catalog.provider_capability_manifest(version=version)):
        with pytest.raises(providers.ProviderError, match='version'):
            call()


@pytest.mark.parametrize('capability', ['translation', 'tts', 'stt', 'voice_cloning', '', None, [], {}])
def test_capability_cannot_be_added_to_a_saved_profile_by_metadata_lookup(capability):
    with pytest.raises(providers.ProviderError):
        catalog.manifest_for(profile(), capability)


def test_profile_is_revalidated_and_compatibility_names_share_one_registry():
    selected = profile()
    object.__setattr__(selected, 'endpoint', 'http://remote.example/v1')
    with pytest.raises(providers.ProviderError, match='HTTPS'):
        catalog.manifest_for(selected, 'llm')
    with pytest.raises(providers.ProviderError):
        catalog.manifests_for_profile(SimpleNamespace(capabilities=('llm',)))
    selected = profile()
    object.__setattr__(selected, 'capabilities', ())
    with pytest.raises(providers.ProviderError):
        catalog.manifests_for_profile(selected)
    assert catalog.SCHEMA == catalog.MANIFEST_SCHEMA
    assert catalog.capability_record is catalog.manifest_for
    assert catalog.profile_capabilities is catalog.manifests_for_profile
    assert catalog.profile_capability_records is catalog.manifests_for_profile
    multiple = replace(profile('elevenlabs', 'tts'), capabilities=('music', 'tts', 'sound_effects'))
    assert [item['capability'] for item in catalog.manifests_for_profile(multiple)] == list(multiple.capabilities)


def test_lookup_does_not_open_state_vault_transport_or_model_discovery(monkeypatch):
    from carr_library.audio import engines

    def forbidden(*args, **kwargs):
        raise AssertionError('A passive manifest attempted active work.')
    for name in ('ProfileStore', 'BudgetLedger', 'WindowsCredentialVault', 'DirectTransport'):
        monkeypatch.setattr(providers, name, forbidden)
    monkeypatch.setattr(providers.socket, 'getaddrinfo', forbidden)
    monkeypatch.setattr(engines.VoiceRegistry, 'voices', forbidden)
    for selected in PROFILES:
        assert catalog.manifests_for_profile(selected)
    assert {'llm', 'tts', 'music', 'sound_effects', 'translation'} <= set(catalog.supported_capabilities())
    assert 'unregistered-capability' not in catalog.supported_capabilities()


def test_general_inventory_lists_admitted_routes_without_user_accounts_or_unknown_aliases(monkeypatch):
    inventory = catalog.provider_capability_manifest()
    assert inventory['schema'] == 'carr-provider-capability-registry/1'
    assert inventory['capability_record_schema'] == catalog.MANIFEST_SCHEMA
    assert inventory['service_contacted'] is False and inventory['manifest_grants_permission'] is False
    actual = {(row['provider'], row['capability'], row['local']) for row in inventory['adapters']}
    expected = {(item.provider, item.capabilities[0], item.local) for item in PROFILES}
    assert expected <= actual
    assert len(actual) == len(inventory['adapters'])
    assert all(set(row) == {'provider', 'capability', 'local', 'profile_required_for_details'}
               for row in inventory['adapters'])
    monkeypatch.setattr(providers, 'CAPABILITIES', providers.CAPABILITIES | {'unreviewed-new-route'})
    with pytest.raises(providers.ProviderError, match='no matching'):
        catalog.provider_capability_manifest()
    with pytest.raises(providers.ProviderError, match='no matching'):
        catalog.supported_capabilities()


ROUTES = [(item, operation) for item in PROFILES for operation in (
    ('languages', 'text', 'text-with-background') if item.model == providers.HYMT_CONTEXT_MODEL else
    ('languages', 'text') if item.provider in providers.TRANSLATION_PROVIDERS else
    ('generate', 'plan-json') if item.local and item.provider == 'openai-compatible' else ('generate',))]


@pytest.mark.parametrize('selected,operation', ROUTES,
                         ids=[item.provider + '-' + operation + ('-local' if item.local else '-remote')
                              for item, operation in ROUTES])
def test_declared_route_matches_real_typed_gateway_before_reservation(monkeypatch, selected, operation):
    capability = selected.capabilities[0]
    if capability == 'translation':
        if operation == 'languages':
            request = providers.translation_request(selected, operation='languages')
        else:
            request = providers.translation_request(selected, 'A short public example.', 'en', 'uk',
                **({'background': 'Scientific prose.'} if operation == 'text-with-background' else {}))
    elif operation == 'plan-json':
        request = providers.LocalPlanRequest('llm', 'A short public example.')
    else:
        request = providers.ProviderRequest(capability, 'A short public example.',
            voice='selected-voice' if capability == 'tts' else None,
            duration_seconds=3 if capability in ('music', 'sound_effects') else None)
    declaration = next(row for row in catalog.manifest_for(selected, capability)['operations']
                       if row['operation'] == operation)
    calls = []

    def reservation_boundary(actual_profile, actual_request, approval, operation_id,
                             estimate, route, raw, cancelled):
        calls.append((actual_profile, actual_request, route, json.loads(raw)))
        return b'no execution: metadata route observed'
    ledger = SimpleNamespace(_operation_guard=lambda identity: nullcontext())
    gateway = providers.ProviderGateway(ledger, transport=object())
    monkeypatch.setattr(gateway, '_perform_reserved', reservation_boundary)
    approval = providers.JobApproval('review', selected.fingerprint, (request.fingerprint(selected),),
        budget_micros=0, mode='LOCAL_ONLY' if selected.local else 'APPROVED_REMOTE',
        allow_loopback=selected.local)
    gateway.perform(selected, request, approval=approval, operation_id='metadata', estimated_micros=0)
    assert len(calls) == 1
    assert calls[0][0:2] == (selected, request)
    assert calls[0][2] == declaration['route'].replace('{voice}', 'selected-voice')
    assert declaration['request_schema']['validator'] == type(request).__module__ + '.' + type(request).__qualname__
    if operation == 'plan-json':
        assert calls[0][3]['response_format'] == {'type': 'json_object'}
    if capability == 'music':
        assert calls[0][3]['force_instrumental'] is True and calls[0][3]['music_length_ms'] == 3000


@pytest.mark.parametrize('capability,minimum,maximum', [('music', 3, 600), ('sound_effects', 1, 30)])
def test_duration_declarations_match_real_request_admission(capability, minimum, maximum):
    bounds = catalog.manifest_for(profile('elevenlabs', capability), capability)['parameters']['duration_seconds']
    assert bounds == {'minimum': minimum, 'maximum': maximum, 'type': 'int'}
    for duration in (minimum, maximum):
        providers.ProviderRequest(capability, 'Public example.', duration_seconds=duration)
    for duration in (minimum - 1, maximum + 1, True, float(minimum)):
        with pytest.raises(providers.ProviderError):
            providers.ProviderRequest(capability, 'Public example.', duration_seconds=duration)


def test_text_limits_use_actual_utf8_music_and_translation_boundaries():
    maximum = catalog.manifest_for(profile(), 'llm')['limits']['text_utf8_bytes']
    providers.ProviderRequest('llm', 'я' * (maximum // 2))
    with pytest.raises(providers.ProviderError):
        providers.ProviderRequest('llm', 'я' * (maximum // 2) + 'x')
    maximum = catalog.manifest_for(profile('elevenlabs', 'music'), 'music')['limits']['text_characters']
    providers.ProviderRequest('music', 'x' * maximum, duration_seconds=3)
    with pytest.raises(providers.ProviderError):
        providers.ProviderRequest('music', 'x' * (maximum + 1), duration_seconds=3)
    for provider in (*providers.GOOGLE_TRANSLATION_PROVIDERS, providers.LOCAL_TRANSLATION_PROVIDER):
        selected = profile(provider, 'translation')
        maximum = catalog.manifest_for(selected, 'translation')['limits']['text_characters']
        providers.translation_request(selected, 'x' * maximum, 'en', 'uk')
        with pytest.raises(providers.ProviderError):
            providers.translation_request(selected, 'x' * (maximum + 1), 'en', 'uk')


def test_qwen_budget_is_rendered_prompt_not_a_false_5000_character_promise():
    selected = profile(providers.QWEN_TRANSLATION_PROVIDER, 'translation')
    record = catalog.manifest_for(selected, 'translation')
    assert 'text_characters' not in record['limits']
    assert record['limits']['prompt_token_budget'] == translation_qwen.MAX_PROMPT_TOKENS
    assert record['limits']['output_token_budget'] == translation_qwen.MAX_OUTPUT_TOKENS
    assert record['languages']['supported'] == translation_qwen.languages()
    assert record['languages']['source_detection'] is False
    constraints = next(row for row in record['operations'] if row['operation'] == 'text')['request_schema']['constraints']
    rendered = translation_qwen.rendered_prompt(translation_qwen.messages('A', 'en', 'uk'))
    maximum = constraints['rendered_prompt_utf8_bytes_plus_special_token_reserve'] - constraints['special_token_reserve']
    text = 'A' * (maximum - len(rendered.encode()) + 1)
    providers.translation_request(selected, text, 'en', 'uk')
    with pytest.raises(ValueError):
        providers.translation_request(selected, text + 'A', 'en', 'uk')
    with pytest.raises(ValueError):
        providers.translation_request(selected, 'A', 'auto', 'uk')


def test_hymt_background_is_exposed_only_for_the_exact_model_and_bound_bytes():
    generic = catalog.manifest_for(profile(providers.LOCAL_TRANSLATION_PROVIDER, 'translation'), 'translation')
    assert 'text-with-background' not in [row['operation'] for row in generic['operations']]
    selected = profile(providers.LOCAL_TRANSLATION_PROVIDER, 'translation', model=providers.HYMT_CONTEXT_MODEL)
    record = catalog.manifest_for(selected, 'translation')
    constraints = next(row for row in record['operations'] if row['operation'] == 'text-with-background')['request_schema']['constraints']
    assert constraints['directions'] == [['en', 'uk'], ['uk', 'en']]
    providers.translation_request(selected, 'A', 'en', 'uk', background='x' * constraints['background_utf8_bytes'])
    with pytest.raises(ValueError):
        providers.translation_request(selected, 'A', 'en', 'uk', background='x' * (constraints['background_utf8_bytes'] + 1))


def test_manifest_modes_do_not_remove_local_only_or_exact_task_guards():
    remote = catalog.manifest_for(profile(), 'llm')
    assert remote['authorization']['allowed_modes'] == ['APPROVED_REMOTE', 'HYBRID']
    local = catalog.manifest_for(profile(local=True), 'llm')
    assert local['authorization']['allowed_modes'] == list(catalog.MODES)
    plan = next(row for row in local['operations'] if row['operation'] == 'plan-json')
    assert plan['request_schema']['constraints']['allowed_modes'] == ['LOCAL_ONLY']
    assert plan['request_schema']['constraints']['budget_micros'] == 0
    for provider in providers.LOCAL_TRANSLATION_PROVIDERS:
        record = catalog.manifest_for(profile(provider, 'translation'), 'translation')
        assert record['authorization']['allowed_modes'] == ['LOCAL_ONLY']
        assert record['cost']['zero_reservation_required'] is True


def test_existing_local_voice_records_preserve_only_declared_engine_controls(monkeypatch):
    from carr_library.audio import engines

    def forbidden(*args, **kwargs):
        raise AssertionError('Voice description started discovery or synthesis.')
    monkeypatch.setattr(engines.VoiceRegistry, 'voices', forbidden)
    monkeypatch.setattr(engines.VoiceRegistry, 'synthesize', forbidden)
    voice = engines.Voice('test-voice', 'Existing declared voice', ('uk',), 'piper',
        available=False, reason='Runtime requires review', controls=('volume',),
        license='Synthetic terms retained exactly', revision='declared-revision')
    record = catalog.voice_capability_record(voice)
    assert record['voice_id'] == voice.id and record['voice_revision'] == voice.revision
    assert record['controls'] == ['volume'] and set(record['parameters']) == {'volume'}
    assert record['languages']['supported'] == ['uk'] and not record['languages']['quality_verified']
    assert record['availability']['declared_available'] is False
    assert record['rights'] == {'declared_voice_terms': voice.license, 'rights_verified': False}
    assert record['limits']['engine_specific_limit_may_be_lower'] is True
    assert json.loads(json.dumps(record)) == record
    with pytest.raises(providers.ProviderError):
        catalog.voice_capability_record(replace(voice, available='yes'))
    with pytest.raises(providers.ProviderError):
        catalog.voice_capability_record(voice, version=True)


def test_local_voice_ranges_match_the_existing_engine_request_validator():
    from carr_library.audio import engines

    voice = engines.Voice('declared', 'Declared test voice', ('en',), 'sapi5',
                          controls=('rate', 'pitch', 'volume'))
    record = catalog.voice_capability_record(voice)
    for control, bounds in record['parameters'].items():
        for value in (bounds['minimum'], bounds['maximum']):
            settings = {'rate': 0, 'pitch': 0, 'volume': 1}
            settings[control] = value
            assert engines._request('Public test text.', 'en', **settings) == 'Public test text.'
        for value in (bounds['minimum'] - 1, bounds['maximum'] + 1, True):
            settings = {'rate': 0, 'pitch': 0, 'volume': 1}
            settings[control] = value
            with pytest.raises(ValueError):
                engines._request('Public test text.', 'en', **settings)
    assert record['limits']['pcm_bytes'] == engines.MAX_PCM_BYTES
    maximum = record['limits']['text_characters']
    engines._request('x' * maximum, 'en', 0, 0, 1)
    with pytest.raises(ValueError):
        engines._request('x' * (maximum + 1), 'en', 0, 0, 1)


@pytest.mark.parametrize('capability,provider', [('transcription', 'openai-compatible'),
                                              ('voice_cloning', 'elevenlabs')])
def test_optional_audio_record_requires_the_actual_gateway_registration(capability, provider):
    request_type = getattr(providers, 'ProviderAudioRequest', None)
    if request_type is None:
        with pytest.raises(providers.ProviderError):
            profile(provider, capability, model='instant-voice-cloning' if capability == 'voice_cloning' else None)
        assert not any(row['provider'] == provider and row['capability'] == capability
                       for row in catalog.provider_capability_manifest()['adapters'])
        return
    from carr_library import provider_audio

    assert request_type is provider_audio.ProviderAudioRequest
    selected = profile(provider, capability,
        model=provider_audio.VOICE_CLONING_MODEL if capability == 'voice_cloning' else None)
    record = catalog.manifest_for(selected, capability)
    owned = provider_audio.audio_adapter_manifest()
    assert record['adapter_manifest'] == owned
    assert record['limits']['request_bytes'] == provider_audio.MAX_AUDIO_REQUEST
    assert record['limits']['response_bytes'] == provider_audio.MAX_AUDIO_RESPONSE
    assert record['limits']['audio_bytes'] == provider_audio.MAX_AUDIO_BYTES
    route = record['operations'][0]
    assert route['route'] == owned['adapters'][capability]['route']
    assert route['method'] == owned['adapters'][capability]['method']
    assert route['request_schema']['validator'] == request_type.__module__ + '.' + request_type.__qualname__
    assert route['request_schema']['constraints']['rights_confirmed'] is True
    record['adapter_manifest']['adapters'].clear()
    assert catalog.manifest_for(selected, capability)['adapter_manifest'] == owned



# Preserve the preference-owner source-binding and admission contracts.
def test_source_bound_manifest_does_not_claim_model_attestation():
    profile = providers.ProviderProfile('local', 'Local', 'openai-compatible',
        'http://127.0.0.1:8123/v1', 'selected-model', ('llm',), local=True)
    record = capability_record(profile, 'llm')
    assert record['implementation_sha256'] == sha256(Path(providers.__file__).read_bytes()).hexdigest()
    assert record['model_id'] == profile.model and 'does not attest' in record['model_identity']
    assert record['languages']['supported'] is None and record['cost']['billed_cost'].startswith('unknown')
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
    assert record['languages']['supported'] == ['uk-UA','en-US'] and record['controls'] == ['rate']
    assert record['rights']['declared_voice_terms'] == voice.license and record['voice_revision'] == voice.revision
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
    assert record['input_formats'] == sorted(provider_stt.SUFFIXES) and record['privacy']['retention'] == provider_stt.RETENTION
    assert record['implementation_files']['provider_stt.py'] == sha256(Path(provider_stt.__file__).read_bytes()).hexdigest()
    with pytest.raises(providers.ProviderError):
        providers.ProviderRequest('stt','Text cannot substitute a reviewed recording')


def test_captured_stt_manifest_matches_actual_registered_gateway_route_before_reservation(monkeypatch):
    from carr_library import provider_stt
    selected = providers.ProviderProfile('stt-current', 'Selected recording account',
        provider_stt.PROVIDER, provider_stt.ENDPOINT, provider_stt.MODEL, ('stt',))
    request = provider_stt.SpeechToTextRequest(b'Owned synthetic recording bytes', '.wav', 'uk')
    record = catalog.manifest_for(selected, 'stt')
    declaration, = record['operations']
    calls = []
    def boundary(actual_profile, actual_request, approval, operation_id, estimate, route, raw,
                 cancelled, **options):
        calls.append((actual_profile, actual_request, route, raw, options))
        return b'no execution: captured-recording route observed'
    ledger = SimpleNamespace(_operation_guard=lambda identity: nullcontext())
    gateway = providers.ProviderGateway(ledger, transport=object())
    monkeypatch.setattr(gateway, '_perform_reserved', boundary)
    approval = providers.JobApproval('review-stt', selected.fingerprint, (request.fingerprint(selected),),
                                    budget_micros=1, mode='APPROVED_REMOTE')
    gateway.perform(selected, request, approval=approval, operation_id='manifest-stt', estimated_micros=1)
    assert len(calls) == 1 and calls[0][:2] == (selected, request)
    assert calls[0][2] == declaration['route'] == provider_stt.ROUTE
    wire, content_type = provider_stt.multipart(request)
    assert calls[0][3] == wire and calls[0][4] == {'content_type': content_type}
    assert declaration['request_schema']['validator'] == (
        provider_stt.SpeechToTextRequest.__module__ + '.' + provider_stt.SpeechToTextRequest.__qualname__)
    assert declaration['request_schema']['constraints']['maximum_bytes'] == provider_stt.MAX_INPUT_BYTES
    assert record['limits']['response_bytes'] == provider_stt.MAX_RESPONSE_BYTES
    assert record['cost']['approved_call_limit'] == {'minimum': 1, 'maximum': 1}
    assert record['cost']['minimum_estimate_micros'] == 1
    with pytest.raises(providers.ProviderError, match='positive cost estimate'):
        gateway.perform(selected, request, approval=approval, operation_id='manifest-stt-zero', estimated_micros=0)
    assert len(calls) == 1
    assert ('elevenlabs', 'stt', False) in {
        (row['provider'], row['capability'], row['local'])
        for row in catalog.provider_capability_manifest()['adapters']}


@pytest.mark.parametrize('provider,module_name,relative', [
    (providers.LOCAL_TRANSLATION_PROVIDER, 'translation_local', 'assistant/translation_local.py'),
    (providers.QWEN_TRANSLATION_PROVIDER, 'translation_qwen', 'assistant/translation_qwen.py')])
def test_translation_manifest_binds_exact_protocol_implementation_bytes(provider, module_name, relative):
    from importlib import import_module
    module = import_module('carr_library.assistant.' + module_name)
    record = catalog.manifest_for(profile(provider, 'translation'), 'translation')
    assert record['implementation_files'][relative] == sha256(Path(module.__file__).read_bytes()).hexdigest()
    if provider == providers.QWEN_TRANSLATION_PROVIDER:
        assert record['request_schema'] == record['adapter_protocol'] == module.PROTOCOL
        assert record['limits']['max_rendered_prompt_utf8_bytes'] == module.MAX_PROMPT_TOKENS - 64
