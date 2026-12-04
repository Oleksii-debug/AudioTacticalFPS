"""Real protocol boundaries for the exact Hy-MT3 native translation recipe."""
import copy
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import struct
import tempfile
import unittest

ROOT = Path(os.environ.get('HYMT_PREPARATION_ROOT',
    str(Path(__file__).resolve().parents[2] / 'scripts' / 'qualification' / 'hymt3'))).resolve(strict=True)
SPEC = importlib.util.spec_from_file_location('_hymt_protocol_contracts', ROOT / 'hymt3_core.py')
core = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(core)
ANSWER_ID = 127959


def pieces(text):
    # Finite native-tokenizer double deliberately splits multibyte UTF-8 into
    # separate byte pieces, exercising the actual byte concatenation boundary.
    return {'tokens': [{'id': byte, 'piece': [byte]} for byte in text.encode('utf-8')]}


def settings():
    value = copy.deepcopy(core.RECIPE)
    for key, item in value.items():
        if type(item) is float:
            value[key] = struct.unpack('<f', struct.pack('<f', item))[0]
    value.update(max_tokens=4096, lora=[], generation_prompt='')
    return value


def result(text='Hello.\r\nKeep\tspacing.', source='en', target='uk', output='Привіт.\r\nЗбережи\tпробіли.'):
    prompt = core.user_prompt(text, source, target)
    tokens = core.framed_tokens(pieces(prompt), prompt, ANSWER_ID)
    return {'index': 0, 'content': output, 'tokens': [81, 82, core.EOS], 'id_slot': 0,
        'stop': True, 'model': core.REVISION, 'tokens_predicted': 3,
        'tokens_evaluated': len(tokens), 'generation_settings': settings(),
        'prompt': core.rendered_prompt(text, source, target), 'truncated': False,
        'stop_type': 'eos', 'stopping_word': '', 'tokens_cached': len(tokens),
        'timings': {}}, tokens


def catalogue(model_path):
    props = {'build_info': 'b12774-171527522', 'chat_template': core.CHAT_TEMPLATE,
        'bos_token': core.START, 'eos_token': core.END, 'model_alias': core.REVISION,
        'total_slots': 1, 'default_generation_settings': {'n_ctx': 8192, 'params': {}},
        'model_path': str(model_path), 'modalities': {'vision': False, 'video': False, 'audio': False},
        'endpoint_props': False, 'endpoint_slots': False, 'endpoint_metrics': False,
        'ui': False, 'cors_proxy_enabled': False, 'is_sleeping': False}
    models = {'object': 'list', 'data': [{'id': core.REVISION, 'object': 'model',
        'owned_by': 'llamacpp', 'architecture': {'input_modalities': ['text'], 'output_modalities': ['text']},
        'meta': {'n_ctx': 8192, 'n_vocab': 128167, 'n_embd': 4096}}]}
    return props, models


