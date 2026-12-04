"""Inert GGUF wire fixtures only; no genuine model/tensor execution."""
from copy import deepcopy
import io
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import res09_translategemma_gguf as subject
import res09_translategemma_protocol as wire


def string(value):
    raw = value.encode('utf-8')
    return struct.pack('<Q', len(raw)) + raw


def scalar(kind, value):
    if kind == 8:
        return string(value)
    return struct.pack('<' + subject.FORMATS[kind], value)


def rows():
    tokens = ['<pad>', '<eos>', '<bos>', '<start_of_turn>', '<end_of_turn>', 'ordinary']
    return [
        ('general.architecture', 8, 'gemma3'),
        ('general.alignment', 4, 32),
        ('gemma3.block_count', 4, 62),
        ('gemma3.context_length', 4, 131072),
        ('tokenizer.ggml.model', 8, 'llama'),
        ('tokenizer.ggml.tokens', 9, (8, tokens)),
        ('tokenizer.ggml.scores', 9, (6, [0.0] * len(tokens))),
        ('tokenizer.ggml.add_space_prefix', 7, 0),
        ('tokenizer.ggml.add_bos_token', 7, 1),
        ('tokenizer.ggml.add_eos_token', 7, 0),
        ('tokenizer.ggml.bos_token_id', 4, 2),
        ('tokenizer.ggml.eos_token_id', 4, 1),
        ('tokenizer.chat_template', 8, '{{ inert_template_never_executed }}'),
    ]


def fixture(entries=None, *, tensor_offset=0, dimension=2):
    entries = rows() if entries is None else entries
    raw = struct.pack('<4sIQQ', b'GGUF', 3, 1, len(entries))
    for name, kind, value in entries:
        raw += string(name) + struct.pack('<I', kind)
        if kind == 9:
            element, values = value
            raw += struct.pack('<IQ', element, len(values))
            if element != 9:
                raw += b''.join(scalar(element, item) for item in values)
        else:
            raw += scalar(kind, value)
    raw += string('token_embd.weight') + struct.pack('<I', dimension)
    raw += struct.pack('<Q', 1) * dimension + struct.pack('<IQ', 0, tensor_offset)
    raw += b'\x00' * (-len(raw) % 32)
    return raw + b'\x00' * 64


def changed(key, kind, value):
    return [(k, kind, value) if k == key else (k, t, v) for k, t, v in rows()]


