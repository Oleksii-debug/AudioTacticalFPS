import base64
import hashlib
from io import BytesIO
import json
import stat
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo
import warnings

import rebuild_pdfium_notice_corpus as r
import verify_pdfium_source_candidate as v


def fixture():
    paths = [v.PREFIX + name for name in v.ROWS]
    paths += [r.ROOT + f'other-{i}.txt' for i in range(19 - len(paths))]
    return {path: ('notice ' + path + '\n').encode() for path in paths}


def archive(entries):
    stream = BytesIO()
    with warnings.catch_warnings(), ZipFile(stream, 'w') as z:
        warnings.simplefilter('ignore', UserWarning)
        for path, body in entries:
            z.writestr(path, body)
    return stream.getvalue()


def expected(raw, bodies):
    wheel = hashlib.sha256(raw).hexdigest()
    rows = [{'path': path, 'bytes': len(body), 'sha256': hashlib.sha256(body).hexdigest(),
             'base64': base64.b64encode(body).decode('ascii')}
            for path, body in sorted(bodies.items())]
    data = (json.dumps({'wheel_sha256': wheel, 'redistribution_clearance': 'NOT_ESTABLISHED',
                        'notices': rows}, indent=2) + '\n').encode()
    return wheel, data


class CorpusReplayTests(unittest.TestCase):
    def setUp(self):
        self.bodies = fixture()
        self.entries = list(self.bodies.items())

    def admit(self, raw, bodies=None):
        wheel, data = expected(raw, self.bodies if bodies is None else bodies)
        with patch.multiple(v, WHEEL=wheel, RETAINED_SHA256=hashlib.sha256(data).hexdigest()):
            return r.rebuild(raw)

    def test_exact_canonical_bytes(self):
        raw = archive(list(reversed(self.entries)))
        self.assertEqual(self.admit(raw), expected(raw, self.bodies)[1])

    def test_unrelated_member_and_explicit_directory(self):
        raw = archive(self.entries + [('unrelated.py', b'never execute'), (r.ROOT, b'')])
        self.assertEqual(self.admit(raw), expected(raw, self.bodies)[1])

    def test_wrong_wheel_hash(self):
        with self.assertRaisesRegex(ValueError, 'wheel identity'):
            r.rebuild(archive(self.entries))

    def test_changed_notice(self):
        raw = archive([(self.entries[0][0], b'changed')] + self.entries[1:])
        with self.assertRaisesRegex(ValueError, 'retained evidence identity'):
            self.admit(raw)

    def test_missing_notice(self):
        with self.assertRaisesRegex(ValueError, 'notice count'):
            self.admit(archive(self.entries[1:]))

    def test_extra_notice(self):
        with self.assertRaisesRegex(ValueError, 'notice count'):
            self.admit(archive(self.entries + [(r.ROOT + 'extra.txt', b'new')]))

    def test_duplicate_and_windows_alias(self):
        name, body = self.entries[0]
        for alias in (name, name.upper(), name + ' ', name.replace('/', '\\'), name.replace('/licenses/', '/licenses/./')):
            with self.subTest(alias=alias), self.assertRaisesRegex(ValueError, 'invalid or duplicate'):
                self.admit(archive(self.entries + [(alias, body)]))

    def test_symlink(self):
        member = ZipInfo(self.entries[0][0])
        member.create_system = 3
        member.external_attr = (stat.S_IFLNK | 0o777) << 16
        with self.assertRaisesRegex(ValueError, 'invalid wheel notice member'):
            self.admit(archive([(member, b'target')] + self.entries[1:]))

    def test_empty_or_oversized_notice(self):
        for bad in (b'', b'x' * (r.MAX_MEMBER + 1)):
            with self.subTest(size=len(bad)), self.assertRaisesRegex(ValueError, 'invalid wheel notice member'):
                self.admit(archive([(self.entries[0][0], bad)] + self.entries[1:]))

    def test_wheel_and_entry_count_limits(self):
        raw = archive(self.entries)
        with patch.object(r, 'MAX_WHEEL', len(raw) - 1), self.assertRaisesRegex(ValueError, 'wheel identity'):
            self.admit(raw)
        with patch.object(r, 'MAX_MEMBERS', len(self.entries) - 1), self.assertRaisesRegex(ValueError, 'too many wheel members'):
            self.admit(raw)


if __name__ == '__main__':
    unittest.main()
