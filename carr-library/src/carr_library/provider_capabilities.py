"""Versioned descriptions of the client contracts that this source implements.

These functions do not discover a service, read credentials, load a model or
approve a request. A configured model name and a server declaration are not an
installation, availability, quality, price or rights certificate. Version 1
names this local descriptor; an absent upstream/request version stays absent.
"""
from __future__ import annotations

from dataclasses import asdict

from . import providers as gateway

SCHEMA = 'resonance.provider-capabilities/1'
CONTRACT_VERSION = 1
_LABELS = {'llm': 'Text reasoning', 'tts': 'Speech generation', 'music': 'Instrumental music',
           'sound_effects': 'Sound effects', 'translation': 'Translation', 'stt': 'Speech recognition'}


def _contract(provider, capability, request_type, *, api_version=None, request_schema=None):
    return {'descriptor': f'resonance.provider-contract/{provider}/{capability}/1',
            'descriptor_version': CONTRACT_VERSION, 'request_type': request_type,
            'request_schema': request_schema, 'upstream_api_version': api_version,
            'version_scope': 'Local client descriptor; null means the request has no explicit schema version.'}


def _languages(*, discovery=None):
    return {'status': 'unknown_until_explicit_provider_discovery' if discovery else 'unknown',
            'inventory': None, 'discovery_route': discovery, 'discovery_is_automatic': False,
            'quality_attested': False}


def _translation(profile):
    provider = profile.provider
    local = profile.local
    entry = {'label': _LABELS['translation'],
        'input': {'format': 'text/plain', 'encoding': 'UTF-8', 'documents_sent': False},
        'output': {'wire_format': 'application/json', 'decoded_format': 'text/plain',
                   'structured_response_validated': True},
        'limits': {'request_bytes': gateway.MAX_REQUEST,
                   'response_bytes': gateway.MAX_TRANSLATION_RESPONSE,
                   'text_characters': 5000, 'decoded_text_characters': 200000,
                   'total_seconds': gateway.LOCAL_TRANSLATION_TOTAL_SECONDS if local else 120,
                   'io_seconds': 30},
        'request_variants': [], 'languages': _languages(),
        'voices': {'status': 'not_applicable'},
        'streaming': False, 'glossary': {'supported': False}}
    if provider == 'google-translation-v2':
        entry['contract'] = _contract(provider, 'translation', 'GoogleTranslationRequest', api_version='v2')
        entry['routes'] = {'translate': 'POST /language/translate/v2',
                           'discover': 'GET /language/translate/v2/languages?target=en&model=nmt'}
        entry['languages'] = _languages(discovery=entry['routes']['discover'])
        entry['source_detection'] = 'explicit auto source sentinel; availability is provider-dependent'
        entry['output']['entity_policy'] = 'Basic v2 translatedText is HTML-unescaped once by the adapter.'
    elif provider == 'google-translation-v3':
        entry['contract'] = _contract(provider, 'translation', 'GoogleAdvancedTranslationRequest', api_version='v3')
        entry['routes'] = {'translate': 'POST /v3/projects/{numeric-project}/locations/{location}:translateText',
                           'discover': 'GET /v3/projects/{numeric-project}/locations/{location}/supportedLanguages'}
        entry['languages'] = _languages(discovery=entry['routes']['discover'])
        entry['source_detection'] = 'explicit auto source sentinel; availability is provider-dependent'
        entry['glossary'] = {'supported': True, 'resource_characters': 512,
            'conditions': 'Explicit source; same numeric project and non-global location; exact returned glossary receipt.'}
        entry['output']['entity_policy'] = 'Literal text/plain entities are preserved.'
    elif provider == gateway.LOCAL_TRANSLATION_PROVIDER:
        entry['contract'] = _contract(provider, 'translation', 'LocalTranslationRequest')
        entry['contract']['reviewed_protocol'] = 'LibreTranslate v1.10.0 client protocol'
        entry['routes'] = {'translate': 'POST /translate', 'discover': 'GET /languages'}
        entry['languages'] = _languages(discovery=entry['routes']['discover'])
        entry['languages']['direction_policy'] = 'Only explicitly declared source-to-target pairs; not all-to-all.'
        entry['source_detection'] = 'auto sentinel; a valid detected-source receipt and declared pair are required'
        entry['output']['entity_policy'] = 'Literal text/plain entities are preserved.'
        if profile.model == gateway.HYMT_CONTEXT_MODEL:
            entry['request_variants'].append({
                'contract': _contract(provider, 'translation-context', 'LocalContextTranslationRequest'),
                'route': 'POST /translate-context', 'wire_revision': 'explicit-context/1',
                'directions': [{'source': 'en', 'target': 'uk'}, {'source': 'uk', 'target': 'en'}],
                'input': 'plain text plus separately approved nonempty background',
                'limits': {'text_characters': 5000, 'text_utf8_bytes': 16384, 'background_utf8_bytes': 2048},
                'source_detection': False, 'glossary': False,
                'model_identity_attested': False})
    else:
        from .assistant import translation_qwen as qwen
        entry['contract'] = _contract(provider, 'translation', 'QwenTranslationRequest', request_schema=qwen.PROTOCOL)
        entry['contract']['reviewed_protocol'] = 'llama.cpp b6000 native completion with exact ChatML receipt'
        entry['routes'] = {'translate': 'POST /completion', 'discover': 'GET /v1/models'}
        # Qwen admits the rendered prompt by byte bound, not a 5000-character request.
        entry['limits'].pop('text_characters')
        entry['limits'].pop('decoded_text_characters')
        entry['limits'].update(prompt_utf8_bytes_plus_special_token_reserve=qwen.MAX_PROMPT_TOKENS,
            special_token_reserve=64, output_tokens=qwen.MAX_OUTPUT_TOKENS, context_tokens=qwen.CONTEXT_TOKENS)
        entry['languages'] = {'status': 'adapter_directions', 'inventory': qwen.languages(),
            'discovery_route': entry['routes']['discover'], 'discovery_is_automatic': False,
            'discovery_meaning': 'Server model declaration only; directions come from the client adapter.',
            'quality_attested': False}
        entry['source_detection'] = False
        entry['output']['completion_policy'] = 'Exact prompt/model/generation receipt; EOS complete; no truncation.'
    return entry


