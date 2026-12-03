"""Bounded scene admission and real PCM routing; no physical-device claim."""
import math
from pathlib import Path
import struct
import wave

import pytest
from carr_library.audio import clip_audio as mix
from carr_library.audio.jobs import RenderCancelled


def row():
    return ('clip.wav', 0, 'music')


def no_io(monkeypatch):
    monkeypatch.setattr(mix.audio, '_destination', lambda *_: pytest.fail('Destination accessed before admission'))


def test_oversized_generator_is_bounded(monkeypatch):
    destinations, consumed = [], []
    def destination(path):
        destinations.append(path)
        return Path(path)
    monkeypatch.setattr(mix.audio, '_destination', destination)
    def source():
        for n in range(100):
            consumed.append(n)
            yield row()
    with pytest.raises(ValueError, match='thirty-two'):
        mix.mix_tracks('core.wav', source(), 'out.wav', ffmpeg=None)
    assert len(consumed) == 33
    assert not destinations


@pytest.mark.parametrize('bad', [None, ('clip.wav',), ('clip.wav', True, 'music'), ('clip.wav', -1, 'music'), ('clip.wav', 0, 'other')])
def test_invalid_rows_before_destination(monkeypatch, bad):
    no_io(monkeypatch)
    with pytest.raises(ValueError):
        mix.mix_tracks('core.wav', [bad], 'out.wav', ffmpeg=None)


@pytest.mark.parametrize('duck', [0, 1, 'false', None])
def test_ducking_is_explicit(monkeypatch, duck):
    no_io(monkeypatch)
    with pytest.raises(ValueError, match='boolean'):
        mix.mix_tracks('core.wav', [], 'out.wav', ffmpeg=None, duck=duck)


@pytest.mark.parametrize('gain', [-1, .81, True, float('nan')])
def test_invalid_music_gain_before_io(monkeypatch, gain):
    no_io(monkeypatch)
    with pytest.raises(ValueError):
        mix.mix_tracks('core.wav', [], 'out.wav', ffmpeg=None, music='music.wav', music_gain=gain)


def test_already_cancelled_never_iterates(monkeypatch):
    no_io(monkeypatch)
    def source():
        pytest.fail('Cancelled operation consumed a row')
        yield row()
    with pytest.raises(RenderCancelled):
        mix.mix_tracks('core.wav', source(), 'out.wav', ffmpeg=None, cancelled=lambda: True)


def test_cancelled_during_admission(monkeypatch):
    no_io(monkeypatch)
    stop = False
    def source():
        nonlocal stop
        yield row()
        stop = True
        yield row()
        pytest.fail('Continued after cancellation')
    with pytest.raises(RenderCancelled):
        mix.mix_tracks('core.wav', source(), 'out.wav', ffmpeg=None, cancelled=lambda: stop)


def test_cancelled_on_iterator_end(monkeypatch):
    no_io(monkeypatch)
    stop = False
    def source():
        nonlocal stop
        yield row()
        stop = True
    with pytest.raises(RenderCancelled):
        mix.mix_tracks('core.wav', source(), 'out.wav', ffmpeg=None, cancelled=lambda: stop)


def test_exact_limit_is_admitted(monkeypatch):
    class Admitted(Exception): pass
    def destination(_): raise Admitted
    monkeypatch.setattr(mix.audio, '_destination', destination)
    with pytest.raises(Admitted):
        mix.mix_tracks('core.wav', (row() for _ in range(32)), 'out.wav', ffmpeg=None)


