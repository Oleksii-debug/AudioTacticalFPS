"""The OSD bridge owns its derived raster, not the caller's source."""
from hashlib import sha256
import subprocess
from types import SimpleNamespace

import pytest
from PIL import Image
from carr_library.extract import ocr_orientation_bridge as bridge, page_ocr


@pytest.mark.parametrize('angle', [90, 180, 270])
@pytest.mark.parametrize('outcome', ['success', 'empty', 'bad_layout', 'timeout', 'cancel'])
def test_derived_raster_released(monkeypatch, angle, outcome):
    source = Image.new('RGB', (12, 8), 'white')
    source.putpixel((0, 0), (1, 2, 3))
    source_digest = sha256(source.tobytes()).hexdigest()
    retained = []
    original_candidate = bridge.candidate_image

    def candidate(image, evidence):
        derived = original_candidate(image, evidence)
        retained.append(derived)
        return derived

    def recognize(image, name):
        assert image is retained[0] and name == 'oriented'
        assert image.size == ((8, 12) if angle in (90, 270) else (12, 8))
        image.tobytes()
        if outcome == 'timeout':
            raise subprocess.TimeoutExpired('synthetic', 1)
        if outcome == 'cancel':
            raise InterruptedError('synthetic cancellation')
        return 'text', 'tsv'

    def matching(tsv, size, raw):
        assert (tsv, size, raw) == ('tsv', retained[0].size, 'text')
        if outcome == 'bad_layout':
            raise ValueError('synthetic invalid layout')
        return [] if outcome == 'empty' else [{'text': raw}]

    def run(argv):
        assert '--psm' in argv
        return SimpleNamespace(stdout=f'Rotate: {angle}\nOrientation confidence: 25\n'.encode())

    def closed():
        assert len(retained) == 1
        with pytest.raises(ValueError, match='closed image'):
            retained[0].tobytes()

    def observations(*args):
        # Do not keep a potentially large RGB raster alive while hashing models.
        closed()
        return {'eng': 'synthetic'}

    monkeypatch.setattr(bridge, 'candidate_image', candidate)
    monkeypatch.setattr(page_ocr, '_matching_ocr_blocks', matching)
    monkeypatch.setattr(bridge, '_model_observations', observations)
    config = SimpleNamespace(dpi=240, max_pixels=1000, model_policy='default', languages='eng')
    try:
        if outcome == 'cancel':
            with pytest.raises(InterruptedError):
                bridge.orientation_candidate(source, config, 'synthetic', lambda: 10,
                                             run, recognize, native_cli=True)
        else:
            result = bridge.orientation_candidate(source, config, 'synthetic', lambda: 10,
                                                  run, recognize, native_cli=True)
            assert result['status'] == {
                'success': 'ocr_candidate', 'empty': 'orientation_candidate_empty',
                'bad_layout': 'orientation_candidate_layout_invalid',
                'timeout': 'orientation_failed_or_timed_out',
            }[outcome]
            assert result['source_rgb_sha256'] == source_digest
            assert result['clockwise'] == angle
            if outcome != 'timeout':
                assert result['raw_text'] == 'text' and result['raw_tsv'] == 'tsv'
                assert result['traineddata_sha256_observed'] == {'eng': 'synthetic'}
        closed()
        assert sha256(source.tobytes()).hexdigest() == source_digest
    finally:
        source.close()
        for image in retained:
            image.close()
