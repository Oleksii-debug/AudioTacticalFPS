"""Actual raster OCR and shared automatic review; no recognition-quality claim.

The selected gate provides the pinned English/Ukrainian Fast models and the
optional pinned detector. Missing prerequisites fail these cases without skips.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
from time import monotonic

import pytest
from PIL import Image, ImageDraw, ImageFont

from carr_library.conversion import ConversionBudget, ConversionService
from carr_library.conversion import adapters
from carr_library.extract import language_detection, ocr_regions, page_ocr
from carr_library.extract.page_ocr import Config, config_dict
from carr_library.extract.pinned_tessdata import POLICY

LINES = ('The research library preserves the original document and its exact words.',
         'A reader compares every proposed quotation with the printed page before approving it.',
         'The original source remains unchanged during language detection and regional review.')
TEXT = ' '.join(LINES)


@pytest.fixture(autouse=True)
def actual_runtime(monkeypatch):
    if 'CARR_OCR_DIR' not in os.environ and os.environ.get('CARR_CI_OCR_DIR'):
        monkeypatch.setenv('CARR_OCR_DIR', os.environ['CARR_CI_OCR_DIR'])
    assert page_ocr.discover_ocr_runtime('eng') is not None, 'Actual English OCR is required.'


def raster(path, *, frames=1):
    images = []
    try:
        for index in range(frames):
            image = Image.new('RGB', (1600, 650), 'white')
            draw = ImageDraw.Draw(image)
            font = ImageFont.load_default(size=36)
            # Every real OCR line must satisfy the existing language guard.
            # A short wrapped tail abstains before the crop/cancellation paths
            # this fixture is intended to exercise.
            assert all(sum(char.isalpha() for char in line) >= language_detection.MIN_LETTERS
                       and draw.textbbox((55, 55), line, font=font)[2] < image.width - 55
                       for line in LINES)
            draw.multiline_text((55, 55), '\n'.join(LINES),
                font=font, fill='black', spacing=25)
            images.append(image)
        images[0].save(path, format='TIFF' if frames > 1 else 'PNG',
            save_all=frames > 1, append_images=images[1:], dpi=(150, 150))
    finally:
        for image in images:
            image.close()
    return path.read_bytes()


@pytest.mark.parametrize('frames,languages', [(1, 'eng+ukr'), (2, 'eng')],
                         ids=['whole-page-selected-model', 'independent-tiff-frames'])
def test_actual_owned_conversion_preserves_source_and_bounded_language_evidence(tmp_path, frames, languages):
    source = tmp_path / ('Оригінал.tiff' if frames > 1 else 'Оригінал.png')
    original = raster(source, frames=frames)
    output = tmp_path / 'output'
    output.mkdir()
    config = Config(languages=languages, dpi=150, timeout=120,
                    model_policy=POLICY, automatic_languages=True)
    result = ConversionService(output, input_roots=(source,), image_ocr=True,
        budget=ConversionBudget(timeout=120), ocr_config=config).extract(source, 'reading.txt')
    text = result.path.read_text(encoding='utf-8')
    assert 'research library' in text.lower()
    assert source.read_bytes() == original
    assert result.report['source_sha256'] == sha256(original).hexdigest()
    assert result.report['text_sha256'] == sha256(result.path.read_bytes()).hexdigest()
    assert result.report['verified_for_quotation'] is False
    assert result.report['printed_pages_reconstructed'] is False
    assert len(result.report['segments']) == frames
    evidence_bytes = 0
    for index, row in enumerate(result.report['segments'], 1):
        locator = row['logical_locator']
        assert locator['image_frame'] == index and locator['image_size'] == [1600, 650]
        assert locator['ocr_config'] == {key: value for key, value in config_dict(config).items()
                                         if key != 'model_pack_path'}
        assert row['status'] == 'review_required' and row['printed_label_verified'] is False
        review = locator['automatic_language_review']
        observation = review['language_detection']
        assert observation['model_sha256'] == language_detection.MODEL_SHA256
        assert observation['document']['language'] == 'en', observation
        candidates = [part for part in observation['regions'] if part['status'] == 'ocr_candidate']
        diagnostic = {key: observation.get(key) for key in
                      ('status', 'detail', 'document_selection', 'region_inventory_truncated')}
        diagnostic['regions'] = [
            {key: part.get(key) for key in ('status', 'selection', 'selected_model',
                                          'mean_first_pass_ocr_confidence')}
            for part in observation['regions']]
        assert candidates and all(part['selected_model'] == 'eng' for part in candidates), diagnostic
        assert all(part['raw_text'].strip() and part['raw_tsv'] and part['blocks']
                   and part['crop_rgb_sha256'] for part in candidates)
        assert all(part['coordinate_frame'] == 'source_render_pixels_top_left' for part in candidates)
        assert 'automatic_language_candidates_require_review' in row['warnings']
        if frames == 1:
            assert not review['baseline_retained']
            assert observation['chosen_page_model'] == 'eng'
            assert review['candidate_raw_tsv'] and review['candidate_blocks']
            assert observation['first_pass_raw_text'] and observation['first_pass_raw_tsv']
        evidence_bytes += len(json.dumps(review, ensure_ascii=False,
                              separators=(',', ':')).encode('utf-8'))
    assert evidence_bytes <= adapters._MAX_AUTOMATIC_REPORT_BYTES
    assert len(result.report_path.read_bytes()) <= 16 * 1024 * 1024
    assert not list(output.glob('.carr-conversion-*'))


def records(source, data, config):
    return list(adapters._image_records(source, data, source.suffix.casefold(), config,
        ConversionBudget(timeout=120), monotonic() + 120))


def test_actual_manual_raster_mode_never_constructs_a_detector(tmp_path, monkeypatch):
    source = tmp_path / 'manual.png'
    original = raster(source)
    def forbidden(**kwargs):
        pytest.fail('Manual raster OCR cannot initialize an automatic detector.')
    monkeypatch.setattr(ocr_regions, 'Detector', forbidden)
    rows = records(source, original, Config(languages='eng', dpi=150, timeout=120))
    assert len(rows) == 1 and 'research library' in rows[0]['raw_text'].lower()
    assert 'automatic_language_review' not in rows[0]['logical_locator']
    assert 'automatic_languages' not in rows[0]['logical_locator']['ocr_config']
    assert source.read_bytes() == original and not list(tmp_path.glob('raster-ocr-*'))


def test_actual_raster_detector_absence_is_explicit_and_keeps_baseline(tmp_path, monkeypatch):
    source = tmp_path / 'unavailable.png'
    original = raster(source)
    def unavailable(**kwargs):
        raise language_detection.DetectorUnavailable('Deliberate detector refusal.')
    monkeypatch.setattr(ocr_regions, 'Detector', unavailable)
    rows = records(source, original, Config(languages='eng', dpi=150, timeout=120,
                                            automatic_languages=True))
    review = rows[0]['logical_locator']['automatic_language_review']
    assert review['baseline_retained'] is True
    assert review['language_detection']['status'] == 'detector_unavailable'
    assert 'research library' in rows[0]['raw_text'].lower()
    assert rows[0]['status'] == 'review_required'
    assert 'automatic_language_baseline_retained:detector_unavailable' in rows[0]['warnings']
    assert source.read_bytes() == original and not list(tmp_path.glob('raster-ocr-*'))


def test_raster_optional_evidence_budget_refuses_extra_work_before_detector(tmp_path, monkeypatch):
    source = tmp_path / 'bounded.png'
    original = raster(source)
    monkeypatch.setattr(adapters, '_MAX_AUTOMATIC_REPORT_BYTES', 1024)
    def forbidden(*args, **kwargs):
        pytest.fail('No optional work is admitted without its bounded evidence allowance.')
    monkeypatch.setattr(ocr_regions, 'language_candidates', forbidden)
    rows = records(source, original, Config(languages='eng', dpi=150, timeout=120,
                                            automatic_languages=True))
    assert rows[0]['logical_locator']['automatic_language_review'] == {
        'status': 'conversion_evidence_budget', 'baseline_retained': True}
    assert 'research library' in rows[0]['raw_text'].lower()
    assert 'automatic_language_baseline_retained:conversion_evidence_budget' in rows[0]['warnings']
    assert source.read_bytes() == original and not list(tmp_path.glob('raster-ocr-*'))


def test_cancellation_during_real_regional_ocr_retains_owner_until_private_stage_is_removed(tmp_path):
    source = tmp_path / 'cancelled.png'
    original = raster(source)
    output = tmp_path / 'output'
    output.mkdir()
    observed = []
    def cancelled():
        if list(output.glob('.carr-conversion-*/raster-ocr-*/language-region-*.png')):
            observed.append(True)
        return bool(observed)
    with pytest.raises(InterruptedError):
        ConversionService(output, input_roots=(source,), image_ocr=True,
            budget=ConversionBudget(timeout=120),
            ocr_config=Config(languages='eng', dpi=150, timeout=120,
                              automatic_languages=True)).extract(source, 'reading.txt', cancelled=cancelled)
    assert observed
    assert source.read_bytes() == original
    assert list(output.iterdir()) == []


def test_actual_mixed_raster_keeps_baseline_and_binds_each_language_crop(tmp_path):
    """Native OCR + real pinned detector, never inferred from an oracle crop."""
    source = tmp_path / 'Змішана knižnica.png'
    lines = {
        'ukr': ('Ґрунтовне дослідження зберігає кожен оригінал і точну адресу цитати.',
                'Ганна перевірила ґанок, ґудзики та глиняний посуд у старому каталозі.'),
        'eng': ('The evidence register records each edition and every source location.',
                'A reader can verify the exact quotation without changing the original.'),
        'slk': ('Štefan preskúmal knižnicu a uložil presný odkaz na pôvodný dokument.',
                'Ľubica číta novú správu o mäkkom ľade a chráni pôvodné údaje.'),
    }
    # The Linux native gate installs fonts-dejavu-core. Do not silently use
    # Pillow's Latin-only default font for Cyrillic or Slovak evidence.
    font = ImageFont.truetype('DejaVuSans.ttf', 30)
    regions_y = {}
    with Image.new('RGB', (1600, 650), 'white') as image:
        draw = ImageDraw.Draw(image)
        for i, (language, pair) in enumerate(lines.items()):
            y = 40 + i * 200
            bounds = []
            for j, line in enumerate(pair):
                point = (55, y + j * 53)
                box = draw.textbbox(point, line, font=font)
                assert sum(c.isalpha() for c in line) >= language_detection.MIN_LETTERS
                assert box[2] < image.width - 55 and box[3] < image.height
                draw.text(point, line, font=font, fill='black')
                bounds.append(box)
            regions_y[language] = (min(b[1] for b in bounds) - 8,
                                   max(b[3] for b in bounds) + 8)
        image.save(source, dpi=(150, 150))
    original = source.read_bytes()
    options = dict(languages='ukr+eng+slk', dpi=150, timeout=120, model_policy=POLICY)
    baseline = records(source, original, Config(**options))
    automatic = records(source, original, Config(**options, automatic_languages=True))
    assert len(baseline) == len(automatic) == 1
    row = automatic[0]
    review = row['logical_locator']['automatic_language_review']
    observations = review['language_detection']
    assert review['baseline_retained'] is True, observations
    assert row['raw_text'] == baseline[0]['raw_text']
    assert row['status'] == 'review_required'
    assert observations['model_sha256'] == language_detection.MODEL_SHA256
    candidates = [part for part in observations['regions'] if part['status'] == 'ocr_candidate']
    assert {part['selected_model'] for part in candidates} == set(lines), observations
    with Image.open(source) as image:
        for part in candidates:
            x, y, w, h = part['crop_bbox']
            top, bottom = regions_y[part['selected_model']]
            assert 0 <= x < x + w <= image.width and top <= y < y + h <= bottom
            assert part['coordinate_frame'] == 'source_render_pixels_top_left'
            with image.crop((x, y, x + w, y + h)) as crop:
                assert sha256(crop.tobytes()).hexdigest() == part['crop_rgb_sha256']
            assert part['raw_text'].strip() and part['raw_tsv'] and part['blocks']
    assert source.read_bytes() == original
    assert not list(tmp_path.glob('raster-ocr-*'))