class HyMTProtocolContracts(unittest.TestCase):
    def test_exact_official_prompt_preserves_raw_source_and_has_no_system_or_json_wrapper(self):
        text = '  Quote "this".\r\nУкраїнська\t\\path\n<|extra_0|> is literal.'
        expected = ('Translate the following text into Ukrainian. Note that you should only output '
                    'the translated result without any additional explanation:\n\n' + text)
        self.assertEqual(core.user_prompt(text, 'en', 'uk'), expected)
        self.assertEqual(core.rendered_prompt(text, 'en', 'uk'), core.START + expected + core.ANSWER)
        self.assertEqual(hashlib.sha256(core.CHAT_TEMPLATE.encode()).hexdigest(), core.CHAT_TEMPLATE_SHA256)
        self.assertEqual(len(core.CHAT_TEMPLATE.encode()), 662)
        self.assertEqual(core.CATALOG, [
            {'code': 'en', 'name': 'English', 'targets': ['uk']},
            {'code': 'uk', 'name': 'Ukrainian', 'targets': ['en']}])

    def test_source_type_direction_unicode_and_bound_refusals_precede_any_native_request(self):
        valid = {'q': 'hello', 'source': 'en', 'target': 'uk'}
        bad = [None, [], {**valid, 'extra': 1}, {**valid, 'q': ''},
               {**valid, 'q': ' \r\n\t'}, {**valid, 'q': 'x' * 5001},
               {**valid, 'q': True}, {**valid, 'q': '\ud800'}, {**valid, 'q': 'a\x00b'},
               {**valid, 'q': 'a\x1bb'}, {**valid, 'source': 'auto'},
               {**valid, 'target': 'en'}, {**valid, 'source': ['en']}]
        for value in bad:
            with self.subTest(value=repr(value)[:80]):
                calls = []
                with self.assertRaises(core.ProtocolError):
                    core.translate(lambda *args: calls.append(args), value, answer_id=ANSWER_ID)
                self.assertEqual(calls, [])

    def test_json_duplicate_nonfinite_invalid_utf8_and_size_refuse(self):
        for raw in (b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":Infinity}', b'\xff',
                    b'{"x":1} trailing', b'', b'[]' * 40):
            with self.subTest(raw=raw[:30]), self.assertRaises(core.ProtocolError):
                core.decode(raw, 64)
        self.assertEqual(core.decode(core.encoded({'x': 'Україна\r\n'})), {'x': 'Україна\r\n'})

    def test_byte_pieces_reconstruct_multibyte_text_exactly(self):
        text = 'Україна € 👋\r\n\t'
        value = pieces(text)
        self.assertEqual(core.token_pieces(value, text), list(text.encode('utf-8')))
        self.assertEqual(core.token_pieces({'tokens': [{'id': 1, 'piece': text}]}, text), [1])

    def test_missing_reordered_changed_or_nonbyte_token_piece_refuses(self):
        original = pieces('аб')
        changed = []
        a = copy.deepcopy(original); a['tokens'].pop(); changed.append(a)
        a = copy.deepcopy(original); a['tokens'].reverse(); changed.append(a)
        a = copy.deepcopy(original); a['tokens'][0]['piece'] = [0]; changed.append(a)
        a = copy.deepcopy(original); a['tokens'][0]['piece'] = [True]; changed.append(a)
        a = copy.deepcopy(original); a['tokens'][0]['id'] = True; changed.append(a)
        a = copy.deepcopy(original); a['tokens'][0]['id'] = core.VOCAB; changed.append(a)
        a = copy.deepcopy(original); a['tokens'][0]['piece'] = '\ud800'; changed.append(a)
        for value in changed:
            with self.subTest(value=value), self.assertRaises(core.ProtocolError):
                core.token_pieces(value, 'аб')

    def test_control_identity_is_three_exact_unique_tokens(self):
        good = {'tokens': [
            {'id': core.BOS, 'piece': core.START}, {'id': ANSWER_ID, 'piece': core.ANSWER},
            {'id': core.EOS, 'piece': core.END}]}
        self.assertEqual(core.control_tokens(good), ANSWER_ID)
        for index, field, value in ((0, 'id', 4), (1, 'id', core.BOS), (2, 'id', 5),
                                    (1, 'piece', 'changed')):
            bad = copy.deepcopy(good); bad['tokens'][index][field] = value
            with self.subTest(index=index, field=field), self.assertRaises(core.ProtocolError):
                core.control_tokens(bad)

    def test_context_boundary_reserves_complete_output_and_refuses_without_truncation(self):
        text = 'a' * 4093
        self.assertEqual(len(core.framed_tokens(pieces(text), text, ANSWER_ID)), 4095)
        text += 'a'
        with self.assertRaises(core.ProtocolError):
            core.framed_tokens(pieces(text), text, ANSWER_ID)

    def test_source_control_ids_refuse_even_when_text_pieces_look_correct(self):
        content = 'ordinary'
        for token in (core.BOS, core.EOS, ANSWER_ID):
            bad = pieces(content); bad['tokens'][0]['id'] = token
            with self.subTest(token=token), self.assertRaises(core.ProtocolError):
                core.framed_tokens(bad, content, ANSWER_ID)

    def test_over_context_preflight_never_calls_completion(self):
        value = {'q': 'x' * 5000, 'source': 'en', 'target': 'uk'}
        calls = []
        def call(method, route, body):
            calls.append((method, route))
            self.assertEqual(route, '/tokenize')
            return pieces(body['content'])
        with self.assertRaises(core.ProtocolError):
            core.translate(call, value, answer_id=ANSWER_ID)
        self.assertEqual(calls, [('POST', '/tokenize')])

    def test_native_request_has_one_fixed_seed_full_penalty_and_explicit_sampler_order(self):
        tokens = [core.BOS, 31, 32, ANSWER_ID]
        body = core.completion_request(tokens)
        self.assertEqual(body['prompt'], tokens)
        self.assertIsNot(body['prompt'], tokens)
        self.assertEqual(body['samplers'], ['penalties', 'temperature', 'top_k', 'top_p'])
        self.assertEqual((body['temperature'], body['top_p'], body['top_k'],
                          body['repeat_penalty'], body['repeat_last_n']), (.7, .6, 20, 1.05, 8192))
        self.assertEqual((body['seed'], body['n_predict'], body['n_cmpl'], body['id_slot']), (42, 4096, 1, 0))
        self.assertFalse(body['cache_prompt']); self.assertFalse(body['ignore_eos'])
        self.assertTrue(body['return_tokens']); self.assertEqual(body['grammar'], '')
        self.assertNotIn('json_schema', body); self.assertEqual(body['stop'], [])
        self.assertEqual(body['model'], core.REVISION)

    def test_native_binary32_receipt_accepts_exact_values_and_rejects_decimal_or_neighbor(self):
        good = settings()
        core.sampling_receipt(good)
        for key in ('temperature', 'top_p', 'repeat_penalty'):
            for changed in (core.RECIPE[key], math.nextafter(good[key], math.inf), True):
                bad = copy.deepcopy(good); bad[key] = changed
                with self.subTest(key=key, changed=changed), self.assertRaises(core.ProtocolError):
                    core.sampling_receipt(bad)

    def test_each_hidden_sampler_override_and_missing_required_field_refuses(self):
        good = settings()
        for key, changed in (('repeat_last_n', 64), ('top_k', 1), ('seed', 43),
                ('min_p', .05), ('samplers', ['top_k', 'top_p', 'temperature']),
                ('grammar', 'root ::= "x"'), ('logit_bias', [{'token': 7, 'bias': -1}]),
                ('ignore_eos', True), ('n_predict', 4095), ('lora', [{'id': 0, 'scale': 1}]),
                ('generation_prompt', 'Answer:'), ('n_probs', True)):
            bad = copy.deepcopy(good); bad[key] = changed
            with self.subTest(key=key), self.assertRaises(core.ProtocolError):
                core.sampling_receipt(bad)
        bad = copy.deepcopy(good); del bad['temperature']
        with self.assertRaises(core.ProtocolError):
            core.sampling_receipt(bad)

    def test_valid_complete_response_preserves_output_whitespace(self):
        text, output = 'Hello.\r\nKeep\tspacing.', '  Привіт.\r\nЗбережи\tпробіли.  '
        value, tokens = result(text=text, output=output)
        self.assertEqual(core.completion_result(value, text=text, source='en', target='uk',
                                                prompt_tokens=tokens), (output, [81, 82]))

    def test_model_prompt_slot_count_limit_and_truncation_cannot_be_accepted(self):
        value, tokens = result()
        for key, bad_value in (('stop', False), ('truncated', True), ('stop_type', 'limit'),
                ('stopping_word', 'STOP'), ('model', 'different-model'),
                ('prompt', value['prompt'] + ' '), ('tokens_evaluated', len(tokens) - 1),
                ('tokens_evaluated', True), ('id_slot', 1), ('index', True),
                ('content', ''), ('content', 'x\x00y')):
            changed = copy.deepcopy(value); changed[key] = bad_value
            with self.subTest(key=key), self.assertRaises(core.ProtocolError):
                core.completion_result(changed, text='Hello.\r\nKeep\tspacing.', source='en',
                                       target='uk', prompt_tokens=tokens)

    def test_missing_duplicate_nonfinal_or_false_eos_refuses(self):
        value, tokens = result()
        for generated in ([81, 82], [81, core.EOS, core.EOS], [81, True, core.EOS],
                          [core.EOS], [81, core.EOS, 82], [81] * 4096 + [core.EOS]):
            changed = copy.deepcopy(value); changed['tokens'] = generated
            changed['tokens_predicted'] = len(generated)
            with self.subTest(count=len(generated)), self.assertRaises(core.ProtocolError):
                core.completion_result(changed, text='Hello.\r\nKeep\tspacing.', source='en',
                                       target='uk', prompt_tokens=tokens)

    def test_full_translation_uses_exact_three_native_calls_and_literal_source_tokens(self):
        text = 'Literal <|extra_0|> and <|eos|> remain data.\r\n"Україна".'
        output = 'Збережений результат.\r\n'
        value, _ = result(text=text, output=output)
        calls = []
        def call(method, route, body):
            calls.append((method, route, copy.deepcopy(body)))
            if route == '/tokenize':
                self.assertEqual(body['content'], core.user_prompt(text, 'en', 'uk'))
                self.assertIs(body['parse_special'], False)
                self.assertIs(body['add_special'], False)
                return pieces(body['content'])
            if route == '/completion':
                self.assertEqual(body['prompt'].count(core.BOS), 1)
                self.assertEqual(body['prompt'].count(ANSWER_ID), 1)
                self.assertNotIn(core.EOS, body['prompt'])
                return copy.deepcopy(value)
            self.assertEqual(route, '/detokenize')
            self.assertEqual(body, {'tokens': [81, 82]})
            return {'content': output}
        actual = core.translate(call, {'q': text, 'source': 'en', 'target': 'uk'}, answer_id=ANSWER_ID)
        self.assertEqual(actual, output)
        self.assertEqual([row[1] for row in calls], ['/tokenize', '/completion', '/detokenize'])

    def test_failed_completion_is_not_retried_repaired_or_replaced(self):
        calls = []
        value, _ = result()
        value['stop_type'] = 'limit'
        def call(method, route, body):
            calls.append(route)
            return pieces(body['content']) if route == '/tokenize' else value
        with self.assertRaises(core.ProtocolError):
            core.translate(call, {'q': 'Hello.\r\nKeep\tspacing.', 'source': 'en', 'target': 'uk'},
                           answer_id=ANSWER_ID)
        self.assertEqual(calls, ['/tokenize', '/completion'])

    def test_output_token_text_mismatch_never_returns_the_unverified_answer(self):
        value, _ = result()
        calls = []
        def call(method, route, body):
            calls.append(route)
            if route == '/tokenize': return pieces(body['content'])
            if route == '/completion': return value
            return {'content': value['content'] + ' changed'}
        with self.assertRaises(core.ProtocolError):
            core.translate(call, {'q': 'Hello.\r\nKeep\tspacing.', 'source': 'en', 'target': 'uk'},
                           answer_id=ANSWER_ID)
        self.assertEqual(calls.count('/completion'), 1)

    def test_cancellation_at_each_boundary_prevents_the_next_native_stage_or_publication(self):
        value, _ = result()
        for cancelled_at, expected in ((0, []), (1, ['/tokenize']),
                (2, ['/tokenize', '/completion']), (3, ['/tokenize', '/completion', '/detokenize'])):
            calls = []
            def call(method, route, body):
                calls.append(route)
                if route == '/tokenize': return pieces(body['content'])
                if route == '/completion': return copy.deepcopy(value)
                return {'content': value['content']}
            with self.subTest(boundary=cancelled_at), self.assertRaises(InterruptedError):
                core.translate(call, {'q': 'Hello.\r\nKeep\tspacing.', 'source': 'en', 'target': 'uk'},
                    answer_id=ANSWER_ID, cancelled=lambda: len(calls) >= cancelled_at)
            self.assertEqual(calls, expected)

    def test_exact_native_catalogue_and_held_real_path_admit_without_weight_claim(self):
        with tempfile.TemporaryDirectory() as temporary:
            model = Path(temporary).resolve(strict=True) / 'official.gguf'
            model.write_bytes(b'finite source fixture')
            props, models = catalogue(model)
            proof = core.native_admission(props, models, model)
            self.assertEqual(proof['context_tokens'], 8192)
            self.assertEqual(proof['template_sha256'], core.CHAT_TEMPLATE_SHA256)
            self.assertIs(proof['native_api_weight_attestation'], False)

    def test_template_context_multimodal_and_mutable_endpoint_drift_refuse(self):
        with tempfile.TemporaryDirectory() as temporary:
            model = Path(temporary).resolve(strict=True) / 'official.gguf'; model.write_bytes(b'x')
            props, models = catalogue(model)
            changes = [('chat_template', core.CHAT_TEMPLATE + '\n'), ('bos_token', 'other'),
                       ('total_slots', True), ('model_alias', 'other'), ('ui', True),
                       ('endpoint_props', True), ('endpoint_slots', True), ('endpoint_metrics', True),
                       ('cors_proxy_enabled', True), ('is_sleeping', True),
                       ('modalities', {'vision': True, 'video': False, 'audio': False}),
                       ('default_generation_settings', {'n_ctx': 4096})]
            for key, value in changes:
                bad = copy.deepcopy(props); bad[key] = value
                with self.subTest(key=key), self.assertRaises(core.ProtocolError):
                    core.native_admission(bad, models, model)

    def test_actual_model_path_architecture_catalogue_and_build_are_not_alias_only(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(strict=True)
            model, other = root / 'official.gguf', root / 'other.gguf'
            model.write_bytes(b'x'); other.write_bytes(b'x')
            props, models = catalogue(model)
            for change in ('path', 'build', 'short', 'tag', 'multiple', 'dimensions', 'vision'):
                p, m = copy.deepcopy(props), copy.deepcopy(models)
                if change == 'path': p['model_path'] = str(other)
                elif change == 'build': p['build_info'] = 'b12774-deadbeef'
                elif change == 'short': p['build_info'] = 'b12774-171527'
                elif change == 'tag': p['build_info'] = 'b6000-171527522'
                elif change == 'multiple': m['data'].append(copy.deepcopy(m['data'][0]))
                elif change == 'dimensions': m['data'][0]['meta']['n_vocab'] = 128256
                elif change == 'vision': m['data'][0]['architecture']['input_modalities'].append('image')
                with self.subTest(change=change), self.assertRaises(core.ProtocolError):
                    core.native_admission(p, m, model)

    def test_native_admission_uses_only_metadata_tokenizer_and_exact_template_no_inference(self):
        with tempfile.TemporaryDirectory() as temporary:
            model = Path(temporary).resolve(strict=True) / 'official.gguf'; model.write_bytes(b'x')
            props, models = catalogue(model); calls = []
            def call(method, route, body):
                calls.append((method, route))
                if route == '/props': return props
                if route == '/v1/models': return models
                if route == '/tokenize':
                    self.assertIs(body['parse_special'], True)
                    return {'tokens': [
                        {'id': core.BOS, 'piece': core.START}, {'id': ANSWER_ID, 'piece': core.ANSWER},
                        {'id': core.EOS, 'piece': core.END}]}
                self.assertEqual(body, {'messages': [{'role': 'user', 'content': 'Hy-MT3 template admission.'}]})
                return {'prompt': core.START + 'Hy-MT3 template admission.' + core.ANSWER}
            answer_id, proof = core.admit(call, model)
            self.assertEqual(answer_id, ANSWER_ID)
            self.assertEqual(calls, [('GET', '/props'), ('GET', '/v1/models'),
                                    ('POST', '/tokenize'), ('POST', '/apply-template')])
            self.assertIs(proof['native_api_weight_attestation'], False)

    def test_native_template_rendering_change_refuses_before_any_inference(self):
        with tempfile.TemporaryDirectory() as temporary:
            model = Path(temporary).resolve(strict=True) / 'official.gguf'; model.write_bytes(b'x')
            props, models = catalogue(model)
            def call(method, route, body):
                if route == '/props': return props
                if route == '/v1/models': return models
                if route == '/tokenize':
                    return {'tokens': [{'id': core.BOS, 'piece': core.START},
                        {'id': ANSWER_ID, 'piece': core.ANSWER}, {'id': core.EOS, 'piece': core.END}]}
                return {'prompt': '<|im_start|>user\nHy-MT3 template admission.'}
            with self.assertRaises(core.ProtocolError):
                core.admit(call, model)

    def test_wrong_output_count_and_recipe_type_are_rejected_without_tolerance(self):
        value, tokens = result()
        for field, wrong in (('tokens_predicted', True), ('tokens_predicted', 2),
                              ('generation_settings', None)):
            bad = copy.deepcopy(value); bad[field] = wrong
            with self.subTest(field=field), self.assertRaises(core.ProtocolError):
                core.completion_result(bad, text='Hello.\r\nKeep\tspacing.', source='en',
                                       target='uk', prompt_tokens=tokens)


if __name__ == '__main__':
    unittest.main()