class TranslateGemmaGgufContracts(unittest.TestCase):
    def test_complete_bounded_header_retains_inert_template_and_control_ids(self):
        raw = fixture()
        stream = io.BytesIO(raw)
        observed = subject.inspect(stream, len(raw))
        self.assertIs(subject.admit(observed), observed)
        self.assertEqual(observed['architecture'], 'gemma3')
        self.assertEqual(observed['vocabulary_size'], 6)
        self.assertEqual(observed['control_ids'], {
            '<bos>': 2, '<eos>': 1, '<start_of_turn>': 3, '<end_of_turn>': 4})
        self.assertEqual(observed['metadata']['tokenizer.chat_template'], '{{ inert_template_never_executed }}')
        self.assertEqual(observed['embedded_template_execution'], 'NEVER')
        self.assertEqual(observed['tensor_execution'], 'NOT_RUN')
        self.assertEqual(stream.tell(), 0)
        self.assertFalse(stream.closed)

    def test_truncation_wrong_version_and_header_budget_refuse(self):
        raw = fixture()
        for invalid in (raw[:12], raw[:24], b'NOPE' + raw[4:],
                        raw[:4] + struct.pack('<I', 2) + raw[8:],
                        raw[:16] + struct.pack('<Q', subject.MAX_KEYS + 1) + raw[24:]):
            with self.subTest(size=len(invalid)), self.assertRaises(ValueError):
                subject.inspect(io.BytesIO(invalid), len(invalid))
        with patch.object(subject, 'MAX_HEADER', 32), self.assertRaises(ValueError):
            subject.inspect(io.BytesIO(raw), len(raw))

    def test_duplicate_metadata_and_control_token_aliases_refuse(self):
        candidates = [
            rows() + [('general.architecture', 8, 'gemma3')],
            changed('tokenizer.ggml.tokens', 9,
                    (8, ['<bos>', '<eos>', '<bos>', '<start_of_turn>', '<end_of_turn>'])),
            changed('tokenizer.ggml.tokens', 9, (4, [1, 2, 3, 4])),
        ]
        for entries in candidates:
            raw = fixture(entries)
            with self.subTest(entries=len(entries)), self.assertRaises(ValueError):
                subject.inspect(io.BytesIO(raw), len(raw))

    def test_incompatible_operands_are_observed_then_refused_before_native_load(self):
        for key, kind, value in (
            ('general.architecture', 8, 'qwen3'),
            ('gemma3.block_count', 4, 34),
            ('gemma3.block_count', 4, 48),
            ('gemma3.context_length', 4, 1024),
            ('tokenizer.ggml.model', 8, 'gpt2'),
            ('tokenizer.ggml.add_space_prefix', 7, 1),
            ('tokenizer.ggml.add_bos_token', 7, 0),
            ('tokenizer.ggml.add_eos_token', 7, 1),
            ('tokenizer.ggml.bos_token_id', 4, 5),
            ('tokenizer.ggml.eos_token_id', 4, 5),
            ('tokenizer.chat_template', 8, ''),
        ):
            raw = fixture(changed(key, kind, value))
            observed = subject.inspect(io.BytesIO(raw), len(raw))
            self.assertEqual(observed['metadata'][key], bool(value) if kind == 7 else value)
            with self.subTest(key=key), self.assertRaises(ValueError):
                subject.admit(observed)

    def test_noncanonical_boolean_nonfinite_and_nested_array_refuse(self):
        candidates = [
            changed('tokenizer.ggml.add_bos_token', 7, 2),
            changed('tokenizer.ggml.scores', 9, (6, [float('nan')])),
            changed('tokenizer.ggml.scores', 9, (9, [[]])),
            rows() + [('empty\x00key', 8, 'value')],
        ]
        for entries in candidates:
            raw = fixture(entries)
            with self.subTest(entries=repr(entries[-1])[:80]), self.assertRaises(ValueError):
                subject.inspect(io.BytesIO(raw), len(raw))
        raw = fixture()
        key = string('tokenizer.ggml.tokens') + struct.pack('<IIQ', 9, 8, 6)
        oversized = raw.replace(key, string('tokenizer.ggml.tokens') +
                                struct.pack('<IIQ', 9, 8, subject.MAX_ARRAY + 1), 1)
        with self.assertRaises(ValueError):
            subject.inspect(io.BytesIO(oversized), len(oversized))

    def test_tensor_directory_alignment_and_payload_bounds_refuse(self):
        for raw in (fixture(tensor_offset=1), fixture(tensor_offset=2**32),
                    fixture(dimension=5), fixture(changed('general.alignment', 4, 3))):
            with self.subTest(size=len(raw)), self.assertRaises(ValueError):
                subject.inspect(io.BytesIO(raw), len(raw))

    def test_cancel_keeps_caller_owned_stream_and_never_evaluates_template(self):
        raw = fixture()
        stream = io.BytesIO(raw)
        checks = 0
        def cancelled():
            nonlocal checks
            checks += 1
            return checks == 9
        with self.assertRaises(InterruptedError):
            subject.inspect(stream, len(raw), cancelled=cancelled)
        self.assertFalse(stream.closed)
        self.assertGreater(stream.tell(), 0)

    def test_tampered_observation_hash_and_control_types_refuse(self):
        raw = fixture()
        observed = subject.inspect(io.BytesIO(raw), len(raw))
        changes = [
            lambda x: x.update(embedded_template_sha256='0' * 64),
            lambda x: x['control_ids'].update({'<bos>': True}),
            lambda x: x.update(vocabulary_size=True),
            lambda x: x.update(add_bos_token=False),
            lambda x: x['metadata'].update({'tokenizer.chat_template': 'replaced'}),
        ]
        for change in changes:
            candidate = deepcopy(observed)
            change(candidate)
            with self.subTest(change=repr(change)), self.assertRaises(ValueError):
                subject.admit(candidate)


if __name__ == '__main__':
    unittest.main()