def _stt():
    # The descriptor is usable only with the installed typed implementation.
    from . import provider_stt as stt
    return {'label': _LABELS['stt'],
        'contract': _contract('elevenlabs', 'stt', 'SpeechToTextRequest', api_version='v1', request_schema=stt.REQUEST_SCHEMA),
        'routes': {'transcribe': 'POST /v1/speech-to-text'},
        'input': {'format': 'audio/wav', 'encoding': 'uncompressed PCM', 'extension': '.wav',
                  'channels': [1, 2], 'sample_width_bytes': [1, 2, 3, 4],
                  'sample_rate_hz': {'minimum': 8000, 'maximum': 192000},
                  'metadata': 'Canonical PCM copy strips RIFF metadata and original filename; original bytes remain unchanged.'},
        'output': {'wire_format': 'application/json', 'decoded_format': 'text/plain',
                   'structured_response_validated': True, 'saved_format': 'application/json',
                   'saved_schema': stt.RESULT_SCHEMA, 'timing_or_speaker_identity_qualified': False},
        'limits': {'selected_file_bytes': stt.MAX_AUDIO_BYTES, 'canonical_wav_bytes': stt.MAX_AUDIO_BYTES,
                   'request_bytes': stt.MAX_MULTIPART_BYTES, 'response_bytes': stt.MAX_STT_RESPONSE,
                   'decoded_text_utf8_bytes': stt.MAX_STT_RESPONSE // 2,
                   'audio_seconds': {'minimum': 0.1, 'maximum': 600}, 'total_seconds': 120, 'io_seconds': 30},
        'languages': {**_languages(), 'selection': 'auto or lowercase two/three-letter code'},
        'voices': {'status': 'not_applicable'}, 'streaming': False,
        'fixed_options': {'webhook': False, 'cloud_file_url': False, 'diarize': False,
                          'tag_audio_events': False, 'timestamps_granularity': 'none',
                          'use_multi_channel': False, 'no_verbatim': False}}


def _generic(profile, capability):
    llm = capability == 'llm'
    entry = {'label': _LABELS[capability],
        'contract': _contract(profile.provider, capability, 'ProviderRequest',
                              api_version=None if llm else 'v1'),
        'input': {'format': 'text/plain', 'encoding': 'UTF-8'},
        'output': ({'wire_format': 'application/json', 'decoded_format': 'text/plain',
                    'structured_response_validated': True, 'executable_tool_calls': False}
                   if llm else {'wire_accept': 'audio/mpeg', 'decoded_format': None,
                    'format_verification': 'Not performed by this gateway; bounded returned bytes are retained.'}),
        'limits': {'text_utf8_bytes': gateway.MAX_REQUEST // 2, 'request_bytes': gateway.MAX_REQUEST,
            'response_bytes': gateway.MAX_LOCAL_LLM_RESPONSE if llm and profile.local else gateway.MAX_RESPONSE,
            'total_seconds': gateway.LOCAL_LLM_TOTAL_SECONDS if llm and profile.local else 120, 'io_seconds': 30},
        'languages': _languages(), 'voices': {'status': 'not_applicable'}, 'streaming': False,
        'request_variants': []}
    if llm:
        entry['routes'] = {'generate': 'POST {selected-base}/chat/completions'}
        entry['contract']['reviewed_protocol'] = 'OpenAI-compatible non-streaming chat completion subset'
        entry['output']['completion_policy'] = 'One assistant text choice; supplied finish_reason must be stop; omitted field remains compatible.'
        if profile.local:
            entry['request_variants'].append({
                'contract': _contract(profile.provider, 'local-json-plan', 'LocalPlanRequest'),
                'response_format': {'type': 'json_object'},
                'conditions': 'Explicit LOCAL_ONLY approval, loopback enabled, one call, zero reservation.'})
    elif capability == 'tts':
        entry['routes'] = {'generate': 'POST /v1/text-to-speech/{voice-id}'}
        entry['voices'] = {'status': 'user_selected_identifier', 'inventory': None,
                           'identifier_pattern': gateway._ID.pattern, 'availability_attested': False}
    elif capability == 'music':
        entry['routes'] = {'generate': 'POST /v1/music'}
        entry['limits'].update(prompt_characters=4100, requested_duration_seconds={'minimum': 3, 'maximum': 600})
        entry['fixed_options'] = {'force_instrumental': True}
    else:
        entry['routes'] = {'generate': 'POST /v1/sound-generation'}
        entry['limits']['requested_duration_seconds'] = {'minimum': 1, 'maximum': 30}
    return entry


