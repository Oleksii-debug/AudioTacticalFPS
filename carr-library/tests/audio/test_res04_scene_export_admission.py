"""Independent RES-04 source tests for non-positioned mix, measurements and encoding."""
from contextlib import contextmanager
from pathlib import Path
import shutil
import wave
import pytest
from carr_library.audio import ffmpeg as audio
from carr_library.audio.jobs import RenderCancelled


def pcm(path, *, channels=2):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, 8000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x00\x10' * channels * 8000)
    return path


def dispatch(action, source, music, output, stop, ffmpeg):
    if action == 'mix':
        return audio.mix_scene(source, music, output, ffmpeg=ffmpeg, cancelled=stop)
    if action == 'encode':
        return audio.transcode(source, output, ffmpeg=ffmpeg, format='flac', metadata=music, cancelled=stop)
    if action == 'loudness':
        return audio.measure_loudness(source, ffmpeg=ffmpeg, cancelled=stop)
    if action == 'peak':
        return audio.measure_peak(source, cancelled=stop)
    raise AssertionError(action)


@pytest.mark.parametrize('action', ['mix', 'encode', 'loudness', 'peak'])
def test_initial_stop_never_reads_or_creates_destination(tmp_path, monkeypatch, action):
    def forbidden(*args, **kwargs):
        pytest.fail('A cancelled operation touched the filesystem.')
    monkeypatch.setattr(audio, 'regular_file', forbidden)
    monkeypatch.setattr(audio, '_destination', forbidden)
    with pytest.raises(RenderCancelled):
        dispatch(action, tmp_path/'missing.wav', None, tmp_path/'new'/'out', lambda: True, None)
    assert not (tmp_path/'new').exists()


@pytest.mark.parametrize('action', ['mix', 'encode'])
def test_invalid_controls_do_not_create_output_directory(tmp_path, action):
    source = pcm(tmp_path/'input.wav')
    output = tmp_path/'new'/'out'
    with pytest.raises(ValueError):
        if action == 'mix':
            audio.mix_scene(source, None, output, ffmpeg=None, music_gain=float('nan'))
        else:
            audio.transcode(source, output, ffmpeg=None, format=[])
    assert not output.parent.exists()


@pytest.mark.parametrize('action', ['mix', 'encode', 'loudness'])
def test_stop_after_native_return_skips_remaining_reads(tmp_path, monkeypatch, action):
    source = pcm(tmp_path/'source.wav')
    output = tmp_path/'result.wav'
    stopped = False
    original_info = audio.wav_info
    original_regular = audio.regular_file
    def no_late_info(path):
        assert not stopped, 'WAV header read after cancellation'
        return original_info(path)
    def no_late_regular(path):
        assert not stopped, 'File identity read after cancellation'
        return original_regular(path)
    def native(*args, **kwargs):
        nonlocal stopped
        stopped = True
        return ''
    monkeypatch.setattr(audio, 'wav_info', no_late_info)
    monkeypatch.setattr(audio, 'regular_file', no_late_regular)
    monkeypatch.setattr(audio, 'run_ffmpeg', native)
    with pytest.raises(RenderCancelled):
        dispatch(action, source, None, output, lambda: stopped, None)
    assert not output.exists()
    assert not list(tmp_path.glob('.mix-*'))
    assert not list(tmp_path.glob('.encode-*'))


@pytest.mark.parametrize('action', ['mix', 'encode', 'loudness'])
def test_native_input_leases_and_final_failure_precede_publication(tmp_path, monkeypatch, action):
    source = pcm(tmp_path/'source.wav')
    companion = None
    if action == 'mix':
        companion = pcm(tmp_path/'music.wav', channels=1)
    elif action == 'encode':
        companion = tmp_path/'chapters.ffmeta'
        companion.write_text(';FFMETADATA1\ntitle=test\n', encoding='utf-8')
    output = tmp_path/'result.wav'
    expected = {source} | ({companion} if companion else set())
    active = set()
    real_reader = audio.verified_reader
    @contextmanager
    def retained(path, *, expected_identity=None):
        path = Path(path)
        owned = path in expected and expected_identity is not None
        with real_reader(path, expected_identity=expected_identity) as stream:
            if owned:
                active.add(path)
            try:
                yield stream
            finally:
                if owned:
                    active.remove(path)
        if owned and path == source:
            raise RuntimeError('simulated final lease refusal')
    def native(ffmpeg, args, **kwargs):
        assert active == expected, 'Native reads ran without retained input leases'
        if action != 'loudness':
            pcm(Path(args[-1]))
        return '{"input_i":"-18.0","input_tp":"-3.0","input_lra":"0.0"}'
    monkeypatch.setattr(audio, 'verified_reader', retained)
    monkeypatch.setattr(audio, 'run_ffmpeg', native)
    with pytest.raises(RuntimeError, match='simulated final lease refusal'):
        dispatch(action, source, companion, output, lambda: False, None)
    assert not active and not output.exists()
    assert not list(tmp_path.glob('.mix-*'))
    assert not list(tmp_path.glob('.encode-*'))


def test_peak_observes_stop_at_lease_exit(tmp_path, monkeypatch):
    source = pcm(tmp_path/'source.wav')
    stopped = False
    real_reader = audio.verified_reader
    @contextmanager
    def retained(path, *, expected_identity=None):
        nonlocal stopped
        with real_reader(path, expected_identity=expected_identity) as stream:
            yield stream
        if expected_identity is not None:
            stopped = True
    monkeypatch.setattr(audio, 'verified_reader', retained)
    with pytest.raises(RenderCancelled):
        audio.measure_peak(source, cancelled=lambda: stopped)
