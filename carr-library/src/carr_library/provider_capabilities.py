"""Versioned, offline descriptions of the installed optional API adapters.

A manifest describes the implemented protocol and application limits. It is
not a provider account probe, model inventory, price quotation, voice licence
or grant of network permission. Account-specific capabilities need the user's
explicitly reviewed connection test. No credential reference is exported.
"""
from __future__ import annotations

from .providers import (
    MAX_REQUEST, MAX_RESPONSE, MAX_LOCAL_LLM_RESPONSE, MAX_TRANSLATION_RESPONSE,
    LOCAL_LLM_TOTAL_SECONDS, LOCAL_TRANSLATION_TOTAL_SECONDS, ProviderError,
    ProviderProfile, TRANSLATION_PROVIDERS, LOCAL_TRANSLATION_PROVIDERS,
    QWEN_TRANSLATION_PROVIDER, HYMT_CONTEXT_MODEL,
)
from .provider_transcription import (
    AUDIO_TYPES, MAX_TRANSCRIPTION_AUDIO, MAX_TRANSCRIPTION_REQUEST, MAX_TRANSCRIPTION_RESPONSE,
)
from .provider_media import (
    MAX_CLONE_AUDIO, MAX_CLONE_REQUEST, MAX_CLONE_RESPONSE, MAX_OCR_IMAGE,
    MAX_OCR_PIXELS, MAX_OCR_DIMENSION, MAX_OCR_REQUEST, MAX_OCR_RESPONSE,
)


SCHEMA = 'carr-provider-capabilities/1'
REVIEWED = '2026-12-09'
OPENAI_CHAT = 'https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create'
OPENAI_STT = 'https://developers.openai.com/api/reference/resources/audio/subresources/transcriptions/methods/create'
OPENAI_VISION = 'https://developers.openai.com/api/docs/guides/images-vision?api-mode=chat'
ELEVEN_IVC = 'https://elevenlabs.io/docs/api-reference/voices/ivc/create'


