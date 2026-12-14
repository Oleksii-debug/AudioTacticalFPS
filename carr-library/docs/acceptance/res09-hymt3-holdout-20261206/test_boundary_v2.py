import json
from pathlib import Path
import random
import unittest
from boundary_v2 import sentence_end, split
from sentence_probe import sentence_end as v1_end, split as v1_split

FALSE = (
    ('Fig.', 'Seven shows the result'), ('Eq.', 'Four applies'),
    ('Vol.', 'Two includes this'), ('Jan.', 'Six was recorded'),
    ('Inc.', 'Research division'), ('Ltd.', 'Research division'),
    ('напр.', 'Київ має'), ('див.', 'Розділ нижче'),
    ('обл.', 'Київська область'), ('тис.', 'Гривень'),
    ('“Stop!”', 'she said quietly'), ('«Стій!»', 'сказала вона'),
    ('“Really?”', 'he asked'), ('«Справді?»', '— запитала вона'),
    ('(really?)', 'the report continues'), ('6.', 'грудня було'),
)
TRUE = (
    ('The test passed.', 'Another test starts'),
    ('Перевірку завершено.', 'Наступна перевірка'),
    ('She called out!', 'Everyone listened'),
    ('Він відповів?', 'Ніхто не знав'),
    ('“Done.”', 'The next task starts'),
    ('«Готово!»', 'Наступний етап'),
    ('It was over…', 'A new day'), ('Усе завершено…', 'Новий день'),
)


def fixture(left, right):
    # Force the candidate inside the half-window without treating artificial
    # padding as linguistic quality data.
    prefix = 'x '*140 + left
    return prefix+' '+right+' '+('word '*100), len(prefix)


class BoundaryTest(unittest.TestCase):
    def test_false_preference(self):
        for left,right in FALSE:
            with self.subTest(left=left,right=right):
                value, at = fixture(left,right)
                self.assertEqual(v1_end(value,0,512), at)
                self.assertIsNone(sentence_end(value,0,512))

    def test_true_preference(self):
        for left,right in TRUE:
            with self.subTest(left=left,right=right):
                value, at=fixture(left,right)
                self.assertEqual(v1_end(value,0,512), at)
                self.assertEqual(sentence_end(value,0,512), at)

    def test_beyond_window(self):
        for left,right in (('x'*511+'!', 'she said'), ('x'*511+'!', 'Next sentence')):
            value=left+' '+right
            self.assertEqual(sentence_end(value,0,512), 512 if right[0].isupper() else None)

    def test_historical_reconstruction(self):
        previous=json.loads(Path(__file__).with_name('sentence-probe.json').read_text(encoding='utf-8'))
        audit=json.loads(Path(__file__).with_name('audit.json').read_text(encoding='utf-8'))
        for direction,row in previous.items():
            with self.subTest(direction=direction):
                # Reconstruction from already retained request texts, not a
                # claim to independently possess the original installed ZIP.
                value=' '.join(row['new_requests'])
                historical=[p['source'] for p in audit['pairs'] if p['direction']==direction][3:]
                self.assertEqual([p for p in split(value,None) if p.strip()],historical)
                self.assertEqual(split(value,None),v1_split(value,False))
                self.assertEqual([p for p in split(value) if p.strip()],row['new_requests'])

    def test_unicode_properties(self):
        rng=random.Random(92127)
        for i in range(600):
            value=''.join(rng.choices('abCDEабВГїє🙂 .!?,\n\r\t\u00a0«»',k=rng.randint(1,1800)))
            with self.subTest(i=i):
                parts=split(value)
                self.assertEqual(''.join(parts),value)
                self.assertTrue(all(0<len(p.encode('utf-8'))<=512 for p in parts))
                self.assertEqual(split(value,None),v1_split(value,False))

if __name__=='__main__': unittest.main()
