"""Read-only qualification of Ukrainian Tesseract model bytes and glyph fidelity.

No model download, installation, product mutation or text repair. Input files are
public, pinned upstream model blobs supplied by the caller. Outputs are synthetic
fixtures, recognition evidence and metadata; models never enter the receipt.
"""
from argparse import ArgumentParser
from hashlib import sha1, sha256
from pathlib import Path
import json
import os
import subprocess
import tempfile
import time
import unicodedata

from PIL import Image, ImageDraw, ImageFilter, ImageFont

PINS = {
    'fast': ('tesseract-ocr/tessdata_fast', '87416418657359cb625c412a48b6e1d6d41c29bd',
             'd02cf90b2911a3da66dac6ae380bcefb18dd7663', 3825102, 1, 'lstm-unicharset'),
    'best': ('tesseract-ocr/tessdata_best', 'e12c65a915945e4c28e237a9b52bc4a8f39a0cec',
             'be88f63252a3d9e81cdac161e11e4e8498129cfa', 10859081, 1, 'lstm-unicharset'),
    'hybrid-lstm': ('tesseract-ocr/tessdata', 'ced78752cc61322fb554c280d13360b35b8684e4',
                    '65bebacefa7a1df86456df3a7476fdbee252ca85', 12408644, 1, 'lstm-unicharset'),
    'hybrid-legacy': ('tesseract-ocr/tessdata', 'ced78752cc61322fb554c280d13360b35b8684e4',
                      '65bebacefa7a1df86456df3a7476fdbee252ca85', 12408644, 0, 'unicharset'),
}
# The historical model is stored as an LFS/Xet pointer. Its public SHA256
# and exact byte length bind the binary, not the Git object for the pointer.
HISTORIC_REPO = 'bicolino34/tesseract-ukr-historic'
HISTORIC_REVISION = '672e50089a207fbde2ad672f060342f1bedf4bc0'
HISTORIC_PINS = {
    'historic-fast': (1035101, '678d36a9c7cb98d56cdfbecfbbb52ccaf3b02f39819cebd85838795b3b122c39'),
    'historic-best': (7953090, 'be5e2df9690c14b39e8af9e1056f5f85797b593058a6a7b91e66c85f725a7b44'),
}
GLYPHS = 'Ґґ'
TEXTS = {
    'positive': 'Ґанок і ґудзик. Ґалаґан та ґрунт.\nҐедзь, ґрати, ґава, дзиґа.',
    'negative': 'Ганна і гілка. Галина та горіх.\nГарний город, гуска, гора.',
    'ukrainian': 'Ґрунт, горіх, ґанок, гілка.\nЇжак, єдність, йод, Київ, п’ять.\nІван, ідея, Ґалаґан, Галина.',
    'mixed': 'Ґанок, ґудзик, ґрунт, їжак, єдність.\nKnižnica: ľalia, šťastie, čučoriedka.\nEnglish research: original text.',
}
ENV = {**os.environ, 'OMP_THREAD_LIMIT': '1'}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def normalized(value):
    return ' '.join(unicodedata.normalize('NFC', value).split())


def alignment(expected, actual):
    """Levenshtein alignment; count actual matching target glyphs, not raw totals."""
    dp = [[0] * (len(actual) + 1) for _ in range(len(expected) + 1)]
    for i in range(len(expected) + 1):
        dp[i][0] = i
    for j in range(len(actual) + 1):
        dp[0][j] = j
    for i, ca in enumerate(expected, 1):
        for j, cb in enumerate(actual, 1):
            dp[i][j] = min(dp[i-1][j]+1, dp[i][j-1]+1, dp[i-1][j-1]+(ca != cb))
    i, j = len(expected), len(actual)
    matches = dict.fromkeys(GLYPHS, 0)
    false = dict.fromkeys(GLYPHS, 0)
    while i or j:
        ca = expected[i-1] if i else None
        cb = actual[j-1] if j else None
        if i and j and dp[i][j] == dp[i-1][j-1] + (ca != cb):
            if cb in matches:
                if ca == cb:
                    matches[cb] += 1
                else:
                    false[cb] += 1
            i -= 1
            j -= 1
        elif i and dp[i][j] == dp[i-1][j] + 1:
            i -= 1
        else:
            if not j or dp[i][j] != dp[i][j-1] + 1:
                raise AssertionError('invalid alignment')
            if cb in false:
                false[cb] += 1
            j -= 1
    return {'edits': dp[-1][-1], 'chars': len(expected),
            'expected_ghe': {c: expected.count(c) for c in GLYPHS},
            'matched_ghe': matches, 'false_ghe': false}


