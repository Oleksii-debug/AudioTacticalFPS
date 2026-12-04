"""Complete recipe-boundary contracts; no model download or language verdict."""
from contextlib import nullcontext, redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
PRODUCT = ROOT.parent
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]
import res09_hymt3_protocol as wire
import res09_hymt3_assets as assets
import res09_hymt3_runtime_probe as probe
import qualify_res09_hymt3_source as owner

BASELINE = 'hymt3-readme-hf-dual-eos-absent-eom-v1'
OLD_RECIPES = ('hymt2-recommended-temperature-0.7-v1', 'hymt2-greedy-temperature-0-v1')
SAMPLING = {'temperature': 0.7, 'seed': 42, 'top_k': 20, 'top_p': 0.6,
    'min_p': 0.0, 'repeat_penalty': 1.05, 'presence_penalty': 0.0,
    'frequency_penalty': 0.0, 'repeat_last_n': 2048}
SAMPLERS = ['penalties', 'dry', 'top_n_sigma', 'top_k', 'typ_p',
            'top_p', 'min_p', 'xtc', 'temperature']
META = {'vocabulary_size': 128167, 'control_ids': {
    '<|startoftext|>': 127958, '<|eos|>': 127960,
    '<|extra_0|>': 127962, '<|extra_4|>': 127966},
    'raw_special_token_ids': list(range(127957, 128166)),
    'named_runtime_tokens': {'<|endoftext|>': 127957, '<|startoftext|>': 127958,
        '<|eos|>': 127960, '<|extra_0|>': 127962, '<|extra_4|>': 127966,
        '<|extra_5|>': 127967}}
IDS = [127958, 90, 91, 127962]


def completion(recipe, text='Open A-17.', source='en', target='uk'):
    settings = dict(wire.sampling_for(recipe),
        max_tokens=768, ignore_eos=False, stream=False, stop=[],
        dynatemp_range=0.0, dynatemp_exponent=1.0, top_n_sigma=-1.0,
        xtc_probability=0.0, typical_p=1.0, dry_multiplier=0.0,
        mirostat=0, samplers=list(SAMPLERS))
    identifiers = list(wire.identifiers(text).elements())
    return dict(index=0, content='Synthetic fixture output. ' + ' '.join(identifiers),
        model=wire.FAMILY, prompt=wire.prompt(text, source, target),
        stop=True, stop_type='eos', stopping_word='', truncated=False,
        tokens_evaluated=len(IDS), tokens_predicted=7, generation_settings=settings,
        timings={'prompt_n': len(IDS), 'prompt_ms': 1.0, 'prompt_per_token_ms': 0.25,
                 'prompt_per_second': 4000.0, 'predicted_n': 7, 'predicted_ms': 1.0,
                 'predicted_per_token_ms': 1.0 / 7, 'predicted_per_second': 7000.0})


def admit(recipe, value=None):
    original = completion(recipe) if value is None else value
    return wire.response(wire.encode(original), wire.request(IDS, META, recipe=recipe),
                         META, 'Open A-17.', 'en', 'uk', recipe=recipe)


