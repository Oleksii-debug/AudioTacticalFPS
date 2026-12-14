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


@pytest.mark.parametrize('kind', ['stop', 'keyboard', 'system', 'timeout', 'standalone'])
def test_primary_orientation_failure_survives_derived_close(monkeypatch, kind):
    from hashlib import sha256
    from carr_library.extract import page_ocr
    source = Image.new('RGB', (12, 8), 'white')
    source.putpixel((0, 0), (1, 2, 3))
    before = sha256(source.tobytes()).hexdigest()
    retained, closes = [], []
    armed = True
    primary = {'stop': InterruptedError('Stop'), 'keyboard': KeyboardInterrupt('keyboard'),
               'system': SystemExit('system'), 'timeout': subprocess.TimeoutExpired('fixture', 1),
               'standalone': None}[kind]
    original_candidate = bridge.candidate_image

    def candidate(image, evidence):
        derived = original_candidate(image, evidence)
        retained.append(derived)
        original_close = derived.close
        if armed:
            def bad_close():
                closes.append(1)
                original_close()
                raise OSError('injected close failure')
            derived.close = bad_close
        return derived

    def recognize(image, name):
        if armed and primary is not None:
            raise primary
        return 'text', 'tsv'

    def run(argv):
        return SimpleNamespace(stdout=b'Rotate: 90\nOrientation confidence: 25\n')

    monkeypatch.setattr(bridge, 'candidate_image', candidate)
    monkeypatch.setattr(bridge, '_model_observations', lambda *args: {'eng': 'fixture'})
    monkeypatch.setattr(page_ocr, '_matching_ocr_blocks', lambda *args: [{'text': 'text'}])
    cfg = SimpleNamespace(dpi=240, max_pixels=1000, model_policy='default', languages='eng')
    try:
        if kind in ('stop', 'keyboard', 'system'):
            with pytest.raises(type(primary)) as caught:
                bridge.orientation_candidate(source, cfg, 'synthetic', lambda: 10,
                                             run, recognize, native_cli=True)
            assert caught.value is primary
            assert any('cleanup failure' in note for note in primary.__notes__)
        else:
            result = bridge.orientation_candidate(source, cfg, 'synthetic', lambda: 10,
                                                  run, recognize, native_cli=True)
            assert result['status'] == 'orientation_failed_or_timed_out'
            assert result['failure_type'] == ('TimeoutExpired' if kind == 'timeout' else 'OSError')
        assert len(closes) == 1
        with pytest.raises(ValueError, match='closed image'):
            retained[0].tobytes()
        armed = False
        result = bridge.orientation_candidate(source, cfg, 'synthetic', lambda: 10,
                                              run, recognize, native_cli=True)
        assert result['status'] == 'ocr_candidate' and result['raw_text'] == 'text'
        with pytest.raises(ValueError, match='closed image'):
            retained[1].tobytes()
        assert sha256(source.tobytes()).hexdigest() == before
    finally:
        source.close()

