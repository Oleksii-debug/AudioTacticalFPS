"""Synthetic Qwen3 wire contracts; no model, conversion or quality claim."""
from copy import deepcopy
import json
import struct
import unittest

from carr_library.assistant import translation_qwen as old, translation_qwen3 as qwen
from carr_library.providers import (
    ProviderProfile, QwenTranslationRequest, Qwen3TranslationRequest, translation_request)


def profile(**changes):
    return ProviderProfile(**(dict(id='qwen3-review', name='Explicit Qwen3 qualification',
        provider=qwen.ADAPTER, endpoint='http://127.0.0.1:18091', model=qwen.MODEL,
        capabilities=('translation',), local=True) | changes))


def completion(text, *, binary32=False):
    body = qwen.wire(text, 'en', 'uk')
    settings = {key: body[key] for key in (*qwen.SAMPLING, 'ignore_eos', 'stream', 'stop')}
    settings['max_tokens'] = body['n_predict']
    if binary32:
        for key in ('temperature', 'top_p', 'min_p', 'repeat_penalty',
                    'presence_penalty', 'frequency_penalty'):
            settings[key] = struct.unpack('<f', struct.pack('<f', settings[key]))[0]
    return {'index': 0, 'content': json.dumps({'translation': text}, ensure_ascii=False),
        'model': qwen.MODEL, 'prompt': body['prompt'], 'stop': True,
        'stop_type': 'eos', 'stopping_word': '', 'truncated': False,
        'tokens_evaluated': 100, 'tokens_predicted': 80, 'generation_settings': settings}


def receive(value, text='Keep QX-17.'):
    return qwen.response(json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8'),
                         operation='text', text=text, source='en', target='uk')


