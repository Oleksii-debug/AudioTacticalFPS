import io
import json
from pathlib import Path
import stat
import struct
import tempfile
import unittest
import zipfile
import audit_numpy_native as a


def pe(payload=b'code'):
    raw = bytearray(256 + len(payload))
    raw[:2] = b'MZ'
    struct.pack_into('<I', raw, 60, 64)
    raw[64:68] = b'PE\0\0'
    struct.pack_into('<HH', raw, 68, 0x8664, 1)
    struct.pack_into('<H', raw, 84, 2)
    raw[88:90] = b'\x0b\x02'
    raw[90:95] = b'.text'
    struct.pack_into('<II', raw, 106, len(payload), 256)
    raw[256:] = payload
    return bytes(raw)


def wheel(rows):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as archive:
        for name, data in rows:
            archive.writestr(name, data)
    return out.getvalue()


class AuditTests(unittest.TestCase):
    def test_digest_pin_and_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/'x'; p.write_bytes(b'abc')
            self.assertEqual(a.pinned(p, a.digest(b'abc'), 3), b'abc')
            for sha, limit in [('0'*64, 3), (a.digest(b'abc'), 2)]:
                with self.subTest(sha=sha, limit=limit), self.assertRaises(ValueError):
                    a.pinned(p, sha, limit)

    def test_exact_and_changed_binary(self):
        n = a.report_wheel(wheel([('numpy.libs/a.dll', pe()), ('LICENSE', b'a')]))
        b = a.report_wheel(wheel([('lib/a.dll', pe()), ('LICENSE', b'b')]))
        self.assertTrue(a.compare(n, b)[0]['exact'])
        changed = bytearray(pe()); changed[2] = 1
        c = a.report_wheel(wheel([('lib/a.dll', bytes(changed)), ('LICENSE', b'b')]))
        self.assertFalse(a.compare(n, c)[0]['exact'])
        self.assertTrue(a.compare(n, c)[0]['text_section_equal'])
        d = a.report_wheel(wheel([('lib/a.dll', pe(b'evil')), ('LICENSE', b'b')]))
        self.assertFalse(a.compare(n, d)[0]['text_section_equal'])

    def test_receipt_replay_and_mutation(self):
        name = 'x.dist-info/licenses/LICENSE.txt'
        expected = {name: {'bytes': 1, 'sha256': a.digest(b'a')}}
        self.assertEqual(a.report_wheel(wheel([('a.dll', pe()), (name,b'a')]), expected)['prior_notices_verified'],1)
        for rows in [[('a.dll',pe()),(name,b'b')],[('a.dll',pe()),('LICENSE',b'a')]]:
            with self.subTest(rows=len(rows)), self.assertRaises(ValueError):
                a.report_wheel(wheel(rows),expected)

    def test_unsafe_or_ambiguous_path(self):
        for name in ['../LICENSE','/LICENSE','C:/LICENSE','x\\LICENSE','LICENSE.','license']:
            with self.subTest(name=name), self.assertRaises(ValueError):
                a.report_wheel(wheel([('a.dll',pe()),('LICENSE',b'a'),(name,b'b')]))

    def test_duplicate_path(self):
        with self.assertWarns(UserWarning):
            raw = wheel([('LICENSE',b'a'),('LICENSE',b'b'),('a.dll',pe())])
        with self.assertRaises(ValueError):
            a.report_wheel(raw)

    def test_symlink_notice(self):
        info=zipfile.ZipInfo('LICENSE'); info.create_system=3; info.external_attr=(stat.S_IFLNK|0o777)<<16
        with self.assertRaises(ValueError):
            a.report_wheel(wheel([(info,b'elsewhere'),('a.dll',pe())]))

    def test_pe_rejects_malformed(self):
        for raw in [b'',pe()[:80],pe()[:-1]]:
            with self.subTest(length=len(raw)), self.assertRaises(ValueError):
                a.pe_sections(raw)
        raw=bytearray(pe()); struct.pack_into('<H',raw,68,0x14c)
        with self.assertRaises(ValueError):
            a.pe_sections(bytes(raw))

    def test_missing_inventory(self):
        for rows in [[('LICENSE',b'a')],[('a.dll',pe())]]:
            with self.subTest(rows=rows[0][0]), self.assertRaises(ValueError):
                a.report_wheel(wheel(rows))

    def test_expected_receipt(self):
        records=[{'path':f'p{i}','bytes':1,'sha256':'0'*64} for i in range(20)]
        receipt={'components':[{'name':'numpy','version':'2.4.6','sha256':a.NUMPY,'license_members':records}]}
        self.assertEqual(len(a.expected_notices(json.dumps(receipt))),20)
        records[-1]['path']=records[0]['path']
        with self.assertRaises(ValueError):
            a.expected_notices(json.dumps(receipt))


if __name__ == '__main__':
    unittest.main()
