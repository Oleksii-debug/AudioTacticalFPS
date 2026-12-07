"""Clip admission, cancellation boundaries and real PCM DSP; no device claim."""
from contextlib import contextmanager
from hashlib import sha256
import math
from pathlib import Path
import struct
import wave

import pytest
from carr_library.audio import clip_audio as dsp
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.models import Clip


def tone(path, rate=8000, channels=1):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, rate, 'NONE', 'PCM'))
        data = bytearray()
        for n in range(rate):
            v = round(6000 * math.sin(2 * math.pi * 400 * n / rate))
            data.extend(struct.pack('<' + 'h' * channels, *([v] if channels == 1 else [v, v // 2])))
        stream.writeframes(data)


@pytest.mark.parametrize('rate', [8000.0, 48000.0, True, 7999, '8000', None])
def test_invalid_rate_before_destination(tmp_path, rate):
    source = tmp_path / 'source.wav'
    tone(source)
    out = tmp_path / 'not-created' / 'result.wav'
    with pytest.raises(ValueError, match='supported project sample rate'):
        dsp.process_clip(source, out, Clip('clip', source.name), ffmpeg=None, sample_rate=rate)
    assert not out.parent.exists()


@pytest.mark.parametrize('rate', [8000.0, 48000.0])
def test_clip_window_requires_integer_rate(tmp_path, rate):
    source = tmp_path / 'source.wav'
    tone(source)
    with pytest.raises(ValueError, match='supported project sample rate'):
        dsp.clip_window(Clip('clip', source.name), dsp.audio.wav_info(source), rate)


def test_invalid_clip_before_destination(tmp_path):
    source = tmp_path / 'source.wav'
    tone(source)
    out = tmp_path / 'not-created' / 'result.wav'
    with pytest.raises(ValueError, match='validated clip'):
        dsp.process_clip(source, out, None, ffmpeg=None, sample_rate=8000)
    assert not out.parent.exists()


def test_changed_source_before_destination(tmp_path):
    source = tmp_path / 'source.wav'
    tone(source)
    out = tmp_path / 'not-created' / 'result.wav'
    with pytest.raises(ValueError, match='changed before processing'):
        dsp.process_clip(source, out, Clip('clip', source.name), ffmpeg=None, sample_rate=8000,
                         expected_identity=('wrong',))
    assert not out.parent.exists()


PHASES = ('entry', 'source', 'destination', 'lease_enter', 'input_probe', 'window',
          'native_return', 'output_probe', 'source_recheck', 'lease_exit')


@pytest.mark.parametrize('stop_at', PHASES)
def test_cancellation_stops_before_next_boundary(monkeypatch, tmp_path, stop_at):
    source, out = tmp_path / 'Джерело.wav', tmp_path / 'Вихід.wav'
    tone(source)
    raw = sha256(source.read_bytes()).digest()
    clip = Clip('clip', source.name)
    calls = []
    stop = stop_at == 'entry'

    def mark(phase):
        nonlocal stop
        calls.append(phase)
        if phase == stop_at:
            stop = True

    regular = dsp.regular_file
    def inspect(path):
        mark('source' if 'source' not in calls else 'source_recheck')
        return regular(path)

    dest = dsp.audio._destination
    def destination(path):
        mark('destination')
        return dest(path)

    reader = dsp.verified_reader
    @contextmanager
    def lease(*args, **kwargs):
        with reader(*args, **kwargs) as stream:
            mark('lease_enter')
            yield stream
        if not stop or stop_at == 'lease_exit':
            mark('lease_exit')

    probe = dsp.audio.wav_info
    def wav_info(path):
        mark('input_probe' if Path(path) == source else 'output_probe')
        return probe(path)

    window = dsp.clip_window
    def clip_window(*args):
        mark('window')
        return window(*args)

    def render(_binary, arguments, *, cancelled):
        target = Path(arguments[-1])
        tone(target, channels=2)
        mark('native_return')

    def publish(*args, **kwargs):
        calls.append('publication')
        pytest.fail('A cancelled operation reached publication')

    monkeypatch.setattr(dsp, 'regular_file', inspect)
    monkeypatch.setattr(dsp.audio, '_destination', destination)
    monkeypatch.setattr(dsp, 'verified_reader', lease)
    monkeypatch.setattr(dsp.audio, 'wav_info', wav_info)
    monkeypatch.setattr(dsp, 'clip_window', clip_window)
    monkeypatch.setattr(dsp.audio, 'run_ffmpeg', render)
    monkeypatch.setattr(dsp, 'publish_noreplace', publish)
    with pytest.raises(RenderCancelled):
        dsp.process_clip(source, out, clip, ffmpeg=None, sample_rate=8000, cancelled=lambda: stop)
    assert calls == list(PHASES[1:PHASES.index(stop_at)+1])
    assert not out.exists() and not list(tmp_path.glob('.clip-*'))
    assert sha256(source.read_bytes()).digest() == raw


@pytest.mark.parametrize('source_rate,target_rate,channels,pan', [
    (8000, 16000, 1, -1), (16000, 8000, 1, 1),
    (44100, 48000, 2, 0), (48000, 44100, 2, 1),
])
def test_native_clip_pan_trim_gain_fades(tmp_path, source_rate, target_rate, channels, pan):
    from carr_library.audio.runtime import resolve_ffmpeg
    binary = resolve_ffmpeg()
    assert binary is not None, 'Actual FFmpeg required for this DSP test'
    source, out = tmp_path / 'Джерело.wav', tmp_path / 'Кліп.wav'
    tone(source, source_rate, channels)
    original = sha256(source.read_bytes()).digest()
    clip = Clip('clip', source.name, trim_start=.2, duration=.4, pan=pan,
                gain_db=-6, fade_in=.1, fade_out=.1)
    assert dsp.process_clip(source, out, clip, ffmpeg=binary, sample_rate=target_rate) == out
    info = dsp.audio.wav_info(out)
    assert (info.frames, info.rate, info.channels) == (round(.4 * target_rate), target_rate, 2)
    with out.open('rb') as stream:
        stream.seek(info.data_offset)
        data = struct.unpack('<' + 'h' * (info.data_size // 2), stream.read(info.data_size))
    left, right = data[::2], data[1::2]
    def rms(seq):
        return math.sqrt(sum(x*x for x in seq) / len(seq))
    middle = slice(round(.15*target_rate), round(.25*target_rate))
    active = left if pan != 1 else right
    expected = 6000 * (0.5 if channels == 2 and pan == 1 else 1) * 10**(-6/20) / math.sqrt(2)
    assert abs(rms(active[middle]) / expected - 1) < .02
    if pan == 0:
        assert 1.95 < rms(left[middle])/rms(right[middle]) < 2.05
    else:
        inactive = right if pan == -1 else left
        assert max(map(abs, inactive)) <= 1
    edge = round(.01*target_rate)
    assert rms(active[:edge]) < .12*rms(active[middle])
    assert rms(active[-edge:]) < .12*rms(active[middle])
    assert sha256(source.read_bytes()).digest() == original
    before = sha256(out.read_bytes()).digest()
    with pytest.raises(FileExistsError):
        dsp.process_clip(source, out, clip, ffmpeg=binary, sample_rate=target_rate)
    assert sha256(out.read_bytes()).digest() == before


@pytest.mark.parametrize('route,boundary', [
    ('retain', boundary) for boundary in ('entry', 'directory', 'lock', 'none')
] + [
    (route, boundary) for route in ('add', 'remove', 'duration', 'preview')
    for boundary in ('entry', 'lock', 'none')
])
def test_editor_stop_before_clip_worker(tmp_path, monkeypatch, route, boundary):
    """Stop at admission must not dispatch the edit, retention or preview."""
    from carr_library.audio import clips

    class ReachedWorker(Exception):
        pass

    editor = clips.ClipEditor('Words.', tmp_path)
    stopped = boundary == 'entry'
    calls = []
    original_directory = clips.checked_directory
    original_lock = clips.project_lock

    def directory(path):
        nonlocal stopped
        calls.append('directory')
        value = original_directory(path)
        if boundary == 'directory':
            stopped = True
        return value

    @contextmanager
    def lock(path):
        nonlocal stopped
        calls.append('lock')
        with original_lock(path):
            try:
                if boundary == 'lock':
                    stopped = True
                yield
            finally:
                calls.append('unlock')

    def worker(*args, **kwargs):
        calls.append('worker')
        raise ReachedWorker

    monkeypatch.setattr(clips, 'checked_directory', directory)
    monkeypatch.setattr(clips, 'project_lock', lock)
    monkeypatch.setattr(clips, '_retain_pcm_asset', worker)
    monkeypatch.setattr(editor, '_scene', worker)
    monkeypatch.setattr(editor, '_clip', worker)

    def run():
        if route == 'retain':
            return clips.retain_pcm_asset(tmp_path / 'unused.wav', tmp_path,
                                          cancelled=lambda: stopped)
        if route == 'preview':
            return editor.preview('clip', ffmpeg='unused', cancelled=lambda: stopped)
        return editor.apply({'action': route, 'clip_id': 'clip',
                             'scene_id': 'scene-000001', 'source': 'unused.wav'},
                            cancelled=lambda: stopped)

    # The no-Stop control deliberately stops at the first worker call, not
    # after actual audio work. All cancelled cases must avoid that call.
    with pytest.raises(ReachedWorker if boundary == 'none' else RenderCancelled):
        run()
    prefix = ['directory'] if route == 'retain' and boundary != 'entry' else []
    expected = prefix + {
        'entry': [], 'directory': [], 'lock': ['lock', 'unlock'],
        'none': ['lock', 'worker', 'unlock'],
    }[boundary]
    assert calls == expected
    assert (tmp_path / '.render.lock').exists() == (boundary in ('lock', 'none'))
    if boundary in ('lock', 'none'):
        # Actual project lock can be reacquired after cancellation/dispatch.
        with original_lock(tmp_path):
            pass
    assert not (tmp_path / 'assets').exists()
    assert not (tmp_path / 'cache').exists()
