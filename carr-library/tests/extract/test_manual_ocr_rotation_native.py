"""Actual Tesseract over short and independent negative scans; selected gate, no skips."""
from dataclasses import replace
from hashlib import sha256
import json
import os

import pytest
from rapidfuzz.distance import Levenshtein

from carr_library.extract import page_ocr
from carr_library.extract.page_ocr import Config, config_dict
from carr_library.extract.pinned_tessdata import POLICY, MODELS
from tests.manual_ocr_corpus import SHORT_TEXT, source, evidence, normalized


@pytest.fixture(autouse=True)
def actual_runtime(monkeypatch):
    if 'CARR_OCR_DIR' not in os.environ and os.environ.get('CARR_CI_OCR_DIR'):
        monkeypatch.setenv('CARR_OCR_DIR', os.environ['CARR_CI_OCR_DIR'])
    assert page_ocr.discover_ocr_runtime('eng') is not None, 'Actual local Tesseract is required.'


@pytest.mark.parametrize('language', ['eng', 'ukr'])
@pytest.mark.parametrize('source_clockwise', [90, 180, 270])
def test_actual_short_scan_uses_only_selected_clockwise_correction(tmp_path, language, source_clockwise):
    path = tmp_path / 'short-original.pdf'
    original = source(path, kind=language, source_clockwise=source_clockwise)
    config = Config(languages=language, dpi=150, timeout=120, model_policy=POLICY)
    baseline = page_ocr.extract_page(path, 1, config)
    correction = (360 - source_clockwise) % 360
    selected = replace(config, rotation_clockwise=correction, orientation=True)
    result = page_ocr.extract_page(path, 1, selected)
    expected = SHORT_TEXT[language]
    metrics = {name: Levenshtein.distance(expected, normalized(row['raw_text'])) / len(expected)
               for name, row in [('default', baseline), ('explicit', result)]}
    evidence(tmp_path / 'ocr-evidence.json', fixture='synthetic short scan', language=language,
        source_clockwise=source_clockwise, explicit_clockwise=correction, expected=expected,
        normalized_cer=metrics, default=baseline, explicit=result)
    assert normalized(result['raw_text']) == expected, result
    assert result['status'] == 'review_required' and not result['printed_label_verified']
    assert baseline['status'] == 'review_required' and 'manual_rotation' not in baseline['provenance']
    provenance = result['provenance']
    rotation = provenance['manual_rotation']
    assert rotation['authority'] == 'explicit_user_selection' and rotation['clockwise_degrees'] == correction
    assert rotation['source_size'] == baseline['provenance']['render_size']
    assert rotation['transformed_size'] == provenance['render_size']
    assert provenance['ocr_coordinate_frame'] == rotation['coordinate_frame'] == 'manual_rotation_pixels_top_left'
    assert provenance['asset_sha256'] == sha256(original).hexdigest()
    assert provenance['config'] == config_dict(selected)
    assert provenance['ocr_model']['model_sha256'] == {language: MODELS[language][1]}
    orientation = provenance['orientation']
    assert orientation['min_confidence'] == 15.0
    assert orientation['source_coordinate_frame'] == 'manual_rotation_pixels_top_left'
    assert orientation['source_rgb_sha256'] == rotation['transformed_rgb_sha256']
    assert orientation['source_size'] == rotation['transformed_size']
    assert provenance['ocr_text'] == result['raw_text']
    width, height = provenance['render_size']
    assert result['blocks'] and all(0 <= row['bbox'][0] < width and 0 <= row['bbox'][1] < height
        and row['bbox'][0] + row['bbox'][2] <= width and row['bbox'][1] + row['bbox'][3] <= height
        for row in result['blocks'])
    assert path.read_bytes() == original


@pytest.mark.parametrize('kind,source_clockwise', [
    ('eng', 0), ('ukr', 0), ('blank', 0), ('nontext', 0), ('symmetric', 0),
    ('mixed', 0), ('mixed', 90),
], ids=['upright-en', 'upright-uk', 'blank', 'nontext', 'ambiguous-numbers', 'mixed-0-180', 'mixed-90-270'])
def test_independent_negative_set_keeps_default_bytes_and_never_guesses_rotation(tmp_path, kind, source_clockwise):
    path = tmp_path / 'independent-negative.pdf'
    original = source(path, kind=kind, source_clockwise=source_clockwise)
    config = Config(languages='ukr' if kind == 'ukr' else 'eng', dpi=150,
                    timeout=120, model_policy=POLICY, orientation=True)
    baseline = page_ocr.extract_page(path, 1, config)
    explicit_zero = page_ocr.extract_page(path, 1, replace(config, rotation_clockwise=0))
    evidence(tmp_path / 'ocr-evidence.json', fixture='independent synthetic negative',
        kind=kind, source_clockwise=source_clockwise, default=baseline, explicit_zero=explicit_zero)
    assert json.dumps(baseline, ensure_ascii=False, sort_keys=True) == json.dumps(
        explicit_zero, ensure_ascii=False, sort_keys=True)
    assert 'manual_rotation' not in baseline['provenance']
    assert 'rotation_clockwise' not in baseline['provenance']['config']
    assert baseline['status'] == ('blank' if kind == 'blank' else 'review_required')
    assert not baseline['printed_label_verified']
    if kind != 'blank':
        assert baseline['provenance']['ocr_coordinate_frame'] == 'source_render_pixels_top_left'
        assert baseline['provenance']['orientation']['min_confidence'] == 15.0
        assert baseline['raw_text'] == baseline['provenance']['ocr_text']
    assert path.read_bytes() == original


