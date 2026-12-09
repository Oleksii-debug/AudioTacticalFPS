"""Versioned, passive descriptions of the installed API gateway contracts.

These records describe application-enforced limits, not vendor availability,
prices, language quality, a credential test, or permission to send a request.
ProviderProfile and the existing typed requests/gateway remain authoritative.
Every lookup returns fresh ordinary JSON data; no state, vault or transport is
opened. Local non-HTTP voice/model workers retain their existing engine owners.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import MISSING, fields
from hashlib import sha256
from importlib import import_module
from pathlib import Path

from . import providers


MANIFEST_VERSION = 1
MANIFEST_SCHEMA = 'carr-provider-capability/1'
REGISTRY_SCHEMA = 'carr-provider-capability-registry/1'
MODES = ('LOCAL_ONLY', 'APPROVED_REMOTE', 'HYBRID')


def _revision(module):
    return sha256(Path(module.__file__).read_bytes()).hexdigest()


def _version(version):
    if type(version) is not int or version != MANIFEST_VERSION:
        raise providers.ProviderError('Unsupported provider capability manifest version.')


def _request_schema(request_type, **constraints):
    """Reflect actual Python request fields without creating a request.

    This is a typed-request description, not a second validator or a claim that
    Python bytes/tuples are wire JSON. The named request class validates input.
    """
    result = []
    for item in fields(request_type):
        if not item.init:
            continue
        row = {'name': item.name, 'type': str(item.type),
               'required': item.default is MISSING and item.default_factory is MISSING}
        if item.default is not MISSING:
            row['default'] = item.default
        result.append(row)
    return {'kind': 'typed-python-request',
            'validator': request_type.__module__ + '.' + request_type.__qualname__,
            'fields': result, 'constraints': constraints}


def _operation(name, method, route, request_type, *, response, **constraints):
    return {'operation': name, 'method': method, 'route': route,
            'request_schema': _request_schema(request_type, **constraints),
            'response': response}


def _base(profile, capability):
    local_translation = profile.provider in providers.LOCAL_TRANSLATION_PROVIDERS
    allowed_modes = (('LOCAL_ONLY',) if local_translation else MODES if profile.local
                     else ('APPROVED_REMOTE', 'HYBRID'))
    implementation = _revision(providers)
    return {
        'schema': MANIFEST_SCHEMA, 'version': MANIFEST_VERSION,
        'provider': profile.provider, 'capability': capability, 'model': profile.model,
        'adapter_id': profile.provider, 'model_id': profile.model,
        'model_identity': 'selected identifier; the API does not attest model files',
        'implementation_sha256': implementation,
        'implementation_files': {'providers.py': implementation},
        'profile_id': profile.id, 'profile_fingerprint': profile.fingerprint,
        'endpoint': profile.endpoint, 'local': profile.local,
        'operations': [], 'parameters': {},
        'limits': {'request_bytes': providers.MAX_REQUEST,
                   'response_bytes': providers.MAX_RESPONSE,
                   'io_timeout_seconds': 30, 'total_seconds_by_operation': {}},
        'languages': {'status': 'model-or-service-dependent', 'supported': None,
                      'discovery_operation': None, 'quality_verified': False},
        'voices': {'status': 'not-applicable', 'supported': None,
                   'discovery_operation': None},
        'execution': {
            'response_streaming': False, 'provider_job_polling': False,
            'automatic_retry': False, 'automatic_provider_fallback': False,
            'provider_idempotency_key': False,
            'application_idempotency': 'durable operation ID and exact request hash; completed, reserved and uncertain operations are not blindly repeated',
            'client_cancellation': True, 'provider_cancel_endpoint': False,
            'cancellation_after_dispatch': 'retain an uncertain reservation; cancellation does not prove that the provider stopped or waived a charge',
            'rate_limit_scheduler': False,
            'rate_limit_response': 'fail the request; no automatic retry',
            'publication': 'existing caller owns atomic output publication after response admission',
        },
        'authorization': {
            'default_mode': 'LOCAL_ONLY', 'allowed_modes': list(allowed_modes),
            'exact_profile_and_task_approval_required': True,
            'explicit_loopback_approval_required': profile.local,
            'manifest_grants_permission': False,
            'credentials_or_approval_in_portable_backup': False,
        },
        'cost': {
            'estimate': 'explicit user-reviewed integer millionths of the approval currency',
            'actual_provider_charge': 'unknown; the ledger estimate is not a bill or a provider-enforced price cap',
            'price': None, 'free_service_claim': False,
            'zero_reservation_required': local_translation,
            'approved_call_limit': {'minimum': 1, 'maximum': 100000},
            'approved_budget_micros': {'minimum': 0, 'maximum': 10**12},
        },
        'privacy': {
            'transfer': 'only the exact approved request; no automatic whole-library upload',
            'credential_resolution': ('none' if local_translation else
                                      'just-in-time OS vault; no key value in this manifest or model context'),
            'remote_tls_required': not profile.local,
            'redirects_or_proxies': False,
            'retention': ('local service policy is separate; loopback does not establish server egress isolation'
                          if profile.local else 'provider/account terms apply; the application does not promise zero retention'),
        },
        'rights': {
            'input': 'the user must have permission to process and transmit the selected content',
            'output': 'provider, model, voice and account terms must be reviewed separately; no universal distribution right is asserted',
        },
        'availability': {'service_contacted': False, 'credentials_tested': False,
                         'model_files_verified': False, 'live_vendor_execution_verified': False},
        'qualification': 'adapter contract only; actual language, model and output quality require separate evidence',
    }


def _text_or_audio(profile, capability, result):
    constraints = {'capability': capability, 'nonempty_text': True,
                   'text_utf8_bytes': providers.MAX_REQUEST // 2, 'nul_allowed': False}
    result['parameters'] = {'model': {'selection': 'exact saved profile', 'value': profile.model}}
    result['limits']['text_utf8_bytes'] = providers.MAX_REQUEST // 2
    response = {'format': 'bounded bytes', 'requested_media_type': 'audio/mpeg',
                'codec_or_acoustic_quality_verified': False}
    if capability == 'llm':
        route = '/chat/completions'
        response = {'format': 'UTF-8 JSON chat response', 'tool_execution': False}
        result['parameters']['stream'] = {'fixed': False}
        if profile.local:
            result['limits']['response_bytes'] = providers.MAX_LOCAL_LLM_RESPONSE
        result['limits']['total_seconds_by_operation']['generate'] = (
            providers.LOCAL_LLM_TOTAL_SECONDS if profile.local else 120)
    elif capability == 'tts':
        route = '/text-to-speech/{voice}'
        constraints['voice_id_pattern'] = providers._ID.pattern
        result['voices'] = {'status': 'explicit-user-selected-provider-ID', 'supported': None,
                            'id_pattern': providers._ID.pattern, 'discovery_operation': None}
        result['parameters']['voice'] = {'required': True, 'pattern': providers._ID.pattern}
    elif capability == 'music':
        route = '/music'
        constraints.update(text_characters=4100, duration_seconds={'minimum': 3, 'maximum': 600})
        result['limits']['text_characters'] = 4100
        result['parameters'].update(duration_seconds={'minimum': 3, 'maximum': 600, 'type': 'int'},
                                    force_instrumental={'fixed': True})
    else:
        route = '/sound-generation'
        constraints['duration_seconds'] = {'minimum': 1, 'maximum': 30}
        result['parameters']['duration_seconds'] = {'minimum': 1, 'maximum': 30, 'type': 'int'}
    result['operations'].append(_operation('generate', 'POST', route,
        providers.ProviderRequest, response=response, **constraints))
    result['limits']['total_seconds_by_operation'].setdefault('generate', 120)
    if capability == 'llm' and profile.local:
        result['operations'].append(_operation('plan-json', 'POST', route,
            providers.LocalPlanRequest, response=response, **constraints,
            response_format='json_object', allowed_modes=['LOCAL_ONLY'],
            budget_micros=0, estimate_micros=0, maximum_calls=1))
        result['limits']['total_seconds_by_operation']['plan-json'] = providers.LOCAL_LLM_TOTAL_SECONDS


def _translation(profile, result):
    name = profile.provider
    result['limits'].update(response_bytes=providers.MAX_TRANSLATION_RESPONSE,
                            text_characters=5000)
    result['limits']['total_seconds_by_operation'] = {
        'languages': 120, 'text': providers.LOCAL_TRANSLATION_TOTAL_SECONDS if profile.local else 120}
    result['languages'].update(status='explicit-approved-service-discovery',
                               discovery_operation='languages', source_detection=True)
    result['parameters'] = {'format': {'fixed': 'text'}, 'source': {'default': 'auto'},
                            'target': {'required': True}, 'model': {'value': profile.model}}
    constraints = {'nonempty_text': True, 'text_characters': 5000,
                   'nul_allowed': False, 'different_source_and_target': True}
    response = {'format': 'UTF-8 JSON', 'decoded_translation_receipt': 'carr-decoded-translation/1'}
    if name == 'google-translation-v2':
        request_type, text_route = providers.GoogleTranslationRequest, ''
        language_route = '/languages?target=en&model=nmt'
        result['languages']['code_pattern'] = providers._LANGUAGE.pattern
    elif name == 'google-translation-v3':
        request_type, text_route = providers.GoogleAdvancedTranslationRequest, ':translateText'
        language_route = providers._advanced_wire(profile, request_type(operation='languages'))[0]
        result['languages']['code_pattern'] = providers._ADVANCED_LANGUAGE.pattern
        result['parameters']['glossary'] = {
            'optional': True, 'maximum_characters': 512,
            'scope': 'same explicit non-global project/location and explicit source language'}
        result['privacy']['credential_resolution'] = 'just-in-time endpoint-bound OAuth access token in OS vault; explicit expiry and renewal, no automatic ADC or token exchange'
    elif name == providers.LOCAL_TRANSLATION_PROVIDER:
        from .assistant import translation_local
        result['implementation_files']['assistant/translation_local.py'] = _revision(translation_local)
        request_type, text_route = providers.LocalTranslationRequest, '/translate'
        language_route = '/languages'
        result['languages']['code_pattern'] = translation_local.LANGUAGE
        result['languages']['directional_inventory_required'] = True
        result['parameters']['model']['attestation'] = 'user label; the generic local protocol does not attest installed model files'
    else:
        from .assistant import translation_qwen as qwen
        result['implementation_files']['assistant/translation_qwen.py'] = _revision(qwen)
        request_type, text_route = providers.QwenTranslationRequest, '/completion'
        language_route = '/v1/models'
        result['adapter_protocol'] = qwen.PROTOCOL
        result['limits'].pop('text_characters')
        result['limits'].update(prompt_token_budget=qwen.MAX_PROMPT_TOKENS,
                                output_token_budget=qwen.MAX_OUTPUT_TOKENS,
                                context_tokens=qwen.CONTEXT_TOKENS)
        constraints.pop('text_characters')
        constraints.update(rendered_prompt_utf8_bytes_plus_special_token_reserve=qwen.MAX_PROMPT_TOKENS,
                           special_token_reserve=64, reserved_control_tokens_allowed=False)
        result['languages'] = {'status': 'fixed-client-directions', 'supported': qwen.languages(),
            'discovery_operation': 'languages', 'discovery_meaning': 'verify the declared server model alias; not model-file or quality attestation',
            'source_detection': False, 'quality_verified': False}
        result['parameters'] = {'source': {'enum': ['en', 'uk']}, 'target': {'enum': ['en', 'uk']},
            'model': {'fixed': qwen.MODEL}, 'temperature': {'fixed': 0}, 'seed': {'fixed': 42},
            'top_k': {'fixed': 1}, 'top_p': {'fixed': 1}, 'min_p': {'fixed': 0},
            'repeat_penalty': {'fixed': 1}, 'stream': {'fixed': False},
            'cache_prompt': {'fixed': False}, 'ignore_eos': {'fixed': False},
            'n_predict': {'fixed': qwen.MAX_OUTPUT_TOKENS}}
    result['operations'].extend((
        _operation('languages', 'GET', language_route, request_type,
            response={'format': 'UTF-8 JSON language or model declaration'},
            operation='languages', text='', source='auto', target='en'),
        _operation('text', 'POST', text_route, request_type,
            response=response, **constraints)))
    if name == providers.LOCAL_TRANSLATION_PROVIDER and profile.model == providers.HYMT_CONTEXT_MODEL:
        result['operations'].append(_operation('text-with-background', 'POST', '/translate-context',
            providers.LocalContextTranslationRequest, response=response, **constraints,
            text_utf8_bytes=16384, background_utf8_bytes=2048, nonempty_background=True,
            directions=[['en', 'uk'], ['uk', 'en']],
            forbidden_background_tokens=['[Background Information]', '[Source Text]', '<|']))
        result['limits']['total_seconds_by_operation']['text-with-background'] = providers.LOCAL_TRANSLATION_TOTAL_SECONDS


def _audio_extension(profile, capability, result):
    """Use the already registered audio adapter's own versioned description."""
    request_type = getattr(providers, 'ProviderAudioRequest', None)
    if request_type is None:
        return False
    audio = import_module('.provider_audio', __package__)
    if request_type is not audio.ProviderAudioRequest:
        raise providers.ProviderError('The audio capability manifest does not match the installed gateway.')
    manifest = audio.audio_adapter_manifest()
    if type(manifest) is not dict or manifest.get('schema') != 'carr-provider-audio-adapters/1':
        raise providers.ProviderError('Unsupported audio capability manifest version.')
    entry = manifest.get('adapters', {}).get(capability)
    if not entry or entry.get('provider') != profile.provider:
        return False
    result['adapter_manifest'] = deepcopy(manifest)
    result['implementation_files']['provider_audio.py'] = _revision(audio)
    result['operations'] = [_operation('generate', entry['method'], entry['route'], request_type,
        response={'format': entry['result']}, capability=capability, rights_confirmed=True,
        maximum_files=entry.get('maximum_files', manifest['maximum_files']))]
    result['limits'].update(request_bytes=audio.MAX_AUDIO_REQUEST,
        response_bytes=audio.MAX_AUDIO_RESPONSE, audio_bytes=audio.MAX_AUDIO_BYTES,
        total_seconds_by_operation={'generate': 120})
    result['parameters'] = {'formats': manifest['formats'], 'sample_rates': manifest['sample_rates'],
        'channels': manifest['channels'], 'sample_width_bytes': manifest['sample_width_bytes'],
        'maximum_files': entry.get('maximum_files', manifest['maximum_files'])}
    result['privacy']['transfer'] = 'only the exact approved immutable PCM WAV snapshots with generic upload names; no source paths on wire'
    if capability == 'transcription':
        result['languages'].update(source_detection=True, selection=entry['language_hint'])
    else:
        result['voices'] = {'status': 'new-provider-registration-only', 'supported': None,
            'discovery_operation': None, 'automatic_synthesis': False,
            'verification_may_be_required': entry['verification_may_be_required']}
        result['rights']['input'] = 'explicit ownership or speaker permission and permission to upload the selected recordings are required'
    return True


