"""Actual selected rotation reaches supervised conversion and its durable receipt."""
from hashlib import sha256
import json

import pytest

from carr_library.conversion import ConversionBudget, ConversionService
from carr_library.extract.page_ocr import Config, config_dict
from carr_library.extract.pinned_tessdata import POLICY
from tests.manual_ocr_corpus import SHORT_TEXT, source, evidence, normalized


@pytest.mark.parametrize('suffix,frames,source_clockwise', [
    ('.pdf', 1, 90), ('.png', 1, 180), ('.tiff', 2, 270),
])
def test_actual_conversion_retains_explicit_transform_without_verifying_quotation(
        tmp_path, suffix, frames, source_clockwise):
    path = tmp_path / ('unchanged-original' + suffix)
    original = source(path, source_clockwise=source_clockwise, frames=frames)
    output = tmp_path / 'reading'
    output.mkdir()
    config = Config(languages='eng', dpi=150, timeout=120, model_policy=POLICY,
                    rotation_clockwise=(360 - source_clockwise) % 360, orientation=True)
    result = ConversionService(output, input_roots=(path,), image_ocr=suffix != '.pdf',
        budget=ConversionBudget(timeout=120), ocr_config=config).extract(path, 'reading.txt')
    text = result.path.read_text(encoding='utf-8')
    evidence(tmp_path / 'conversion-evidence.json', fixture='synthetic conversion receipt',
        source_clockwise=source_clockwise, text=text, report=result.report)
    assert normalized(text) == ' '.join([SHORT_TEXT['eng']] * frames)
    assert result.report == json.loads(result.report_path.read_bytes())
    assert result.report['source_sha256'] == sha256(original).hexdigest()
    assert not result.report['verified_for_quotation'] and not result.report['printed_pages_reconstructed']
    assert len(result.report['segments']) == frames
    for row in result.report['segments']:
        locator = row['logical_locator']
        rotation = locator['manual_rotation']
        assert rotation['authority'] == 'explicit_user_selection'
        assert rotation['clockwise_degrees'] == config.rotation_clockwise
        assert locator['ocr_config'] == {key: value for key, value in config_dict(config).items()
                                         if key != 'model_pack_path'}
        assert locator['ocr_coordinate_frame'] == rotation['coordinate_frame'] == 'manual_rotation_pixels_top_left'
        assert rotation['source_rgb_sha256'] and rotation['transformed_rgb_sha256']
        assert rotation['transformed_size'] == [1500, 400]
        assert row['status'] == 'review_required' and not row['printed_label_verified']
        if suffix != '.pdf':
            assert locator['image_size'] == rotation['source_size']
            orientation = locator['orientation_review']
            assert orientation['source_rgb_sha256'] == rotation['transformed_rgb_sha256']
            assert orientation['source_coordinate_frame'] == 'manual_rotation_pixels_top_left'
            assert orientation['min_confidence'] == 15.0
    assert path.read_bytes() == original
    assert sorted(item.name for item in output.iterdir()) == ['reading.txt', 'reading.txt.provenance.json']


def test_rotated_raster_automatic_region_receipt_keeps_parent_frame(tmp_path):
    path = tmp_path / 'long-sideways.png'
    original = source(path, kind='long', source_clockwise=270)
    output = tmp_path / 'reading'
    output.mkdir()
    config = Config(languages='eng+ukr', dpi=150, timeout=120, model_policy=POLICY,
                    rotation_clockwise=90, automatic_languages=True)
    result = ConversionService(output, input_roots=(path,), image_ocr=True,
        budget=ConversionBudget(timeout=120), ocr_config=config).extract(path, 'reading.txt')
    evidence(tmp_path / 'conversion-evidence.json', fixture='synthetic raster language receipt', report=result.report)
    locator = result.report['segments'][0]['logical_locator']
    review = locator['automatic_language_review']
    candidates = [row for row in review['language_detection']['regions'] if row['status'] == 'ocr_candidate']
    assert candidates
    assert all(row['coordinate_frame'] == 'manual_rotation_pixels_top_left'
        and row['crop_coordinate_frame'] == 'crop_pixels_top_left; add crop_bbox left/top for manual_rotation_pixels_top_left'
        for row in candidates)
    if not review['baseline_retained']:
        assert review['coordinate_frame'] == 'manual_rotation_pixels_top_left'
    assert not result.report['verified_for_quotation'] and path.read_bytes() == original