def test_selected_wrong_rotation_is_not_silently_overridden_by_osd(tmp_path):
    path = tmp_path / 'upright.pdf'
    original = source(path)
    config = Config(languages='eng', dpi=150, timeout=120, model_policy=POLICY,
                    rotation_clockwise=180)
    manual = page_ocr.extract_page(path, 1, config)
    with_suggestion = page_ocr.extract_page(path, 1, replace(config, orientation=True))
    assert manual['raw_text'] == with_suggestion['raw_text']
    assert manual['blocks'] == with_suggestion['blocks']
    assert manual['provenance']['ocr_tsv'] == with_suggestion['provenance']['ocr_tsv']
    assert with_suggestion['status'] == 'review_required'
    assert with_suggestion['provenance']['manual_rotation']['clockwise_degrees'] == 180
    assert path.read_bytes() == original


def test_actual_rotated_automatic_language_regions_use_the_transformed_frame(tmp_path):
    path = tmp_path / 'long-sideways.pdf'
    original = source(path, kind='long', source_clockwise=90)
    result = page_ocr.extract_page(path, 1, Config(languages='eng+ukr', dpi=150,
        timeout=120, model_policy=POLICY, rotation_clockwise=270, automatic_languages=True))
    evidence(tmp_path / 'ocr-evidence.json', fixture='generated multiline region frame', explicit=result)
    assert 'careful reader' in result['raw_text'].lower(), result
    observation = result['provenance']['language_detection']
    candidates = [row for row in observation['regions'] if row['status'] == 'ocr_candidate']
    assert candidates, observation
    for row in candidates:
        assert row['coordinate_frame'] == 'manual_rotation_pixels_top_left'
        assert row['crop_coordinate_frame'] == (
            'crop_pixels_top_left; add crop_bbox left/top for manual_rotation_pixels_top_left')
        assert row['crop_rgb_sha256'] and row['raw_tsv'] and row['blocks']
    assert result['status'] == 'review_required' and not result['printed_label_verified']
    assert path.read_bytes() == original


def test_rotation_does_not_bypass_the_existing_render_pixel_limit(tmp_path, monkeypatch):
    path = tmp_path / 'too-large.pdf'
    original = source(path, source_clockwise=90)
    def forbidden(*args, **kwargs):
        pytest.fail('A raster beyond max_pixels must not enter the rotation helper.')
    monkeypatch.setattr(page_ocr, '_manual_ocr_raster', forbidden)
    result = page_ocr.extract_page(path, 1, Config(rotation_clockwise=270, max_pixels=1))
    assert result['warnings'] == ['ocr_required', 'render_limit']
    assert result['status'] == 'review_required' and path.read_bytes() == original


@pytest.mark.parametrize('mode', ['blank', 'success', 'runtime_missing',
    'cancel', 'rotated_success', 'rotated_cancel'])
def test_owned_page_rasters_close_even_with_retained_references(tmp_path, monkeypatch, mode):
    """Actual PDFium raster and PIL storage, not merely garbage collection."""
    import pypdfium2 as pdfium
    from PIL import Image

    path = tmp_path / 'незмінний-оригінал.pdf'
    rotated = mode.startswith('rotated_')
    original = source(path, kind='blank' if mode == 'blank' else 'eng',
                      source_clockwise=90 if rotated else 0)
    native_views, owned, transformed = [], [], []
    to_pil = pdfium.PdfBitmap.to_pil
    convert = Image.Image.convert
    rotate = page_ocr._manual_ocr_raster

    def track_view(bitmap, *args, **kwargs):
        view = to_pil(bitmap, *args, **kwargs)
        native_views.append(view)
        return view

    def track_convert(view, *args, **kwargs):
        result = convert(view, *args, **kwargs)
        if any(view is native_view for native_view in native_views):
            owned.append(result)
        return result

    def track_rotation(image, *args, **kwargs):
        result, evidence = rotate(image, *args, **kwargs)
        transformed.append(result)
        return result, evidence

    monkeypatch.setattr(pdfium.PdfBitmap, 'to_pil', track_view)
    monkeypatch.setattr(Image.Image, 'convert', track_convert)
    monkeypatch.setattr(page_ocr, '_manual_ocr_raster', track_rotation)
    config = Config(languages='eng', dpi=150, timeout=120,
                    model_policy=POLICY, rotation_clockwise=270 if rotated else 0)
    if mode == 'runtime_missing':
        monkeypatch.setattr(page_ocr, 'discover_ocr_runtime', lambda *args, **kwargs: None)
    if mode.endswith('cancel'):
        def stop(*args, **kwargs):
            raise InterruptedError('owner cancellation with retained traceback')
        monkeypatch.setattr(page_ocr, 'discover_ocr_runtime', stop)
        with pytest.raises(InterruptedError, match='owner cancellation') as retained:
            page_ocr.extract_page(path, 1, config)
        assert retained.value.__traceback__ is not None
    else:
        result = page_ocr.extract_page(path, 1, config)
        if mode == 'blank':
            assert result['status'] == 'blank'
        elif mode == 'runtime_missing':
            assert result['status'] == 'review_required'
            assert 'ocr_engine_missing' in result['warnings']
        else:
            assert normalized(result['raw_text']) == SHORT_TEXT['eng']
            assert result['status'] == 'review_required'
    assert len(owned) == 1
    assert len(transformed) == int(rotated)
    for raster in [*owned, *transformed]:
        # A retained Python reference must not retain accessible pixel storage.
        with pytest.raises(ValueError, match='closed'):
            raster.getpixel((0, 0))
    assert path.read_bytes() == original