def _retained_transcription(profile, capability, result):
    """Describe the canonical typed STT route only after profile admission.

    Its service, wire builder, worker and backup protocol stay adapter-owned.
    No alternate stt alias or second transcription implementation is added.
    """
    if profile.provider != 'elevenlabs' or capability != 'transcription':
        return False
    remote = import_module('.transcription_remote', __package__)
    remote.profile_for_transcription(profile)
    result['implementation_files']['transcription_remote.py'] = _revision(remote)
    result['adapter_protocol'] = remote.PROTOCOL
    result['operations'] = [_operation('transcribe', 'POST', '/speech-to-text?enable_logging=true',
        remote.TranscriptionRequest, response={'format': remote.TRANSCRIPT_SCHEMA},
        maximum_files=1, immutable_audio_sha256=True, maximum_bytes=remote.MAX_INPUT_BYTES,
        suffixes=sorted(remote.SUFFIXES), review_expiry_seconds=remote.MAX_REVIEW_SECONDS)]
    result['limits'].update(request_bytes=remote.MAX_INPUT_BYTES + 16384,
        response_bytes=remote.MAX_RESPONSE_BYTES, audio_bytes=remote.MAX_INPUT_BYTES,
        transcript_characters=remote.MAX_TEXT_CHARACTERS, word_count=remote.MAX_WORDS,
        total_seconds_by_operation={'transcribe': remote.MAX_CALL_SECONDS})
    result['languages'].update(source_detection=True, selection='auto or an explicit lowercase ISO 639-1/3 code; provider coverage is not attested')
    result['parameters'] = {'model': {'fixed': remote.MODEL}, 'maximum_files': 1,
        'timestamps_granularity': {'fixed': 'word'}, 'diarize': {'fixed': False},
        'webhook': {'fixed': False}, 'enable_logging': {'fixed': True}}
    result['authorization']['allowed_modes'] = ['APPROVED_REMOTE']
    result['cost']['approved_call_limit'] = {'minimum': 1, 'maximum': 1}
    result['cost']['approved_budget_micros']['minimum'] = 1
    result['cost']['minimum_estimate_micros'] = 1
    result['privacy']['retention'] = remote.RETENTION
    result['privacy']['transfer'] = 'one explicitly selected recording, verified again against the exact approved audio hash in the owned worker'
    return True


