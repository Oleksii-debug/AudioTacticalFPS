"""Actual local multilingual Tesseract, synthetic raster evidence only."""
from hashlib import sha256
from itertools import permutations
import shutil
import subprocess
import time

import pytest
from PIL import Image, ImageDraw, ImageFont
from rapidfuzz.distance.Levenshtein import distance

from carr_library.extract.pinned_tessdata import MODELS, stage_pinned_models

LINES = (
    'The original archive has three separate documents.',
    'Ґанок, їжак, єдність, щирість — українські слова.',
    'Príliš žltý kôň, mäkké ľ, čerstvé šťastie.',
)


@pytest.mark.parametrize('order', ['+'.join(p) for p in permutations(MODELS)])
@pytest.mark.parametrize('dpi', [300, 150])
def test_real_pinned_multilingual(order, dpi, tmp_path):
    exe = shutil.which('tesseract')
    if exe is None:
        pytest.fail('real Tesseract required for pinned model acceptance')
    report = subprocess.run([exe, '--list-langs'], check=True,
                            capture_output=True, timeout=5).stdout.decode()
    deadline = time.monotonic() + 30

    def remaining():
        seconds = deadline - time.monotonic()
        if seconds <= 0:
            raise TimeoutError('deadline')
        return seconds

    args, provenance = stage_pinned_models(report, order, tmp_path/'Моделі', remaining)
    assert list(provenance['model_sha256']) == order.split('+')
    assert provenance['model_sha256'] == {lang: MODELS[lang][1] for lang in MODELS}
    image = Image.new('RGB', (1800, 500), 'white')
    ImageDraw.Draw(image).multiline_text((35, 35), '\n'.join(LINES),
        font=ImageFont.truetype('DejaVuSans.ttf', 45), fill='black', spacing=35)
    if dpi == 150:
        image = image.resize((900, 250), Image.Resampling.LANCZOS)
    path = tmp_path/'Змішаний текст — č.png'
    image.save(path, dpi=(dpi, dpi))
    before = sha256(path.read_bytes()).hexdigest()
    started = time.monotonic()
    result = subprocess.run([exe, str(path), 'stdout', '-l', order, '--psm', '6',
                             '--dpi', str(dpi), *args], check=True, capture_output=True,
                            timeout=remaining()).stdout.decode('utf-8')
    elapsed = time.monotonic() - started
    lines = tuple(' '.join(line.split()) for line in result.splitlines() if line.strip())
    assert len(lines) == len(LINES), repr(result)
    rates = [distance(expected, actual)/len(expected) for expected, actual in zip(LINES, lines)]
    print(f'{order} dpi={dpi}: CER eng/ukr/slk={rates!r}, inference={elapsed:.3f}s, lines={lines!r}')
    assert sha256(path.read_bytes()).hexdigest() == before
    assert max(rates) <= .08
