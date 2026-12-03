"""Small real NPZ/parser fixtures; no public weights or model inference."""
from contextlib import contextmanager
import io
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import warnings
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import res09_hplt_models as subject


class Vocabulary:
    def __init__(self, values=None):
        self.values = values or ['</s>', '<unk>', '<s>', 'word']
    def get_piece_size(self):
        return len(self.values)
    def id_to_piece(self, index):
        return self.values[index]
    def piece_to_id(self, token):
        return self.values.index(token) if token in self.values else 1
    def eos_id(self):
        return 0
    def unk_id(self):
        return 1
    def bos_id(self):
        return 2


def config():
    return {'type': 'transformer', 'enc-depth': 6, 'dec-depth': 6, 'dim-emb': 512,
            'transformer-heads': 8, 'transformer-decoder-autoreg': 'self-attention',
            'transformer-no-projection': False, 'dim-vocabs': [4, 4],
            'transformer-ffn-activation': 'relu', 'transformer-postprocess-emb': 'd',
            'transformer-preprocess': '', 'transformer-postprocess': 'dan'}


def checkpoint(path, *, transform=None, raw_config=None):
    import numpy as np
    import yaml
    raw = (yaml.safe_dump(config()) if raw_config is None else raw_config).encode('utf-8') + b'\0'
    arrays = {'special:model.yml': np.frombuffer(raw, dtype=np.uint8),
              'Wemb': np.zeros((4, 512), dtype=np.float32)}
    if transform:
        transform(arrays)
    np.savez(path, **arrays)
    return path


def npy_header(descr='<f4', shape=(1,), body=b'\0\0\0\0'):
    raw = repr({'descr': descr, 'fortran_order': False, 'shape': shape}).encode('ascii') + b'\n'
    return b'\x93NUMPY\x01\x00' + struct.pack('<H', len(raw)) + raw + body


