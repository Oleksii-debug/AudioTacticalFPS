"""Fixture-specific review of real MADLAD long documents; never a quality oracle."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import unittest
import zipfile

PINS = {
    'ea96d3c0febc1fa9c2b3482512f31f2861ed02e88355aba2a41ef97fb832d815': 'd809b88a0fb10ad445434c73e93b191e86458d98',
    '9993f176f76bb62a49c01e1748582444dffc0a9eba5d441e11ec1e20616c1043': 'c8eab40a9af5f656c82fb89a4e8d0fec39389756',
}
UNITS = {
    'en-uk': 'The sample contains 17 observations. Kyiv is named in the source; the technical term resonance must remain consistent. ',
    'uk-en': 'Вибірка містить 17 спостережень. Київ названо в джерелі; технічний термін резонанс має залишатися послідовним. ',
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(value):
    return sha256(value.encode('utf-8') if isinstance(value, str) else value).hexdigest()


def boundary(text, left, right):
    state = sha256()
    hits = []
    for i, char in enumerate(text, 1):
        state.update(char.encode('utf-8'))
        if state.hexdigest() == left and digest(text[i:]) == right:
            hits.append(i)
    require(len(hits) == 1, 'missing or ambiguous receipt boundary')
    return hits[0]


def review_long(direction, source, output):
    require(direction in UNITS, 'unsupported fixture direction')
    require(source == UNITS[direction] * 60, 'different frozen long source')
    sentences = re.split(r'(?<=\.)\s+', output.strip())
    require(len(sentences) == 120 and all(x.endswith('.') for x in sentences), 'sentence inventory changed; manual review required')
    first, second = sentences[::2], sentences[1::2]
    require(all(re.findall(r'\d+', s) == ['17'] for s in first), 'observation count changed')
    require(all(not re.search(r'\d', s) for s in second), 'unexpected number in terminology sentence')
    variants = {'observation': dict(Counter(first)), 'terminology': dict(Counter(second))}
    if direction == 'en-uk':
        drift = {'sample_as_collection': sum(s.startswith('Збірка ') for s in first),
                 'consistent_as_unchanging': sum('залишатися незмінним' in s for s in second)}
        target_names = [r'\bКи(?:їв|єва)\b', r'\bрезонанс\b']
    else:
        drift = {'should_instead_of_must_review': sum('should remain consistent' in s for s in second)}
        target_names = [r'\b(?:Kyiv|Kiev)\b', r'\bresonance\b']
    require(all(all(len(re.findall(p, s, re.I)) == 1 for p in target_names) for s in second), 'city or resonance inventory changed')
    return {'source_sha256': digest(source), 'output_sha256': digest(output), 'observation_sentences': len(first),
            'terminology_sentences': len(second), 'variants': variants, 'review_flags': drift,
            'linguistic_quality': 'NOT_CERTIFIED'}


def audit(path):
    pin = digest(Path(path).read_bytes())
    require(pin in PINS, 'archive pin mismatch')
    with zipfile.ZipFile(path) as z:
        require(z.testzip() is None, 'archive CRC')
        require(z.read('product-commit.txt').decode().strip() == PINS[pin], 'product identity')
        runtime = json.loads(z.read('probe/runtime-evidence.json'))
        result = {}
        for direction in UNITS:
            prefix = f'probe/{direction}/'
            docs = json.loads(z.read(prefix + 'structured-translation.json'))['documents']
            prov = json.loads(z.read(prefix + 'translation-provenance.json'))
            row, = [r for r in runtime['directions'] if r['direction'] == direction]
            require(docs[1]['kind'] == 'document' and len(docs) == 2 and len(docs[1]['sections']) == 1, 'long document inventory')
            section = docs[1]['sections'][0]
            chunks = prov['chunks']
            observed = row['observed_response_sha256']
            require([c['response_sha256'] for c in chunks if c['operation_id']] == observed, 'response receipt inventory')
            receipt = chunks[-2:]
            require(all(c['operation_id'] for c in receipt), 'missing long operations')
            cuts = [boundary(section[field], *(c[key] for c in receipt)) for field, key in [('text', 'source_sha256'), ('translated', 'translation_sha256')]]
            report = review_long(direction, section['text'], section['translated'])
            report['long_receipts'] = receipt
            report['source_cut'], report['output_cut'] = cuts
            wrong = []
            for i, s in enumerate(docs[0]['sections']):
                if direction == 'en-uk' and s['kind'] == 'paragraph' and (s['translated'].startswith('Сначала проверь источник.') or 'Термин "резонанс"' in s['translated']):
                    c = chunks[i]
                    require(c['operation_id'] and digest(s['text']) == c['source_sha256'] and digest(s['translated']) == c['translation_sha256'], 'wrong-language receipt mismatch')
                    wrong.append({'section_index': i, 'source': s['text'], 'output': s['translated'], 'receipt': c})
            report['known_wrong_language_sections'] = wrong
            result[direction] = report
        return {'archive_sha256': pin, 'product_sha': PINS[pin], 'directions': result}


class Tests(unittest.TestCase):
    def setUp(self):
        self.source = UNITS['en-uk'] * 60
        self.output = ('Вибірка містить 17 спостережень. Київ названо у джерелі; технічний термін резонанс має залишатися послідовним. ' * 60)

    def test_exact(self):
        self.assertEqual(review_long('en-uk', self.source, self.output)['review_flags'], {'sample_as_collection': 0, 'consistent_as_unchanging': 0})

    def test_count_drifts(self):
        report = review_long('en-uk', self.source, self.output.replace('Вибірка', 'Збірка', 19).replace('послідовним', 'незмінним', 58))
        self.assertEqual(report['review_flags'], {'sample_as_collection': 19, 'consistent_as_unchanging': 58})

    def test_negative_inputs(self):
        for direction, source, output in [
            ('en-ru', self.source, self.output), ('en-uk', self.source[:-1], self.output),
            ('en-uk', self.source, self.output[:-120]), ('en-uk', self.source, self.output.replace('17', '18', 1)),
            ('en-uk', self.source, self.output.replace('Київ', 'Львів', 1)), ('en-uk', self.source, self.output.replace('резонанс', 'луна', 1)),
            ('en-uk', self.source, self.output.replace('термін', 'термін 4', 1)), ('en-uk', self.source, self.output.replace('17', '117', 1)),
        ]:
            with self.subTest(direction=direction, output=output[:120]):
                with self.assertRaises(ValueError):
                    review_long(direction, source, output)

    def test_unicode_boundary(self):
        self.assertEqual(boundary('Київ🇺🇦резонанс', digest('Київ🇺🇦'), digest('резонанс')), 6)
        for a, b in [('x', digest('резонанс')), (digest('Київ🇺🇦'), 'x')]:
            with self.assertRaises(ValueError):
                boundary('Київ🇺🇦резонанс', a, b)

    def test_reverse(self):
        report = review_long('uk-en', UNITS['uk-en'] * 60, UNITS['en-uk'].replace('must', 'should') * 60)
        self.assertEqual(report['review_flags']['should_instead_of_must_review'], 60)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archives', type=Path, nargs='*')
    parser.add_argument('--self-test', action='store_true')
    args = parser.parse_args()
    if args.self_test:
        result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
        if not result.wasSuccessful():
            raise SystemExit(1)
    if args.archives:
        print(json.dumps([audit(p) for p in args.archives], ensure_ascii=False, indent=2))
    elif not args.self_test:
        parser.error('specify archives or --self-test')
