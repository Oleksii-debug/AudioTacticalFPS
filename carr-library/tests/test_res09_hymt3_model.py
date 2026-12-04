"""Complete inert contracts for the fixed Hy3 admission adapter.

The captured203887-byte JSON is the actual authenticated header observation.
Synthetic vocabulary/print_info fixtures exercise logic only; no GGUF payload,
runtime library, model, network, device or process is loaded by this module.
"""
from __future__ import annotations

import copy
from hashlib import sha256
import io
import json
from pathlib import Path
import struct
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import res09_hymt3_model as model

FIXTURE = ROOT / 'tests/fixtures/hymt3/gguf-observation-original.json'


def header():
    raw = FIXTURE.read_bytes()
    if len(raw) != 203887 or sha256(raw).hexdigest() != 'b1be6017e7f1f4920b0dc1058d4c4cffb47970a62717654a54144d62d8a0106f':
        raise AssertionError('The actual original header fixture changed.')
    return json.loads(raw)


def array(values, kind=8, prefix=b'prefix:'):
    payload = b''.join(
        struct.pack('<Q', len(value.encode('utf-8'))) + value.encode('utf-8')
        if kind == 8 else struct.pack('<I' if kind == 4 else '<i', value)
        for value in values)
    canonical = b''.join(model.inert.encode(value) + b'\n' for value in values)
    row = dict(element_type=kind, count=len(values), raw_values_offset=len(prefix),
        raw_values_bytes=len(payload), raw_values_sha256=sha256(payload).hexdigest(),
        observed_jsonl_sha256=sha256(canonical).hexdigest())
    return io.BytesIO(prefix + payload + b'unrelated-tail'), row


def synthetic_vocabulary():
    # Unique inert pieces for all128167 positions; the only model-derived strings
    # here are the entire209 observed control declarations.
    observed = header()
    pieces = [f'ordinary-fixture-{i}' for i in range(128167)]
    kinds = [1] * 128167
    for row in observed['all209_control_observations']:
        pieces[row['id']] = row['piece']
        kinds[row['id']] = row['token_type']
    return pieces, kinds


def complete_scan(named=None, special=None, empty=None):
    return dict(schema='res09-hymt3-whole-vocabulary-scan/1', complete=True,
        entries=128167, unique_effective_pieces=128167,
        arrays={key: dict(model.EXPECTED_ARRAYS[key]) for key in
                ('tokenizer.ggml.tokens', 'tokenizer.ggml.token_type')},
        named_runtime_tokens=dict(model.ACTUAL_PIECES) if named is None else named,
        raw_special_token_ids=list(range(127957, 128166)) if special is None else special,
        empty_token_ids=[] if empty is None else empty,
        native_rules_commit='25726898e855ec6dffba227f2233a63c57184036')


def ready(named=None):
    observed, scan = header(), complete_scan(named=named)
    observed.update(control_ids=dict(model.CONTROL_IDS),
        named_runtime_tokens=scan['named_runtime_tokens'],
        raw_special_token_ids=scan['raw_special_token_ids'], complete_vocabulary_scan=scan)
    return observed


def scan_boundary(pieces, kinds, *, cancelled=lambda: False):
    # The real reader/digest boundary is tested separately with actual BytesIO.
    # This inert boundary lets the full128167-entry classifier run without
    # pretending to possess/download the original2.1MiB vocabulary.
    observed = header()
    def read(stream, row, *, cancelled):
        if row == observed['arrays']['tokenizer.ggml.tokens']:
            return pieces
        if row == observed['arrays']['tokenizer.ggml.token_type']:
            return kinds
        raise AssertionError('An unrequested array reached the boundary.')
    with mock.patch.object(model, 'read_array', side_effect=read) as reader:
        result = model.scan_vocabulary(io.BytesIO(), observed, cancelled=cancelled)
    if reader.call_count != 2:
        raise AssertionError('The entire vocabulary and types must both be read.')
    return result


def loaded(plan):
    lines = ['llama_model_loader: - kv tokenizer.ggml.eos_token_id = 127960']
    lines += [f"print_info: {role.upper()} token = {row['id']} '{row['piece']}'"
              for role, row in plan['effective_roles'].items() if row is not None]
    lines += [f"print_info: EOG token = {row['id']} '{row['piece']}'"
              for row in plan['effective_eog']]
    return ('\n'.join(lines) + '\n').encode('utf-8')