def self_test():
    assert alignment('ҐґГг', 'ҐґГг')['matched_ghe'] == {'Ґ': 1, 'ґ': 1}
    assert alignment('ҐґГг', 'ГгҐґ')['edits'] == 4
    assert alignment('ҐґГг', 'ГгҐґ')['matched_ghe'] != {'Ґ': 1, 'ґ': 1}
    assert alignment('Гг', 'Ґґ')['false_ghe'] == {'Ґ': 1, 'ґ': 1}
    assert alignment('', 'Ґ')['false_ghe']['Ґ'] == 1
    assert alignment('ґ', '')['matched_ghe']['ґ'] == 0


def fixtures(root, fonts):
    for label, source in TEXTS.items():
        for fp in fonts:
            for size in (32, 48):
                font = ImageFont.truetype(str(fp), size)
                lines = source.splitlines()
                width = int(max(font.getlength(x) for x in lines)) + 100
                height = (size + 18) * len(lines) + 90
                for variant in ('clean', 'degraded'):
                    path = root / f'{label}-{fp.stem}-{size}-{variant}.png'
                    with Image.new('L', (width, height), 255 if variant == 'clean' else 225) as im:
                        draw = ImageDraw.Draw(im)
                        for i, line in enumerate(lines):
                            draw.text((40, 35+i*(size+18)), line, font=font,
                                      fill=0 if variant == 'clean' else 80)
                        if variant == 'degraded':
                            with im.filter(ImageFilter.GaussianBlur(0.7)) as blurred:
                                blurred.save(path, dpi=(300, 300))
                        else:
                            im.save(path, dpi=(300, 300))
                    yield path, label, source, fp.name, size, variant, digest(path)


def checked_model(profile, origin, folder):
    historic = profile in HISTORIC_PINS
    if historic:
        size, expected_sha256 = HISTORIC_PINS[profile]
        repo, revision = HISTORIC_REPO, HISTORIC_REVISION
        expected_blob, oem, component = None, 1, 'lstm-unicharset'
    else:
        repo, revision, expected_blob, size, oem, component = PINS[profile]
        expected_sha256 = None
    # Bound input before passing bytes to the native model reader.
    if origin.stat().st_size != size:
        raise ValueError(f'{profile}: model byte length mismatch')
    with origin.open('rb') as stream:
        raw = stream.read(size + 1)
    if len(raw) != size:
        raise ValueError(f'{profile}: model byte length mismatch')
    if historic:
        if sha256(raw).hexdigest() != expected_sha256:
            raise ValueError(f'{profile}: input does not match pinned LFS SHA256')
    elif sha1(f'blob {size}\0'.encode() + raw).hexdigest() != expected_blob:
        raise ValueError(f'{profile}: input does not match pinned Git blob')
    folder.mkdir()
    staged = folder / 'ukr.traineddata'
    staged.write_bytes(raw)
    component_path = folder / f'ukr.{component}'
    command = ['combine_tessdata', '-e', str(staged), str(component_path)]
    p = subprocess.run(command, capture_output=True, timeout=30, check=True)
    lines = component_path.read_text(encoding='utf-8').splitlines()
    if int(lines[0]) != len(lines)-1:
        raise ValueError(f'{profile}: malformed unicharset count')
    symbols = {line.split(' ', 1)[0] for line in lines[1:]}
    record = {'profile': profile, 'repo': repo, 'revision': revision,
              'git_blob': expected_blob, 'bytes': size, 'model_sha256': sha256(raw).hexdigest(),
              'license': (f'https://huggingface.co/{repo}/blob/{revision}/README.md' if historic
                          else f'https://github.com/{repo}/blob/{revision}/LICENSE'),
              'expected_lfs_sha256': expected_sha256, 'oem': oem,
              'component': component, 'component_sha1': sha1(component_path.read_bytes()).hexdigest(),
              'component_sha256': digest(component_path), 'alphabet_count': int(lines[0]),
              'target_membership': {c: c in symbols for c in 'ҐґГгЇїЄєІі'},
              'native_extract_exit_code': p.returncode}
    return staged, record


