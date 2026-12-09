"""Capability records agree with typed admission; they grant no execution authority."""
from dataclasses import replace
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import wave

from carr_library import providers as gateway
from carr_library import provider_stt as stt
from carr_library.assistant import translation_qwen as qwen
from carr_library.provider_capabilities import SCHEMA, capability_manifest, capability_summary


def profiles():
    return (
        gateway.ProviderProfile('chat', 'Selected chat', 'openai-compatible', 'https://example.com/v1', 'user-model', ('llm',)),
        gateway.ProviderProfile('audio', 'Selected audio', 'elevenlabs', 'https://api.elevenlabs.io/v1', 'user-model', ('tts', 'music', 'sound_effects')),
        gateway.ProviderProfile('basic', 'Basic', 'google-translation-v2', gateway.GOOGLE_TRANSLATION_ENDPOINT, 'nmt', ('translation',)),
        gateway.ProviderProfile('advanced', 'Advanced', 'google-translation-v3', 'https://translation.googleapis.com/v3/projects/123/locations/us-central1', 'general/nmt', ('translation',)),
        gateway.ProviderProfile('local', 'Selected local', gateway.LOCAL_TRANSLATION_PROVIDER, 'http://127.0.0.1:5000', 'local-user-model', ('translation',), local=True),
        gateway.ProviderProfile('qwen', 'Selected Qwen', gateway.QWEN_TRANSLATION_PROVIDER, 'http://127.0.0.1:8080', qwen.MODEL, ('translation',), local=True),
    )


def speech_profile():
    return gateway.ProviderProfile('transcribe', 'Selected speech recognition', 'elevenlabs',
        'https://api.elevenlabs.io/v1', stt.MODEL, ('stt',))


def pcm(frames=800, rate=8000):
    out = io.BytesIO()
    with wave.open(out, 'wb') as writer:
        writer.setnchannels(1)
        writer.setsampwidth(1)
        writer.setframerate(rate)
        writer.writeframes(b'\x80' * frames)
    return out.getvalue()