def test_cancelled_during_pcm_preflight(monkeypatch, tmp_path):
    paths = [tmp_path / name for name in ('core.wav', 'one.wav', 'two.wav')]
    for path in paths: tone(path, 8000, 400, 1000)
    original = mix.audio.wav_info
    seen = []
    def read(path):
        seen.append(Path(path))
        return original(path)
    monkeypatch.setattr(mix.audio, 'wav_info', read)
    monkeypatch.setattr(mix.audio, 'run_ffmpeg', lambda *a, **k: pytest.fail('Native launch after cancellation'))
    out = tmp_path / 'out.wav'
    with pytest.raises(RenderCancelled):
        mix.mix_tracks(paths[0], [(p, 0, 'music') for p in paths[1:]], out, ffmpeg=None,
                       cancelled=lambda: len(seen) >= 2)
    assert seen == paths[:2] and not out.exists()
    assert not list(tmp_path.glob('.clip-mix-*'))


def tone(path, frames, frequency, amplitude, *, rate=8000, active=None, channels=2):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, frames, 'NONE', 'not compressed'))
        raw = bytearray()
        for n in range(frames):
            v = round(amplitude * math.sin(2 * math.pi * n * frequency / rate)) if active is None or active(n) else 0
            raw.extend(struct.pack('<' + 'h' * channels, *([v] * channels)))
        stream.writeframes(raw)


def native_binary():
    from carr_library.audio.runtime import resolve_ffmpeg
    binary = resolve_ffmpeg()
    assert binary is not None, 'Actual FFmpeg required for this test'
    return binary


def read_left(path):
    with wave.open(str(path), 'rb') as stream:
        geometry = (stream.getnframes(), stream.getframerate(), stream.getnchannels())
        data = struct.unpack('<' + 'h' * (geometry[0] * geometry[2]), stream.readframes(geometry[0]))
    return geometry, data[::geometry[2]]


def component(samples, frequency, start, end, rate=8000):
    seq = samples[start:end]
    s = sum(v * math.sin(2 * math.pi * (start+n)*frequency/rate) for n,v in enumerate(seq))
    c = sum(v * math.cos(2 * math.pi * (start+n)*frequency/rate) for n,v in enumerate(seq))
    return 2 * math.hypot(s,c) / len(seq)


def test_mutable_generator_rows_keep_each_position(tmp_path):
    core, clip, out = [tmp_path / name for name in ('core.wav','clip.wav','out.wav')]
    tone(core, 8000, 400, 0)
    tone(clip, 800, 700, 5000)
    def source():
        item = [clip, 800, 'sfx']
        yield item
        item[1] = 4000
        yield item
    mix.mix_tracks(core, source(), out, ffmpeg=native_binary(), duck=False)
    geometry, values = read_left(out)
    assert geometry == (8000, 8000, 2)
    assert component(values,700,800,1600) > 4000
    assert component(values,700,4000,4800) > 4000
    assert max(map(abs, values[2000:3600])) <= 1


def test_native_four_track_scene_ducks_bed_without_changing_frames(tmp_path):
    core, bed, music, reaction = [tmp_path / name for name in ('Діалог.wav','Фон.wav','Музика.wav','Реакція.wav')]
    tone(core, 32000, 400, 12000, active=lambda n: 8000 <= n < 16000)
    tone(bed, 32000, 600, 3000)
    tone(music, 32000, 1000, 5000, channels=1)
    tone(reaction, 1600, 1400, 3500)
    inputs = [core, bed, music, reaction]
    hashes = [p.read_bytes() for p in inputs]
    outputs = []
    for duck in (False, True):
        out = tmp_path / f'mix-{duck}.wav'
        mix.mix_tracks(core, [(bed,0,'ambience'),(reaction,24000,'sfx')], out,
                       ffmpeg=native_binary(), music=music, music_gain=.5, duck=duck)
        geometry, values = read_left(out)
        assert geometry == (32000,8000,2)
        assert max(map(abs,values)) < 32767
        assert component(values,400,10400,14400) > 11000
        assert component(values,1400,24400,25200) > 3000
        outputs.append(values)
    dry, wet = outputs
    for freq in (600,1000):
        assert component(wet,freq,10400,14400) < .8*component(dry,freq,10400,14400)
        assert component(wet,freq,2000,6000) > .95*component(dry,freq,2000,6000)
    assert hashes == [p.read_bytes() for p in inputs]
