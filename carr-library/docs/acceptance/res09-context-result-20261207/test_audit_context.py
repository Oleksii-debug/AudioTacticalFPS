import copy
import json
from pathlib import Path
import unittest
import zipfile
import audit_context as a

ARCHIVE = Path(__file__).with_name('github-actions-artifact-16017859824.zip')

class EvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = ARCHIVE.read_bytes()
        with zipfile.ZipFile(ARCHIVE) as z:
            cls.rows = [a.load(line) for line in z.read('pair/wire.jsonl').splitlines()]
            cls.assets = a.load(z.read('asset-hashes-before.json'))
            cls.firewall = [a.load(z.read(p)) for p in ('firewall-before.json','firewall-after.json','firewall-owned.json','firewall-profiles-before.json','firewall-cleanup.json')]

    def test_exact_archive(self):
        report = a.verify(self.raw)
        self.assertEqual((report['responses'], report['pairs'], report['identical_outputs']), (16,8,4))
        with self.assertRaises(ValueError): a.verify(self.raw + b'X')

    def test_row_mutations(self):
        changes = {'source':'new','source_sha256':'0'*64,'request_sha256':'0'*64,'response_sha256':'0'*64,'translation':'wrong','id':'Q999','direction':'uk-en','arm':'context','background':'new','message_sha256':'0'*64,'prompt_sha256':'short','response_hex':'00'}
        for k,v in changes.items():
            with self.subTest(field=k), self.assertRaises(ValueError):
                rows = copy.deepcopy(self.rows); rows[0][k]=v; a.verify_rows(rows)
        for rows in (self.rows[:-1], self.rows + [self.rows[0]], self.rows[1:]+self.rows[:1]):
            with self.assertRaises(ValueError): a.verify_rows(rows)
        rows = copy.deepcopy(self.rows); rows[1]['prompt_sha256']=rows[0]['prompt_sha256']
        with self.assertRaises(ValueError): a.verify_rows(rows)
        for body in (b'{"translatedText":"x","translatedText":"x"}', b'{"translatedText":NaN}', b'{"translatedText":"x","extra":1}'):
            rows=copy.deepcopy(self.rows); rows[0].update(response_hex=body.hex(),response_sha256=a.digest(body),translation='x')
            with self.assertRaises(ValueError): a.verify_rows(rows)

    def test_assets(self):
        a.verify_assets(self.assets)
        for key,value in (('bytes',0),('sha256','0'*64),('path','wrong')):
            rows=copy.deepcopy(self.assets); rows[0][key]=value
            with self.assertRaises(ValueError): a.verify_assets(rows)
        for rows in (self.assets[:-1], self.assets[:-1]+[self.assets[0]]):
            with self.assertRaises(ValueError): a.verify_assets(rows)

    def test_firewall(self):
        a.verify_firewall(*self.firewall)
        for idx,key in ((0,'status'),(1,'status'),(4,'status')):
            args=copy.deepcopy(self.firewall); args[idx][key]='FAIL'
            with self.assertRaises(ValueError): a.verify_firewall(*args)
        for idx,key in ((0,'programs'),(1,'rules')):
            args=copy.deepcopy(self.firewall); args[idx][key].pop()
            with self.assertRaises(ValueError): a.verify_firewall(*args)
        args=copy.deepcopy(self.firewall); args[2].pop()
        with self.assertRaises(ValueError): a.verify_firewall(*args)
        args=copy.deepcopy(self.firewall); args[3].pop()
        with self.assertRaises(ValueError): a.verify_firewall(*args)
        args=copy.deepcopy(self.firewall); args[1]['programs'].reverse(); a.verify_firewall(*args)

if __name__ == '__main__': unittest.main()