def _captured_stt(profile, capability, result):
    """Describe the installed captured-recording route through its owner.

    Admission above already ran ProviderProfile's real capability validator.
    This record grants no request and does not alias a text/audio capability.
    """
    if capability != 'stt':
        return False
    stt = import_module('.provider_stt', __package__)
    stt.require_profile(profile)
    result['adapter_protocol'] = stt.PROTOCOL
    result['implementation_files']['provider_stt.py'] = _revision(stt)
    result['operations'] = [_operation('transcribe', 'POST', stt.ROUTE,
        stt.SpeechToTextRequest, response={'format': 'validated transcript with word timestamps'},
        maximum_files=1, immutable_audio_sha256=True, maximum_bytes=stt.MAX_INPUT_BYTES,
        suffixes=sorted(stt.SUFFIXES), language_pattern='auto|[a-z]{2,3}')]
    result['limits'].update(request_bytes=stt.MAX_INPUT_BYTES + 16384,
        response_bytes=stt.MAX_RESPONSE_BYTES, audio_bytes=stt.MAX_INPUT_BYTES,
        transcript_characters=stt.MAX_TEXT_CHARACTERS, word_count=stt.MAX_WORDS,
        total_seconds_by_operation={'transcribe': 120})
    result['languages'].update(source_detection=True,
        selection='auto or an explicit lowercase ISO 639-1/3 code; provider coverage is not attested')
    result['parameters'] = {'model': {'fixed': stt.MODEL}, 'maximum_files': 1,
        'timestamps_granularity': {'fixed': 'word'}, 'diarize': {'fixed': False},
        'webhook': {'fixed': False}, 'enable_logging': {'fixed': True}}
    result['cost']['currency'] = 'explicit reviewed job currency'
    result['cost']['approved_call_limit'] = {'minimum': 1, 'maximum': 1}
    result['cost']['approved_budget_micros']['minimum'] = 1
    result['cost']['minimum_estimate_micros'] = 1
    result['privacy']['retention'] = stt.RETENTION
    result['privacy']['transfer'] = 'one explicitly selected captured recording; immutable hash and generic upload name, never a source path'
    result['input_formats'] = sorted(stt.SUFFIXES)
    return True


