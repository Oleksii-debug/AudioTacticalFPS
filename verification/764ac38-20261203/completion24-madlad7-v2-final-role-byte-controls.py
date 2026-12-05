"""Finite local packaging controls only; no installed result or authority fixture."""
from pathlib import Path
import importlib.util
import json
import tempfile
import unittest

SOURCE = Path(__file__).with_name('pack_installed_evidence_roles.py')
spec = importlib.util.spec_from_file_location('_role_bytes_only', SOURCE)
subject = importlib.util.module_from_spec(spec)
spec.loader.exec_module(subject)


class RoleByteBoundaries(unittest.TestCase):
    def member(self, root, name, raw):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        inputs = subject.Inputs({'original': root})
        self.assertEqual(inputs.read('original', name, subject.identity(raw)), raw)
        return inputs, inputs.member('original', name)

    def test_complete_utf8_bom_crlf_trailing_and_empty_bytes_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for number, raw in enumerate((b'', b'\xef\xbb\xbf{"x": 1.0, "x":2}\r\n\t ',
                                         'Український повний рядок\r\n\x00'.encode('utf-8'))):
                with self.subTest(number=number):
                    inputs, member = self.member(root, str(number) + '.txt', raw)
                    self.assertEqual(member['representation'], 'utf-8')
                    self.assertEqual(subject.decode_member(member), raw)
                    wrapper = subject.serialized_role('full64_source_output', {}, {}, [member])
                    self.assertEqual(subject.decode_member(subject.parsed(wrapper)['members'][0]), raw)
                    self.assertEqual(inputs.verify_after()[0], inputs.verify_after()[1])

    def test_bom_utf16_and_arbitrary_non_utf8_are_full_base64(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for number, raw in enumerate(('Повний журнал\r\n'.encode('utf-16'), b'\xff\x00\x81\xfe\n')):
                with self.subTest(number=number):
                    inputs, member = self.member(root, str(number) + '.log', raw)
                    self.assertEqual(member['representation'], 'base64')
                    self.assertEqual(subject.decode_member(member), raw)
                    self.assertEqual(inputs.cache[('original', str(number) + '.log')], raw)

    def test_real_complete_role_size_refusal_never_truncates_input(self):
        self.assertEqual(subject.MAX_ROLE, 8388608)
        raw = b'x' * subject.MAX_ROLE
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs, member = self.member(root, 'full-large.txt', raw)
            before = subject.identity(raw)
            with self.assertRaisesRegex(ValueError, 'exceeds 8MiB'):
                subject.serialized_role('both_long_source_output', {}, {}, [member])
            self.assertEqual(subject.identity((root / 'full-large.txt').read_bytes()), before)
            self.assertEqual(inputs.cache[('original', 'full-large.txt')], raw)
            self.assertEqual(list(root.iterdir()), [root / 'full-large.txt'])

    def test_real_input_mutation_after_admission_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs, member = self.member(root, 'original.txt', b'original bytes\r\n')
            (root / 'original.txt').write_bytes(b'changed! bytes\r\n')
            with self.assertRaisesRegex(ValueError, 'changed'):
                inputs.verify_after()
            self.assertEqual(subject.decode_member(member), b'original bytes\r\n')

    def test_duplicate_and_nonfinite_control_json_are_refused(self):
        for raw in (b'{"status":"PASS","status":"FAIL"}', b'{"x":NaN}', b'{"x":Infinity}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                subject.parsed(raw)
        self.assertEqual(subject.parsed(b'\xef\xbb\xbf{"kept":1}\r\n'), {'kept': 1})

    def test_path_escape_link_and_changed_member_identity_are_refused(self):
        for name in ('../outside', '/absolute', 'a/../b', 'a//b', 'a\\b', 'C:drive', 'bad\x00name'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                subject.relative(name)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs, member = self.member(root, 'real.txt', b'full original')
            (root / 'link.txt').symlink_to(root / 'real.txt')
            with self.assertRaisesRegex(ValueError, 'Linked'):
                inputs.read('original', 'link.txt')
            altered = dict(member, content='other original')
            with self.assertRaisesRegex(ValueError, 'identity'):
                subject.decode_member(altered)


if __name__ == '__main__':
    unittest.main(verbosity=2)
