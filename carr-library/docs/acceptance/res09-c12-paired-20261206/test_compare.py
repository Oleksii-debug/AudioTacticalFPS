import copy
import json
from pathlib import Path
import unittest
from compare import compare, parse_groups, sha, OLD_AUDIT_SHA

class PairedAudit(unittest.TestCase):
    def setUp(self):
        raw=Path('historical-audit.json').read_bytes()
        self.assertEqual(sha(raw), OLD_AUDIT_SHA)
        self.old=json.loads(raw)
        self.groups=Path('current-groups.txt').read_text()
        self.rows=parse_groups(self.groups)
    def test_exact(self):
        r=compare(self.old,self.rows)
        self.assertEqual((r['paired_requests'],r['paired_responses'],r['unique_pairs']),(45,45,13))
        self.assertFalse(r['quality_accepted'])
        self.assertEqual(len(r['reproduced_defects']),9)
    def test_reject_changed_row(self):
        for i in [1,18,19,21,45]:
            for k,v in [(0,'uk-en' if i<=18 else 'en-uk'),(1,'0'*64),(2,'0'*64)]:
                with self.subTest(i=i,k=k):
                    rows=self.rows.copy(); row=list(rows[i]);row[k]=v;rows[i]=tuple(row)
                    with self.assertRaises(ValueError): compare(self.old,rows)
    def test_reject_changed_source(self):
        for i in [0,20,44]:
            with self.subTest(i=i):
                old=copy.deepcopy(self.old);old['pairs'][i]['source']+='!'
                with self.assertRaises(ValueError):compare(old,self.rows)
    def test_duplicate_group(self):
        with self.assertRaises(ValueError):parse_groups(self.groups+self.groups.splitlines()[1]+'\n')
    def test_missing_group(self):
        with self.assertRaises(ValueError):parse_groups('\n'.join(self.groups.splitlines()[:-1]))
    def test_invalid_hash(self):
        with self.assertRaises(ValueError):parse_groups(self.groups.replace(self.rows[1][1],'bad'))
    def test_reject_swapped_ordinals(self):
        rows=self.rows.copy();rows[1],rows[2]=rows[2],rows[1]
        with self.assertRaises(ValueError):compare(self.old,rows)
    def test_reject_changed_historical_id(self):
        self.old['pairs'][0]['id']=2
        with self.assertRaises(ValueError):compare(self.old,self.rows)
if __name__=='__main__':unittest.main()
