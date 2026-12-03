"""Compare native Tesseract PSM 7/13 on one line per image, without text repair."""
from argparse import ArgumentParser
from pathlib import Path
import json
import subprocess
import tempfile
import time

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from ukrainian_ocr_quality import (TEXTS, ENV, checked_model, digest, alignment,
                                   normalized, summarize, self_test)

MODES = (7, 13)


def line_fixtures(root, fonts):
    for label, source in TEXTS.items():
        for number, line in enumerate(source.splitlines(), 1):
            for fp in fonts:
                for size in (32, 48):
                    font = ImageFont.truetype(str(fp), size)
                    width = int(font.getlength(line)) + 100
                    height = size + 90
                    for variant in ('clean', 'degraded'):
                        path = root / f'{label}-{number}-{fp.stem}-{size}-{variant}.png'
                        with Image.new('L', (width, height), 255 if variant == 'clean' else 225) as im:
                            draw = ImageDraw.Draw(im)
                            draw.text((40, 35), line, font=font, fill=0 if variant == 'clean' else 80)
                            if variant == 'degraded':
                                with im.filter(ImageFilter.GaussianBlur(0.7)) as blurred:
                                    blurred.save(path, dpi=(300, 300))
                            else:
                                im.save(path, dpi=(300, 300))
                        yield path, label, number, line, fp.name, size, variant, digest(path)


def identities(rows):
    return [(r['label'], r['line'], r['font'], r['pixels'], r['variant'],
             r['image_sha256'], r['expected_raw']) for r in rows]


def run(args):
    self_test()
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=True)
    fonts = tuple(args.font)
    if len(fonts) not in (2, 4) or len({p.stem for p in fonts}) != len(fonts):
        raise ValueError('Two or four distinct font files are required.')
    if len({x[0] for x in args.model}) != len(args.model):
        raise ValueError('Duplicate model profile.')
    start = time.monotonic()
    result = {'scope': 'native isolated line recognition, synthetic only; no automatic replacement or text repair',
              'version': subprocess.check_output(['tesseract', '--version'], text=True).splitlines()[0],
              'font_sha256': {p.name: digest(p) for p in fonts}, 'profiles': []}
    with tempfile.TemporaryDirectory(prefix='res10-historic-lines-') as tmp:
        temp = Path(tmp)
        files = list(line_fixtures(temp, fonts))
        count = sum(len(text.splitlines()) for text in TEXTS.values()) * len(fonts) * 4
        if len(files) != count or len({item[0].name for item in files}) != count:
            raise AssertionError('Incomplete line fixture inventory')
        baseline_inputs = None
        for profile, source in args.model:
            origin = Path(source).resolve(strict=True)
            before = digest(origin)
            staged, record = checked_model(profile, origin, temp / profile)
            for psm in MODES:
                rows = []
                for path, label, number, line, font, size, variant, image_hash in files:
                    command = ['tesseract', str(path), 'stdout', '--tessdata-dir', str(staged.parent),
                               '--oem', str(record['oem']), '-l', 'ukr', '--psm', str(psm)]
                    t0 = time.monotonic()
                    p = subprocess.run(command, capture_output=True, encoding='utf-8', timeout=30, env=ENV)
                    elapsed = round(time.monotonic() - t0, 4)
                    if p.returncode or digest(path) != image_hash:
                        raise RuntimeError(f'{profile} PSM {psm}: native OCR or image integrity failure')
                    rows.append({'label': label, 'line': number, 'font': font, 'pixels': size,
                                 'variant': variant, 'image_sha256': image_hash, 'expected_raw': line,
                                 'recognized_raw': p.stdout, 'elapsed_seconds': elapsed,
                                 'exit_code': p.returncode, **alignment(normalized(line), normalized(p.stdout))})
                if baseline_inputs is None:
                    baseline_inputs = identities(rows)
                    if len(set(baseline_inputs)) != count:
                        raise AssertionError('Duplicate fixture identity')
                elif identities(rows) != baseline_inputs:
                    raise AssertionError('Profiles did not recognize identical line inputs')
                by_pair = []
                for pair_index in range(0, len(fonts), 2):
                    pair = {p.name for p in fonts[pair_index:pair_index+2]}
                    selected = [r for r in rows if r['font'] in pair]
                    by_pair.append({'fonts': sorted(pair), **summarize(selected, record)})
                result['profiles'].append({**record, 'psm': psm, **summarize(rows, record),
                                           'by_font_pair': by_pair, 'cases': rows})
            if digest(origin) != before or digest(staged) != before:
                raise RuntimeError('Model bytes changed')
    result['elapsed_seconds'] = round(time.monotonic() - start, 3)
    result['execution'] = 'PASS'
    result['runs'] = sum(p['runs'] for p in result['profiles'])
    result['candidate_glyph_gate'] = 'PASS' if any(p['profile'].startswith('historic-') and
        p['synthetic_ghe_status'] == 'PASS' for p in result['profiles']) else 'FAIL'
    (root / 'historical-line-quality.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({**result, 'profiles': [{k: v for k, v in p.items() if k != 'cases'}
                                               for p in result['profiles']]}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--model', nargs=2, action='append', required=True, metavar=('PROFILE', 'PATH'))
    parser.add_argument('--font', type=Path, action='append', required=True)
    parser.add_argument('--output', type=Path, required=True)
    run(parser.parse_args())
