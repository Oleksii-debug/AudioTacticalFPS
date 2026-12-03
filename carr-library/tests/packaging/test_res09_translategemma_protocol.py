"""Portable protocol contracts; synthetic receipts are never model-quality evidence."""
from copy import deepcopy
import json
from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import res09_translategemma_protocol as subject

META = {'vocabulary_size': 100, 'control_ids': {
    '<bos>': 2, '<eos>': 1, '<start_of_turn>': 3, '<end_of_turn>': 4},
    'add_bos_token': True, 'add_eos_token': False}
IDS = [2, 3, 10, 4, 3, 11]


def receipt(text='A public source.', output='Публічний текст.'):
    body = subject.request(text, 'en', 'uk')
    settings = dict(subject.SAMPLING, max_tokens=subject.MAX_OUTPUT_TOKENS,
                    ignore_eos=False, stream=False, stop=[])
    value = {'index': 0, 'content': output, 'model': subject.FAMILY,
             'prompt': '<bos>' + body['prompt'], 'stop': True, 'stop_type': 'eos',
             'stopping_word': '', 'truncated': False, 'tokens_evaluated': len(IDS),
             'tokens_predicted': 10, 'generation_settings': settings,
             'timings': {'prompt_n': len(IDS), 'predicted_n': 10, 'predicted_ms': 2.5}}
    return body, value


def declaration():
    return {'models': [{'name': subject.FAMILY, 'model': subject.FAMILY,
                        'type': 'model', 'capabilities': ['completion'],
                        'details': {'format': 'gguf'}}],
            'object': 'list', 'data': [{'id': subject.FAMILY, 'object': 'model',
                'owned_by': 'llamacpp', 'meta': {'vocab_type': 1, 'n_ctx_train': 131072}}]}


