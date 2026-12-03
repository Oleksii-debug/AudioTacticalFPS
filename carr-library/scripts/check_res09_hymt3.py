"""Finite source-only Hy-MT3 contracts; no network, model or native inference."""
from __future__ import annotations

from copy import deepcopy
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import sys
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

HERE = Path(__file__).resolve().parent


def module(name):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + '.py'))
    loaded = importlib.util.module_from_spec(spec)
    sys.modules[name] = loaded
    spec.loader.exec_module(loaded)
    return loaded


P = module('res09_hymt3_contract')
CONTROL = module('qualify_res09_hymt3')
CONTROL.C = P


def response(ids=(1, 2, 3)):
    return {
        'index': 0, 'content': '  Незмінений текст.\n', 'tokens': [4, 5],
        'id_slot': 0, 'stop': True, 'model': P.ALIAS, 'tokens_predicted': 3,
        'tokens_evaluated': len(ids),
        'generation_settings': {**deepcopy(P.SETTINGS), 'max_tokens': P.MAX_OUTPUT},
        'prompt': 'model-rendered source', 'has_new_line': True, 'truncated': False,
        'stop_type': 'eos', 'stopping_word': '', 'tokens_cached': 5, 'timings': {},
    }


def archive(rows):
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, 'w') as output:
        for name, data in rows:
            output.writestr(name, data)
    raw.seek(0)
    return zipfile.ZipFile(raw)


def notices():
    originals = {'README.md': b'Official card\n', 'LICENSE.txt': b'Apache License\n'}
    rows = [{'rfilename': name, 'size': len(data), 'blobId': P.blob_id(data)}
            for name, data in originals.items()]
    rows.append({'rfilename': P.MODEL_NAME, 'size': P.MODEL_BYTES,
                 'lfs': {'size': P.MODEL_BYTES, 'sha256': P.MODEL_SHA256}})
    document = {'id': P.MODEL_REPOSITORY, 'sha': P.MODEL_REVISION, 'siblings': rows}
    return document, originals



def observed_capacity(memory_bytes, disk_bytes, *, before_assets, native_ok=1):
    class Query:
        def __call__(self, pointer):
            pointer._obj.available_physical = memory_bytes
            return native_ok

    kernel = SimpleNamespace(GlobalMemoryStatusEx=Query())
    with patch.object(CONTROL.ctypes, 'WinDLL', return_value=kernel, create=True), \
            patch.object(CONTROL.shutil, 'disk_usage', return_value=SimpleNamespace(free=disk_bytes)):
        return CONTROL.capacity(Path('observed-owned-volume'), before_assets=before_assets)

