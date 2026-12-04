"""Complete inert GGUF/EOG contracts; synthetic metadata, never tensor execution."""
from copy import deepcopy
import io
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import res09_hymt2_gguf as subject
import res09_hymt2_protocol as wire

TEMPLATE = (ROOT / 'packaging/hymt2-qualification/originals/hf/base/chat_template.jinja').read_text(
    encoding='utf-8')


def string(value):
    raw = value.encode('utf-8')
    return struct.pack('<Q', len(raw)) + raw


def scalar(kind, value):
    return string(value) if kind == 8 else struct.pack('<' + subject.FORMATS[kind], value)


def rows(*, complete=False):
    tokens = ['<|startoftext|>', '<|eos|>', '<|extra_0|>', '<|extra_4|>',
              '<|endoftext|>', '<|extra_5|>']
    if complete:
        tokens = ['ordinary-' + str(i) for i in range(128167)]
        for piece, token in subject.ACTUAL_PIECES.items():
            tokens[token] = piece
        tokens[3] = '$'  # Actual raw artifact EOS; this payload remains synthetic.
    return [
        ('general.architecture', 8, 'hunyuan-dense'), ('general.file_type', 4, 7),
        ('general.alignment', 4, 32), ('hunyuan-dense.block_count', 4, 32),
        ('hunyuan-dense.context_length', 4, 262144),
        ('hunyuan-dense.embedding_length', 4, 4096),
        ('hunyuan-dense.feed_forward_length', 4, 14336),
        ('hunyuan-dense.attention.head_count', 4, 32),
        ('hunyuan-dense.attention.head_count_kv', 4, 8),
        ('tokenizer.ggml.model', 8, 'gpt2'),
        ('tokenizer.ggml.tokens', 9, (8, tokens)),
        ('tokenizer.ggml.add_bos_token', 7, 0),
        ('tokenizer.ggml.add_eos_token', 7, 0),
        ('tokenizer.ggml.bos_token_id', 4, 127958 if complete else 0),
        ('tokenizer.ggml.eos_token_id', 4, 3 if complete else 1),
        ('tokenizer.ggml.eot_token_id', 4, 127960 if complete else 1),
        ('tokenizer.chat_template', 8, TEMPLATE),
    ]


def fixture(entries=None, *, complete=False, tensor_offset=0, dimension=2):
    entries = rows(complete=complete) if entries is None else entries
    names = ['token_embd.weight']
    if complete:
        names.extend('blk.' + str(i) + '.attn_' + role + suffix + '.weight'
                     for i in range(32)
                     for roles, suffix in (('qk', '_norm'), ('kv', ''))
                     for role in roles)
    blocks = [struct.pack('<4sIQQ', b'GGUF', 3, len(names), len(entries))]
    for name, kind, value in entries:
        blocks.append(string(name) + struct.pack('<I', kind))
        if kind == 9:
            element, values = value
            blocks.append(struct.pack('<IQ', element, len(values)))
            if element != 9:
                blocks.extend(scalar(element, item) for item in values)
        else:
            blocks.append(scalar(kind, value))
    for name in names:
        blocks.extend((string(name), struct.pack('<I', dimension),
                       struct.pack('<Q', 1) * dimension, struct.pack('<IQ', 0, tensor_offset)))
    raw = b''.join(blocks)
    # Every payload is explicitly inert zero bytes; this is not a runnable model.
    return raw + b'\0' * (-len(raw) % 32) + b'\0' * 64


def changed(key, kind, value):
    return [(k, kind, value) if k == key else (k, t, v) for k, t, v in rows()]


