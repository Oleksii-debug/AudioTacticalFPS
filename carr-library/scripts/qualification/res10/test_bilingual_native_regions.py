"""Real installed OCR and pinned offline language detector; synthetic source only."""
from hashlib import sha256
import json
import os
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader

from carr_library.extract import page_ocr, language_detection

UK = (
    'Ґрунтові зразки з північної ділянки дослідники зберігали в окремому архіві.',
    'Їжак і ґедзь зображені на рисунку, а спостереження записані в лабораторному журналі.',
)
SK = (
    'Dĺžku merania pri vŕbe zaznamenali študenti v samostatnej knižnici a porovnali údaje.',
    'Ĺadový povrch pri potoku skúmali výskumníci, ktorí opísali vŕzganie a vlhkosť dreva.',
)
SHORT = ('Ґрунт зберігає вологу.', 'Vŕba rastie pri potoku.',
         'Їжак сховався за ґратами.', 'Ĺadový povrch sa leskne.')


@pytest.mark.parametrize('profile', ['separate-long', 'alternating-long', 'alternating-short'])
@pytest.mark.parametrize('order', ['ukr+slk', 'slk+ukr'])
def test_real_bilingual_regions(tmp_path, profile, order):
    # Source profile is deliberately separate from the product's model
    # qualification. No OCR engine/detector callback is replaced here.
    font_path = Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')
    assert font_path.is_file()
    font = ImageFont.truetype(str(font_path), 38)
    if profile == 'separate-long':
        lines, positions = UK + SK, (50, 112, 325, 387)
    elif profile == 'alternating-long':
        lines, positions = (UK[0], SK[0], UK[1], SK[1]), (50, 112, 174, 236)
    else:
        lines, positions = SHORT, (50, 112, 174, 236)
    width = max(int(font.getlength(line)) for line in lines) + 120
    with Image.new('RGB', (width, positions[-1]+100), 'white') as image:
        draw = ImageDraw.Draw(image)
        for y, line in zip(positions, lines):
            draw.text((50, y), line, font=font, fill='black')
        source = tmp_path / 'Скан-ľščť-Ґ.pdf'
        image.save(source, 'PDF', resolution=150.0)
    original = source.read_bytes()
    assert not (PdfReader(source).pages[0].extract_text() or '').strip()
    manual = page_ocr.extract_page(source, 1, page_ocr.Config(
        languages=order, dpi=150, timeout=120))
    auto = page_ocr.extract_page(source, 1, page_ocr.Config(
        languages=order, dpi=150, timeout=120, automatic_languages=True))
    assert source.read_bytes() == original
    for value in (manual, auto):
        assert value['status'] == 'review_required'
        assert value['printed_label_verified'] is False
        assert value['provenance']['asset_sha256'] == sha256(original).hexdigest()
        assert value['provenance']['ocr_engine'].startswith('tesseract')
        assert value['provenance']['ocr_text'].strip()
        assert value['provenance']['ocr_tsv']
    review = auto['provenance']['language_detection']
    assert review['model_sha256'] == language_detection.MODEL_SHA256
    assert 'document' in review and review['regions'], review
    assert review['status'] not in ('detector_unavailable', 'language_review_failed_or_timed_out')
    assert 'automatic_language_candidates_require_review' in auto['warnings']
    if 'chosen_page_model' in review:
        assert review['first_pass_raw_text'] == manual['provenance']['ocr_text']
        assert review['first_pass_raw_tsv'] == manual['provenance']['ocr_tsv']
    else:
        assert auto['raw_text'] == manual['raw_text']
        assert auto['provenance']['ocr_tsv'] == manual['provenance']['ocr_tsv']
    # Mixed-language ground truth is independent of the model prediction.
    # A full-page monolingual replacement corrupts the short Slovak lines in
    # the donor run even when geometry coverage passes.
    assert 'chosen_page_model' not in review
    assert auto['raw_text'] == manual['raw_text']
    assert auto['provenance']['ocr_tsv'] == manual['provenance']['ocr_tsv']
    if profile == 'alternating-short':
        assert any(row['status'] in ('unverified_line_language', 'mixed_paragraph_language_evidence')
                   or row['selected_model'] is None for row in review['regions']), review
    detected = sorted({row['detection']['language'] for row in review['regions']
                       if row.get('detection', {}).get('status') == 'confident'})
    receipt = {'profile': profile, 'order': order, 'expected_lines': list(lines),
               'pdf_sha256': sha256(original).hexdigest(),
               'font_sha256': sha256(font_path.read_bytes()).hexdigest(),
               'manual': manual, 'automatic': auto, 'detected_languages': detected,
               'mixed_page_retained': 'chosen_page_model' not in review,
               'quality': 'DIAGNOSTIC_ONLY; not a model or release qualification'}
    output = os.environ.get('RES10_REGIONAL_REPORT')
    if output:
        path = Path(output) / (profile + '-' + order + '.json')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({key: receipt[key] for key in ('profile', 'order',
          'detected_languages', 'mixed_page_retained', 'quality')}, ensure_ascii=False))