def _summary_fields(record):
    """Keep the settings/review API on the same canonical contract values.

    The richer registry's language, voice, privacy and rights records remain
    structured. Existing nonconflicting field names are projections, never a
    second capability registry or an independent set of numerical limits.
    """
    record['network'] = 'explicit-loopback' if record['local'] else 'approved-https'
    request_schema = ('carr-typed-translation-request/1' if record['capability'] == 'translation'
                      else 'carr-provider-request/1' if record['capability'] in
                      {'llm', 'tts', 'music', 'sound_effects'}
                      else record['operations'][0]['request_schema']['validator'])
    record['request_schema'] = record.get('adapter_protocol', request_schema)
    record['streaming'] = record['execution']['response_streaming']
    record['job_polling'] = record['execution']['provider_job_polling']
    record['remote_job_cancellation'] = record['execution']['provider_cancel_endpoint']
    record['client_cancellation'] = record['execution']['cancellation_after_dispatch']
    record['retry'] = 'no automatic retry or fallback; uncertain operations require reconciliation'
    record['idempotency'] = record['execution']['application_idempotency']
    record['language_discovery'] = record['languages']['discovery_operation'] or 'not implemented by this adapter'
    record['formats'] = list(dict.fromkeys(item['response']['format'] for item in record['operations']))
    record['controls'] = list(record['parameters'])
    record['cost']['billed_cost'] = record['cost']['actual_provider_charge']
    record['cost'].setdefault('currency', 'explicit approval currency; USD is the default')
    limits = record['limits']
    for primary, compatible in (
            ('request_bytes', 'max_request_bytes'), ('response_bytes', 'max_response_bytes'),
            ('text_utf8_bytes', 'max_text_utf8_bytes'), ('text_characters', 'max_text_characters'),
            ('audio_bytes', 'max_audio_bytes'), ('word_count', 'max_words'),
            ('transcript_characters', 'max_text_characters'),
            ('prompt_token_budget', 'max_prompt_tokens'), ('output_token_budget', 'max_output_tokens')):
        if primary in limits:
            limits[compatible] = limits[primary]
    duration = record['parameters'].get('duration_seconds')
    if duration is not None:
        limits.update(minimum_seconds=duration['minimum'], maximum_seconds=duration['maximum'])
    if record['capability'] == 'music':
        limits['max_prompt_characters'] = limits['text_characters']
    for operation in record['operations']:
        constraints = operation['request_schema']['constraints']
        if 'rendered_prompt_utf8_bytes_plus_special_token_reserve' in constraints:
            limits['max_rendered_prompt_utf8_bytes'] = (
                constraints['rendered_prompt_utf8_bytes_plus_special_token_reserve'] - constraints['special_token_reserve'])
        if operation['operation'] == 'text-with-background':
            limits.update(max_context_text_utf8_bytes=constraints['text_utf8_bytes'],
                          max_background_utf8_bytes=constraints['background_utf8_bytes'])
    return record


