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
from importlib import import_module

from . import providers


MANIFEST_VERSION = 1
MANIFEST_SCHEMA = 'carr-provider-capability/1'
REGISTRY_SCHEMA = 'carr-provider-capability-registry/1'
MODES = ('LOCAL_ONLY', 'APPROVED_REMOTE', 'HYBRID')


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
    allowed_modes = (('LOCAL_ONLY', 'HYBRID') if profile.local
                     else ('APPROVED_REMOTE', 'HYBRID'))
    return {
        'schema': MANIFEST_SCHEMA, 'version': MANIFEST_VERSION,
        'provider': profile.provider, 'capability': capability, 'model': profile.model,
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
    if capability == 'llm' and 'ocr' in profile.capabilities:
        # The installed transport shares this route's smaller response budget.
        from .provider_media import MAX_OCR_RESPONSE
        result['limits']['response_bytes'] = MAX_OCR_RESPONSE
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
        request_type, text_route = providers.LocalTranslationRequest, '/translate'
        language_route = '/languages'
        result['languages']['code_pattern'] = translation_local.LANGUAGE
        result['languages']['directional_inventory_required'] = True
        result['parameters']['model']['attestation'] = 'user label; the generic local protocol does not attest installed model files'
    else:
        from .assistant import translation_qwen as qwen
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



def _selected_media(profile, capability, result):
    """Describe only the installed gateway's admitted typed media requests.

    File suffix and byte limits do not establish audio duration, decoding,
    recognition quality or a usable cloned voice. This lookup never reads a
    selected file, constructs a request, opens a credential or contacts a host.
    """
    if profile.provider == 'openai-compatible' and capability == 'stt':
        media = import_module('.provider_transcription', __package__)
        request_type = media.TranscriptionRequest
        result['adapter_protocol'] = 'carr-file-transcription/1'
        result['operations'] = [_operation('transcribe', 'POST', '/audio/transcriptions',
            request_type, response={'format': 'UTF-8 JSON with complete text string; empty no-speech text allowed',
                'timing_or_diarization_verified': False},
            capability='stt', maximum_files=1, immutable_selected_bytes=True,
            format_enum=sorted(media.AUDIO_TYPES), audio_bytes={'minimum': 1, 'maximum': media.MAX_TRANSCRIPTION_AUDIO},
            audio_container_or_duration_validated=False)]
        result['limits'].update(request_bytes=media.MAX_TRANSCRIPTION_REQUEST,
            response_bytes=media.MAX_TRANSCRIPTION_RESPONSE, audio_bytes=media.MAX_TRANSCRIPTION_AUDIO,
            duration_seconds=None, total_seconds_by_operation={'transcribe': 120})
        result['parameters'] = {'model': {'selection': 'exact saved profile', 'value': profile.model},
            'response_format': {'fixed': 'json'}, 'stream': {'fixed': False},
            'formats': deepcopy(media.AUDIO_TYPES), 'maximum_files': 1,
            'language_selection': 'not sent by this adapter',
            'audio_admission': 'selected immutable bytes and supported suffix/MIME; no decoded audio geometry or duration claim'}
        result['languages'].update(source_detection=None, selection='provider/model result; no language hint sent',
                                   detected_language_metadata_required=False,
                                   detected_language_metadata_verified=False,
                                   supported=None, quality_verified=False)
        result['privacy']['transfer'] = 'only the exact approved selected audio bytes, generic audio.<format> name and model; embedded file metadata is not stripped'
        result['documentation'] = [
            'https://developers.openai.com/api/reference/resources/audio/subresources/transcriptions/methods/create',
            'https://developers.openai.com/api/docs/guides/speech-to-text']
    elif profile.provider == 'openai-compatible' and capability == 'ocr':
        media = import_module('.provider_media', __package__)
        request_type = media.OcrRequest
        result['adapter_protocol'] = 'carr-image-text-request/1'
        result['operations'] = [_operation('extract-image-text', 'POST', '/chat/completions',
            request_type, response={'format': 'UTF-8 JSON with one complete assistant text choice and finish_reason stop',
                'citation_or_ocr_quality_verified': False, 'tools_executed': False},
            capability='ocr', maximum_files=1, immutable_selected_bytes=True,
            suffixes=sorted(media.IMAGE_TYPES), image_bytes={'minimum': 1, 'maximum': media.MAX_OCR_IMAGE},
            maximum_pixels=media.MAX_OCR_PIXELS, maximum_dimension=media.MAX_OCR_DIMENSION,
            frames=1, container_verified=True, full_pixel_decode_claim=False, detail_enum=['auto', 'low', 'high', 'original'])]
        result['limits'].update(request_bytes=media.MAX_OCR_REQUEST,
            response_bytes=media.MAX_OCR_RESPONSE, image_bytes=media.MAX_OCR_IMAGE,
            pixels=media.MAX_OCR_PIXELS, dimension=media.MAX_OCR_DIMENSION,
            total_seconds_by_operation={'extract-image-text':
                providers.LOCAL_LLM_TOTAL_SECONDS if profile.local else 120})
        result['parameters'] = {'model': {'selection': 'exact saved profile', 'value': profile.model},
            'stream': {'fixed': False}, 'formats': deepcopy(media.IMAGE_TYPES),
            'detail': {'default': 'auto', 'enum': ['auto', 'low', 'high', 'original']},
            'instruction': {'fixed': media.OCR_INSTRUCTION}, 'maximum_files': 1}
        result['languages'].update(selection='preserve visible source language; no language field sent',
                                   supported=None, quality_verified=False)
        result['privacy']['transfer'] = 'only the exact approved PNG/JPEG bytes encoded as a data URL, fixed extraction instruction, detail and model; embedded image metadata is not stripped'
        result['documentation'] = [
            'https://developers.openai.com/api/docs/guides/images-vision?api-mode=chat',
            'https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create']
    elif profile.provider == 'elevenlabs' and capability == 'voice_clone':
        media = import_module('.provider_media', __package__)
        request_type = media.VoiceCloneRequest
        result['adapter_protocol'] = 'carr-voice-clone-request/1'
        result['operations'] = [_operation('register-voice', 'POST', '/voices/add',
            request_type, response={'format': 'UTF-8 JSON with voice_id and requires_verification',
                'library_voice_match': 'optional provider verification metadata',
                'usable_voice_or_synthesis_verified': False},
            capability='voice_clone', minimum_files=1, maximum_files=10,
            immutable_selected_bytes=True, rights_confirmed=True,
            sample_validator=media.VoiceSample.__module__ + '.' + media.VoiceSample.__qualname__,
            suffixes=sorted(media.VOICE_TYPES), total_audio_bytes=media.MAX_CLONE_AUDIO,
            name_characters={'minimum': 1, 'maximum': 200},
            audio_container_or_duration_validated=False)]
        result['limits'].update(request_bytes=media.MAX_CLONE_REQUEST,
            response_bytes=media.MAX_CLONE_RESPONSE, audio_bytes=media.MAX_CLONE_AUDIO,
            duration_seconds=None, total_seconds_by_operation={'register-voice': 120})
        result['parameters'] = {'model': {'value': profile.model,
                'selection': 'saved profile label; not sent to the instant voice-registration route'},
            'name': {'required': True, 'maximum_characters': 200},
            'formats': deepcopy(media.VOICE_TYPES), 'minimum_files': 1, 'maximum_files': 10,
            'rights_confirmed': {'required': True},
            'audio_admission': 'immutable selected bytes and suffix/MIME; no decoded audio geometry or duration claim'}
        result['voices'] = {'status': 'new-provider-registration-only', 'supported': None,
            'discovery_operation': None, 'automatic_synthesis': False,
            'verification_may_be_required': True, 'usable_voice_verified': False}
        result['rights']['input'] = 'explicit ownership or speaker permission and consent to clone and upload every selected sample; this acknowledgement is separate from network/budget approval'
        result['privacy']['transfer'] = 'only exact approved sample bytes under generic sample-N filenames plus reviewed voice name; embedded file metadata is not stripped'
        result['documentation'] = [
            'https://elevenlabs.io/docs/api-reference/voices/ivc/create',
            'https://elevenlabs.io/docs/eleven-api/guides/how-to/voices/instant-voice-cloning']
    else:
        return False
    if request_type.capability != capability:
        raise providers.ProviderError('The media capability manifest does not match the installed typed request.')
    return True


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
    elif not (_selected_media(profile, capability, result)
              or _audio_extension(profile, capability, result)
              or _retained_transcription(profile, capability, result)):
        raise providers.ProviderError('Capability details are unavailable for this installed adapter.')
    return result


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
        *[('openai-compatible', item, 'selected-model', endpoint, local)
          for item in ('stt', 'ocr') for endpoint, local in (
              ('https://example.com/v1', False), ('http://127.0.0.1:8080/v1', True))],
        ('elevenlabs', 'voice_clone', 'selected-registration-label', 'https://api.elevenlabs.io/v1', False),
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
    return {'schema': MANIFEST_SCHEMA, 'version': MANIFEST_VERSION,
        'provider': voice.engine, 'adapter_id': voice.engine, 'capability': 'tts',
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
        'authorization': {'manifest_grants_permission': False}}


# Compatibility names for the existing preference-review and settings callers.
# They share one implementation, with no second registry or capability alias.
SCHEMA = MANIFEST_SCHEMA
capability_record = manifest_for
profile_capabilities = manifests_for_profile
profile_capability_records = manifests_for_profile
