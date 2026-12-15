"""Owned regional OCR crops must release pixels on every exit path."""
from hashlib import sha256
import subprocess
from types import SimpleNamespace

from PIL import Image
import pytest

from carr_library.extract import ocr_regions, page_ocr


@pytest.mark.parametrize('frame', ['source_render_pixels_top_left',
                                   'manual_rotation_pixels_top_left'])
@pytest.mark.parametrize('outcome', ['success', 'empty', 'layout_error',
                                     'timeout', 'cancel', 'hash_error'])
def test_owned_region_crop_lifetime(monkeypatch, frame, outcome):
    words = [dict(line=[1, p, 1], bbox=[8, y, 16, 8],
                  text='Synthetic', confidence=99) for p, y in [(1, 8), (2, 32)]]
    crops, snapshots = [], []
    source = Image.new('RGB', (64, 64), 'white')
    source.putpixel((8, 8), (1, 2, 3))
    original = source.tobytes()
    original_crop = source.crop

    def assert_closed(crop):
        with pytest.raises(ValueError, match='closed image'):
            crop.tobytes()

    def crop_region(box):
        if crops:
            assert_closed(crops[-1])
        crop = original_crop(box)
        snapshots.append(crop.tobytes())
        crops.append(crop)
        if outcome == 'hash_error' and len(crops) == 2:
            def fail_hash():
                raise OSError('synthetic hash failure')
            # Restore the method after failure so the lifetime assertion
            # observes the actual Pillow image rather than the test double.
            def fail_once():
                del crop.tobytes
                fail_hash()
            crop.tobytes = fail_once
        return crop

    monkeypatch.setattr(source, 'crop', crop_region)
    monkeypatch.setattr(ocr_regions, 'Detector', lambda **kw: SimpleNamespace(
        identify=lambda text: {'status': 'confident', 'language': 'en'}))
    monkeypatch.setattr(ocr_regions, 'choose_model', lambda *args: ('eng', 'selected'))

    def layout(tsv, size, raw):
        if raw == 'baseline':
            return words
        if raw == 'invalid':
            raise ValueError('synthetic layout rejection')
        return [] if not raw else [dict(text=raw)]

    monkeypatch.setattr(page_ocr, '_matching_ocr_blocks', layout)

    def recognize(crop, name, **kwargs):
        assert crop is crops[-1]
        assert crop.tobytes() == snapshots[-1]
        assert kwargs['languages'] == 'eng' and kwargs['psm'] == 6
        if len(crops) == 2:
            if outcome == 'timeout':
                raise subprocess.TimeoutExpired(name, 1)
            if outcome == 'cancel':
                raise InterruptedError('synthetic cancellation')
            if outcome == 'layout_error':
                return 'invalid', 'tsv'
            if outcome == 'empty':
                return '', ''
        return 'recognized', 'tsv'

    try:
        args = (source, 'baseline', 'tsv', SimpleNamespace(languages='eng',
                max_pixels=4096), lambda: 60, recognize)
        if outcome == 'cancel':
            with pytest.raises(InterruptedError, match='synthetic cancellation'):
                ocr_regions.language_candidates(*args, coordinate_frame=frame)
        else:
            result, candidate = ocr_regions.language_candidates(*args, coordinate_frame=frame)
            assert candidate is None
            assert result['regions'][0]['crop_rgb_sha256'] == sha256(snapshots[0]).hexdigest()
            assert result['regions'][0]['coordinate_frame'] == frame
            expected = {'success': 'region_candidates', 'empty': 'mixed_or_partial_region_candidates'}
            assert result['status'] == expected.get(outcome, 'language_review_failed_or_timed_out')
        assert len(crops) == 2
        for crop in crops:
            assert_closed(crop)
        assert source.tobytes() == original
    finally:
        for crop in crops:
            crop.close()
        source.close()
