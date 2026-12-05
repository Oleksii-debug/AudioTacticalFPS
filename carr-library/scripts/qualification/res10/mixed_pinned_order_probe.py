"""Independent diagnostic of exact pinned Tesseract models; not a product gate."""
import argparse
import hashlib
import itertools
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unicodedata
from PIL import Image, ImageDraw, ImageFont

PINS = {
    'eng': '7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2',
    'ukr': 'd59e53e2bded32f4445f124b4b00240fcac7e8044c003ab822ccb94f0b3db59b',
    'slk': 'fbcc400a9c74c6a13d922fcb1211b655d1b165387b675ed75cd2dbd756b974a5',
}
LINES = (
    'Архів: Ґанок, Євгенія, їжак, Ілля, п’ять, об’єкт.',
    'Výskum: Ľubica, ĺ, ŕ, mäkký, kôň, žĺtok, vŕba, čučoriedka.',
    'Reference: page 17, edition 2026, quoted text and source.',
    'Підпис: ї, є, ґ, і; Ď, Ť, Ň, Ľ; 42, ISBN 1234567890.',
)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def normalized(s):
    return ' '.join(unicodedata.normalize('NFC', s).split())

def distance(a, b):
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        nxt = [i]
        for j, y in enumerate(b, 1):
            nxt.append(min(row[j] + 1, nxt[-1] + 1, row[j-1] + (x != y)))
        row = nxt
    return row[-1]

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--tessdata', type=Path, required=True)
    p.add_argument('--font', type=Path, action='append', required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    hashes = {k: sha(args.tessdata / (k + '.traineddata')) for k in PINS}
    if hashes != PINS:
        raise SystemExit('Exact model hashes required; refusing fallback')
    env = dict(os.environ, OMP_THREAD_LIMIT='1')
    version = subprocess.check_output(['tesseract', '--version'], env=env, text=True)
    reference = normalized('\n'.join(LINES))
    result = {'source_head': '9cdafdf5a218f1dfcb35098cf1c6e500c1fd740d', 'engine': version.splitlines()[0], 'model_sha256': hashes, 'reference': LINES, 'cases': [], 'line_controls': []}
    with tempfile.TemporaryDirectory(prefix='res10-mixed-') as tmp:
        root = Path(tmp) / 'Бібліотека Ľubica'
        root.mkdir()
        for font_path in args.font:
            font = ImageFont.truetype(str(font_path), 38)
            original = Image.new('L', (1600, 360), 255)
            draw = ImageDraw.Draw(original)
            for i, line in enumerate(LINES):
                draw.text((40, 35 + i * 75), line, font=font, fill=0)
            if any(draw.textlength(line, font=font) > 1520 for line in LINES):
                raise ValueError('Fixture would clip a reference line')
            for variant, im in [('clean', original), ('reduced', original.resize((800, 180), Image.Resampling.LANCZOS))]:
                path = root / 'Сторінка č. 1.png'
                im.save(path, dpi=(300, 300))
                for order in itertools.permutations(PINS):
                    lang = '+'.join(order)
                    argv = ['tesseract', str(path), 'stdout', '--tessdata-dir', str(args.tessdata), '--oem', '1', '--psm', '6', '-l', lang]
                    proc = subprocess.run(argv, env=env, capture_output=True, timeout=30, check=True)
                    actual = proc.stdout.decode('utf-8')
                    errors = distance(reference, normalized(actual))
                    result['cases'].append({'font': font_path.name, 'font_sha256': sha(font_path), 'variant': variant, 'image_sha256': sha(path), 'language_order': lang, 'text': actual, 'edit_distance': errors, 'reference_chars': len(reference), 'cer': errors / len(reference)})
                # Oracle line boundaries/languages: diagnostic upper bound, not automatic detection.
                factor = 1 if variant == 'clean' else 2
                for i, lang in enumerate(('ukr', 'slk', 'eng', 'ukr+slk+eng')):
                    crop = im.crop((0, (25+i*75)//factor, im.width, (100+i*75)//factor))
                    crop.save(path, dpi=(300, 300))
                    argv = ['tesseract', str(path), 'stdout', '--tessdata-dir', str(args.tessdata), '--oem', '1', '--psm', '7', '-l', lang]
                    proc = subprocess.run(argv, env=env, capture_output=True, timeout=30, check=True)
                    actual = proc.stdout.decode('utf-8')
                    errors = distance(normalized(LINES[i]), normalized(actual))
                    result['line_controls'].append({'font': font_path.name, 'variant': variant, 'line': i+1, 'language_order': lang, 'image_sha256': sha(path), 'text': actual, 'edit_distance': errors})
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f"{len(result['cases'])} native calls; exact: {sum(c['edit_distance']==0 for c in result['cases'])}; reference chars: {len(reference)}")

if __name__ == '__main__':
    main()