def _capability(profile, capability):
    common = dict(capability=capability, request_type='ProviderRequest',
        request_encoding='application/json', response_encoding='application/json',
        streaming=False, polling=False, automatic_retry=False, automatic_fallback=False,
        app_request_bytes=MAX_REQUEST, app_response_bytes=MAX_RESPONSE,
        app_total_seconds=120, model_selection='explicit profile model',
        languages='model/account dependent; no language inventory was fetched',
        voices='not applicable', caller_parameters=[], documentation=[])
    if capability == 'llm':
        common.update(route='/chat/completions', caller_parameters=['text'],
            app_text_utf8_bytes=MAX_REQUEST // 2, documentation=[OPENAI_CHAT],
            response='one complete assistant text; executable calls are refused')
        if profile.local or 'ocr' in profile.capabilities:
            # The transport selects its bound from this shared chat route.
            # A combined OCR/LLM account therefore retains the OCR response
            # cap even when this particular request is an LLM task.
            common['app_response_bytes'] = MAX_LOCAL_LLM_RESPONSE if profile.local else MAX_OCR_RESPONSE
        if profile.local:
            common['app_total_seconds'] = LOCAL_LLM_TOTAL_SECONDS
    elif capability == 'stt':
        common.update(route='/audio/transcriptions', request_type='TranscriptionRequest',
            request_encoding='multipart/form-data', caller_parameters=['selected_audio'],
            app_selected_audio_bytes=MAX_TRANSCRIPTION_AUDIO,
            app_request_bytes=MAX_TRANSCRIPTION_REQUEST, app_response_bytes=MAX_TRANSCRIPTION_RESPONSE,
            input_formats=dict(AUDIO_TYPES), response='JSON text; empty no-speech result is valid',
            language_selection='automatic; no incompatible model-specific hints are sent',
            output_formats=['UTF-8 text'], documentation=[OPENAI_STT])
    elif capability == 'ocr':
        common.update(route='/chat/completions', request_type='OcrRequest',
            caller_parameters=['selected_image', 'detail'],
            input_formats={'png': 'image/png', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg'},
            app_selected_image_bytes=MAX_OCR_IMAGE, app_pixels=MAX_OCR_PIXELS,
            app_max_dimension=MAX_OCR_DIMENSION, app_images=1,
            app_request_bytes=MAX_OCR_REQUEST, app_response_bytes=MAX_OCR_RESPONSE,
            detail_default='auto', detail_options=['auto', 'low', 'high', 'original'],
            detail_support='selected model must support the requested option',
            model_requirement='image-capable Chat Completions model selected by the user',
            response='complete plain text; unverified derivative, never an approved citation',
            output_formats=['UTF-8 text'], documentation=[OPENAI_CHAT, OPENAI_VISION])
        if profile.local:
            common['app_total_seconds'] = LOCAL_LLM_TOTAL_SECONDS
    elif capability == 'voice_clone':
        common.update(route='/voices/add', request_type='VoiceCloneRequest',
            request_encoding='multipart/form-data', caller_parameters=['name', 'selected_samples', 'rights_confirmed'],
            input_formats={'wav': 'audio/wav', 'mp3': 'audio/mpeg'},
            app_selected_audio_bytes=MAX_CLONE_AUDIO, app_samples_min=1, app_samples_max=10,
            app_request_bytes=MAX_CLONE_REQUEST, app_response_bytes=MAX_CLONE_RESPONSE,
            model_selection='provider IVC operation; profile model label is not sent',
            voices='returns a voice ID and the provider verification requirement',
            speaker_consent_required=True,
            response='voice ID plus requires_verification; no automatic voice activation or synthesis',
            output_formats=['JSON receipt'], documentation=[ELEVEN_IVC])
    elif capability == 'tts':
        common.update(route='/text-to-speech/{voice_id}', caller_parameters=['text', 'voice_id'],
            app_text_utf8_bytes=MAX_REQUEST // 2, response_encoding='audio/mpeg',
            voices='explicit provider voice ID; availability and rights require account review',
            model_limits='provider/model may impose a lower text limit than the application bound',
            output_formats=['MP3'], documentation=['https://elevenlabs.io/docs/api-reference/text-to-speech/convert'])
    elif capability == 'music':
        common.update(route='/music', caller_parameters=['text', 'duration_seconds'],
            app_prompt_characters=4100, app_duration_seconds_min=3, app_duration_seconds_max=600,
            force_instrumental=True, response_encoding='audio/mpeg', output_formats=['MP3'],
            documentation=['https://elevenlabs.io/docs/api-reference/music/compose'])
    elif capability == 'sound_effects':
        common.update(route='/sound-generation', caller_parameters=['text', 'duration_seconds'],
            app_text_utf8_bytes=MAX_REQUEST // 2, app_duration_seconds_min=1, app_duration_seconds_max=30,
            response_encoding='audio/mpeg', output_formats=['MP3'],
            documentation=['https://elevenlabs.io/docs/api-reference/text-to-sound-effects/convert'])
    elif capability == 'translation' and profile.provider in TRANSLATION_PROVIDERS:
        common.update(request_type='version-specific translation_request factory',
            caller_parameters=['text', 'source', 'target'], app_text_characters=5000,
            app_response_bytes=MAX_TRANSLATION_RESPONSE,
            response='one admitted translation with raw-response and decoded-text receipts',
            output_formats=['UTF-8 text', 'versioned translation export'],
            languages='separately approved language/model discovery; no automatic request')
        if profile.provider == 'google-translation-v2':
            common.update(route='profile endpoint', discovery_route='/languages?target=en&model=nmt',
                documentation=['https://cloud.google.com/translate/docs/reference/rest/v2/translate'])
        elif profile.provider == 'google-translation-v3':
            common.update(route=':translateText', discovery_route='/supportedLanguages',
                caller_parameters=['text', 'source', 'target', 'same-project glossary'],
                credential='endpoint-bound OAuth access token with explicit actual expiry; no automatic refresh',
                documentation=['https://cloud.google.com/translate/docs/reference/rest/v3/projects.locations/translateText'])
        elif profile.provider == QWEN_TRANSLATION_PROVIDER:
            common.update(route='/completion', discovery_route='/v1/models',
                app_total_seconds=LOCAL_TRANSLATION_TOTAL_SECONDS,
                documentation=['https://github.com/ggml-org/llama.cpp/tree/b6000/tools/server'])
        else:
            common.update(route='/translate', discovery_route='/languages',
                app_total_seconds=LOCAL_TRANSLATION_TOTAL_SECONDS,
                documentation=['https://docs.libretranslate.com/api/operations/translate/'])
            if profile.model == HYMT_CONTEXT_MODEL:
                common.update(optional_context_route='/translate-context',
                    context_app_utf8_bytes=2048, context_source_app_utf8_bytes=16384,
                    context_language_pairs=[['en', 'uk'], ['uk', 'en']])
    else:
        raise ProviderError('No installed manifest exists for this selected provider capability.')
    return common


def capability_manifest(profile):
    """Return a fresh JSON-serializable description, without probing the account."""
    if type(profile) is not ProviderProfile:
        raise ProviderError('Select a typed saved profile to inspect its capabilities.')
    return dict(schema=SCHEMA, reviewed=REVIEWED, adapter=profile.provider,
        profile_id=profile.id, profile_fingerprint=profile.fingerprint,
        endpoint=profile.endpoint, model=profile.model,
        scope='explicit numeric loopback' if profile.local else 'explicit remote HTTPS',
        authority=dict(default_mode='LOCAL_ONLY', modes=['LOCAL_ONLY', 'APPROVED_REMOTE', 'HYBRID'],
            task_binding=['profile fingerprint', 'exact request hash', 'budget', 'call count'],
            defaults_grant_permission=False, import_grants_permission=False,
            connection_test_requires_separate_approval=True),
        accounting=dict(currency='approved currency', unit='integer millionths',
            actual_bill='unknown unless separately reconciled', unknown_cost_requires_approval=True,
            uncertain_operation='retained across restart; never automatically repeated'),
        cancellation=dict(before_send='no transmission',
            after_send='cooperative client stop; provider work or charge may continue',
            automatic_resubmit=False),
        privacy=dict(upload='only explicitly selected text or immutable file bytes',
            original_file_names_uploaded=False, library_scan=False,
            credentials='endpoint/model/account-bound operating-system vault',
            credential_export=False, provider_retention='review the selected provider terms',
            rights='user-reviewed input rights and provider/account output licence; not inferred by this manifest'),
        account_or_model_quality_verified=False,
        capabilities=[_capability(profile, capability) for capability in profile.capabilities])