class HyMT3RecipeContracts(unittest.TestCase):
    def test_single_pinned_recipe_keeps_readme_sampling_and_original_metadata_distinct(self):
        selected, raw = assets.load_recipe(PRODUCT, BASELINE)
        self.assertEqual(assets.digest(raw), assets.RECIPE_INPUT_SHA256)
        lock, lock_raw = assets.load_lock(PRODUCT)
        self.assertEqual(assets.digest(lock_raw),
                         '286a5de22bcf37ab47efccd59a637035f36d4bdb18e1b21b8b97f3458ce5f135')
        self.assertEqual(lock['sampling'], SAMPLING)
        self.assertEqual(wire.SAMPLING, SAMPLING)
        self.assertEqual(wire.sampling_for(), SAMPLING)
        self.assertEqual(selected['sampling'], SAMPLING)
        document = assets.decode(raw)
        self.assertEqual(document['default_recipe'], BASELINE)
        self.assertEqual(set(document['recipes']), {BASELINE})
        self.assertEqual(selected['label'],
                         'Hy3 README sampling + HF dual-EOS via absent-EOM mapping')
        self.assertEqual(selected['quality_acceptance'], 'NOT_ACCEPTED')
        self.assertEqual(selected['baseline_source_lock_sha256'], assets.LOCK_SHA256)
        self.assertEqual(selected['input'], dict(path=assets.RECIPE_INPUT,
            bytes=len(raw), sha256=assets.digest(raw)))
        originals = assets.bundled_originals(PRODUCT, owner.load_setup(PRODUCT), lock,
                                            cancelled=lambda: False)
        facts = assets.admit_originals(originals, lock)
        self.assertEqual(facts['generation']['top_p'], 0.8)
        self.assertEqual(selected['sampling']['top_p'], 0.6)
        self.assertNotIn('bos_token_id', facts['generation'])
        self.assertEqual(facts['generation']['eos_token_id'], [127960, 127967])
        self.assertEqual(lock['termination']['required_raw_roles'],
                         dict(bos=127958, eos=127960, eot=127960, eom='ABSENT'))
        self.assertEqual(lock['termination']['conditional_override'],
                         'tokenizer.ggml.eom_token_id=int:127967')
        self.assertEqual(lock['termination']['root_source_decision'],
                         '1996b5896e0c4da43f1fdb476c9bffc61fc2f3f5')
        copied = wire.sampling_for(BASELINE)
        copied['top_k'] = 1
        selected['sampling']['top_p'] = 1
        self.assertEqual(wire.sampling_for(BASELINE), SAMPLING)

    def test_unknown_recipe_refuses_before_any_source_or_case_mutation(self):
        from carr_library.audio import jobs
        for selected in (None, 0, True, {}, 'greedy', BASELINE + ' ', *OLD_RECIPES):
            with self.subTest(recipe=selected), TemporaryDirectory() as temporary:
                path = Path(temporary) / 'untouched'
                with patch.object(jobs, 'verified_reader') as reader, \
                        patch.object(owner, 'admitted_source') as source:
                    with self.assertRaises(ValueError):
                        assets.load_recipe(path, selected)
                    with self.assertRaises(ValueError):
                        owner.run(SimpleNamespace(allow_public_models=True,
                            allow_loopback=True, recipe=selected))
                    with self.assertRaises(ValueError):
                        probe.run(SimpleNamespace(recipe=selected))
                    with self.assertRaises(ValueError):
                        probe.one_case({}, path, META, lambda _: self.fail('Unexpected HTTP'),
                                       recipe=selected)
                reader.assert_not_called()
                source.assert_not_called()
                self.assertFalse(path.exists())

    def test_changed_capped_and_nonordinary_recipe_inputs_are_refused(self):
        _, raw = assets.load_recipe(PRODUCT, BASELINE)
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            path = root / assets.RECIPE_INPUT
            path.parent.mkdir(parents=True)
            for altered in (raw + b' ', raw.replace(b'"temperature": 0.7', b'"temperature": 0.0'),
                            b'x' * (assets.MAX_SMALL + 1)):
                path.write_bytes(altered)
                with self.assertRaises(ValueError):
                    assets.load_recipe(root, BASELINE)
            path.unlink()
            path.mkdir()
            with self.assertRaises((ValueError, OSError)):
                assets.load_recipe(root, BASELINE)
            path.rmdir()
            path.write_bytes(raw)
            self.assertEqual(assets.load_recipe(root, BASELINE)[1], raw)

    def test_recipe_reader_retains_original_read_error_across_close_and_rejects_close_failure(self):
        from carr_library.audio import jobs
        _, raw = assets.load_recipe(PRODUCT, BASELINE)
        for read_fails in (True, False):
            with self.subTest(read_fails=read_fails):
                first = OSError('original recipe read failure')
                later = OSError('later recipe close failure')
                events = []
                class Reader:
                    def __enter__(self):
                        events.append('enter')
                        return self
                    def read(self, count):
                        events.append(('read', count))
                        if read_fails:
                            raise first
                        return raw
                    def __exit__(self, *args):
                        events.append('close')
                        raise later
                with patch.object(jobs, 'verified_reader', return_value=Reader()):
                    with self.assertRaises(OSError) as caught:
                        assets.load_recipe(PRODUCT, BASELINE)
                self.assertIs(caught.exception, first if read_fails else later)
                self.assertEqual(events, ['enter', ('read', assets.MAX_SMALL + 1), 'close'])
                if read_fails:
                    self.assertTrue(any('later recipe close failure' in note for note in first.__notes__))

    def test_requests_keep_exact_source_vector_readme_sampling_and_limits(self):
        default = wire.request(IDS, META)
        selected = wire.request(IDS, META, recipe=BASELINE)
        self.assertEqual(default, selected)
        self.assertEqual({key: selected[key] for key in SAMPLING}, SAMPLING)
        self.assertIs(type(selected['temperature']), float)
        self.assertEqual(selected['prompt'], IDS)
        self.assertEqual(selected['n_predict'], 768)
        self.assertEqual(selected['repeat_last_n'], 2048)
        self.assertIs(selected['ignore_eos'], False)
        self.assertEqual(selected['stop'], [])
        self.assertNotIn('recipe', selected)
        self.assertNotIn('recipe_id', selected)
        self.assertNotIn('reference', selected)
        self.assertEqual(wire.tokenize_request('Open A-17.', 'en', 'uk'), {
            'content': '<|startoftext|>Translate the following text into Ukrainian. '
                'Note that you should only output the translated result without any additional explanation:'
                '\n\nOpen A-17.<|extra_0|>', 'add_special': False,
            'parse_special': True, 'with_pieces': False})
        selected['prompt'][1] = 92
        self.assertEqual(IDS, [127958, 90, 91, 127962])
        for historical in OLD_RECIPES:
            with self.assertRaises(ValueError):
                wire.request(IDS, META, recipe=historical)

    def test_actual_response_must_match_readme_recipe_and_original_request(self):
        self.assertIn('A-17', admit(BASELINE))
        native = completion(BASELINE)
        for key in ('temperature', 'top_p', 'min_p', 'repeat_penalty',
                    'presence_penalty', 'frequency_penalty'):
            native['generation_settings'][key] = struct.unpack(
                '<f', struct.pack('<f', native['generation_settings'][key]))[0]
        self.assertEqual(admit(BASELINE, native), native['content'])
        for key, wrong in (('temperature', 0.0), ('temperature', True),
                           ('temperature', '0.7'), ('temperature', None),
                           ('top_p', 0.8), ('top_p', True), ('top_p', None)):
            changed = completion(BASELINE)
            changed['generation_settings'][key] = wrong
            with self.subTest(key=key, actual=wrong), self.assertRaises(ValueError):
                admit(BASELINE, changed)
        changed_body = wire.request(IDS, META, recipe=BASELINE)
        changed_body['temperature'] = 0.0
        with self.assertRaisesRegex(ValueError, 'original completion request'):
            wire.response(wire.encode(completion(BASELINE)), changed_body, META,
                          'Open A-17.', 'en', 'uk', recipe=BASELINE)

    def test_recipe_name_cannot_substitute_for_measured_sampling_or_stop_receipts(self):
        for key, wrong in (('seed', 43), ('seed', True), ('top_k', 21),
                           ('repeat_penalty', 1.0), ('repeat_last_n', 64),
                           ('min_p', 0.1), ('presence_penalty', 0.1),
                           ('frequency_penalty', 0.1), ('ignore_eos', True),
                           ('stop', ['<|extra_5|>']), ('stream', True),
                           ('max_tokens', 769)):
            value = completion(BASELINE)
            value['generation_settings'][key] = wrong
            value['generation_settings']['recipe_id'] = BASELINE
            with self.subTest(key=key), self.assertRaises(ValueError):
                admit(BASELINE, value)
        for key in (*SAMPLING, 'max_tokens', 'ignore_eos', 'stream', 'stop'):
            value = completion(BASELINE)
            del value['generation_settings'][key]
            with self.subTest(missing=key), self.assertRaises(ValueError):
                admit(BASELINE, value)
        value = completion(BASELINE)
        value['generation_settings']['recipe_id'] = BASELINE
        self.assertEqual(admit(BASELINE, value), value['content'])

    def test_one_case_binds_recipe_and_actual_settings_without_adding_payload_metadata(self):
        original = probe.inventory(ROOT / 'scripts')[0]
        for selected in (BASELINE,):
            with self.subTest(recipe=selected), TemporaryDirectory() as temporary:
                work = Path(temporary).resolve()
                destination = work / 'probe'
                destination.mkdir()
                record, _ = assets.load_recipe(PRODUCT, selected)
                calls = []
                answer = completion(selected, original['source'],
                    original['source_language'], original['target_language'])
                answer['generation_settings']['top_p'] = struct.unpack('<f', struct.pack('<f', 0.6))[0]
                class Exchange:
                    def __init__(self, folder):
                        self.folder = folder
                    def call(self, label, route, body):
                        calls.append((route, deepcopy(body)))
                        raw = wire.encode({'tokens': IDS} if route == '/tokenize' else answer)
                        probe.write_raw(self.folder / (label + '.request.json'), wire.encode(body))
                        probe.write_raw(self.folder / (label + '.response.json'), raw)
                        return raw, {'route': route, 'response_complete': True}
                stdout = io.StringIO()
                with redirect_stdout(stdout):
                    result = probe.one_case(original,
                        destination / (original['direction'] + '-' + original['id']),
                        META, Exchange, recipe=selected)
                self.assertEqual(result['recipe_id'], selected)
                self.assertEqual(result['requested_sampling'], wire.sampling_for(selected))
                self.assertEqual(result['observed_sampling'],
                    {key: answer['generation_settings'][key] for key in SAMPLING})
                self.assertEqual(calls, [('/tokenize', wire.tokenize_request(original['source'],
                    original['source_language'], original['target_language'])),
                    ('/completion', wire.request(IDS, META, recipe=selected))])
                case = destination / (original['direction'] + '-' + original['id'])
                self.assertEqual(assets.decode((case / 'original-case.json').read_bytes()), original)
                self.assertEqual((case / 'completion.response.json').read_bytes(), wire.encode(answer))
                (work / 'probe.stdout.log').write_text(stdout.getvalue(), encoding='utf-8')
                probe.save(destination / 'runtime-evidence.json',
                           {'cases': [result], 'evaluation_recipe': record})
                report = {'native_protocol': 'NOT_RUN', 'evaluation_recipe': record}
                self.assertEqual(owner.emit_original_pairs(work, report, emit=False),
                                 dict(frozen64=1, previous16=0, fresh16=0))
                wrong = deepcopy(result)
                wrong['recipe_id'] = OLD_RECIPES[1]
                (work / 'probe.stdout.log').write_bytes(
                    b'HYMT3_ORIGINAL_PAIR ' + wire.encode(wrong) + b'\n')
                with self.assertRaisesRegex(ValueError, 'evaluation recipe'):
                    owner.emit_original_pairs(work, report, emit=False)

    def test_owner_failure_preserves_recipe_input_originals_and_first_error(self):
        setup = owner.load_setup(PRODUCT)
        commit = owner.git(PRODUCT, 'rev-parse', 'HEAD')
        for selected in (BASELINE,):
            with self.subTest(recipe=selected), TemporaryDirectory() as temporary:
                record, raw = assets.load_recipe(PRODUCT, selected)
                root = Path(temporary).resolve()
                args = SimpleNamespace(allow_public_models=True, allow_loopback=True,
                    product=PRODUCT, source_commit=commit, output=root / 'originals',
                    parent_evidence=True, recipe=selected)
                first, later = OSError('original selected acquisition failure'), OSError('later authority output')
                with patch.object(owner, 'load_setup', return_value=setup), \
                        patch.object(setup, '_windows', return_value=None), \
                        patch.object(owner, 'reserve_endpoint',
                            return_value=nullcontext(SimpleNamespace(close=lambda: None))), \
                        patch.object(assets, 'download_assets', side_effect=first), \
                        patch.object(owner, 'publish_original_output', side_effect=later):
                    with self.assertRaises(OSError) as caught:
                        owner.run(args)
                self.assertIs(caught.exception, first)
                self.assertTrue(any('later authority output' in note for note in first.__notes__))
                self.assertEqual((args.output / 'evaluation-recipe-input.json').read_bytes(), raw)
                qualification = assets.decode((args.output / 'qualification.json').read_bytes())
                invocation = assets.decode((args.output / 'invocation.json').read_bytes())
                provenance = assets.decode((args.output / 'provenance.json').read_bytes())
                self.assertEqual(qualification['status'], 'FAIL')
                self.assertEqual(qualification['native_protocol'], 'NOT_RUN')
                self.assertEqual(qualification['quality_acceptance'], 'NOT_ACCEPTED')
                self.assertEqual(qualification['sampling'], record['sampling'])
                self.assertEqual(qualification['evaluation_recipe'], record)
                self.assertEqual(invocation['evaluation_recipe'], record)
                self.assertEqual(provenance['files']['evaluation-recipe-input.json'],
                                 dict(bytes=len(raw), sha256=assets.digest(raw)))

    def test_real_cli_and_probe_argv_keep_explicit_recipe_and_refuse_unknown(self):
        for selected in (BASELINE,):
            argv = owner.probe_command(PRODUCT, '0' * 40, Path('metadata.json'),
                                       '0' * 64, Path('probe'), selected)
            self.assertEqual(argv[-2:], ['--recipe', selected])
            self.assertEqual(argv[1:5], ['-I', '-B', '-X', 'utf8'])
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            for script, label, extra in (
                ('qualify_res09_hymt3_source.py', 'owner', ['--allow-public-models']),
                ('res09_hymt3_runtime_probe.py', 'probe', [
                    '--origin', wire.ORIGIN, '--metadata', str(root / 'absent.json'),
                    '--metadata-sha256', '0' * 64])):
                output = root / (label + '-must-not-exist')
                argv = owner.command(Path(sys.executable).absolute(), PRODUCT, script,
                    '--product', PRODUCT, '--source-commit', '0' * 40, '--output', output,
                    '--allow-loopback', *extra, '--recipe', 'not-an-admitted-recipe')
                record = {}
                with self.assertRaisesRegex(RuntimeError, 'exit 2'):
                    owner.run_command(argv, root, label, 30,
                                      env=owner.environment(root), record=record)
                self.assertEqual(record['returncode'], 2)
                self.assertIs(record['owned_family_settled'], True)
                self.assertFalse(output.exists())
                self.assertIn(b'invalid choice', (root / (label + '.stderr.log')).read_bytes())
                self.assertEqual(assets.decode((root / (label + '.process.json')).read_bytes()), record)


if __name__ == '__main__':
    unittest.main(verbosity=2)
