import random
import unittest
from sentence_probe import sentence_end, split, run, LIMIT
from test_audit_hymt3 import ARCHIVE
from audit_hymt3 import load_archive


class SentenceProbeTest(unittest.TestCase):
    def test_exact_real_history_and_candidate(self):
        rows = run(load_archive(ARCHIVE))
        self.assertEqual(rows['en-uk']['historical']['mid_sentence_seams'], 11)
        self.assertEqual(rows['uk-en']['historical']['mid_sentence_seams'], 12)
        self.assertEqual(rows['en-uk']['experimental']['mid_sentence_seams'], 0)
        self.assertEqual(rows['uk-en']['experimental']['mid_sentence_seams'], 0)
        self.assertEqual(rows['en-uk']['experimental']['requests'], 15)
        self.assertEqual(rows['uk-en']['experimental']['requests'], 30)

    def test_english_sentence(self):
        text = 'a'*300 + '. ' + 'b'*150 + ' words ' + 'x'*200
        self.assertEqual(split(text, True)[0], 'a'*300+'.')

    def test_ukrainian_quotes(self):
        text = 'а'*140+'!» ' + 'б'*200
        self.assertTrue(split(text, True)[0].endswith('!»'))

    def test_abbreviations(self):
        for short in ('Dr.', 'Prof.', 'e.g.', 'і т.д.', 'ім.', 'А.', 'No.'):
            with self.subTest(short=short):
                value='a'*275+' '+short+' '+ 'b'*240
                self.assertIsNone(sentence_end(value,0,min(len(value),512)))

    def test_decimal(self):
        text='a'*300+' 3.14 '+ 'b'*300
        self.assertIsNone(sentence_end(text,0,512))

    def test_cap_exact(self):
        text='a'*511+'. '+ 'b'*100
        self.assertEqual(len(split(text,True)[0].encode()),512)

    def test_no_sentence_fallback(self):
        text=('word ' * 500).rstrip()
        self.assertEqual(split(text,True),split(text,False))

    def test_long_unbroken_unicode(self):
        for value in ('а'*1000,'🙂'*1000,'x'*1200,' '*1025,'\r\n'*300):
            with self.subTest(value=value[:5]):
                parts=split(value,True)
                self.assertEqual(''.join(parts),value)
                self.assertTrue(all(0 < len(p.encode('utf-8'))<=LIMIT for p in parts))

    def test_whitespace_literal(self):
        value='a'*300+'.\r\n\t  '+ 'b'*300
        parts=split(value,True)
        self.assertEqual(parts[1],'\r\n\t  ')

    def test_deterministic_mixed_fuzz(self):
        rng=random.Random(20261206)
        for i in range(500):
            value=''.join(rng.choices('abcdefабвіїє🙂 .!?,\n\r\t\u00a0«»',k=rng.randint(1,1800)))
            with self.subTest(i=i):
                for policy in (True,False):
                    parts=split(value,policy)
                    self.assertEqual(''.join(parts),value)
                    self.assertTrue(all(0 < len(p.encode('utf-8'))<=LIMIT for p in parts))

    def test_bad_input(self):
        for value in ('',None,42,'x'*2_000_001):
            with self.subTest(type=type(value)):
                with self.assertRaises(ValueError):split(value,True)

if __name__=='__main__':unittest.main()