class HpltModelContracts(unittest.TestCase):
    def test_real_numeric_checkpoint_uses_explicit_pickle_refusal(self):
        import numpy as np
        with TemporaryDirectory() as temporary:
            path = checkpoint(Path(temporary) / 'small.npz')
            real_load = np.load
            with patch.object(np, 'load', wraps=real_load) as observed:
                result = subject.inspect_checkpoint(path, Vocabulary())
            self.assertEqual(observed.call_args.kwargs, {'allow_pickle': False, 'max_header_size': subject.MAX_HEADER})
            self.assertEqual(result['vocabulary_size'], 4)
            self.assertEqual(result['arrays'], 2)
            self.assertEqual(result['special_ids'], {'eos': 0, 'unknown': 1, 'bos': 2})

    def test_marian_config_byte_order_aliases_use_real_numpy_without_casting(self):
        import numpy as np
        import yaml
        raw_config = yaml.safe_dump(config()).encode('utf-8') + b'\0'
        with TemporaryDirectory() as temporary:
            for descriptor in ('<i1', '>i1', '|i1'):
                with self.subTest(descriptor=descriptor):
                    path = Path(temporary) / ('config-' + str(ord(descriptor[0])) + '.npz')
                    with zipfile.ZipFile(path, 'w') as archive:
                        archive.writestr('special:model.yml.npy', npy_header(
                            descr=descriptor, shape=(len(raw_config),), body=raw_config))
                        archive.writestr('Wemb.npy', npy_header(
                            shape=(4, 512), body=b'\0' * (4 * 512 * 4)))
                    admitted = subject.inspect_archive(path)
                    self.assertEqual(admitted['special:model.yml'],
                        {'shape': (len(raw_config),), 'descr': '|i1', 'payload_bytes': len(raw_config)})
                    with np.load(path, allow_pickle=False, max_header_size=subject.MAX_HEADER) as arrays:
                        self.assertEqual(arrays['special:model.yml'].dtype.str, '|i1')
                        self.assertEqual(arrays['special:model.yml'].tobytes(), raw_config)
                    actual = subject.inspect_checkpoint(path, Vocabulary())
                    self.assertEqual(actual['config'], config())
                    self.assertEqual(actual['config_sha256'], subject.digest(raw_config))
                    self.assertEqual(actual['arrays'], 2)

    def test_config_alias_does_not_admit_other_dtypes_or_tensor_bytes(self):
        bad = [
            ('special:model.yml', '|O', (1,), b'\0' * 8),
            ('special:model.yml', '<i2', (1,), b'\0' * 2),
            ('special:model.yml', '<f4', (1,), b'\0' * 4),
            ('special:model.yml', '|S1', (1,), b'\0'),
            ('special:model.yml', '<U1', (1,), b'\0' * 4),
            ('Wemb', '<i1', (4, 512), b'\0' * (4 * 512)),
        ]
        for name, descriptor, shape, body in bad:
            with self.subTest(name=name, descriptor=descriptor):
                raw = npy_header(descr=descriptor, shape=shape, body=body)
                with self.assertRaisesRegex(ValueError, 'fixed numeric'):
                    subject.array_header(io.BytesIO(raw), len(raw), name)

    def test_object_array_is_rejected_before_numpy_is_called(self):
        import numpy as np
        with TemporaryDirectory() as temporary:
            path = checkpoint(Path(temporary) / 'object.npz',
                transform=lambda arrays: arrays.update(Wemb=np.array([{'do_not_load': True}], dtype=object)))
            with patch.object(np, 'load', side_effect=AssertionError('NumPy must not see an object member')) as loader:
                with self.assertRaisesRegex(ValueError, 'fixed numeric'):
                    subject.inspect_checkpoint(path, Vocabulary())
            loader.assert_not_called()

    def test_array_header_rejects_structured_dtype_overflow_and_trailing_payload(self):
        bad = [
            npy_header(descr=[('object', '|O')]),
            npy_header(shape=(1_000_000, 1_000_000)),
            npy_header(body=b'\0' * 8),
            npy_header(descr='<U1'),
            npy_header(shape=(True,)),
        ]
        for raw in bad:
            with self.subTest(raw=raw[:80]):
                with self.assertRaises(ValueError):
                    subject.array_header(io.BytesIO(raw), len(raw), 'Wemb')

    def test_archive_rejects_duplicate_traversal_and_link_members(self):
        with TemporaryDirectory() as temporary:
            for kind in ('duplicate', 'traversal', 'link'):
                with self.subTest(kind=kind):
                    path = Path(temporary) / (kind + '.npz')
                    with warnings.catch_warnings():
                        warnings.simplefilter('ignore', UserWarning)
                        with zipfile.ZipFile(path, 'w') as archive:
                            archive.writestr('Wemb.npy', npy_header())
                            if kind == 'duplicate':
                                archive.writestr('Wemb.npy', npy_header())
                            elif kind == 'traversal':
                                archive.writestr('../foreign.npy', npy_header())
                            else:
                                member = zipfile.ZipInfo('linked.npy')
                                member.create_system = 3
                                member.external_attr = 0o120777 << 16
                                archive.writestr(member, npy_header())
                    with self.assertRaises(ValueError):
                        subject.inspect_archive(path)

    def test_embedded_yaml_alias_and_wrong_architecture_are_refused(self):
        import yaml
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / 'invalid.npz'
            checkpoint(path, raw_config=yaml.safe_dump(config()) + 'extra: &alias value\nother: *alias\n')
            with self.assertRaisesRegex(ValueError, 'aliases'):
                subject.inspect_checkpoint(path, Vocabulary())
            changed = config()
            changed['enc-depth'] = True
            checkpoint(path, raw_config=yaml.safe_dump(changed))
            with self.assertRaisesRegex(ValueError, 'enc-depth'):
                subject.inspect_checkpoint(path, Vocabulary())

    def test_nonfinite_weights_and_wrong_embedding_ids_are_refused(self):
        import numpy as np
        with TemporaryDirectory() as temporary:
            for kind in ('nan', 'shape'):
                with self.subTest(kind=kind):
                    def change(arrays):
                        if kind == 'nan':
                            arrays['Wemb'][0, 0] = np.nan
                        else:
                            arrays['Wemb'] = np.zeros((5, 512), dtype=np.float32)
                    path = checkpoint(Path(temporary) / (kind + '.npz'), transform=change)
                    with self.assertRaisesRegex(ValueError, 'Nonfinite|embedding'):
                        subject.inspect_checkpoint(path, Vocabulary())

    def test_cancellation_closes_the_real_checkpoint_reader(self):
        with TemporaryDirectory() as temporary:
            path = checkpoint(Path(temporary) / 'cancel.npz')
            calls = 0
            def cancel():
                nonlocal calls
                calls += 1
                return calls >= 3
            with self.assertRaises(InterruptedError):
                subject.inspect_checkpoint(path, Vocabulary(), cancelled=cancel)
            path.rename(path.with_name('closed.npz'))  # Also meaningful on Windows.

    def test_actual_converter_identity_and_parser_retain_source_and_every_token_id(self):
        from ctranslate2.converters import marian
        from ctranslate2.converters.marian import load_vocab
        installed = Path(marian.__file__).read_bytes()
        observed = subject.converter_identity(installed)
        self.assertEqual(observed['converter_git_blob'], subject.CONVERTER_BLOB)
        self.assertEqual(observed['converter_sha256'], subject.digest(installed))
        canonical = installed.replace(b'\r\n', b'\n')
        for ending, raw in (('LF', canonical), ('CRLF', canonical.replace(b'\n', b'\r\n'))):
            with self.subTest(ending=ending):
                actual = subject.converter_identity(raw)
                self.assertEqual(actual['converter_git_blob'], subject.CONVERTER_BLOB)
                self.assertEqual(actual['converter_line_endings'], ending)
                self.assertEqual(actual['converter_sha256'], subject.digest(raw))
        for changed in (canonical + b'# unexpected edit\n',
                        canonical.replace(b'\n', b'\r\n', 1),
                        canonical.replace(b'\n', b'\r', 1)):
            with self.subTest(changed_sha256=subject.digest(changed)), self.assertRaises(ValueError):
                subject.converter_identity(changed)
        values = ['</s>', '<unk>', '<s>', "single'quote", 'colon:token', r'back\slash', '"quoted"']
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / 'vocabulary.yml'
            subject.write_vocabulary(path, values, load_vocab)
            self.assertEqual(load_vocab(str(path)), values)

    def test_vocabulary_mapping_and_parser_disagreement_are_refused(self):
        wrong = Vocabulary(['</s>', '<unk>', '<s>', '<unk>'])
        with self.assertRaises(ValueError):
            subject.vocabulary(wrong)
        with TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(ValueError, 'remap'):
                subject.write_vocabulary(Path(temporary) / 'vocabulary.yml',
                    ['</s>', '<unk>', '<s>', 'word'], lambda _: ['wrong'])

    def test_empty_logs_are_observed_but_not_admitted_as_models(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / 'empty'
            path.touch()
            with self.assertRaises(ValueError):
                subject.file_row(path)
            self.assertEqual(subject.file_row(path, allow_empty=True),
                             {'bytes': 0, 'sha256': subject.digest(b'')})

    def test_existing_conversion_is_never_overwritten(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            sentinel = root / 'keep.txt'
            sentinel.write_bytes(b'preserve')
            with patch.object(subject, 'runtime_info', return_value={}):
                # Existing output refusal precedes any checkpoint or model call.
                with self.assertRaises(FileExistsError):
                    subject.convert_pair(root / 'not-present', root, {'assets': {}})
            self.assertEqual(sentinel.read_bytes(), b'preserve')

    def test_held_scope_rechecks_all_files_and_preserves_the_first_error(self):
        events, primary = [], RuntimeError('original operation failed')
        class Setup:
            def __init__(self):
                self.calls = 0
            def _external(self, root):
                return Path(root)
            def _inventory(self, root, expected):
                events.append('inventory')
            def _hold(self, held, path, row, cancelled):
                self.calls += 1
                events.append('hash-' + path.name)
                if self.calls == 3:
                    raise OSError('posthash failed')
                @contextmanager
                def reader():
                    try:
                        yield
                    finally:
                        events.append('close-' + path.name)
                held.enter_context(reader())
        with TemporaryDirectory() as temporary:
            try:
                with subject.held_inventory(Path(temporary), {'a': {}, 'b': {}}, Setup()):
                    raise primary
            except RuntimeError as actual:
                self.assertIs(actual, primary)
            else:
                self.fail('The primary failure disappeared.')
        self.assertEqual(events.count('hash-b'), 2)
        self.assertEqual(events.count('close-a'), 1)
        self.assertEqual(events.count('close-b'), 2)
        self.assertTrue(any('posthash failed' in note for note in primary.__notes__))


if __name__ == '__main__':
    unittest.main()
