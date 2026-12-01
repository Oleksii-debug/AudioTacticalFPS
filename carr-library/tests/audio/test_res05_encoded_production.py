"""Full source-tree production integration; run with a configured FFmpeg."""
import hashlib
import os
from pathlib import Path
import shutil

import pytest
from carr_library.audio import production, peak_guard
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.export_measurement import measure_encoded_output


@pytest.fixture
def binary():
    path = os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg')
    if not path or not Path(path).is_file():
        pytest.skip('Requires installed FFmpeg')
    return Path(path).absolute()


def plan(format):
    return production.parse_script(
        f'[output format={format} sample_rate=24000 stems=false]\n'
        '[music mood=calm tempo=90 gain=0.15 seed=7]\n[pause 2]')


@pytest.mark.parametrize('format', ['wav', 'flac', 'mp3'])
def test_production_receipt_and_verified_reuse(tmp_path, binary, monkeypatch, format):
    selected = plan(format)
    first = production.render_project(selected, tmp_path, engine=None, ffmpeg=binary)
    output = Path(first['output'])
    assert first['measurement_artifact'] == 'master.wav'
    assert first['frames'] == 48000
    assert output.name == 'master.' + format
    if format == 'wav':
        assert 'encoded_measurements' not in first
        assert 'encoded_peak_guard' not in first
    else:
        expected = measure_encoded_output(output, format=format, ffmpeg=binary)
        assert first['encoded_measurements'] == expected
        assert peak_guard.peak_guard_matches(first['encoded_peak_guard'], expected)
        assert expected['sha256'] == hashlib.sha256(output.read_bytes()).hexdigest()
    def fail(*args, **kwargs):
        pytest.fail('A verified complete export must not be encoded or measured again')
    monkeypatch.setattr(peak_guard, 'measure_encoded_output', fail)
    second = production.render_project(selected, tmp_path, engine=None, ffmpeg=binary)
    assert second['run_key'] == first['run_key']
    assert second.get('encoded_measurements') == first.get('encoded_measurements')
    assert second.get('encoded_peak_guard') == first.get('encoded_peak_guard')


def test_cancel_before_encoded_receipt_publication(tmp_path, binary, monkeypatch):
    selected = plan('mp3')
    def cancel(*args, **kwargs):
        raise RenderCancelled('cancel encoded measurement')
    monkeypatch.setattr(peak_guard, 'measure_encoded_output', cancel)
    with pytest.raises(RenderCancelled):
        production.render_project(selected, tmp_path, engine=None, ffmpeg=binary)
    assert not list((tmp_path / 'renders').glob('*/complete.json'))
    monkeypatch.setattr(peak_guard, 'measure_encoded_output', measure_encoded_output)
    resumed = production.render_project(selected, tmp_path, engine=None, ffmpeg=binary)
    assert resumed['status'] == 'complete'
    assert resumed['encoded_measurements']['artifact'] == 'master.mp3'
    assert peak_guard.peak_guard_matches(resumed['encoded_peak_guard'], resumed['encoded_measurements'])
