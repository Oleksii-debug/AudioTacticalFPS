import hashlib
import unittest
from collections import Counter
from holdout_corpus import CASES, report

class HoldoutCorpusTest(unittest.TestCase):
    def test_inventory(self):
        rows=report()
        self.assertEqual(len(rows),12)
        self.assertEqual(len({r['id'] for r in rows}),12)
        self.assertEqual(Counter(r['direction'] for r in rows),{'uk-en':6,'en-uk':6})
        self.assertEqual(sum(len(r['source'].encode())>512 for r in rows),4)
        self.assertTrue(all(r['reference'] and r['rubric'] and r['actual_inference']=='NOT_RUN' for r in rows))
        self.assertTrue(all(r['source_sha256']==hashlib.sha256(r['source'].encode()).hexdigest() for r in rows))
    def test_seams_and_request_counts(self):
        rows=report()
        for policy,expected in [('historical',5),('experimental',0)]:
            self.assertEqual(sum(r[policy]['false_seams'] for r in rows),expected)
            self.assertEqual(sum(r[policy]['requests'] for r in rows),18)
    def test_reference_not_in_requests(self):
        # Only source sentences form the candidate input; no reference or rubric leakage.
        rows=report()
        for row,case in zip(rows,CASES):
            self.assertEqual(row['source'],' '.join(case[2]))
            self.assertNotEqual(row['source'],row['reference'])
            self.assertEqual(row['reference'],case[3])

if __name__=='__main__': unittest.main()