class TranslateGemmaProtocolContracts(unittest.TestCase):
    def test_exact_one_user_publisher_instruction_and_turns(self):
        actual = subject.prompt('  Keep this source.\n', 'en', 'uk')
        expected = (
            '<start_of_turn>user\n'
            'You are a professional English (en) to Ukrainian (uk) translator. '
            'Your goal is to accurately convey the meaning and nuances of the original '
            'English text while adhering to Ukrainian grammar, vocabulary, and cultural sensitivities.\n'
            'Produce only the Ukrainian translation, without any additional explanations or '
            'commentary. Please translate the following English text into Ukrainian:\n\n\n'
            'Keep this source.<end_of_turn>\n<start_of_turn>model\n')
        self.assertEqual(actual, expected)
        self.assertNotIn('<bos>', actual)
        self.assertEqual(actual.count('<start_of_turn>'), 2)
        self.assertEqual(actual.count('<end_of_turn>'), 1)
        reverse = subject.prompt('Збережіть текст.', 'uk', 'en')
        self.assertIn('Ukrainian (uk) to English (en)', reverse)
        self.assertTrue(reverse.endswith('Збережіть текст.<end_of_turn>\n<start_of_turn>model\n'))

    def test_source_language_and_control_refusals_preserve_plain_unicode(self):
        for text in ('', ' \n ', '\x00', 'text\x01', '<bos>x', '<end_of_turn>', '<|im_start|>',
                     '<start_of_image>', 'x' * (16 * 1024 + 1), True, 7):
            with self.subTest(text=repr(text)[:48]), self.assertRaises(ValueError):
                subject.prompt(text, 'en', 'uk')
        for languages in (('auto', 'uk'), ('ru', 'uk'), ('en', 'en'), ('uk', 'de')):
            with self.subTest(languages=languages), self.assertRaises(ValueError):
                subject.prompt('text', *languages)
        self.assertIn('−12 °C\n\nОлена', subject.prompt('−12 °C\n\nОлена', 'uk', 'en'))

    def test_request_has_frozen_neutral_greedy_parameters_and_no_answer_hint(self):
        body = subject.request('Only source.', 'en', 'uk')
        self.assertEqual(body['temperature'], 0)
        self.assertEqual(body['presence_penalty'], 0)
        self.assertEqual(body['repeat_penalty'], 1)
        self.assertEqual(body['repeat_last_n'], 0)
        self.assertIs(body['cache_prompt'], False)
        self.assertIs(body['ignore_eos'], False)
        self.assertEqual(body['stop'], [])
        self.assertNotIn('json_schema', body)
        self.assertNotIn('grammar', body)
        self.assertNotIn('messages', body)
        self.assertNotIn('reference', body)
        self.assertNotIn('<think>', body['prompt'])
        self.assertEqual(body['response_fields'], list(subject.RESPONSE_FIELDS))

    def test_actual_tokenizer_receipts_prove_exactly_one_bos(self):
        actual = subject.admit_tokens(subject.encode({'tokens': IDS}),
            subject.encode({'tokens': IDS[1:]}), META)
        self.assertEqual(actual, IDS)
        self.assertEqual(actual[0], META['control_ids']['<bos>'])
        self.assertEqual(actual.count(2), 1)

    def test_duplicate_bos_wrong_turns_and_invalid_token_types_refuse(self):
        for ids in ([2] + IDS, IDS[1:], [2, 3, 10, 1, 4, 3, 11],
                    [2, 3, 10, 4, 11], [2, 3, 4, 10, 3, True],
                    [2, 3, 10, 4, 3, 100], IDS * 300):
            with self.subTest(ids=str(ids[:12])), self.assertRaises(ValueError):
                subject.admit_tokens(subject.encode({'tokens': ids}),
                    subject.encode({'tokens': IDS[1:]}), META)
        for key in ('add_bos_token', 'add_eos_token'):
            changed = deepcopy(META)
            changed[key] = not changed[key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                subject.admit_tokens(subject.encode({'tokens': IDS}),
                    subject.encode({'tokens': IDS[1:]}), changed)

    def test_native_model_declaration_requires_distinct_alias_and_spm(self):
        value = declaration()
        self.assertEqual(subject.model_declaration(subject.encode(value)), value)
        changes = [
            lambda x: x['data'][0]['meta'].update(vocab_type=2),
            lambda x: x['data'][0]['meta'].update(vocab_type=True),
            lambda x: x['data'][0]['meta'].update(n_ctx_train=1024),
            lambda x: x['models'][0].update(name='qwen3-8b-q6_k-nonthinking'),
            lambda x: x['data'].append(deepcopy(x['data'][0])),
            lambda x: x.update(extra='not the exact endpoint'),
        ]
        for change in changes:
            changed = deepcopy(value)
            change(changed)
            with self.subTest(change=repr(change)), self.assertRaises(ValueError):
                subject.model_declaration(subject.encode(changed))

    def test_complete_receipt_preserves_exact_native_output(self):
        body, value = receipt(output='  Публічний текст.\n')
        self.assertEqual(subject.response(subject.encode(value), body, IDS, 'A public source.'),
                         '  Публічний текст.\n')
        self.assertEqual(value['prompt'], '<bos>' + body['prompt'])

    def test_echo_truncation_termination_and_counts_remain_strict(self):
        body, value = receipt()
        changes = {'prompt': body['prompt'], 'truncated': True, 'stop': False,
                   'stop_type': 'limit', 'stopping_word': '<end_of_turn>',
                   'tokens_evaluated': len(IDS) - 1, 'tokens_predicted': 0, 'index': True}
        for field, replacement in changes.items():
            changed = deepcopy(value)
            changed[field] = replacement
            with self.subTest(field=field), self.assertRaises(ValueError):
                subject.response(subject.encode(changed), body, IDS, 'A public source.')
        changed = deepcopy(value)
        changed['tokens_predicted'] = subject.MAX_OUTPUT_TOKENS + 1
        with self.assertRaises(ValueError):
            subject.response(subject.encode(changed), body, IDS, 'A public source.')

    def test_settings_bool_changed_and_huge_integer_refuse_without_overflow(self):
        body, value = receipt()
        float_keys = ('temperature', 'top_p', 'min_p', 'repeat_penalty',
                      'presence_penalty', 'frequency_penalty')
        for key in float_keys:
            for replacement in (True, 10**400, subject.SAMPLING[key] + .01):
                changed = deepcopy(value)
                changed['generation_settings'][key] = replacement
                with self.subTest(key=key, replacement=type(replacement).__name__), self.assertRaises(ValueError):
                    subject.response(subject.encode(changed), body, IDS, 'A public source.')
        for key in ('seed', 'top_k', 'repeat_last_n', 'max_tokens'):
            changed = deepcopy(value)
            changed['generation_settings'][key] = True
            with self.subTest(key=key), self.assertRaises(ValueError):
                subject.response(subject.encode(changed), body, IDS, 'A public source.')

    def test_output_control_and_exact_identifier_changes_refuse(self):
        body, value = receipt('Keep LM_204 and QX-17.', 'Збережіть LM_204 і QX-17.')
        self.assertEqual(subject.response(subject.encode(value), body, IDS, 'Keep LM_204 and QX-17.'),
                         'Збережіть LM_204 і QX-17.')
        for output in (' ', 'changed LM_205 QX-17', 'LM_204 QX-17 QX-17',
                       'LM_204 QX-17<end_of_turn>', 'LM_204 QX-17\x00'):
            changed = deepcopy(value)
            changed['content'] = output
            with self.subTest(output=repr(output)), self.assertRaises(ValueError):
                subject.response(subject.encode(changed), body, IDS, 'Keep LM_204 and QX-17.')

    def test_json_duplicate_nonfinite_oversized_and_bad_utf8_refuse(self):
        for raw in (b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":1e999}',
                    b'"\xff"', b'"\\ud800"', b'x' * (subject.MAX_RESPONSE + 1)):
            with self.subTest(prefix=raw[:24]), self.assertRaises(ValueError):
                subject.decode(raw)

    def test_frozen_corpus_never_enters_request_as_reference_or_checklist(self):
        import res09_translategemma_runtime_probe as probe
        rows = probe.inventory(ROOT / 'scripts')
        self.assertEqual(len(rows), 96)
        self.assertEqual({scope: sum(r['scope'] == scope for r in rows)
                          for scope in ('frozen64', 'previous16', 'fresh16')},
                         {'frozen64': 64, 'previous16': 16, 'fresh16': 16})
        for row in rows:
            body = subject.request(row['source'], row['source_language'], row['target_language'])
            self.assertIn(row['source'].strip(), body['prompt'])
            self.assertNotIn(row['reference'], body['prompt'])
            self.assertNotIn(row['checklist'], body['prompt'])
            self.assertNotIn(row['id'], body['prompt'])


if __name__ == '__main__':
    unittest.main()