class HyMT2GgufContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = fixture(complete=True)
        cls.observed = subject.inspect(io.BytesIO(cls.raw), len(cls.raw))

    def test_complete_actual_id_header_is_inert_and_bound_to_original_template(self):
        value = deepcopy(self.observed)
        self.assertIs(subject.admit(value), value)
        self.assertEqual(value['vocabulary_size'], 128167)
        self.assertEqual(value['control_ids'], wire.CONTROL_IDS)
        self.assertEqual(value['declared_runtime_roles'], {
            'bos': {'id': 127958, 'piece': '<|startoftext|>'},
            'eos': {'id': 3, 'piece': '$'},
            'eot': {'id': 127960, 'piece': '<|eos|>'}})
        self.assertEqual(value['metadata']['tokenizer.chat_template'], TEMPLATE)
        self.assertEqual(value['embedded_template_execution'], 'NEVER')
        self.assertEqual(value['tensor_execution'], 'NOT_RUN')
        self.assertEqual(len(value['qk_norm_tensors']), 64)
        self.assertEqual(len(value['kv_tensors']), 64)
        raw = fixture()
        stream = io.BytesIO(raw)
        subject.inspect(stream, len(raw))
        self.assertEqual(stream.tell(), 0)
        self.assertFalse(stream.closed)

    def test_truncation_version_inventory_and_header_allowance_refuse(self):
        raw = fixture()
        for invalid in (raw[:12], raw[:24], b'NOPE' + raw[4:],
                        raw[:4] + struct.pack('<I', 2) + raw[8:],
                        raw[:16] + struct.pack('<Q', subject.MAX_KEYS + 1) + raw[24:]):
            with self.subTest(size=len(invalid)), self.assertRaises(ValueError):
                subject.inspect(io.BytesIO(invalid), len(invalid))
        with patch.object(subject, 'MAX_HEADER', 32), self.assertRaises(ValueError):
            subject.inspect(io.BytesIO(raw), len(raw))

    def test_duplicate_keys_named_tokens_and_wrong_array_types_refuse(self):
        candidates = [
            rows() + [('general.architecture', 8, 'hunyuan-dense')],
            changed('tokenizer.ggml.tokens', 9, (8,
                ['<|eos|>', '<|eos|>', '<|startoftext|>', '<|extra_0|>'])),
            changed('tokenizer.ggml.tokens', 9, (4, [1, 2, 3, 4])),
        ]
        for entries in candidates:
            raw = fixture(entries)
            with self.subTest(entries=len(entries)), self.assertRaises(ValueError):
                subject.inspect(io.BytesIO(raw), len(raw))

    def test_noncanonical_boolean_nonfinite_nested_and_oversize_arrays_refuse(self):
        candidates = [
            changed('tokenizer.ggml.add_bos_token', 7, 2),
            rows() + [('inert_scores', 9, (6, [float('nan')]))],
            rows() + [('inert_nested', 9, (9, [[]]))],
            rows() + [('empty\0key', 8, 'value')],
        ]
        for entries in candidates:
            raw = fixture(entries)
            with self.subTest(last=repr(entries[-1])[:80]), self.assertRaises(ValueError):
                subject.inspect(io.BytesIO(raw), len(raw))
        raw = fixture()
        key = string('tokenizer.ggml.tokens') + struct.pack('<IIQ', 9, 8, 6)
        oversized = raw.replace(key, string('tokenizer.ggml.tokens') +
                                struct.pack('<IIQ', 9, 8, subject.MAX_ARRAY + 1), 1)
        with self.assertRaises(ValueError):
            subject.inspect(io.BytesIO(oversized), len(oversized))

    def test_tensor_directory_alignment_dimensions_and_offsets_are_bounded(self):
        for raw in (fixture(tensor_offset=1), fixture(tensor_offset=2**32),
                    fixture(dimension=5), fixture(changed('general.alignment', 4, 3))):
            with self.subTest(size=len(raw)), self.assertRaises(ValueError):
                subject.inspect(io.BytesIO(raw), len(raw))

    def test_official_architecture_layer_attention_vocabulary_template_and_qk_admission(self):
        changes = [
            ('general.architecture', 'gemma3'), ('general.file_type', 8),
            ('hunyuan-dense.block_count', 31), ('hunyuan-dense.embedding_length', 4095),
            ('hunyuan-dense.feed_forward_length', 14335), ('hunyuan-dense.attention.head_count', 16),
            ('hunyuan-dense.attention.head_count_kv', 4), ('hunyuan-dense.context_length', 2048),
            ('tokenizer.ggml.model', 'llama'), ('tokenizer.ggml.bos_token_id', 127959),
            ('tokenizer.ggml.eos_token_id', 127960), ('tokenizer.ggml.eos_token_id', 127967),
            ('tokenizer.ggml.eot_token_id', 127967), ('tokenizer.chat_template', TEMPLATE + ' '),
            ('tokenizer.ggml.add_bos_token', 0), ('hunyuan-dense.attention.key_length', 127),
        ]
        for key, value in changes:
            candidate = deepcopy(self.observed)
            candidate['metadata'][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                subject.admit(candidate)
        for key in ('qk_norm_tensors', 'kv_tensors'):
            candidate = deepcopy(self.observed)
            candidate[key].pop()
            with self.assertRaises(ValueError):
                subject.admit(candidate)

    def test_tampered_observation_role_and_token_string_bindings_refuse(self):
        changes = [
            lambda x: x.update(embedded_template_sha256='0' * 64),
            lambda x: x['control_ids'].update({'<|extra_0|>': 40}),
            lambda x: x.update(vocabulary_size=True),
            lambda x: x['named_runtime_tokens'].update({'<|extra_5|>': 127966}),
            lambda x: x['declared_runtime_roles']['bos'].update(piece='<|bos|>'),
            lambda x: x['declared_runtime_roles']['eos'].update(id=True),
            lambda x: x['declared_runtime_roles']['eos'].update(piece='ordinary-dollar'),
            lambda x: x['declared_runtime_roles']['eot'].update(piece='<|extra_5|>'),
            lambda x: x['declared_runtime_roles'].pop('eos'),
        ]
        for change in changes:
            candidate = deepcopy(self.observed)
            change(candidate)
            with self.subTest(change=repr(change)), self.assertRaises(ValueError):
                subject.admit(candidate)

    def test_fixed_artifact_eos_only_correction_preserves_original_eot_and_header(self):
        value = deepcopy(self.observed)
        before = deepcopy(value)
        plan = subject.effective_tokens(value)
        self.assertEqual(value, before)
        self.assertEqual(plan['argv_overrides'], ['tokenizer.ggml.eos_token_id=int:127967'])
        self.assertEqual(plan['original_declared_roles'], before['declared_runtime_roles'])
        self.assertEqual(plan['effective_roles'], {
            'bos': {'id': 127958, 'piece': '<|startoftext|>'},
            'eos': {'id': 127967, 'piece': '<|extra_5|>'},
            'eot': {'id': 127960, 'piece': '<|eos|>'}, 'eom': None})
        self.assertEqual(plan['native_eog_before_override'], [
            {'id': 3, 'piece': '$'}, {'id': 127957, 'piece': '<|endoftext|>'},
            {'id': 127960, 'piece': '<|eos|>'}])
        self.assertEqual(plan['effective_eog'], [
            {'id': 127957, 'piece': '<|endoftext|>'}, {'id': 127960, 'piece': '<|eos|>'},
            {'id': 127967, 'piece': '<|extra_5|>'}])
        self.assertEqual(plan['role_correction'], {
            'key': 'tokenizer.ggml.eos_token_id',
            'original_eos': {'id': 3, 'piece': '$'},
            'effective_eos': {'id': 127967, 'piece': '<|extra_5|>'},
            'preserved_eot': {'id': 127960, 'piece': '<|eos|>'},
            'base_config_eos_id': 127960, 'generation_config_eos_ids': [127960, 127967]})
        self.assertIs(plan['header_rewritten'], False)

    def test_absent_changed_or_additional_raw_roles_refuse_instead_of_repair(self):
        for role in ('bos', 'eos', 'eot'):
            value = deepcopy(self.observed)
            del value['metadata'][subject.ROLE_KEYS[role]]
            del value['declared_runtime_roles'][role]
            with self.subTest(missing=role), self.assertRaises(ValueError):
                subject.effective_tokens(value)
        for role, token, piece in (
                ('eos', 127960, '<|eos|>'), ('eos', 127967, '<|extra_5|>'),
                ('eot', 127967, '<|extra_5|>'), ('eot', 127957, '<|endoftext|>'),
                ('eom', 127967, '<|extra_5|>'), ('fim_pad', 127961, '<|pad|>')):
            value = deepcopy(self.observed)
            value['metadata'][subject.ROLE_KEYS[role]] = token
            value['declared_runtime_roles'][role] = {'id': token, 'piece': piece}
            before = deepcopy(value)
            with self.subTest(role=role, token=token), self.assertRaises(ValueError):
                subject.effective_tokens(value)
            self.assertEqual(value, before)

    def test_inconsistent_dollar_eog_and_ambiguous_native_heuristic_are_not_admitted(self):
        value = deepcopy(self.observed)
        value['named_runtime_tokens']['<|im_end|>'] = 3
        with self.assertRaisesRegex(ValueError, 'inconsistent'):
            subject.effective_tokens(value)
        value = deepcopy(self.observed)
        value['named_runtime_tokens'].update({'<|fim_pad|>': 100, '<PAD>': 101})
        with self.assertRaisesRegex(ValueError, 'ambiguous'):
            subject.effective_tokens(value)

    def test_actual_loaded_print_info_roles_and_eog_are_required_including_native_default(self):
        plan = subject.effective_tokens(deepcopy(self.observed))
        lines = ["load: - kv: tokenizer.ggml.eos_token_id = 3",
                 "load: - kv: tokenizer.ggml.eot_token_id = 127960"]
        for role, row in plan['effective_roles'].items():
            if row is not None:
                lines.append("print_info: " + role.upper() + " token = " + str(row['id']) + " '" + row['piece'] + "'")
        lines.extend("print_info: EOG token = " + str(row['id']) + " '" + row['piece'] + "'"
                     for row in plan['effective_eog'])
        raw = ('\n'.join(lines) + '\n').encode('utf-8') + b'debug sampled partial token: \xff\n'
        observed = subject.loaded_tokens(raw, plan)
        self.assertEqual(observed['eog'], plan['effective_eog'])
        self.assertEqual(observed['original_log_sha256'], wire.digest(raw))
        for candidate in (b"load: tokenizer.ggml.eos_token_id=127967\n",
                          raw.replace(b"127967 '<|extra_5|>'", b"127966 '<|extra_4|>'"),
                          raw.replace(b"EOS token = 127967 '<|extra_5|>'", b"EOS token = 3 '$'"),
                          raw.replace(b"EOT token = 127960 '<|eos|>'",
                                      b"EOT token = 127967 '<|extra_5|>'"),
                          raw + b"print_info: EOG token = 3 '$'\n",
                          raw + (lines[-1] + '\n').encode('utf-8'),
                          b'\n'.join(line for line in raw.splitlines() if b"EOG token = 127957 " not in line)):
            with self.subTest(bytes=len(candidate)), self.assertRaises(ValueError):
                subject.loaded_tokens(candidate, plan)

    def test_cancellation_keeps_caller_owned_stream_without_native_or_template_execution(self):
        raw = fixture()
        stream, calls = io.BytesIO(raw), 0
        def cancelled():
            nonlocal calls
            calls += 1
            return calls == 9
        with self.assertRaises(InterruptedError):
            subject.inspect(stream, len(raw), cancelled=cancelled)
        self.assertFalse(stream.closed)
        self.assertGreater(stream.tell(), 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