class CapabilityTests(unittest.TestCase):
    def test_six_adapters_and_stt_selection_are_pure_json_without_probe_or_vault(self):
        selected = (*profiles(), speech_profile())
        with patch.object(gateway.DirectTransport, 'post', side_effect=AssertionError('network')), \
             patch.object(gateway.DirectTransport, 'get', side_effect=AssertionError('network')), \
             patch.object(gateway.WindowsCredentialVault, 'get', side_effect=AssertionError('vault')), \
             patch.object(gateway.ProfileStore, 'profiles', side_effect=AssertionError('settings')), \
             patch.object(Path, 'write_bytes', side_effect=AssertionError('write')), \
             patch('socket.getaddrinfo', side_effect=AssertionError('DNS')), \
             patch('subprocess.Popen', side_effect=AssertionError('process')):
            for profile in selected:
                with self.subTest(provider=profile.provider, tasks=profile.capabilities):
                    result = capability_manifest(profile)
                    self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
                    self.assertEqual(result['schema'], SCHEMA)
                    self.assertEqual(set(result['capabilities']), set(profile.capabilities))
                    self.assertFalse(result['model']['identity_attested'])
                    self.assertIsNone(result['model']['installed'])
                    self.assertIsNone(result['model']['available'])
                    self.assertFalse(result['execution']['manifest_grants_permission'])
                    self.assertFalse(result['execution']['automatic_retry'])
                    self.assertIn('Uncertain requests need review', capability_summary(profile))

    def test_selection_rejects_unavailable_or_untyped_capability(self):
        profile = profiles()[0]
        for task in ('stt', 'translation', '', [], 1):
            with self.subTest(task=task), self.assertRaises(gateway.ProviderError):
                capability_manifest(profile, task)
        with self.assertRaises(gateway.ProviderError):
            capability_manifest({'provider': 'openai-compatible'})
        self.assertEqual(set(capability_manifest(profiles()[1], 'tts')['capabilities']), {'tts'})

    def test_no_saved_credentials_endpoint_or_qualification_are_inferred(self):
        profile = replace(profiles()[0], credential_ref='url-api-' + '1' * 32)
        result = capability_manifest(profile)
        raw = json.dumps(result)
        self.assertNotIn(profile.credential_ref, raw)
        self.assertNotIn(profile.endpoint, raw)
        self.assertEqual(result['cost']['price_schedule'], 'unknown')
        self.assertEqual(result['cost']['billed_cost'], 'unknown')
        self.assertEqual(result['rights']['output_usage_rights'], 'unknown')
        self.assertFalse(result['network']['server_egress_attested'])
        self.assertFalse(result['model']['quality_attested'])

    def test_mutating_one_description_does_not_change_the_next(self):
        first = capability_manifest(profiles()[4])
        first['capabilities']['translation']['limits']['text_characters'] = 999999
        first['model']['identity_attested'] = True
        second = capability_manifest(profiles()[4])
        self.assertEqual(second['capabilities']['translation']['limits']['text_characters'], 5000)
        self.assertFalse(second['model']['identity_attested'])

    def test_translation_character_bound_matches_real_request_factories(self):
        for profile in profiles()[2:5]:
            with self.subTest(provider=profile.provider):
                entry = capability_manifest(profile, 'translation')['capabilities']['translation']
                maximum = entry['limits']['text_characters']
                request = gateway.translation_request(profile, '\u042f' * maximum, 'en', 'uk')
                self.assertEqual(type(request).__name__, entry['contract']['request_type'])
                with self.assertRaises((gateway.ProviderError, ValueError)):
                    gateway.translation_request(profile, '\u042f' * (maximum + 1), 'en', 'uk')
                self.assertEqual(entry['limits']['response_bytes'], gateway._response_budget(profile, ''))

    def test_generic_text_byte_bound_and_local_response_budget(self):
        local = replace(profiles()[0], endpoint='http://127.0.0.1:8080/v1', local=True)
        for profile in (profiles()[0], local):
            entry = capability_manifest(profile)['capabilities']['llm']
            maximum = entry['limits']['text_utf8_bytes']
            gateway.ProviderRequest('llm', '\u042f' * (maximum // 2))
            with self.assertRaises(gateway.ProviderError):
                gateway.ProviderRequest('llm', '\u042f' * (maximum // 2 + 1))
            self.assertEqual(entry['limits']['response_bytes'], gateway._response_budget(profile, '/chat/completions'))
            self.assertEqual(bool(entry['request_variants']), profile.local)
        self.assertEqual(capability_manifest(local)['network']['scope'], 'explicit_numeric_loopback')
        self.assertEqual(capability_manifest(profiles()[0])['network']['scope'], 'public_https')

    def test_audio_generation_duration_and_prompt_are_request_limits(self):
        for task in ('music', 'sound_effects'):
            entry = capability_manifest(profiles()[1], task)['capabilities'][task]
            limits = entry['limits']['requested_duration_seconds']
            for duration in (limits['minimum'], limits['maximum']):
                gateway.ProviderRequest(task, 'Synthetic selected prompt.', duration_seconds=duration)
            for duration in (limits['minimum'] - 1, limits['maximum'] + 1, True):
                with self.subTest(task=task, duration=duration), self.assertRaises(gateway.ProviderError):
                    gateway.ProviderRequest(task, 'Synthetic selected prompt.', duration_seconds=duration)
        maximum = capability_manifest(profiles()[1], 'music')['capabilities']['music']['limits']['prompt_characters']
        gateway.ProviderRequest('music', 'a' * maximum, duration_seconds=3)
        with self.assertRaises(gateway.ProviderError):
            gateway.ProviderRequest('music', 'a' * (maximum + 1), duration_seconds=3)

    def test_audio_format_and_voice_availability_are_not_certified(self):
        entry = capability_manifest(profiles()[1], 'tts')['capabilities']['tts']
        self.assertEqual(entry['output']['wire_accept'], 'audio/mpeg')
        self.assertIsNone(entry['output']['decoded_format'])
        self.assertFalse(entry['voices']['availability_attested'])
        gateway.ProviderRequest('tts', 'Synthetic speech.', voice='v' * 100)
        with self.assertRaises(gateway.ProviderError):
            gateway.ProviderRequest('tts', 'Synthetic speech.', voice='v' * 101)

    def test_qwen_uses_exact_prompt_budget_and_adapter_directions(self):
        profile = profiles()[5]
        entry = capability_manifest(profile)['capabilities']['translation']
        self.assertEqual(entry['contract']['request_schema'], qwen.PROTOCOL)
        self.assertEqual(entry['languages']['inventory'], qwen.languages())
        self.assertFalse(entry['source_detection'])
        self.assertNotIn('text_characters', entry['limits'])
        body = qwen.wire('A synthetic small sentence.', 'en', 'uk')
        self.assertEqual(body['n_predict'], entry['limits']['output_tokens'])
        self.assertLessEqual(len(body['prompt'].encode()) + entry['limits']['special_token_reserve'],
                             entry['limits']['prompt_utf8_bytes_plus_special_token_reserve'])
        with self.assertRaises(ValueError):
            gateway.translation_request(profile, 'a' * entry['limits']['prompt_utf8_bytes_plus_special_token_reserve'], 'en', 'uk')
        with self.assertRaises(ValueError):
            gateway.translation_request(profile, 'Synthetic.', 'auto', 'uk')

    def test_hymt_extension_is_only_the_selected_alias_and_preserves_base(self):
        base = profiles()[4]
        selected = replace(base, model=gateway.HYMT_CONTEXT_MODEL)
        self.assertEqual(capability_manifest(base)['capabilities']['translation']['request_variants'], [])
        entry = capability_manifest(selected)['capabilities']['translation']
        variant, = entry['request_variants']
        limit = variant['limits']['background_utf8_bytes']
        request = gateway.translation_request(selected, 'Synthetic.', 'en', 'uk', background='a' * limit)
        self.assertEqual(type(request).__name__, variant['contract']['request_type'])
        self.assertEqual(variant['route'], 'POST ' + gateway._local_translation_wire(selected, request)[0])
        with self.assertRaises(gateway.ProviderError):
            gateway.translation_request(selected, 'Synthetic.', 'en', 'uk', background='a' * (limit + 1))
        with self.assertRaises(gateway.ProviderError):
            gateway.translation_request(selected, '\U0001f600' * 5000, 'en', 'uk', background='Selected context.')
        with self.assertRaises(gateway.ProviderError):
            gateway.translation_request(selected, 'Synthetic.', 'fr', 'uk', background='Selected context.')
        self.assertEqual(entry['languages']['status'], 'unknown_until_explicit_provider_discovery')

    def test_request_versions_are_explicit_and_never_guessed_from_model_names(self):
        for profile in profiles()[:5]:
            for entry in capability_manifest(profile)['capabilities'].values():
                self.assertIsNone(entry['contract']['request_schema'])
                self.assertEqual(entry['contract']['descriptor_version'], 1)
        self.assertEqual(capability_manifest(profiles()[2])['capabilities']['translation']['contract']['upstream_api_version'], 'v2')
        self.assertEqual(capability_manifest(profiles()[3])['capabilities']['translation']['contract']['upstream_api_version'], 'v3')
        self.assertEqual(capability_manifest(profiles()[0])['capabilities']['llm']['contract']['upstream_api_version'], None)

    def test_stt_exact_typed_request_and_result_schema_and_duration_bounds(self):
        profile = speech_profile()
        entry = capability_manifest(profile)['capabilities']['stt']
        self.assertEqual(entry['contract']['request_schema'], stt.REQUEST_SCHEMA)
        self.assertEqual(entry['output']['saved_schema'], stt.RESULT_SCHEMA)
        self.assertEqual(entry['limits']['request_bytes'], stt.MAX_MULTIPART_BYTES)
        self.assertEqual(entry['limits']['response_bytes'], stt.MAX_STT_RESPONSE)
        self.assertEqual(entry['limits']['selected_file_bytes'], stt.MAX_AUDIO_BYTES)
        request = stt.SpeechToTextRequest(pcm(), 'uk')
        self.assertEqual(request.duration_seconds, entry['limits']['audio_seconds']['minimum'])
        route, raw, mime = stt.multipart_request(profile, request)
        self.assertEqual('/v1' + route, entry['routes']['transcribe'].split(' ', 1)[1])
        self.assertLessEqual(len(raw), entry['limits']['request_bytes'])
        self.assertTrue(mime.startswith('multipart/form-data;'))
        with self.assertRaises(gateway.ProviderError):
            stt.SpeechToTextRequest(pcm(frames=799))
        with self.assertRaises(gateway.ProviderError):
            stt.SpeechToTextRequest(pcm(frames=8000 * 600 + 1))
        for key in ('webhook', 'cloud_file_url', 'diarize', 'tag_audio_events'):
            self.assertFalse(entry['fixed_options'][key])

    def test_current_llm_completion_policy_agrees_with_record(self):
        entry = capability_manifest(profiles()[0])['capabilities']['llm']
        self.assertIn('supplied finish_reason must be stop', entry['output']['completion_policy'])
        gateway._validate_llm_response(b'{"choices":[{"message":{"content":"Synthetic"},"finish_reason":"stop"}]}')
        with self.assertRaises(gateway.ProviderError):
            gateway._validate_llm_response(b'{"choices":[{"message":{"content":"Incomplete"},"finish_reason":"length"}]}')

    def test_summary_is_informational_and_selected_scope_only(self):
        for profile in (*profiles(), speech_profile()):
            text = capability_summary(profile)
            self.assertIn('calls require explicit approval', text)
            self.assertIn('Prices, actual billed cost and usage rights are unknown', text)
            self.assertIn('no automatic retry', text)
            self.assertNotIn(profile.endpoint, text)
            self.assertIn(profile.model, text)
        self.assertIn('English → Ukrainian', capability_summary(profiles()[5]))
        self.assertIn('format not verified here', capability_summary(profiles()[1]))


if __name__ == '__main__':
    unittest.main()