def capability_manifest(profile, capability=None):
    """Return a fresh JSON-compatible contract for the selected profile/tasks.

    This is informational only. Selecting a described capability neither tests
    the service nor grants the approval required by ProviderGateway.perform.
    """
    if type(profile) is not gateway.ProviderProfile:
        raise gateway.ProviderError('Choose a typed provider profile.')
    profile = gateway.ProviderProfile(**asdict(profile))  # Revalidate without reading settings or credentials.
    if capability is not None and (type(capability) is not str or capability not in profile.capabilities):
        raise gateway.ProviderError('Choose a capability enabled on this profile.')
    selected = (capability,) if capability is not None else profile.capabilities
    entries = {}
    for item in selected:
        if item == 'translation':
            entries[item] = _translation(profile)
        elif item == 'stt':
            from .provider_stt import validate_profile
            validate_profile(profile)
            entries[item] = _stt()
        else:
            entries[item] = _generic(profile, item)
    local_translation = profile.provider in gateway.LOCAL_TRANSLATION_PROVIDERS
    return {'schema': SCHEMA, 'profile_id': profile.id, 'provider': profile.provider,
        'local': profile.local, 'capabilities': entries,
        'model': {'status': 'selection_only', 'selected': profile.model, 'available_models': None,
                  'installed': None, 'available': None, 'identity_attested': False, 'quality_attested': False},
        'network': {'scope': 'explicit_numeric_loopback' if profile.local else 'public_https',
                    'automatic_discovery': False, 'proxies': False, 'redirects': False,
                    'server_egress_attested': False},
        'credentials': {'read_by_manifest': False, 'policy': 'forbidden' if local_translation else
                        'explicit profile-bound credential; remote use requires reconnection when absent'},
        'cost': {'price_schedule': 'unknown', 'billed_cost': 'unknown', 'runtime_operating_cost': 'unknown',
                 'reservation': 'zero remote reservation' if local_translation else 'explicit user-approved estimate; not a provider bill'},
        'rights': {'model_license': 'not_attested', 'input_rights': 'not_attested', 'output_usage_rights': 'unknown'},
        'execution': {'approval_required': True, 'manifest_grants_permission': False,
            'automatic_retry': False, 'cancellation': 'Cooperative checks and local transport close; provider-side cancellation or refund is not guaranteed.',
            'before_dispatch': 'No request submitted; reserved operation is cancelled before send.',
            'uncertain': 'A submitted request without accepted completion remains uncertain; review/reconcile before another request in that job.',
            'restored_receipts': 'Historical data only; never execution permission.'}}


def capability_summary(profile):
    """Human-readable selection information, without probing or secret values."""
    manifest = capability_manifest(profile)
    scope = 'Local loopback service' if manifest['local'] else 'Remote HTTPS service'
    lines = [scope + '; calls require explicit approval.']
    for entry in manifest['capabilities'].values():
        output = entry['output'].get('decoded_format') or 'audio bytes (MP3 requested; format not verified here)'
        limits = entry['limits']
        line = entry['label'] + ': ' + entry['input']['format'] + ' → ' + output + '.'
        bounds = []
        for key, label in (('text_characters', 'text characters'), ('text_utf8_bytes', 'text UTF-8 bytes'),
                           ('selected_file_bytes', 'selected audio bytes'), ('response_bytes', 'response bytes')):
            if key in limits:
                bounds.append(f'{label} ≤ {limits[key]}')
        bounds.append(f'total request ≤ {limits["total_seconds"]} seconds')
        lines.extend([line, '; '.join(bounds) + '.'])
        if 'requested_duration_seconds' in limits:
            duration = limits['requested_duration_seconds']
            lines.append(f'Requested duration: {duration["minimum"]}–{duration["maximum"]} seconds; returned duration is not verified here.')
        if entry['languages']['status'] == 'adapter_directions':
            lines.append('Translation directions: English → Ukrainian or Ukrainian → English; no automatic detection.')
        else:
            lines.append('Language availability is unknown until explicitly checked for this service.')
        if entry['voices']['status'] == 'user_selected_identifier':
            lines.append('Voice ID is selected by the user; availability and rights are not verified here.')
    lines.extend(['Selected model: ' + manifest['model']['selected'] + '. Installation, identity and quality are not verified by this record.',
                  'Prices, actual billed cost and usage rights are unknown.',
                  'Stop closes the local request when checked; provider cancellation or refund is not guaranteed.',
                  'Uncertain requests need review; no automatic retry. Saved receipts never grant permission to run again.'])
    return '\n'.join(lines)