class Hy3ModelAdmissionTests(unittest.TestCase):
    def test_exact_captured354_directory_and_metadata_are_admitted(self):
        observed = header()
        self.assertIs(model.admit_header(observed), observed)
        self.assertEqual(len(observed['tensor_directory']), 354)
        self.assertEqual(observed['tensor_types']['bf16']['tensors'], 65)
        self.assertEqual(observed['tensor_types']['q8_0']['tensors'], 160)
        self.assertEqual(observed['tensor_types']['f32']['tensors'], 129)
        self.assertFalse(observed['output_weight_declared'])
        self.assertEqual(observed['byte_accounting']['file_bytes'], 8725748608)

    def test_scalar_and_type_changes_including_captured_float_are_refused(self):
        for section, key, value in (
            ('metadata', 'tokenizer.ggml.pre', 'hunyuan-dense'),
            ('metadata', 'tokenizer.ggml.clean_spaces', False),
            ('metadata', 'hunyuan-dense.rope.scaling.factor', 1),
            ('metadata', 'hunyuan-dense.attention.head_count_kv', True),
            ('metadata', 'tokenizer.ggml.add_bos_token', 0),
            ('scalar_types', 'tokenizer.ggml.eos_token_id', 5),
        ):
            with self.subTest(section=section, key=key):
                value_in = header()
                value_in[section][key] = value
                with self.assertRaises(ValueError):
                    model.admit_header(value_in)

    def test_old_hy2_eos_and_declared_eom_cannot_enter_hy3(self):
        for change in ('old-eos', 'new-eom', 'role-only', 'missing-eot'):
            with self.subTest(change=change):
                observed = header()
                if change == 'old-eos':
                    observed['metadata']['tokenizer.ggml.eos_token_id'] = 3
                    observed['declared_runtime_roles']['eos'].update(id=3, piece='$')
                elif change == 'new-eom':
                    observed['metadata']['tokenizer.ggml.eom_token_id'] = 127967
                    observed['scalar_types']['tokenizer.ggml.eom_token_id'] = 4
                elif change == 'role-only':
                    observed['declared_runtime_roles']['eom'] = dict(declaration='DECLARED',
                        id=127967, piece='<|extra_5|>', token_type=3, scalar_type=4)
                else:
                    del observed['metadata']['tokenizer.ggml.eot_token_id']
                with self.assertRaises(ValueError):
                    model.admit_header(observed)

    def test_all209_actual_control_rows_are_required_and_typed(self):
        for index, field, value in ((0, 'piece', 'not-end'), (10, 'id', 127968),
                                   (208, 'token_type', True), (208, 'piece', '<|extra_202|>')):
            with self.subTest(index=index, field=field):
                observed = header()
                observed['all209_control_observations'][index][field] = value
                with self.assertRaises(ValueError):
                    model.admit_header(observed)
        observed = header()
        observed['all209_control_observations'].pop()
        with self.assertRaises(ValueError):
            model.admit_header(observed)

    def test_full_tensor_rows_refuse_shape_type_offset_duplicate_and_omission(self):
        for field, value in (('dimensions', [4096, 4096]), ('type', 1),
                             ('absolute_offset', 0), ('alignment_padding_bytes', 32),
                             ('storage_bytes', 8388607), ('elements', True)):
            with self.subTest(field=field):
                observed = header()
                observed['tensor_directory'][2][field] = value
                with self.assertRaises(ValueError):
                    model.admit_header(observed)
        for mutation in ('duplicate', 'missing', 'extra-output'):
            with self.subTest(mutation=mutation):
                observed = header()
                if mutation == 'duplicate':
                    observed['tensor_directory'][-1] = copy.deepcopy(observed['tensor_directory'][0])
                elif mutation == 'missing':
                    observed['tensor_directory'].pop()
                else:
                    observed['tensor_directory'].append(dict(name='output.weight'))
                with self.assertRaises(ValueError):
                    model.admit_header(observed)

    def test_complete_header_array_and_byte_accounting_authorities_are_fixed(self):
        for section, key, value in (
            (None, 'header_sha256', '0' * 64), (None, 'tensor_directory_sha256', '1' * 64),
            (None, 'file_bytes', 7981928896), (None, 'metadata_bytes', 7518912),
            ('byte_accounting', 'trailing_bytes', 32),
        ):
            with self.subTest(key=key):
                observed = header()
                target = observed if section is None else observed[section]
                target[key] = value
                with self.assertRaises(ValueError):
                    model.admit_header(observed)
        observed = header()
        observed['arrays']['tokenizer.ggml.tokens']['raw_values_offset'] += 1
        with self.assertRaises(ValueError):
            model.admit_header(observed)

    def test_real_array_read_retains_position_and_authenticates_original_bytes(self):
        for values, kind in ((['hello', 'Привіт', '<|extra_5|>'], 8),
                             ([0, 1, 3, 6], 4), ([0, 1, 3, 6], 5)):
            with self.subTest(kind=kind):
                stream, row = array(values, kind)
                stream.seek(2)
                self.assertEqual(model.read_array(stream, row), values)
                self.assertEqual(stream.tell(), 2)
                self.assertFalse(stream.closed)

    def test_actual_string_bound_utf8_truncation_and_digest_refuse(self):
        stream, row = array(['a' * model.inert.MAX_STRING])
        self.assertEqual(len(model.read_array(stream, row)[0]), model.inert.MAX_STRING)
        stream, row = array(['a' * (model.inert.MAX_STRING + 1)])
        with self.assertRaises(ValueError):
            model.read_array(stream, row)
        for mutation in ('short', 'utf8', 'raw-digest', 'canonical-digest', 'extra-bytes'):
            with self.subTest(mutation=mutation):
                stream, row = array(['é'])
                raw = stream.getvalue()
                if mutation == 'short':
                    stream = io.BytesIO(raw[:row['raw_values_offset'] + 9])
                elif mutation == 'utf8':
                    at = row['raw_values_offset'] + 8
                    stream = io.BytesIO(raw[:at] + b'\xff\xff' + raw[at + 2:])
                elif mutation == 'raw-digest':
                    row['raw_values_sha256'] = '0' * 64
                elif mutation == 'canonical-digest':
                    row['observed_jsonl_sha256'] = '0' * 64
                else:
                    row['raw_values_bytes'] += 1
                with self.assertRaises((ValueError, UnicodeError)):
                    model.read_array(stream, row)
                self.assertFalse(stream.closed)

    def test_array_ranges_and_types_cannot_escape_the_old_header_caps(self):
        for key, value in (('count', True), ('count', model.inert.MAX_ARRAY + 1),
                           ('raw_values_offset', -1), ('raw_values_offset', model.inert.MAX_HEADER),
                           ('raw_values_bytes', model.inert.MAX_HEADER + 1),
                           ('element_type', 4.0), ('element_type', 9)):
            with self.subTest(key=key, value=value):
                stream, row = array(['a'])
                row[key] = value
                with self.assertRaises(ValueError):
                    model.read_array(stream, row)
                self.assertEqual(stream.tell(), 0)

    def test_cancellation_after_final_data_is_preserved_and_reader_is_restored(self):
        original, row = array(['a'])
        state = {'cancelled': False}
        class FinalRead(io.BytesIO):
            def read(self, size=-1):
                block = super().read(size)
                if self.tell() == row['raw_values_offset'] + row['raw_values_bytes']:
                    state['cancelled'] = True
                return block
        stream = FinalRead(original.getvalue())
        stream.seek(2)
        with self.assertRaises(InterruptedError):
            model.read_array(stream, row, cancelled=lambda: state['cancelled'])
        self.assertEqual(stream.tell(), 2)
        self.assertFalse(stream.closed)

    def test_original_read_error_survives_restore_failure_without_close(self):
        original, row = array(['a'])
        first = OSError('original read boundary')
        class Broken(io.BytesIO):
            failing = False
            def read(self, size=-1):
                self.failing = True
                raise first
            def seek(self, offset, whence=0):
                if self.failing:
                    raise OSError('later restore boundary')
                return super().seek(offset, whence)
        stream = Broken(original.getvalue())
        stream.seek(2)
        with self.assertRaises(OSError) as caught:
            model.read_array(stream, row)
        self.assertIs(caught.exception, first)
        self.assertTrue(any('later restore boundary' in note for note in first.__notes__))
        self.assertFalse(stream.closed)

    def test_complete128167_entry_classifier_retains_all_named_and_raw_special_ids(self):
        pieces, kinds = synthetic_vocabulary()
        result = scan_boundary(pieces, kinds)
        self.assertEqual(result['entries'], 128167)
        self.assertEqual(result['unique_effective_pieces'], 128167)
        self.assertEqual(result['named_runtime_tokens'], model.ACTUAL_PIECES)
        self.assertEqual(result['raw_special_token_ids'], list(range(127957, 128166)))
        self.assertEqual(result['empty_token_ids'], [])

    def test_last_vocabulary_entry_and_all_native_heuristic_matches_are_observed(self):
        pieces, kinds = synthetic_vocabulary()
        pieces[-1] = '<end_of_utterance>'
        result = scan_boundary(pieces, kinds)
        self.assertEqual(result['named_runtime_tokens']['<end_of_utterance>'], 128166)
        self.assertNotIn(128166, result['raw_special_token_ids'])
        observed = ready(result['named_runtime_tokens'])
        observed['complete_vocabulary_scan'] = result
        observed['raw_special_token_ids'] = result['raw_special_token_ids']
        plan = model.effective_tokens(observed)
        self.assertIn(dict(id=128166, piece='<end_of_utterance>'), plan['effective_eog'])

    def test_duplicate_effective_vocabulary_strings_including_empty_alias_refuse(self):
        for kind in ('duplicate', 'empty-alias'):
            with self.subTest(kind=kind):
                pieces, types = synthetic_vocabulary()
                if kind == 'duplicate':
                    pieces[-1] = pieces[0]
                else:
                    pieces[0] = ''
                    pieces[-1] = '[EMPTY_0]'
                with self.assertRaisesRegex(ValueError, 'Duplicate'):
                    scan_boundary(pieces, types)

    def test_full_classifier_refuses_bad_last_type_piece_and_incomplete_arrays(self):
        for kind in ('type', 'nul', 'short'):
            with self.subTest(kind=kind):
                pieces, types = synthetic_vocabulary()
                if kind == 'type':
                    types[-1] = True
                elif kind == 'nul':
                    pieces[-1] = 'bad\x00piece'
                else:
                    pieces.pop()
                with self.assertRaises(ValueError):
                    scan_boundary(pieces, types)

    def test_only_absent_eom_maps_to_second_hf_eos_preserving_original_roles(self):
        observed = ready()
        self.assertIs(model.admit(observed), observed)
        plan = model.effective_tokens(observed)
        self.assertEqual(plan['argv_overrides'], ['tokenizer.ggml.eom_token_id=int:127967'])
        self.assertEqual(plan['effective_roles']['eos'], dict(id=127960, piece='<|eos|>'))
        self.assertEqual(plan['effective_roles']['eot'], dict(id=127960, piece='<|eos|>'))
        self.assertEqual(plan['effective_roles']['bos'], dict(id=127958, piece='<|startoftext|>'))
        self.assertEqual(plan['effective_roles']['eom'], dict(id=127967, piece='<|extra_5|>'))
        self.assertEqual([r['id'] for r in plan['effective_eog']], [127957, 127960, 127967])
        self.assertFalse(plan['header_rewritten'])
        self.assertFalse(plan['native_eog_is_hf_exact_set'])
        self.assertTrue(plan['tokenizer']['declared_clean_spaces'])
        self.assertFalse(plan['tokenizer']['effective_clean_spaces_by_pinned_source'])
        self.assertEqual(observed['declared_runtime_roles']['eom'], dict(declaration='ABSENT'))

    def test_native_eog_and_fim_superset_is_preserved_without_exact_hf_equivalence(self):
        named = dict(model.ACTUAL_PIECES)
        named.update({'<|im_end|>': 30, '<|fim_pad|>': 31, '<|repo_name|>': 32, '<|file_sep|>': 33})
        plan = model.effective_tokens(ready(named))
        before = plan['native_eog_before_override']
        self.assertTrue(all(row in plan['effective_eog'] for row in before))
        self.assertTrue({30, 31, 32, 33, 127957, 127960, 127967}.issubset(
            {row['id'] for row in plan['effective_eog']}))

    def test_existing_automatically_detected_eom_is_not_replaced(self):
        named = dict(model.ACTUAL_PIECES, **{'<|eom_id|>': 20})
        with self.assertRaisesRegex(ValueError, 'existing'):
            model.effective_tokens(ready(named))

    def test_ambiguous_roles_refuse_and_exact_native_harmony_exception_is_preserved(self):
        named = dict(model.ACTUAL_PIECES, **{'<|fim_pad|>': 20, '<PAD>': 21})
        with self.assertRaisesRegex(ValueError, 'ambiguous'):
            model.effective_tokens(ready(named))
        named = dict(model.ACTUAL_PIECES, **{'<|return|>': 20, '<|call|>': 21, '<|end|>': 22})
        plan = model.effective_tokens(ready(named))
        self.assertNotIn(22, [row['id'] for row in plan['effective_eog']])
        self.assertIn(20, [row['id'] for row in plan['effective_eog']])
        self.assertIn(21, [row['id'] for row in plan['effective_eog']])

    def test_actual_print_info_grammar_records_full_raw_binary_hash(self):
        plan = model.effective_tokens(ready())
        raw = b'\xffordinary raw model log\n' + loaded(plan)
        result = model.loaded_tokens(raw, plan)
        self.assertEqual(result['roles'], plan['effective_roles'])
        self.assertEqual(result['eog'], plan['effective_eog'])
        self.assertEqual(result['original_log_sha256'], sha256(raw).hexdigest())
        self.assertEqual(result['original_log_bytes'], len(raw))

    def test_raw_dump_missing_duplicate_and_foreign_loaded_roles_are_refused(self):
        plan = model.effective_tokens(ready())
        correct = loaded(plan)
        for raw in (
            b'llama_model_loader: - kv tokenizer.ggml.eom_token_id = 127967\n',
            correct.replace(b"print_info: EOM token = 127967 '<|extra_5|>'\n", b''),
            correct + b"print_info: EOS token = 127960 '<|eos|>'\n",
            correct + b"print_info: EOG token = 127960 '<|eos|>'\n",
            correct + b"print_info: EOG token = 3 '$'\n",
            correct.replace(b"EOT token = 127960", b"EOT token = 127967"),
            correct.replace(b"EOM token = 127967 '<|extra_5|>'", b"EOM token = 127967 '\xff'"),
        ):
            with self.subTest(raw_tail=raw[-80:]):
                with self.assertRaises((ValueError, UnicodeError)):
                    model.loaded_tokens(raw, plan)

    def test_partial_forged_or_untyped_scan_receipts_are_refused(self):
        for field, value in (('complete', False), ('entries', True),
                             ('unique_effective_pieces', 128166),
                             ('native_rules_commit', '0' * 40)):
            with self.subTest(field=field):
                observed = ready()
                observed['complete_vocabulary_scan'][field] = value
                with self.assertRaises(ValueError):
                    model.admit(observed)
        observed = ready()
        observed['raw_special_token_ids'].pop()
        with self.assertRaises(ValueError):
            model.admit(observed)
        observed = ready()
        observed['complete_vocabulary_scan']['arrays']['tokenizer.ggml.tokens']['raw_values_sha256'] = '0' * 64
        with self.assertRaises(ValueError):
            model.admit(observed)

    def test_inspect_uses_same_borrowed_reader_and_restores_after_success(self):
        stream = io.BytesIO(b'inert boundary only')
        observed, scan = header(), complete_scan()
        with mock.patch.object(model.inert, 'inspect', return_value=observed) as parse, \
             mock.patch.object(model, 'scan_vocabulary', return_value=scan) as classify:
            result = model.inspect(stream, model.MODEL_BYTES)
        self.assertIs(parse.call_args.args[0], stream)
        self.assertIs(classify.call_args.args[0], stream)
        self.assertEqual(result['complete_vocabulary_scan'], scan)
        self.assertEqual(stream.tell(), 0)
        self.assertFalse(stream.closed)

    def test_inspect_original_failure_survives_late_rewind_and_final_cancellation(self):
        first = OSError('original parser failure')
        class Broken(io.BytesIO):
            def seek(self, *args):
                raise OSError('late borrowed rewind')
        stream = Broken(b'fixture')
        with mock.patch.object(model.inert, 'inspect', side_effect=first):
            with self.assertRaises(OSError) as caught:
                model.inspect(stream, model.MODEL_BYTES)
        self.assertIs(caught.exception, first)
        self.assertTrue(any('late borrowed rewind' in note for note in first.__notes__))
        self.assertFalse(stream.closed)
        stream = io.BytesIO(b'fixture')
        state = {'late': False}
        original = model.admit
        def admitted(value):
            result = original(value)
            state['late'] = True
            return result
        with mock.patch.object(model.inert, 'inspect', return_value=header()), \
             mock.patch.object(model, 'scan_vocabulary', return_value=complete_scan()), \
             mock.patch.object(model, 'admit', side_effect=admitted):
            with self.assertRaises(InterruptedError):
                model.inspect(stream, model.MODEL_BYTES, cancelled=lambda: state['late'])
        self.assertEqual(stream.tell(), 0)
        self.assertFalse(stream.closed)


if __name__ == '__main__':
    unittest.main()
