"""Small actual-byte/file contracts; --tensor additionally uses real CPU torch."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE_BLOB = "eed0db4979cf0a265cd58a6bcc2b66a1c0eda5d4"
SOURCE = Path(__file__).with_name("verify_acestep_loaded_values.py")
raw_source = SOURCE.read_bytes()
assert hashlib.sha1(b"blob " + str(len(raw_source)).encode("ascii") + b"\0" + raw_source).hexdigest() == SOURCE_BLOB
spec = importlib.util.spec_from_file_location("_ace_value_proof_contract", SOURCE)
PROOF = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = PROOF
spec.loader.exec_module(PROOF)


class BytesView:
    """Explicit inert stand-in for block/state mechanics, never a model proof."""
    def __init__(self, raw, shape):
        self.raw, self.shape, self.version = bytearray(raw), tuple(shape), 0
        self.reads, self.callback = 0, None

    def stamp(self):
        return (id(self), self.shape, len(self.raw), self.version)

    def read(self, offset, length):
        self.reads += 1
        result = bytes(self.raw[offset:offset + length])
        if self.callback:
            self.callback(self, offset, length, self.reads)
        return result


def expected_for(raw, header_raw, count):
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
            "tensor_count": count, "header_sha256": hashlib.sha256(header_raw).hexdigest()}


def checkpoint(directory, rows=None, *, name="model.safetensors", header=None, payload=None):
    """Create real tiny safetensors-shaped bytes; no pickle or tensor loader."""
    if rows is None:
        rows = {"weight": ([4], [0x0000, 0x3F80, 0xBF80, 0x0080])}
    if header is None:
        header, values, cursor = {"__metadata__": {"format": "pt"}}, [], 0
        for key, (shape, words) in rows.items():
            block = struct.pack("<" + "H" * len(words), *words)
            header[key] = {"dtype": "BF16", "shape": shape,
                           "data_offsets": [cursor, cursor + len(block)]}
            values.append(block)
            cursor += len(block)
        payload = b"".join(values)
    header_raw = header if isinstance(header, bytes) else json.dumps(header, separators=(",", ":")).encode("ascii")
    raw = struct.pack("<Q", len(header_raw)) + header_raw + payload
    path = directory / name
    path.write_bytes(raw)
    keys = len(json.loads(header_raw)) - int("__metadata__" in json.loads(header_raw))
    authority = expected_for(raw, header_raw, keys)
    return path, authority


def view_from_words(words, shape):
    # Independent byte construction, not the production widening helper.
    raw = b"".join(struct.pack("<I", word << 16) for word in words)
    return BytesView(raw, shape)


class FileValueContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="ace-value-contract-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve(strict=True)

    def fixed(self):
        path, expected = checkpoint(self.root)
        view = view_from_words([0x0000, 0x3F80, 0xBF80, 0x0080], (4,))
        return path, expected, view

    def test_bit_widening_preserves_signed_zero_subnormal_normal_and_extremes(self):
        words = [0x0000, 0x8000, 0x0001, 0x007F, 0x0080, 0x3F80,
                 0xBF80, 0x7F7F, 0xFF7F]
        raw = struct.pack("<" + "H" * len(words), *words)
        expected = b"".join(struct.pack("<I", value << 16) for value in words)
        self.assertEqual(PROOF.widen_finite_bf16(raw), expected)

    def test_all_finite_bf16_bit_patterns_have_exact_independent_widening(self):
        for start in range(0, 65536, 4096):
            words = [v for v in range(start, start + 4096) if v & 0x7F80 != 0x7F80]
            raw = struct.pack("<" + "H" * len(words), *words)
            expected = b"".join(struct.pack("<I", value << 16) for value in words)
            self.assertEqual(PROOF.widen_finite_bf16(raw), expected)

    def test_nonfinite_bf16_is_refused_without_normalization(self):
        for word in (0x7F80, 0xFF80, 0x7F81, 0x7FC0, 0xFFFF):
            with self.subTest(word=word), self.assertRaisesRegex(ValueError, "nonfinite"):
                PROOF.widen_finite_bf16(struct.pack("<HHH", 0x0000, word, 0x3F80))

    def test_odd_oversized_and_nonbytes_blocks_refuse(self):
        for raw in (b"x", bytes(PROOF.CHECKPOINT_BLOCK_BYTES + 2), bytearray(2), "00"):
            with self.subTest(kind=type(raw).__name__), self.assertRaises(ValueError):
                PROOF.widen_finite_bf16(raw)

    def test_real_small_checkpoint_matches_all_values_and_is_unchanged(self):
        path, expected, view = self.fixed()
        before = path.read_bytes()
        result = PROOF.compare_checkpoint(path, expected, {"weight": view})
        self.assertEqual(result["status"], "OBSERVED")
        self.assertEqual(result["value_identity"], "EXACT")
        self.assertEqual(result["matching_tensors"], 1)
        self.assertTrue(result["checkpoint_unchanged"])
        self.assertTrue(result["loaded_state_unchanged"])
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(result["tensors"]["weight"]["expected_f32_sha256"],
                         result["tensors"]["weight"]["loaded_f32_sha256"])
        self.assertGreaterEqual(view.reads, 2)

    def test_multikey_scalar_empty_and_multiple_blocks_are_all_compared(self):
        words = [0x3F80, 0xBF80] * (PROOF.BLOCK_ELEMENTS + 3)
        rows = {"scalar": ([], [0x3F00]), "empty": ([0], []), "matrix": ([2, len(words) // 2], words)}
        path, expected = checkpoint(self.root, rows)
        views = {key: view_from_words(values, shape) for key, (shape, values) in rows.items()}
        result = PROOF.compare_checkpoint(path, expected, views)
        self.assertEqual(result["tensor_count"], 3)
        self.assertEqual(result["matching_tensors"], 3)
        self.assertEqual(result["tensors"]["empty"]["loaded_f32_sha256"], hashlib.sha256(b"").hexdigest())
        self.assertGreaterEqual(views["matrix"].reads, 6)

    def test_single_float32_low_bit_change_is_a_real_value_mismatch(self):
        path, expected, view = self.fixed()
        view.raw[4] ^= 1
        result = PROOF.compare_checkpoint(path, expected, {"weight": view})
        row = result["tensors"]["weight"]
        self.assertEqual(result["value_identity"], "MISMATCH")
        self.assertEqual(result["matching_tensors"], 0)
        self.assertFalse(row["equal"])
        self.assertEqual(row["first_mismatches"], [
            {"element": 1, "expected_f32le": "0000803f", "actual_f32le": "0100803f"}])

    def test_dense_mismatch_report_is_bounded_but_full_hashes_cover_all_bytes(self):
        count = 2 * PROOF.BLOCK_ELEMENTS + 7
        words = [0x3F80] * count
        path, expected = checkpoint(self.root, {"w": ([count], words)})
        view = BytesView(bytes(4 * count), (count,))
        result = PROOF.compare_checkpoint(path, expected, {"w": view})
        row = result["tensors"]["w"]
        self.assertEqual(row["different_blocks"], 3)
        self.assertEqual(len(row["first_mismatches"]), 4)
        self.assertEqual(row["loaded_f32_sha256"], hashlib.sha256(bytes(4 * count)).hexdigest())
        self.assertEqual(row["expected_f32_sha256"], hashlib.sha256(b"\0\0\x80\x3f" * count).hexdigest())
        self.assertLess(len(json.dumps(result)), 4096)

    def test_wrong_original_whole_digest_refuses_before_reading_model_values(self):
        path, expected, view = self.fixed()
        expected["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "original checkpoint bytes"):
            PROOF.compare_checkpoint(path, expected, {"weight": view})
        self.assertEqual(view.reads, 0)

    def test_wrong_original_header_digest_refuses(self):
        path, expected, view = self.fixed()
        expected["header_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "header differs"):
            PROOF.compare_checkpoint(path, expected, {"weight": view})
        self.assertEqual(view.reads, 0)

    def test_missing_or_extra_loaded_key_refuses(self):
        path, expected, view = self.fixed()
        for views in ({}, {"weight": view, "extra": view}):
            with self.subTest(keys=list(views)), self.assertRaisesRegex(ValueError, "keys"):
                PROOF.compare_checkpoint(path, expected, views)

    def test_same_bytes_with_wrong_loaded_shape_refuses(self):
        path, expected, view = self.fixed()
        view.shape = (2, 2)
        with self.assertRaisesRegex(ValueError, "shapes"):
            PROOF.compare_checkpoint(path, expected, {"weight": view})

    def test_duplicate_serialized_header_key_refuses(self):
        header = b'{"w":{"dtype":"BF16","shape":[1],"data_offsets":[0,2]},"w":{"dtype":"BF16","shape":[1],"data_offsets":[0,2]}}'
        path, expected = checkpoint(self.root, header=header, payload=b"\0\0")
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            PROOF.compare_checkpoint(path, expected, {"w": view_from_words([0], (1,))})

    def test_rehashed_overlap_gap_and_trailing_bytes_still_refuse(self):
        variants = [
            ({"a": {"dtype": "BF16", "shape": [1], "data_offsets": [0, 2]},
              "b": {"dtype": "BF16", "shape": [1], "data_offsets": [0, 2]}}, b"\0" * 4),
            ({"a": {"dtype": "BF16", "shape": [1], "data_offsets": [2, 4]}}, b"\0" * 4),
            ({"a": {"dtype": "BF16", "shape": [1], "data_offsets": [0, 2]}}, b"\0" * 4)]
        for index, (header, payload) in enumerate(variants):
            path, expected = checkpoint(self.root, name=str(index) + ".safetensors", header=header, payload=payload)
            views = {key: view_from_words([0], (1,)) for key in header}
            with self.subTest(index=index), self.assertRaisesRegex(ValueError, "ranges|trailing"):
                PROOF.compare_checkpoint(path, expected, views)

    def test_rehashed_foreign_dtype_or_extra_header_field_refuses(self):
        for index, item in enumerate([
            {"dtype": "F16", "shape": [1], "data_offsets": [0, 2]},
            {"dtype": "BF16", "shape": [1], "data_offsets": [0, 2], "offset": 0}]):
            path, expected = checkpoint(self.root, name=str(index) + ".safetensors",
                                        header={"w": item}, payload=b"\0\0")
            with self.subTest(index=index), self.assertRaisesRegex(ValueError, "BF16 checkpoint"):
                PROOF.compare_checkpoint(path, expected, {"w": view_from_words([0], (1,))})

    def test_original_header_tensor_count_is_independent(self):
        path, expected, view = self.fixed()
        expected["tensor_count"] = 2
        with self.assertRaisesRegex(ValueError, "tensor count"):
            PROOF.compare_checkpoint(path, expected, {"weight": view})

    def test_incomplete_loaded_block_refuses(self):
        path, expected, view = self.fixed()
        original = view.read
        view.read = lambda offset, length: original(offset, length)[:-1]
        with self.assertRaisesRegex(ValueError, "incomplete"):
            PROOF.compare_checkpoint(path, expected, {"weight": view})

    def test_actual_checkpoint_mutation_is_refused_or_os_prevented(self):
        path, expected, view = self.fixed()
        before, blocked = path.read_bytes(), []
        def mutate(_view, _offset, _length, count):
            if count == 1:
                changed = before[:-1] + bytes([before[-1] ^ 1])
                try:
                    path.write_bytes(changed)
                except PermissionError:
                    blocked.append(True)
        view.callback = mutate
        try:
            result = PROOF.compare_checkpoint(path, expected, {"weight": view})
        except ValueError:
            self.assertFalse(blocked)
            self.assertNotEqual(path.read_bytes(), before)
        else:
            self.assertEqual(blocked, [True])
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(result["value_identity"], "EXACT")

    def test_same_size_real_overwrite_with_frozen_metadata_requires_fresh_fd_hash(self):
        path, expected, view = self.fixed()
        original = path.read_bytes()
        snapshot = PROOF.file_stamp(path.stat())
        changed = original[:-1] + bytes([original[-1] ^ 1])
        mutated = []
        def mutate(_view, _offset, _length, count):
            if count == 1:
                path.write_bytes(changed)
                mutated.append(True)
        view.callback = mutate
        # Actual bytes change on the same ordinary file. Freeze only the
        # metadata observation to reproduce the observed Windows boundary:
        # the final proof must come from a fresh read of the held fd.
        with patch.object(PROOF, "file_stamp", return_value=snapshot):
            with self.assertRaisesRegex(ValueError, "original checkpoint bytes"):
                PROOF.compare_checkpoint(path, expected, {"weight": view})
        self.assertEqual(mutated, [True])
        self.assertEqual(path.read_bytes(), changed)

    def test_actual_checkpoint_path_replacement_is_refused_or_os_prevented(self):
        path, expected, view = self.fixed()
        before, blocked = path.read_bytes(), []
        replacement = self.root / "replacement.safetensors"
        replacement.write_bytes(before)
        def replace(_view, _offset, _length, count):
            if count == 1:
                try:
                    os.replace(replacement, path)
                except PermissionError:
                    blocked.append(True)
        view.callback = replace
        try:
            result = PROOF.compare_checkpoint(path, expected, {"weight": view})
        except ValueError:
            self.assertFalse(blocked)
            self.assertFalse(replacement.exists())
        else:
            self.assertEqual(blocked, [True])
            self.assertTrue(replacement.exists())
            self.assertEqual(result["value_identity"], "EXACT")
        self.assertEqual(path.read_bytes(), before)

    def test_changed_loaded_version_refuses_even_if_bytes_match(self):
        path, expected, view = self.fixed()
        view.callback = lambda current, _o, _n, count: setattr(current, "version", count)
        with self.assertRaisesRegex(ValueError, "version changed"):
            PROOF.compare_checkpoint(path, expected, {"weight": view})

    def test_late_raw_model_mutation_is_caught_by_second_complete_read(self):
        path, expected, view = self.fixed()
        def mutate(current, _offset, _length, count):
            if count == 1:
                current.raw[0] ^= 1
        view.callback = mutate
        with self.assertRaisesRegex(ValueError, "complete comparison"):
            PROOF.compare_checkpoint(path, expected, {"weight": view})

    def test_changed_loaded_geometry_refuses(self):
        path, expected, view = self.fixed()
        view.callback = lambda current, _o, _n, _c: setattr(current, "shape", (2, 2))
        with self.assertRaisesRegex(ValueError, "identity or version"):
            PROOF.compare_checkpoint(path, expected, {"weight": view})

    def test_real_hardlinked_checkpoint_is_not_one_original_file(self):
        path, expected, view = self.fixed()
        alias = self.root / "same-file"
        os.link(path, alias)
        with self.assertRaisesRegex(ValueError, "ordinary unlinked"):
            PROOF.compare_checkpoint(path, expected, {"weight": view})
        self.assertEqual(view.reads, 0)

    def test_original_entry_has_no_caller_pin_or_foreign_model_escape(self):
        with self.assertRaisesRegex(ValueError, "roles"):
            PROOF.compare_original_model("foreign", object(), self.root / "not-used")
        for role in ("dit", "text"):
            with self.subTest(role=role), self.assertRaisesRegex(ValueError, "original admitted class"):
                PROOF.compare_original_model(role, object(), self.root / "not-used")


class TorchValueContracts(unittest.TestCase):
    """Only run under the separately admitted actual CPU PyTorch runtime."""
    def setUp(self):
        import torch
        self.torch = torch
        self.temporary = tempfile.TemporaryDirectory(prefix="ace-real-tensor-contract-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve(strict=True)

    def test_all_finite_bf16_values_match_actual_torch_float32_cast_bits(self):
        torch = self.torch
        for start in range(0, 65536, 4096):
            words = [v for v in range(start, start + 4096) if v & 0x7F80 != 0x7F80]
            original = torch.tensor(words, dtype=torch.uint16).view(torch.bfloat16)
            loaded = original.to(torch.float32)
            view = PROOF.TorchView.create(loaded, torch)
            actual = view.read(0, len(words) * 4)
            expected = PROOF.widen_finite_bf16(struct.pack("<" + "H" * len(words), *words))
            self.assertEqual(actual, expected)

    def test_real_registered_parameter_and_persistent_buffer_match_held_file(self):
        torch = self.torch
        model = torch.nn.Module()
        model.register_parameter("weight", torch.nn.Parameter(torch.tensor([1.0, -1.0], dtype=torch.float32)))
        model.register_buffer("bias", torch.tensor([0.5], dtype=torch.float32))
        model.register_buffer("ephemeral", torch.tensor([123.0]), persistent=False)
        model.eval()
        path, expected = checkpoint(self.root, {"weight": ([2], [0x3F80, 0xBF80]), "bias": ([1], [0x3F00])})
        views, _ = PROOF.registered_views(model)
        before = {name: value.stamp() for name, value in views.items()}
        self.assertEqual(set(views), {"weight", "bias"})
        result = PROOF.compare_checkpoint(path, expected, views)
        self.assertEqual(result["value_identity"], "EXACT")
        self.assertEqual(before, {name: value.stamp() for name, value in views.items()})

    def test_real_noncontiguous_and_foreign_dtype_views_refuse_without_copy(self):
        torch = self.torch
        for value in (torch.arange(8, dtype=torch.float32).reshape(2, 4).t(),
                      torch.ones(4, dtype=torch.bfloat16), torch.ones(4, dtype=torch.float64)):
            with self.subTest(dtype=str(value.dtype), strides=value.stride()), self.assertRaises(ValueError):
                PROOF.TorchView.create(value, torch)

    def test_real_tied_registered_keys_are_each_compared(self):
        torch = self.torch
        model = torch.nn.Module()
        weight = torch.nn.Parameter(torch.tensor([1.0, -1.0]))
        model.register_parameter("first", weight)
        model.register_parameter("second", weight)
        model.eval()
        path, expected = checkpoint(self.root, {"first": ([2], [0x3F80, 0xBF80]),
                                                "second": ([2], [0x3F80, 0xBF80])})
        views, _ = PROOF.registered_views(model)
        self.assertEqual(views["first"].stamp()[0], views["second"].stamp()[0])
        result = PROOF.compare_checkpoint(path, expected, views)
        self.assertEqual(result["matching_tensors"], 2)
        self.assertEqual(PROOF.storage_alias_groups(views), [{
            "keys": ["first", "second"],
            "regions": [{"key": "first", "byte_offset": 0, "bytes": 8},
                        {"key": "second", "byte_offset": 0, "bytes": 8}]}])

    def test_real_model_hooks_are_not_called_and_training_mode_refuses(self):
        torch = self.torch
        model = torch.nn.Linear(2, 2, bias=False)
        def forbidden(*_a, **_k):
            raise AssertionError("No state_dict hook may run.")
        model.state_dict = forbidden
        model.eval()
        views, _ = PROOF.registered_views(model)
        self.assertEqual(set(views), {"weight"})
        model.train()
        with self.assertRaisesRegex(ValueError, "evaluation"):
            PROOF.registered_views(model)

    def test_real_tensor_single_bit_mismatch_preserves_value_and_version(self):
        torch = self.torch
        values = torch.tensor([1.0, -1.0], dtype=torch.float32)
        bits = values.view(torch.int32)
        bits[0] = bits[0] + 1
        view = PROOF.TorchView.create(values, torch)
        before = view.stamp()
        path, expected = checkpoint(self.root, {"weight": ([2], [0x3F80, 0xBF80])})
        result = PROOF.compare_checkpoint(path, expected, {"weight": view})
        self.assertEqual(result["value_identity"], "MISMATCH")
        self.assertEqual(result["tensors"]["weight"]["first_mismatches"][0]["element"], 0)
        self.assertEqual(view.stamp(), before)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tensor", action="store_true")
    args = parser.parse_args()
    selected = TorchValueContracts if args.tensor else FileValueContracts
    expected = 6 if args.tensor else 25
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(selected)
    require_count = suite.countTestCases()
    if require_count != expected:
        raise RuntimeError("The complete source contract count changed: " + str(require_count))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if (not result.wasSuccessful() or result.testsRun != expected or result.skipped
            or result.expectedFailures or result.unexpectedSuccesses):
        raise SystemExit(1)
    print(json.dumps({"status": "PASS", "contracts": expected,
                      "scope": "ACTUAL_SMALL_CPU_TENSORS" if args.tensor else "ACTUAL_INERT_BYTES_AND_FILES",
                      "native_model_values": "NOT_RUN", "source_blob": SOURCE_BLOB}, sort_keys=True))


if __name__ == "__main__":
    main()