def manifest_for(profile, capability, *, version=MANIFEST_VERSION):
    """Return the exact profile's passive capability record, or refuse safely."""
    _version(version)
    if type(profile) is not providers.ProviderProfile:
        raise providers.ProviderError('Choose an exact saved provider profile.')
    profile.__post_init__()
    if type(capability) is not str or capability not in profile.capabilities:
        raise providers.ProviderError('This profile does not provide the requested capability.')
    result = _base(profile, capability)
    if capability == 'translation' and profile.provider in providers.TRANSLATION_PROVIDERS:
        _translation(profile, result)
    elif ((profile.provider == 'openai-compatible' and capability == 'llm')
          or (profile.provider == 'elevenlabs' and capability in ('tts', 'music', 'sound_effects'))):
        _text_or_audio(profile, capability, result)
    elif not (_captured_stt(profile, capability, result)
              or _audio_extension(profile, capability, result)
              or _retained_transcription(profile, capability, result)):
        raise providers.ProviderError('Capability details are unavailable for this installed adapter.')
    return _summary_fields(result)


def manifests_for_profile(profile, *, version=MANIFEST_VERSION):
    """Preserve the profile's declared capability order; never add a route."""
    _version(version)
    if type(profile) is not providers.ProviderProfile:
        raise providers.ProviderError('Choose an exact saved provider profile.')
    profile.__post_init__()
    return tuple(manifest_for(profile, capability, version=version) for capability in profile.capabilities)