class Contracts(unittest.TestCase):
    def test_entire_frozen96_original_populations_and_hashes(self):
        raw = (HERE.parent / 'packaging/hymt3-diagnostic/public96.json').read_bytes()
        rows = P.frozen_cases(raw)
        self.assertEqual(len(rows), 96)
        self.assertEqual(sum(row['direction'] == 'en-uk' for row in rows), 48)
        self.assertEqual(sum(row['population'] == 'fresh16' for row in rows), 16)

    def test_source_corpus_mutation_is_not_a_new_expected_answer(self):
        raw = (HERE.parent / 'packaging/hymt3-diagnostic/public96.json').read_bytes()
        with self.assertRaisesRegex(ValueError, 'entire pre-output'):
            P.frozen_cases(raw + b'\n')

    def test_official_single_user_prompt_retains_source_only(self):
        source = 'Quote: "17"; speaker: Олена.\nSecond paragraph.'
        query = P.template_request(source, 'en-uk')
        self.assertEqual(set(query), {'messages', 'add_generation_prompt'})
        self.assertIs(query['add_generation_prompt'], True)
        self.assertEqual(query['messages'], [{'role': 'user', 'content':
            'Translate the following text into Ukrainian. Note that you should only output '
            'the translated result without any additional explanation:\n\n' + source}])
        self.assertNotIn('reference', json.dumps(query))
        self.assertNotIn('checklist', json.dumps(query))

    def test_reverse_direction_uses_full_official_target_language(self):
        text = P.user_prompt('Той самий оригінал.', 'uk-en')
        self.assertTrue(text.startswith('Translate the following text into English.'))
        self.assertTrue(text.endswith('\n\nТой самий оригінал.'))

    def test_invalid_direction_and_nul_are_rejected_before_request(self):
        for source, direction in (('x', 'uk-ru'), ('\0', 'en-uk'), ('', 'en-uk')):
            with self.subTest(source=source, direction=direction), self.assertRaises(ValueError):
                P.template_request(source, direction)

    def test_actual_rendered_template_must_retain_one_complete_source_message(self):
        message = P.user_prompt('Source.', 'en-uk')
        actual = '<user>' + message + '</user><assistant>'
        self.assertEqual(P.rendered_prompt({'prompt': actual}, 'Source.', 'en-uk'), actual)
        for value in ({'prompt': actual + message}, {'prompt': 'changed source'},
                      {'prompt': actual, 'extra': 1}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                P.rendered_prompt(value, 'Source.', 'en-uk')

    def test_tokenizer_admits_complete_context_boundary(self):
        ids = [1] * (P.CONTEXT - P.MAX_OUTPUT)
        self.assertEqual(P.token_ids({'tokens': ids}), ids)
        with self.assertRaisesRegex(ValueError, 'fit without truncation'):
            P.token_ids({'tokens': ids + [1]})

    def test_tokenizer_rejects_booleans_negative_and_noninteger_ids(self):
        for ids in ([True], [-1], [2**31], ['1'], [], [1.0]):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                P.token_ids({'tokens': ids})

    def test_generation_has_fixed_full_budget_and_no_hidden_sampler(self):
        ids = [1, 2, 3]
        query = P.completion_request(ids)
        self.assertEqual(query['prompt'], ids)
        self.assertIsNot(query['prompt'], ids)
        self.assertEqual(query['samplers'], ['penalties', 'temperature', 'top_k', 'top_p'])
        self.assertEqual((query['min_p'], query['repeat_last_n']), (0.0, 8192))
        self.assertEqual((query['seed'], query['n_predict']), (20261203, 4096))
        self.assertIs(query['cache_prompt'], False)
        self.assertEqual(query['stop'], [])
        self.assertNotIn('grammar', query)
        self.assertNotIn('json_schema', query)

    def test_native_complete_eos_keeps_raw_whitespace_without_quality_claim(self):
        value = response()
        self.assertEqual(P.complete_response(value, [1, 2, 3]), '  Незмінений текст.\n')
        self.assertNotIn('quality', value)

    def test_native_response_refuses_each_incomplete_stop_mode(self):
        for key, changed in (('stop_type', 'limit'), ('stop_type', 'word'), ('stop_type', 'none'),
                             ('truncated', True), ('stop', 1), ('stopping_word', 'END')):
            value = response()
            value[key] = changed
            with self.subTest(key=key, changed=changed), self.assertRaises(ValueError):
                P.complete_response(value, [1, 2, 3])

    def test_native_response_rejects_wrong_token_budget_and_identity(self):
        for key, changed in (('tokens_evaluated', 2), ('tokens_evaluated', True),
                             ('tokens_predicted', 4096), ('tokens_predicted', 0),
                             ('model', 'qwen-old'), ('id_slot', True)):
            value = response()
            value[key] = changed
            with self.subTest(key=key), self.assertRaises(ValueError):
                P.complete_response(value, [1, 2, 3])

    def test_native_actual_settings_must_match_official_fixed_request(self):
        for key, changed in (('temperature', 0.0), ('seed', 1), ('min_p', .05),
                             ('repeat_penalty', 1.1), ('repeat_last_n', 64),
                             ('samplers', ['temperature']), ('stream', 0)):
            value = response()
            value['generation_settings'][key] = changed
            with self.subTest(key=key), self.assertRaises(ValueError):
                P.complete_response(value, [1, 2, 3])

    def test_native_response_requires_complete_exact_known_top_level_shape(self):
        value = response()
        value['unreviewed'] = True
        with self.assertRaises(ValueError):
            P.complete_response(value, [1, 2, 3])
        value = response()
        del value['generation_settings']
        with self.assertRaises(ValueError):
            P.complete_response(value, [1, 2, 3])

    def test_json_rejects_duplicates_nonfinite_and_invalid_utf8(self):
        for raw in (b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":Infinity}', b'"\xff"', b''):
            with self.subTest(raw=raw), self.assertRaises((ValueError, UnicodeError)):
                P.strict_json(raw)
        with self.assertRaises(ValueError):
            P.strict_json(b'{}', maximum=1)

    def test_real_zip_portable_inventory_is_admitted_without_execution(self):
        with archive([('native/llama-server.exe', b'fixture bytes'),
                      ('native/ggml.dll', b'fixture DLL')]) as selected:
            self.assertEqual([item.filename for item in P.archive_members(selected)],
                             ['native/llama-server.exe', 'native/ggml.dll'])

    def test_real_zip_rejects_traversal_case_alias_and_file_parent(self):
        cases = [
            [('llama-server.exe', b'x'), ('../escape.dll', b'x')],
            [('llama-server.exe', b'x'), ('A.dll', b'x'), ('a.dll', b'x')],
            [('llama-server.exe', b'x'), ('part', b'x'), ('part/child.dll', b'x')],
            [('llama-server.exe', b'x'), ('CON.dll', b'x')],
        ]
        for rows in cases:
            with self.subTest(rows=rows), archive(rows) as selected, self.assertRaises(ValueError):
                P.archive_members(selected)

    def test_real_zip_rejects_link_even_when_filename_is_expected(self):
        raw = io.BytesIO()
        with zipfile.ZipFile(raw, 'w') as output:
            info = zipfile.ZipInfo('llama-server.exe')
            info.create_system = 3
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            output.writestr(info, 'somewhere')
        raw.seek(0)
        with zipfile.ZipFile(raw) as selected, self.assertRaisesRegex(ValueError, 'Special'):
            P.archive_members(selected)

    def test_real_native_inventory_uses_complete_path_metadata(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            native = root / 'native'
            native.mkdir()
            dll = native / 'ggml.dll'
            payload = b'ordinary native inventory fixture'
            dll.write_bytes(payload)
            self.assertEqual(dll.lstat().st_nlink, 1)
            with patch.object(CONTROL, 'READER', lambda path: path.open('rb')):
                actual = CONTROL.inventory(root)
            self.assertEqual(actual, {
                'native/ggml.dll': {'bytes': len(payload), 'sha256': P.digest(payload)}})

    def test_real_native_inventory_rejects_actual_hardlinks(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            original = root / 'original.dll'
            alias = root / 'alias.dll'
            original.write_bytes(b'one actual file with two names')
            os.link(original, alias)
            self.assertEqual(original.lstat().st_nlink, 2)
            self.assertEqual(alias.lstat().st_nlink, 2)
            with patch.object(CONTROL, 'READER', lambda path: path.open('rb')):
                with self.assertRaisesRegex(ValueError, 'special or hardlinked'):
                    CONTROL.inventory(root)

    def test_official_notice_git_oid_is_checked_against_original_bytes(self):
        document, originals = notices()
        rows = P.metadata_identity(P.json_bytes(document), originals)
        self.assertEqual(rows['README.md']['git_blob'], P.blob_id(originals['README.md']))
        originals['LICENSE.txt'] = b'Changed rights\n'
        with self.assertRaisesRegex(ValueError, 'Immutable notice'):
            P.metadata_identity(P.json_bytes(document), originals)

    def test_official_model_revision_size_hash_and_metadata_uniqueness(self):
        baseline, originals = notices()
        candidates = []
        changed = deepcopy(baseline)
        changed['sha'] = '0' * 40
        candidates.append(changed)
        changed = deepcopy(baseline)
        changed['siblings'][-1]['lfs']['sha256'] = '0' * 64
        candidates.append(changed)
        changed = deepcopy(baseline)
        changed['siblings'].append(deepcopy(changed['siblings'][0]))
        candidates.append(changed)
        for candidate in candidates:
            with self.subTest(candidate=candidate), self.assertRaises(ValueError):
                P.metadata_identity(P.json_bytes(candidate), originals)

    def test_public_assets_cannot_redirect_to_arbitrary_or_credentialed_origins(self):
        for url in ('http://huggingface.co/model', 'https://evil.example/model',
                    'https://huggingface.co.evil.example/model',
                    'https://user:password@huggingface.co/model',
                    'https://huggingface.co:8443/model', 'https://127.0.0.1/model',
                    'https://us.aws.cdn.hf.co.evil.example/model',
                    'https://user:secret@us.aws.cdn.hf.co/model'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                CONTROL.public_url(url)
        CONTROL.public_url('https://cas-bridge.xethub.hf.co/file?X-Amz-Signature=public-download')
        CONTROL.public_url('https://release-assets.githubusercontent.com/file')
        for host in ('us.aws.cdn.hf.co', 'us.gcp.cdn.hf.co', 'cdn-lfs-us-1.hf.co', 'cdn-lfs-eu-1.hf.co'):
            CONTROL.public_url('https://' + host + '/signed-file?Signature=not-retained')
        self.assertEqual(CONTROL.origin('https://us.aws.cdn.hf.co/signed-file?Signature=not-retained'),
                         {'scheme': 'https', 'host': 'us.aws.cdn.hf.co', 'port': None})

    def test_native_child_environment_does_not_inherit_connector_or_proxy_secrets(self):
        with patch.dict(os.environ, {'SystemRoot': r'C:\Windows', 'GH_TOKEN': 'not-for-child',
                                     'HTTP_PROXY': 'http://example.invalid', 'PYTHONPATH': 'elsewhere',
                                     'LLAMA_ARG_MODEL_URL': 'https://elsewhere'}, clear=True):
            env = CONTROL.child_environment(Path('owned'))
        self.assertNotIn('GH_TOKEN', env)
        self.assertNotIn('HTTP_PROXY', env)
        self.assertNotIn('PYTHONPATH', env)
        self.assertNotIn('LLAMA_ARG_MODEL_URL', env)
        self.assertEqual(env['HF_HUB_OFFLINE'], '1')

    def test_fixed_actual_server_argv_keeps_owned_cpu_context_and_no_repack(self):
        argv = CONTROL.server_command(Path('native/llama-server.exe'), Path('model.gguf'))
        for flag, expected in (('--host', '127.0.0.1'), ('--ctx-size', '8192'),
                               ('--parallel', '1'), ('--threads', '2'),
                               ('--threads-batch', '2'), ('--n-gpu-layers', '0'),
                               ('--fit', 'off'), ('--load-mode', 'mmap')):
            self.assertEqual(argv[argv.index(flag) + 1], expected)
        self.assertIn('--no-repack', argv)
        self.assertIn('--no-context-shift', argv)
        self.assertIn('--jinja', argv)
        self.assertNotIn('--model-url', argv)


    def test_7b_capacity_records_observed_values_at_both_phases(self):
        for initial, minimum_disk in ((True, 12), (False, 2)):
            with self.subTest(before_assets=initial):
                value = observed_capacity(10 * CONTROL.GIB, minimum_disk * CONTROL.GIB,
                                          before_assets=initial)
                self.assertEqual(value, {
                    'available_memory_bytes': 10 * CONTROL.GIB,
                    'free_disk_bytes': minimum_disk * CONTROL.GIB,
                    'phase': 'before_assets' if initial else 'before_native',
                    'minimum_ram_bytes': 10 * CONTROL.GIB,
                    'minimum_disk_bytes': minimum_disk * CONTROL.GIB})

    def test_7b_capacity_refuses_one_byte_ram_or_disk_shortfall_in_each_phase(self):
        for initial, minimum_disk in ((True, 12), (False, 2)):
            for memory, disk in ((10 * CONTROL.GIB - 1, minimum_disk * CONTROL.GIB),
                                 (10 * CONTROL.GIB, minimum_disk * CONTROL.GIB - 1)):
                with self.subTest(before_assets=initial, memory=memory, disk=disk):
                    with self.assertRaisesRegex(ValueError, 'Actual capacity'):
                        observed_capacity(memory, disk, before_assets=initial)

    def test_7b_capacity_does_not_admit_failed_native_memory_observation(self):
        with self.assertRaisesRegex(ValueError, 'Cannot observe actual free memory'):
            observed_capacity(10 * CONTROL.GIB, 12 * CONTROL.GIB,
                              before_assets=True, native_ok=0)


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Contracts)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    expected = 28
    if result.testsRun != expected or result.skipped or not result.wasSuccessful():
        raise SystemExit(1)
    print('HYMT_SOURCE_CONTRACTS ' + json.dumps({
        'status': 'PASS', 'cases': result.testsRun, 'failed': 0, 'skipped': 0,
        'native_inference': 'NOT_RUN', 'model_acquisition': 'NOT_RUN'}), flush=True)