def summarize(rows, record):
    summary = {}
    for label in TEXTS:
        selected = [r for r in rows if r['label'] == label]
        if not selected:
            raise AssertionError(f'missing fixture class: {label}')
        summary[label] = {'runs': len(selected), 'edits': sum(r['edits'] for r in selected),
                          'chars': sum(r['chars'] for r in selected),
                          'exact': sum(r['edits'] == 0 for r in selected)}
        summary[label]['cer_percent'] = round(100*summary[label]['edits']/summary[label]['chars'], 3)
        for key in ('expected_ghe', 'matched_ghe', 'false_ghe'):
            summary[label][key] = {c: sum(r[key][c] for r in selected) for c in GLYPHS}
    expected = {c: sum(r['expected_ghe'][c] for r in rows) for c in GLYPHS}
    matched = {c: sum(r['matched_ghe'][c] for r in rows) for c in GLYPHS}
    false = {c: sum(r['false_ghe'][c] for r in rows) for c in GLYPHS}
    if not all(expected.values()):
        raise AssertionError('both glyphs must be represented')
    alphabet_pass = all(record['target_membership'][c] for c in GLYPHS)
    quality_pass = alphabet_pass and matched == expected and not any(false.values())
    return {'runs': len(rows), 'alphabet_status': 'PASS' if alphabet_pass else 'FAIL',
            'synthetic_ghe_status': 'PASS' if quality_pass else 'FAIL',
            'expected_ghe': expected, 'matched_ghe': matched, 'false_ghe': false,
            'by_fixture_class': summary}


def run(args):
    self_test()
    start = time.monotonic()
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=True)
    fonts = tuple(args.font)
    if len(fonts) != 2 or len({p.stem for p in fonts}) != 2:
        raise ValueError('exactly two distinct font files are required')
    if len({x[0] for x in args.model}) != len(args.model):
        raise ValueError('duplicate profile')
    result = {'scope': 'local native OCR on synthetic input; not product integration or native-language human review',
              'version': subprocess.check_output(['tesseract', '--version'], text=True).splitlines()[0],
              'font_sha256': {p.name: digest(p) for p in fonts}, 'profiles': []}
    with tempfile.TemporaryDirectory(prefix='res10-ocr-quality-') as tmp:
        temp = Path(tmp)
        files = list(fixtures(temp, fonts))
        for profile, source in args.model:
            origin = Path(source).resolve(strict=True)
            before = digest(origin)
            staged, record = checked_model(profile, origin, temp / profile)
            rows = []
            for path, label, text, font, size, variant, image_hash in files:
                command = ['tesseract', str(path), 'stdout', '--tessdata-dir', str(staged.parent),
                           '--oem', str(record['oem']), '-l', 'ukr', '--psm', '6']
                t0 = time.monotonic()
                p = subprocess.run(command, capture_output=True, encoding='utf-8', timeout=30, env=ENV)
                elapsed = round(time.monotonic()-t0, 4)
                if p.returncode:
                    raise RuntimeError(f'{profile}: native OCR failed: {p.stderr}')
                if digest(path) != image_hash:
                    raise RuntimeError('input image changed')
                rows.append({'label': label, 'font': font, 'pixels': size, 'variant': variant,
                             'image_sha256': image_hash, 'expected_raw': text, 'recognized_raw': p.stdout,
                             'elapsed_seconds': elapsed, 'exit_code': p.returncode,
                             **alignment(normalized(text), normalized(p.stdout))})
            if digest(origin) != before or digest(staged) != before:
                raise RuntimeError('model bytes changed')
            result['profiles'].append({**record, **summarize(rows, record), 'cases': rows})
    result['elapsed_seconds'] = round(time.monotonic()-start, 3)
    (root / 'ukrainian-ocr-quality.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({**result, 'profiles': [{k: v for k, v in p.items() if k != 'cases'} for p in result['profiles']]}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--model', nargs=2, action='append', required=True, metavar=('PROFILE', 'PATH'))
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--font', type=Path, action='append', required=True)
    run(parser.parse_args())
