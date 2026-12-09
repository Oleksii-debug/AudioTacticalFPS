"""Optional OSD must not consume cancellation from the owning OCR job."""
from types import SimpleNamespace
import subprocess

from PIL import Image
import pytest
from carr_library.extract import ocr_orientation_bridge as bridge


@pytest.mark.parametrize('point', ['pinned_inventory', 'pinned_stage', 'native_osd',
                                   'rotated_ocr', 'observation_inventory', 'observation_read'])
def test_cancellation_propagates(monkeypatch, tmp_path, point):
    pinned = point.startswith('pinned_')
    cfg = SimpleNamespace(dpi=150, max_pixels=10000, languages='eng',
                          model_policy=bridge.POLICY if pinned else 'default')
    (tmp_path / 'eng.traineddata').write_bytes(b'test model')
    report = f'List of available languages in "{tmp_path}" (1):\neng\n'.encode()
    stage_called = []
    def stop():
        raise InterruptedError('cancelled by owner')
    def stage(*args, **kwargs):
        stage_called.append(True)
        stop()
    def run(argv):
        if '--list-langs' in argv:
            if point in ('pinned_inventory', 'observation_inventory'):
                stop()
            return SimpleNamespace(stdout=report)
        if point == 'native_osd':
            stop()
        return SimpleNamespace(stdout=b'Rotate: 90\nOrientation confidence: 20.0\n')
    def recognize(*args):
        if point == 'rotated_ocr':
            stop()
        return 'text', 'layout'
    def remaining():
        if point == 'observation_read':
            stop()
        return 10
    monkeypatch.setattr(bridge, 'stage_pinned_models', stage)
    image = Image.new('RGB', (40, 50), 'white')
    before = image.tobytes()
    with pytest.raises(InterruptedError, match='cancelled by owner'):
        bridge.orientation_candidate(image, cfg, 'tesseract', remaining, run, recognize, native_cli=True)
    assert image.tobytes() == before
    assert bool(stage_called) == (point == 'pinned_stage')


def test_ordinary_optional_failure_remains_review_status():
    cfg = SimpleNamespace(dpi=150, max_pixels=10000, languages='eng', model_policy='default')
    def run(argv):
        raise subprocess.TimeoutExpired(argv, 1)
    result = bridge.orientation_candidate(Image.new('RGB', (40, 50)), cfg, 'tesseract',
                                          lambda: 10, run, None, native_cli=True)
    assert result['status'] == 'orientation_failed_or_timed_out'
    assert result['failure_type'] == 'TimeoutExpired'


def test_optional_observation_error_retains_candidate():
    cfg = SimpleNamespace(dpi=150, max_pixels=10000, languages='eng', model_policy='default')
    def run(argv):
        if '--list-langs' in argv:
            raise OSError('optional observation unavailable')
        return SimpleNamespace(stdout=b'Rotate: 90\nOrientation confidence: 20.0\n')
    tsv = ('level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n'
           '5\t1\t1\t1\t1\t1\t1\t2\t4\t5\t95\ttext\n')
    result = bridge.orientation_candidate(Image.new('RGB', (40, 50)), cfg, 'tesseract',
                                          lambda: 10, run, lambda *args: ('text', tsv), native_cli=True)
    assert result['status'] == 'ocr_candidate'
    assert result['raw_text'] == 'text'
    assert result['transformed_size'] == (50, 40)
    assert result['traineddata_sha256_observed'] == {}