def _admitted_templates():
    """Only inert profile construction; never account, key or endpoint probing."""
    from .assistant.translation_qwen import MODEL
    candidates = [
        ('openai-compatible', 'llm', 'selected-model', 'https://example.com/v1', False),
        ('openai-compatible', 'llm', 'selected-model', 'http://127.0.0.1:8080/v1', True),
        *[('elevenlabs', item, 'selected-model', 'https://api.elevenlabs.io/v1', False)
          for item in ('tts', 'music', 'sound_effects')],
        ('google-translation-v2', 'translation', 'nmt', providers.GOOGLE_TRANSLATION_ENDPOINT, False),
        ('google-translation-v3', 'translation', 'general/nmt',
         'https://translation.googleapis.com/v3/projects/123/locations/us-central1', False),
        (providers.LOCAL_TRANSLATION_PROVIDER, 'translation', 'selected-model', 'http://127.0.0.1:8080', True),
        (providers.QWEN_TRANSLATION_PROVIDER, 'translation', MODEL, 'http://127.0.0.1:8080', True),
        ('elevenlabs', 'voice_cloning', 'instant-voice-cloning', 'https://api.elevenlabs.io/v1', False),
        ('openai-compatible', 'transcription', 'selected-model', 'https://example.com/v1', False),
        ('openai-compatible', 'transcription', 'selected-model', 'http://127.0.0.1:8080/v1', True),
        ('elevenlabs', 'transcription', 'scribe_v2', 'https://api.elevenlabs.io/v1', False),
        ('elevenlabs', 'stt', 'scribe_v2', 'https://api.elevenlabs.io/v1', False),
    ]
    for provider, capability, model, endpoint, local in candidates:
        try:
            profile = providers.ProviderProfile('manifest-candidate', 'Capability description',
                provider, endpoint, model, (capability,), local=local)
        except providers.ProviderError:
            continue
        manifest_for(profile, capability)
        yield profile


