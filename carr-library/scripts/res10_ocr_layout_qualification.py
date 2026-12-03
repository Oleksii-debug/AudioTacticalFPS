"""Offline synthetic OCR quality probe; not a full application acceptance gate."""
import argparse
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic
import unicodedata
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from carr_library.extract.pinned_tessdata import stage_pinned_models

LINES = {
    'ukr': ['Ґанок і ґрунт — це різні слова.', 'Їжак, єдність, п’ять, об’єкт.',
            'Українська мова має свою абетку.', 'Цитата зберігає точний текст.'],
    'slk': ['Ľúbim čerešne, kôň a mäkký syr.', 'Šťastný človek číta dlhé vety.',
            'Žltý kvet, päť, ôsmy, ďateľ.', 'Presná citácia zostáva zachovaná.'],
    'eng': ['The source contains an exact citation.', 'A revised edition retains its identity.',
            'A reader can verify the original text.', 'The document contains four distinct lines.'],
}


def normalized(text):
    return ' '.join(unicodedata.normalize('NFC', text).split())


def edits(a, b):
    row = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        new = [i]
        for j, cb in enumerate(b, 1):
            new.append(min(new[-1] + 1, row[j] + 1, row[j-1] + (ca != cb)))
        row = new
    return row[-1]


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def run(root, font):
    root.mkdir(exist_ok=False)
    report = subprocess.run(['tesseract', '--list-langs'], check=True, capture_output=True,
                            text=True, timeout=30).stdout
    version = subprocess.run(['tesseract', '--version'], check=True, capture_output=True,
                             text=True, timeout=30).stdout.splitlines()[0]
    cases = []

    def raster(name, groups, dpi):
        image = Image.new('L', (2400 if len(groups) > 1 else 1400, 600), 'white')
        draw = ImageDraw.Draw(image)
        for i, group in enumerate(groups):
            for j, line in enumerate(group):
                draw.text((40 + i * 1200, 45 + j * 100), line, font=font, fill=0)
        if dpi == 150:
            image = image.resize((image.width//2, image.height//2)).filter(ImageFilter.GaussianBlur(.7))
        path = root / (name + '.png')
        image.save(path, dpi=(dpi, dpi))
        return path

    for lang, lines in LINES.items():
        for dpi in (300, 150):
            path = raster(f'{lang}-{dpi}', [lines], dpi)
            for choice in (lang, 'ukr+slk+eng', 'eng+slk+ukr'):
                for psm in (3, 6):
                    cases.append((path, lines, choice, psm, dpi))
    path = raster('дві-колонки-ľšč', [LINES['ukr'], LINES['slk']], 300)
    for choice in ('ukr+slk+eng', 'slk+ukr+eng', 'eng+slk+ukr'):
        for psm in (3, 6):
            cases.append((path, LINES['ukr'] + LINES['slk'], choice, psm, 300))

    results = []
    for i, (path, lines, choice, psm, dpi) in enumerate(cases):
        before = sha(path)
        deadline = monotonic() + 30

        def remaining():
            seconds = deadline - monotonic()
            if seconds <= 0:
                raise TimeoutError('OCR deadline')
            return seconds

        with TemporaryDirectory() as tmp:
            args, proof = stage_pinned_models(report, choice, Path(tmp)/'моделі', remaining)
            out = Path(tmp)/'результат'
            subprocess.run(['tesseract', str(path), str(out), '-l', choice, '--dpi', str(dpi),
                            '--psm', str(psm), *args, '-c', 'tessedit_create_txt=1',
                            '-c', 'tessedit_create_tsv=1'], check=True, capture_output=True,
                           timeout=remaining())
            raw = out.with_suffix('.txt').read_text(encoding='utf-8')
            tsv = out.with_suffix('.tsv').read_text(encoding='utf-8')
        words = [r for r in csv.DictReader(StringIO(tsv), delimiter='\t', quoting=csv.QUOTE_NONE)
                 if r['level'] == '5' and r['text']]
        with Image.open(path) as image:
            width, height = image.size
        for word in words:
            x, y, w, h = (int(word[k]) for k in ('left', 'top', 'width', 'height'))
            assert 0 <= x < x+w <= width and 0 <= y < y+h <= height
        assert raw.split() == [part for word in words for part in word['text'].split()]
        assert sha(path) == before
        expected, actual = normalized(' '.join(lines)), normalized(raw)
        (root/f'{i:02}.txt').write_text(raw, encoding='utf-8')
        (root/f'{i:02}.tsv').write_text(tsv, encoding='utf-8')
        results.append(dict(id=i, file=path.name, source_sha256=before, languages=choice,
                            psm=psm, dpi=dpi, expected=expected, actual=actual,
                            edits=edits(expected, actual), characters=len(expected),
                            raw_sha256=sha256(raw.encode()).hexdigest(),
                            tsv_sha256=sha256(tsv.encode()).hexdigest(), model=proof))
    summary = dict(engine=version, cases=len(results), exact=sum(not r['edits'] for r in results),
                   edits=sum(r['edits'] for r in results), characters=sum(r['characters'] for r in results))
    (root/'results.json').write_text(json.dumps(dict(summary=summary, observations=results),
                                                ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(summary))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--font', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    options = parser.parse_args()
    run(options.output, ImageFont.truetype(str(options.font), 44))
