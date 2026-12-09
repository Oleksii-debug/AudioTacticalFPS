"""Versioned records of implemented adapters, never model-quality promises.

Records describe this installed client. Provider-controlled models, language
coverage, prices and rights remain unverified until explicitly reviewed. No
catalog request, voice probe, credential read or network access occurs here.
"""
from hashlib import sha256
from pathlib import Path

from . import providers

SCHEMA = 'carr-provider-capability/1'


def _revision(module):
    return sha256(Path(module.__file__).read_bytes()).hexdigest()


def capability_record(profile, capability):
    if type(profile) is not providers.ProviderProfile or capability not in profile.capabilities:
        raise providers.ProviderError('Choose a supported task from the selected account.')
    local_translation = profile.provider in providers.LOCAL_TRANSLATION_PROVIDERS
    translation = profile.provider in providers.TRANSLATION_PROVIDERS
    record = {
        'schema': SCHEMA, 'adapter_id': profile.provider, 'capability': capability,
        'implementation_sha256': _revision(providers),
        'implementation_files': {'providers.py': _revision(providers)},
        'profile_id': profile.id, 'profile_fingerprint': profile.fingerprint,
        'endpoint': profile.endpoint, 'model_id': profile.model,
        'model_identity': 'selected identifier; the API does not attest model files',
        'network': 'explicit-loopback' if profile.local else 'approved-https',
        'request_schema': 'carr-provider-request/1',
        'controls': [], 'voices': 'explicit voice ID; no automatic voice discovery',
        'languages': None, 'language_discovery': 'not implemented by this adapter',
        'formats': ['provider response bytes'],
        'limits': {'max_text_utf8_bytes': providers.MAX_REQUEST // 2,
                   'max_request_bytes': providers.MAX_REQUEST,
                   'max_response_bytes': providers.MAX_RESPONSE},
        'streaming': False, 'job_polling': False, 'remote_job_cancellation': False,
        'client_cancellation': 'cooperative; a dispatched request can retain an uncertain charge',
        'retry': 'no automatic retry or fallback; uncertain operations require reconciliation',
        'idempotency': 'durable local operation ID; no server idempotency promise',
        'cost': {'currency': 'USD', 'estimate': 'explicit user-reviewed upper estimate',
                 'billed_cost': 'unknown; provider billing is not queried'},
        'rights': 'review the selected provider/model/voice terms; no output rights are granted here',
        'privacy': ('only exact reviewed task data is sent to this loopback service; its own network behavior is not attested'
                    if profile.local else 'the provider may retain the exact approved task according to its terms'),
        'qualification': 'adapter contract only; actual language, model and output quality require separate evidence',
    }
    if capability == 'llm':
        record.update(controls=['model', 'text'], voices=None,
                      formats=['UTF-8 text decoded from the provider chat response'])
        if profile.local:
            record['limits']['max_response_bytes'] = providers.MAX_LOCAL_LLM_RESPONSE
            record['formats'] = ['UTF-8 text decoded from a complete local chat response']
    elif capability == 'tts':
        record.update(controls=['model', 'text', 'voice_id'])
    elif capability in ('music', 'sound_effects'):
        record.update(controls=['model', 'prompt', 'duration_seconds'], voices=None)
        record['limits'].update(minimum_seconds=3 if capability == 'music' else 1,
                                maximum_seconds=600 if capability == 'music' else 30)
        if capability == 'music':
            record['limits']['max_prompt_characters'] = 4100
            record['controls'].append('instrumental only')
    elif translation:
        record.update(request_schema='carr-typed-translation-request/1',
                      controls=['source_language', 'target_language', 'text'], voices=None,
                      formats=['UTF-8 derivative text; separate original retained'],
                      language_discovery='explicit approved discovery through the selected translation adapter')
        record['limits'] = {'max_text_characters': 5000,
                            'max_request_bytes': providers.MAX_REQUEST,
                            'max_response_bytes': providers.MAX_TRANSLATION_RESPONSE}
        if profile.provider == 'google-translation-v3':
            record['controls'].append('reviewed glossary in the selected project/location')
        if profile.provider == providers.QWEN_TRANSLATION_PROVIDER:
            from .assistant import translation_qwen
            record['languages'] = ['en', 'uk']
            record['request_schema'] = translation_qwen.PROTOCOL
            record['implementation_files']['assistant/translation_qwen.py'] = _revision(translation_qwen)
            record['limits'].pop('max_text_characters')
            record['limits'].update(max_rendered_prompt_utf8_bytes=translation_qwen.MAX_PROMPT_TOKENS - 64,
                                    max_prompt_tokens=translation_qwen.MAX_PROMPT_TOKENS,
                                    max_output_tokens=translation_qwen.MAX_OUTPUT_TOKENS)
        elif profile.provider == providers.LOCAL_TRANSLATION_PROVIDER:
            from .assistant import translation_local
            record['implementation_files']['assistant/translation_local.py'] = _revision(translation_local)
            if profile.model == providers.HYMT_CONTEXT_MODEL:
                record['controls'].append('explicit optional background')
                record['limits'].update(max_context_text_utf8_bytes=16384,
                                        max_background_utf8_bytes=2048)
        if local_translation:
            record['cost'] = {'currency': 'USD', 'estimate': 'zero remote reservation', 'billed_cost': 'not queried'}
    elif capability == 'stt':
        from . import provider_stt
        provider_stt.require_profile(profile)
        record['implementation_files']['provider_stt.py'] = _revision(provider_stt)
        record.update(request_schema=provider_stt.PROTOCOL,
                      controls=['one reviewed audio file', 'language or automatic detection'], voices=None,
                      formats=['validated transcript with word timestamps'],
                      input_formats=sorted(provider_stt.SUFFIXES), privacy=provider_stt.RETENTION)
        record['limits'] = {'max_audio_bytes': provider_stt.MAX_INPUT_BYTES,
                            'max_response_bytes': provider_stt.MAX_RESPONSE_BYTES,
                            'max_words': provider_stt.MAX_WORDS,
                            'max_text_characters': provider_stt.MAX_TEXT_CHARACTERS}
        record['cost']['currency'] = 'explicit reviewed job currency'
    else:
        raise providers.ProviderError('This capability has no installed contract record.')
    return record


def profile_capabilities(profile):
    return tuple(capability_record(profile, capability) for capability in profile.capabilities)


def voice_capability_record(voice):
    """Use an already discovered local Voice; never start discovery implicitly."""
    from .audio import engines
    if type(voice) is not engines.Voice:
        raise providers.ProviderError('Use a voice from the existing local engine registry.')
    return {'schema': SCHEMA, 'adapter_id': voice.engine, 'capability': 'tts',
            'implementation_sha256': _revision(engines),
            'request_schema': (engines.DORDIAI_ADAPTER_VERSION if voice.engine == 'dordiai-voices'
                               else engines.ADAPTER_VERSION),
            'voice_id': voice.id, 'voice_revision': voice.revision,
            'languages': list(voice.languages), 'controls': list(voice.controls),
            'available': voice.available, 'unavailable_reason': voice.reason,
            'network': 'local engine; existing model-manifest admission required',
            'formats': ['PCM WAV'], 'limits': {'max_text_characters': engines.MAX_TEXT},
            'rights': voice.license, 'qualification': 'existing installed voice declaration; not listening acceptance'}