def provider_capability_manifest(*, version=MANIFEST_VERSION):
    """Return the installed adapter inventory without inventing user profiles.

    General inventory compatibility for the parallel settings owner. Detailed
    fields, limits and model variants require the actual configured profile.
    """
    _version(version)
    records = [{'provider': profile.provider, 'capability': profile.capabilities[0],
                'local': profile.local, 'profile_required_for_details': True}
               for profile in _admitted_templates()]
    declared = set(providers.CAPABILITIES) | {'translation'} | set(getattr(providers, 'AUDIO_CAPABILITIES', ()))
    if not declared <= {row['capability'] for row in records}:
        raise providers.ProviderError('An installed capability has no matching versioned contract record.')
    return {'schema': REGISTRY_SCHEMA, 'version': MANIFEST_VERSION,
            'capability_record_schema': MANIFEST_SCHEMA, 'adapters': records,
            'service_contacted': False, 'manifest_grants_permission': False}


def supported_capabilities(*, version=MANIFEST_VERSION):
    """List described names admitted by the current profile owner.

    Optional audio/STT code is never advertised merely because a file exists.
    Unknown newly declared capabilities require a matching record, not an
    invented alias or an incomplete successful catalog.
    """
    inventory = provider_capability_manifest(version=version)
    supported = {row['capability'] for row in inventory['adapters']}
    declared = set(providers.CAPABILITIES) | {'translation'} | set(getattr(providers, 'AUDIO_CAPABILITIES', ()))
    if not declared <= supported:
        raise providers.ProviderError('An installed capability has no matching versioned contract record.')
    return tuple(sorted(supported))


def voice_capability_record(voice, *, version=MANIFEST_VERSION):
    """Describe an existing local Voice without discovery or synthesis.

    Reuses the existing engine registry's declaration. Available state and the
    voice's license text are retained declarations, not new runtime, listening
    or rights qualification. A particular engine can impose a smaller segment
    limit than the shared upper bound shown here.
    """
    from .audio import engines
    _version(version)
    if (type(voice) is not engines.Voice or type(voice.available) is not bool
            or any(type(value) is not str for value in
                   (voice.id, voice.engine, voice.name, voice.reason, voice.license, voice.revision))
            or any(type(values) is not tuple or any(type(value) is not str for value in values)
                   for values in (voice.languages, voice.controls))):
        raise providers.ProviderError('Use a voice declaration from the existing local engine registry.')
    ranges = {'rate': {'minimum': -10, 'maximum': 10},
              'pitch': {'minimum': -12, 'maximum': 12},
              'volume': {'minimum': 0, 'maximum': 1}}
    result = {'schema': MANIFEST_SCHEMA, 'version': MANIFEST_VERSION,
        'provider': voice.engine, 'adapter_id': voice.engine, 'capability': 'tts',
        'implementation_sha256': _revision(engines),
        'implementation_files': {'audio/engines.py': _revision(engines)},
        'adapter_protocol': (engines.DORDIAI_ADAPTER_VERSION if voice.engine == 'dordiai-voices'
                             else engines.ADAPTER_VERSION),
        'voice_id': voice.id, 'voice_name': voice.name, 'voice_revision': voice.revision,
        'languages': {'status': 'existing-voice-declaration', 'supported': list(voice.languages),
                      'quality_verified': False},
        'controls': list(voice.controls),
        'parameters': {name: ranges[name] for name in voice.controls if name in ranges},
        'availability': {'declared_available': voice.available, 'reason': voice.reason,
                         'discovery_performed': False, 'synthesis_performed': False},
        'network': 'existing local engine; model, process and resource admission remain engine-owned',
        'formats': ['PCM WAV'], 'limits': {'text_characters': engines.MAX_TEXT,
            'pcm_bytes': engines.MAX_PCM_BYTES, 'engine_specific_limit_may_be_lower': True},
        'rights': {'declared_voice_terms': voice.license, 'rights_verified': False},
        'authorization': {'manifest_grants_permission': False},
        'qualification': 'existing installed voice declaration; not listening acceptance'}
    result['request_schema'] = result['adapter_protocol']
    result['available'] = result['availability']['declared_available']
    result['unavailable_reason'] = result['availability']['reason']
    result['limits']['max_text_characters'] = result['limits']['text_characters']
    return result


# Compatibility names for the existing preference-review and settings callers.
# They share one implementation, with no second registry or capability alias.
SCHEMA = MANIFEST_SCHEMA
capability_record = manifest_for
profile_capabilities = manifests_for_profile
profile_capability_records = manifests_for_profile