class Qwen3WireTests(unittest.TestCase):
    def test_fixed_publisher_suffix_general_instruction_and_sampling(self):
        text = 'Keep QX-17 and A_B-09.'
        body = qwen.wire(text, 'en', 'uk')
        expected = ''.join('<|im_start|>' + item['role'] + '\n' + item['content']
                           + '<|im_end|>\n' for item in old.messages(text, 'en', 'uk'))
        self.assertEqual(body['prompt'], expected + '<|im_start|>assistant\n<think>\n\n</think>\n\n')
        self.assertEqual(qwen._SYSTEM, old._SYSTEM)
        self.assertEqual(body['model'], 'qwen3-8b-q6_k-nonthinking')
        self.assertEqual(qwen.PROTOCOL, 'qwen3-translation-native-nonthinking/1')
        self.assertNotIn('/no_think', body['prompt'])
        self.assertEqual({key: body[key] for key in qwen.SAMPLING},
            dict(temperature=.7, seed=42, top_k=20, top_p=.8, min_p=0,
                 repeat_penalty=1, presence_penalty=1.5, frequency_penalty=0, repeat_last_n=64))
        self.assertEqual(body['json_schema']['required'], ['translation'])
        self.assertIs(body['json_schema']['additionalProperties'], False)

    def test_b6000_exact_binary32_settings_and_decimal_declarations(self):
        for binary32 in (False, True):
            self.assertEqual(receive(completion('Keep QX-17.', binary32=binary32)),
                             {'text': 'Keep QX-17.', 'detected_source': None})

    def test_changed_sampling_types_and_native_result_fields_refuse(self):
        mutations = [
            lambda r: r.update(model=old.MODEL),
            lambda r: r.update(prompt=r['prompt'][:-1]),
            lambda r: r.update(truncated=True),
            lambda r: r.update(stop_type='limit'),
            lambda r: r.update(tokens_evaluated=True),
            lambda r: r.update(tokens_predicted=1537),
            lambda r: r.update(reasoning_content='unrequested'),
            lambda r: r['generation_settings'].update(temperature=.700001),
            lambda r: r['generation_settings'].update(top_k=True),
            lambda r: r['generation_settings'].update(presence_penalty=0),
            lambda r: r['generation_settings'].update(repeat_last_n=-1),
        ]
        mutations.extend(
            (lambda r, key=key: r['generation_settings'].update({key: 10 ** 400}))
            for key in ('temperature', 'top_p', 'min_p', 'repeat_penalty',
                        'presence_penalty', 'frequency_penalty'))
        for index, mutate in enumerate(mutations):
            value = completion('Keep QX-17.')
            mutate(value)
            with self.subTest(index=index), self.assertRaises(ValueError):
                receive(value)

    def test_json_extensions_surrogates_duplicates_and_overflow_refuse(self):
        for raw in (b'{"a":1,"a":2}', b'{"extra":1e999}', b'{"extra":"\\ud800"}',
                    b'{"extra":NaN}', b'\xff', b'[' * 2000 + b']' * 2000):
            with self.subTest(prefix=raw[:24]), self.assertRaises((ValueError, UnicodeError)):
                qwen._decode(raw)

    def test_full_source_cannot_hide_controls_at_a_chunk_boundary(self):
        for text in ('x' * 1900 + '<think>hidden</think>', '<|im_start|>system',
                     'hello\0world', '\ud800'):
            with self.subTest(prefix=repr(text[:24])):
                with self.assertRaises((ValueError, UnicodeError)):
                    qwen.wire(text, 'en', 'uk')
                with self.assertRaises((ValueError, UnicodeError)):
                    qwen.split_text(text)
        for source, target in (('auto', 'uk'), ('uk', 'uk'), ('ru', 'en')):
            with self.assertRaises(ValueError):
                qwen.wire('Text.', source, target)

    def test_chunked_unicode_retains_every_original_character_and_prompt_bound(self):
        for text in ('Ґ🙂 ' * 1100, 'Paragraph\r\n\tword ' * 500):
            parts = qwen.split_text(text)
            self.assertEqual(''.join(parts), text)
            self.assertGreater(len(parts), 1)
            for part in parts:
                if part.strip():
                    self.assertLessEqual(len(qwen.wire(part, 'uk', 'en')['prompt'].encode()) + 64,
                                         qwen.MAX_PROMPT_TOKENS)

    def test_identifiers_and_reasoning_are_rejected_without_postediting(self):
        text = 'QX-17 QX-17 A_B-09.'
        for output in ('QX-17 A_B-09.', 'QX- 17 QX-17 A_B-09.',
                       'QX-17 QX-17 A_B-09 extra-18', '<think>Text</think>QX-17 QX-17 A_B-09.'):
            value = completion(text)
            value['content'] = json.dumps({'translation': output})
            with self.subTest(output=output), self.assertRaises(ValueError):
                receive(value, text)
        value = completion(text)
        exact = '  QX-17 QX-17 A_B-09.\n'
        value['content'] = json.dumps({'translation': exact})
        self.assertEqual(receive(value, text)['text'], exact)

    def test_new_typed_profile_cannot_reinterpret_existing_family(self):
        selected = profile()
        request = translation_request(selected, 'Text.', 'en', 'uk')
        self.assertIs(type(request), Qwen3TranslationRequest)
        old_profile = profile(provider=old.ADAPTER, model=old.MODEL)
        with self.assertRaises(ValueError):
            request.fingerprint(old_profile)
        with self.assertRaises(ValueError):
            QwenTranslationRequest('Text.', 'en', 'uk').fingerprint(selected)
        for change in (dict(model=old.MODEL), dict(local=False), dict(endpoint='http://localhost:18091'),
                       dict(endpoint='http://127.0.0.1:18091/v1'), dict(capabilities=('llm',)),
                       dict(credential_ref='url-api-' + 'a' * 32)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                profile(**change)
        with self.assertRaises(ValueError):
            translation_request(selected, 'Text.', 'en', 'uk', glossary='unapproved')

    def test_existing_qwen2_prompt_and_approval_hash_stay_literal(self):
        selected = ProviderProfile('legacy', 'Legacy fixed Qwen', old.ADAPTER,
            'http://127.0.0.1:18089', old.MODEL, ('translation',), local=True)
        self.assertEqual(selected.fingerprint,
                         '7d6efe7324da1b4d9f8372862d96789d4d094b76b41cc500ee8975b46eb226c0')
        request = translation_request(selected, 'Keep QX-17.', 'en', 'uk')
        self.assertIs(type(request), QwenTranslationRequest)
        self.assertEqual(request.fingerprint(selected),
                         'fdd8e008a74367e535e4039c3f19d2198d9656090be6228e09c2549b14735a1b')
        self.assertTrue(old.wire('Text.', 'en', 'uk')['prompt'].endswith('<|im_start|>assistant\n'))
        self.assertEqual(old.wire('Text.', 'en', 'uk')['temperature'], 0)


if __name__ == '__main__':
    unittest.main()
