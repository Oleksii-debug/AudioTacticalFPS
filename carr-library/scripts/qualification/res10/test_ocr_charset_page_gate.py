import unittest
from ocr_charset_page_gate import PAGES,TARGET,focus_lines,gate,score,summarize

class PageGate(unittest.TestCase):
    def test_unicode(self):
        self.assertEqual(score('a Ĺ\nŕ','a L\u0301  r\u0301','Ĺŕ')['edits'],0)
    def test_false_missing(self):
        r=score('Ґ ґ Г г','Г ґ Ґ г','Ґґ')
        self.assertEqual(r['glyphs']['Ґ'],dict(expected=1,correct=0,false=1))
        self.assertEqual(r['glyphs']['ґ']['correct'],1)
    def test_insert_empty(self):
        self.assertEqual(score('a','a Ґ','Ґ')['glyphs']['Ґ']['false'],1)
        self.assertEqual(score('Ґ','','Ґ')['glyphs']['Ґ']['correct'],0)
    def test_gate(self):
        old=summarize([score('Ґ ґ Г','Г г Г','Ґґ')],'Ґґ')
        good=summarize([score('Ґ ґ Г','Ґ ґ Г','Ґґ')],'Ґґ')
        bad=summarize([score('Ґ ґ Г','Ґ ґ Ґ','Ґґ')],'Ґґ')
        self.assertTrue(gate(old,good))
        self.assertFalse(gate(old,bad))
        self.assertFalse(gate(old,old))
        with self.assertRaises(ValueError):
            gate(old,summarize([score('Ґ ґ','Ґ ґ','Ґґ')],'Ґґ'))
    def test_focus(self):
        lines=focus_lines()
        self.assertEqual(len(lines),128)
        self.assertEqual(len(set(lines)),128)
        for p,n in zip(lines[::2],lines[1::2]):
            self.assertEqual(p.replace('Ґ','Г',1),n)
            self.assertEqual(p.count('Ґ'),1)
        self.assertFalse(set(lines)&{x for page in PAGES['ukr'] for x in page})
    def test_coverage(self):
        for lang,pages in PAGES.items():
            for glyph in TARGET[lang]:
                self.assertIn(glyph,'\n'.join(x for p in pages for x in p))
            self.assertTrue(any(not any(g in x for g in TARGET[lang]) for p in pages for x in p))
