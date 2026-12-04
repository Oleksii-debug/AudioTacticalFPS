"""Source-only Marian pair contract tests; no weights, framework or model execution."""
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest


ROOT = Path(os.environ['MARIAN_PREPARATION_ROOT']).resolve(strict=True)


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


core = load('_test_marian_pair_core', 'marian_pair_core.py')
converter = load('_test_marian_pair_converter', 'convert_marian_pair_safely.py')
worker = load('_test_marian_pair_worker', 'marian_pair_worker.py')


class Tokenizer:
    eos_token_id = 0
    pad_token_id = 61586
    pad_token = '<pad>'

    def __init__(self):
        self.encodes = []
        self.decodes = []

    def encode(self, text, **kwargs):
        self.encodes.append((text, kwargs))
        result = [ord(c) + 1 for c in text]
        if '<EOS>' in text:
            result.append(0)
        return result + [0]

    def convert_ids_to_tokens(self, ids):
        return ['</s>' if value == 0 else chr(value - 1) for value in ids]

    def convert_tokens_to_ids(self, tokens):
        return [ord(token) + 1 for token in tokens]

    def decode(self, ids, **kwargs):
        self.decodes.append(kwargs)
        return ''.join(chr(value - 1) for value in ids)


class Translator:
    def __init__(self, output=None):
        self.calls = []
        self.output = list('translated') + ['</s>'] if output is None else output

    def translate_batch(self, batches, **kwargs):
        self.calls.append((batches, kwargs))
        return [SimpleNamespace(hypotheses=[list(self.output)])]


class MarianContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve(strict=True)

    def pair(self, output=None):
        tokenizers = {pair: Tokenizer() for pair in core.PAIRS}
        translators = {pair: Translator(output) for pair in core.PAIRS}
        return tokenizers, translators

    def contract(self):
        models = {}
        for direction, fixed in converter.MODELS.items():
            files = {name: {'bytes': 1, 'kind': 'sha256', 'digest': '1' * 64}
                     for name in converter.INPUT_FILES}
            files['pytorch_model.bin'] = {'bytes': fixed['weight_bytes'], 'kind': 'sha256',
                                         'digest': fixed['weight_sha256']}
            models[direction] = {'repository': fixed['repository'], 'revision': fixed['revision'],
                                 'license': 'Apache-2.0', 'files': files}
        return {'schema': 'resonance-marian-official-inputs/1',
                'status': 'PINNED', 'models': models}

    def read_contract(self, value):
        path = self.root / 'metadata.json'
        raw = (json.dumps(value, ensure_ascii=False) + '\n').encode('utf-8')
        path.write_bytes(raw)
        return converter.load_contract(path, hashlib.sha256(raw).hexdigest())

    def test_generic_request_retains_exact_source(self):
        text = '  Olena: 42 kg.\r\nA  B.\t'
        raw = json.dumps({'q': text, 'source': 'en', 'target': 'uk', 'format': 'text'}).encode()
        self.assertEqual(core.request(raw), (text, 'en', 'uk'))
        self.assertEqual(core.CATALOG, [{'code': 'en', 'name': 'English', 'targets': ['uk']},
                                       {'code': 'uk', 'name': 'Ukrainian', 'targets': ['en']}])

    def test_duplicate_request_key_is_refused(self):
        with self.assertRaises(ValueError):
            core.request(b'{"q":"a","q":"b","source":"en","target":"uk","format":"text"}')

    def test_automatic_or_unsupported_direction_is_refused(self):
        for source, target in [('auto', 'uk'), ('ru', 'en'), ('en', 'en')]:
            with self.subTest(pair=(source, target)), self.assertRaises(ValueError):
                core.request(json.dumps({'q': 'a', 'source': source,
                                         'target': target, 'format': 'text'}).encode())

    def test_unbound_metadata_is_refused_without_any_model_import(self):
        value = self.contract()
        value['status'] = 'UNBOUND_SMALL_FILE_IDENTITIES'
        with self.assertRaises(RuntimeError):
            self.read_contract(value)

    def test_complete_shape_is_accepted_as_data_only(self):
        value = self.contract()
        loaded, receipt = self.read_contract(value)
        self.assertEqual(loaded, value)
        self.assertGreater(receipt['bytes'], 0)
        self.assertFalse((self.root / 'pytorch_model.bin').exists())

    def test_foreign_revision_is_refused(self):
        value = self.contract()
        value['models']['uk-en']['revision'] = value['models']['en-uk']['revision']
        with self.assertRaises(RuntimeError):
            self.read_contract(value)

    def test_lfs_pointer_identity_cannot_replace_fixed_weight_digest(self):
        value = self.contract()
        row = value['models']['en-uk']['files']['pytorch_model.bin']
        row.update(kind='git_blob', digest='0' * 40)
        with self.assertRaises(RuntimeError):
            self.read_contract(value)

    def test_missing_small_file_is_refused(self):
        value = self.contract()
        del value['models']['en-uk']['files']['source.spm']
        with self.assertRaises(RuntimeError):
            self.read_contract(value)

    def test_wrong_metadata_digest_is_refused(self):
        self.read_contract(self.contract())
        with self.assertRaises(RuntimeError):
            converter.load_contract(self.root / 'metadata.json', '0' * 64)

    def test_real_file_receipt_and_hardlink_refusal(self):
        path = self.root / 'ordinary.txt'
        path.write_bytes(b'abc')
        row = converter.file_receipt(path)
        self.assertEqual(row['bytes'], 3)
        self.assertEqual(row['sha256'], hashlib.sha256(b'abc').hexdigest())
        self.assertEqual(row['git_blob'], hashlib.sha1(b'blob 3\0abc').hexdigest())
        os.link(path, self.root / 'second.txt')
        with self.assertRaises(RuntimeError):
            converter.file_receipt(path)

    def test_each_direction_selects_its_own_model_and_beam(self):
        for pair, beams in [(('en', 'uk'), 4), (('uk', 'en'), 6)]:
            with self.subTest(pair=pair):
                tokenizers, translators = self.pair()
                output, input_count, output_count = core.infer(
                    tokenizers, translators, 'example', *pair)
                self.assertEqual(output, 'translated')
                self.assertEqual(input_count, 8)
                self.assertEqual(output_count, 10)
                self.assertEqual(len(translators[pair].calls), 1)
                self.assertEqual(len(translators[(pair[1], pair[0])].calls), 0)
                batches, recipe = translators[pair].calls[0]
                self.assertEqual(batches, [list('example') + ['</s>']])
                self.assertEqual(recipe['beam_size'], beams)
                self.assertEqual(recipe['max_input_length'], 0)
                self.assertEqual(recipe['max_decoding_length'], 512)
                self.assertTrue(recipe['return_end_token'])
                self.assertEqual(recipe['sampling_topk'], 1)
                self.assertTrue(all(kwargs == {'add_special_tokens': True, 'truncation': False}
                                    for _, kwargs in tokenizers[pair].encodes))
                self.assertEqual(tokenizers[pair].decodes, [{
                    'skip_special_tokens': False, 'clean_up_tokenization_spaces': False,
                    'use_source_tokenizer': False}])

    def test_long_source_is_completely_preflighted_without_character_loss(self):
        tokenizer = Tokenizer()
        text = ' \r\n' + ('a word ' * 200) + '\t '
        prepared = core.prepared_segments(tokenizer, text)
        self.assertEqual(''.join(piece for piece, _ in prepared), text)
        self.assertGreater(sum(tokens is not None for _, tokens in prepared), 1)
        self.assertTrue(all(len(tokens) <= 512 for _, tokens in prepared if tokens is not None))
        self.assertEqual(tokenizer.encodes[0][0], text)

    def test_later_control_token_refuses_before_any_translation(self):
        tokenizers, translators = self.pair()
        with self.assertRaises(ValueError):
            core.infer(tokenizers, translators, ('word ' * 200) + '<EOS>', 'en', 'uk')
        self.assertTrue(all(not translator.calls for translator in translators.values()))

    def test_oversized_unbroken_token_is_not_truncated(self):
        tokenizers, translators = self.pair()
        with self.assertRaises(ValueError):
            core.infer(tokenizers, translators, 'x' * 513, 'en', 'uk')
        self.assertTrue(all(not translator.calls for translator in translators.values()))

    def test_missing_early_duplicate_or_oversized_eos_is_refused(self):
        for output in [list('missing'), ['</s>', 'x', '</s>'], ['x'] * 512 + ['</s>']]:
            with self.subTest(output_length=len(output)):
                tokenizers, translators = self.pair(output)
                with self.assertRaises(RuntimeError):
                    core.infer(tokenizers, translators, 'x', 'en', 'uk')

    def test_cancel_before_translation_never_calls_model(self):
        tokenizers, translators = self.pair()
        with self.assertRaises(InterruptedError):
            core.infer(tokenizers, translators, 'x', 'en', 'uk', cancelled=lambda: True)
        self.assertTrue(all(not translator.calls for translator in translators.values()))

    def test_cancel_after_translation_does_not_return_partial_result(self):
        tokenizers, translators = self.pair()
        calls = iter((False, True))
        with self.assertRaises(InterruptedError):
            core.infer(tokenizers, translators, 'x', 'en', 'uk', cancelled=lambda: next(calls))
        self.assertEqual(len(translators[('en', 'uk')].calls), 1)

    def test_empty_decoded_output_is_refused(self):
        tokenizers, translators = self.pair(['</s>'])
        with self.assertRaises(RuntimeError):
            core.infer(tokenizers, translators, 'x', 'en', 'uk')

    def test_a_missing_direction_never_falls_back(self):
        tokenizers, translators = self.pair()
        del translators[('uk', 'en')]
        with self.assertRaises(ValueError):
            core.infer(tokenizers, translators, 'x', 'en', 'uk')
        self.assertTrue(all(not translator.calls for translator in translators.values()))

    def test_worker_admission_keeps_distinct_pair_identity(self):
        payload = self.root / 'ordinary.txt'
        payload.write_bytes(b'bound source')
        value = {'files': {'ordinary.txt': hashlib.sha256(payload.read_bytes()).hexdigest()},
                 'engine': 'opus-marian-pair-local', 'revision': worker.PAIR_REVISION,
                 'model_pair': copy.deepcopy(worker.MODEL_PAIR), 'protocol': core.PROTOCOL,
                 'license_accepted': True, 'trusted_weights': True}
        path = self.root / 'manifest.json'
        for mutation in ('engine', 'revision', 'model_pair', 'license_accepted', 'trusted_weights'):
            changed = copy.deepcopy(value)
            if mutation == 'model_pair':
                changed[mutation]['en-uk']['revision'] = '0' * 40
            elif mutation in ('license_accepted', 'trusted_weights'):
                changed[mutation] = False
            else:
                changed[mutation] = 'madlad-local'
            raw = json.dumps(changed).encode()
            path.write_bytes(raw)
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                worker.verify(self.root, hashlib.sha256(raw).hexdigest())


    def delivery_fixture(self):
        source = self.root / 'original'
        source.mkdir()
        for name in converter.INPUT_FILES:
            (source / name).write_bytes(('original-' + name).encode())
        inputs = {name: converter.file_receipt(source / name) for name in converter.INPUT_FILES}
        apache = ROOT / 'APACHE-2.0.txt'
        license_identity = converter.license_receipt(apache, converter.APACHE_SHA256)
        output = self.root / 'delivered'
        (output / 'ct2').mkdir(parents=True)
        (output / 'ct2/model.bin').write_bytes(b'converted fixture')
        (output / 'ct2/config.json').write_bytes(b'{"eos_token":"</s>"}')
        converted = {path.name: converter.file_receipt(path) for path in (output / 'ct2').iterdir()}
        return source, output, inputs, apache, license_identity, converted

    def test_complete_delivery_retains_original_small_files_and_license(self):
        source, output, inputs, apache, license_identity, converted = self.delivery_fixture()
        contract_identity = {'bytes': 7, 'sha256': 'a' * 64, 'git_blob': 'b' * 40}
        rows = converter.retain_delivery(source, output, inputs, apache, license_identity,
                                         'en-uk', contract_identity, converted)
        self.assertEqual(set(rows), {'ct2/model.bin', 'ct2/config.json',
            'notices/APACHE-2.0.txt', 'notices/MODEL-CARD.md', 'provenance.json'}
            | {'tokenizer/' + name for name in converter.TOKENIZER_FILES})
        for name in converter.TOKENIZER_FILES:
            self.assertEqual((output / 'tokenizer' / name).read_bytes(), (source / name).read_bytes())
            self.assertEqual(rows['tokenizer/' + name], inputs[name])
        self.assertEqual(rows['notices/APACHE-2.0.txt'], license_identity)
        self.assertFalse((output / 'tokenizer/pytorch_model.bin').exists())
        provenance = json.loads((output / 'provenance.json').read_text())
        self.assertEqual(provenance['metadata_contract'], contract_identity)
        self.assertEqual(provenance['original_inputs'], inputs)
        self.assertEqual(provenance['converted_files'], converted)
        self.assertEqual(provenance['repository'], converter.MODELS['en-uk']['repository'])
        self.assertEqual(provenance['quality'], 'NOT_EVALUATED')
        self.assertEqual(converter.delivery_inventory(output), rows)
        self.assertEqual({name: converter.file_receipt(source / name)
                          for name in converter.INPUT_FILES}, inputs)

    def test_changed_source_is_refused_before_copy_and_no_existing_file_is_overwritten(self):
        source = self.root / 'original.txt'
        source.write_bytes(b'original')
        expected = converter.file_receipt(source)
        source.write_bytes(b'changed')
        target = self.root / 'new.txt'
        with self.assertRaisesRegex(RuntimeError, 'Source changed'):
            converter.verified_copy(source, target, expected)
        self.assertFalse(target.exists())
        source.write_bytes(b'original')
        target.write_bytes(b'preserve existing')
        with self.assertRaises(FileExistsError):
            converter.verified_copy(source, target, expected)
        self.assertEqual(target.read_bytes(), b'preserve existing')

    def test_only_fixed_canonical_license_bytes_are_admitted(self):
        apache = ROOT / 'APACHE-2.0.txt'
        self.assertEqual(converter.license_receipt(apache, converter.APACHE_SHA256)['bytes'], 11358)
        wrong = self.root / 'APACHE-2.0.txt'
        wrong.write_bytes(apache.read_bytes() + b'\n')
        with self.assertRaises(RuntimeError):
            converter.license_receipt(wrong, converter.APACHE_SHA256)
        with self.assertRaises(RuntimeError):
            converter.license_receipt(apache, hashlib.sha256(wrong.read_bytes()).hexdigest())

    def test_delivery_refuses_extra_file_and_nested_directory(self):
        source, output, inputs, apache, license_identity, converted = self.delivery_fixture()
        converter.retain_delivery(source, output, inputs, apache, license_identity,
                                  'uk-en', {'sha256': 'a' * 64}, converted)
        extra = output / 'unexpected.txt'
        extra.write_bytes(b'not admitted')
        with self.assertRaises(RuntimeError):
            converter.delivery_inventory(output)
        extra.unlink()
        (output / 'ct2/nested').mkdir()
        with self.assertRaises(RuntimeError):
            converter.delivery_inventory(output)

    def test_delivery_refuses_hardlinked_original_and_changed_runtime_inventory(self):
        source, output, inputs, apache, license_identity, converted = self.delivery_fixture()
        rows = converter.retain_delivery(source, output, inputs, apache, license_identity,
                                         'en-uk', {'sha256': 'a' * 64}, converted)
        original = output / 'tokenizer/source.spm'
        os.link(original, self.root / 'second-source.spm')
        with self.assertRaises(RuntimeError):
            converter.delivery_inventory(output)
        (self.root / 'second-source.spm').unlink()
        original.write_bytes(b'changed tokenizer')
        self.assertNotEqual(converter.delivery_inventory(output), rows)

    def test_delivery_cannot_be_prepopulated_or_reused(self):
        source, output, inputs, apache, license_identity, converted = self.delivery_fixture()
        (output / 'tokenizer').mkdir()
        with self.assertRaisesRegex(RuntimeError, 'Only the fresh converted'):
            converter.retain_delivery(source, output, inputs, apache, license_identity,
                                      'en-uk', {'sha256': 'a' * 64}, converted)
        self.assertFalse((output / 'provenance.json').exists())



if __name__ == '__main__':
    unittest.main()
