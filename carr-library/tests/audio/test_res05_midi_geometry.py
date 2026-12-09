"""Independent SMF geometry and long score writer regression coverage (no audio backend)."""
import struct
from fractions import Fraction
import pytest
from carr_library.audio.music import _write_midi
from carr_library.audio.models import MusicDirection


def parse_score(path):
    data = path.read_bytes()
    assert data[:14] == b'MThd' + struct.pack('>IHHH', 6, 0, 1, 480)
    assert data[14:18] == b'MTrk'
    assert int.from_bytes(data[18:22], 'big') == len(data)-22
    i, tick = 22, 0
    events = []
    while i < len(data):
        delta = 0
        for _ in range(4):
            b = data[i]; i += 1
            delta = (delta << 7) | (b & 127)
            if b < 128:
                break
        else:
            raise AssertionError('invalid VLQ')
        tick += delta
        status = data[i]; i += 1
        if status == 255:
            kind, length = data[i:i+2]; i += 2
            payload = data[i:i+length]; i += length
            events.append((tick, status, kind, payload))
        elif status in (192, 193):
            events.append((tick, status, data[i], None)); i += 1
        else:
            assert status in (128,129,144,145)
            pitch, velocity = data[i:i+2]; i += 2
            assert pitch < 128 and velocity < 128
            events.append((tick,status,pitch,velocity))
    assert i == len(data)
    assert events[-1][1:] == (255,47,b'')
    return events


@pytest.mark.parametrize('rate,tempo', [(8000,30),(22050,137.3),(48000,90),(96000,240)])
@pytest.mark.parametrize('meter', ['3/4','4/4','6/8'])
def test_score_geometry(tmp_path, rate, tempo, meter):
    direction=MusicDirection(meter=meter, instrumentation='strings', key='Eb', mode='minor')
    frames=round(rate*21.125)
    args=dict(frames=frames,sample_rate=rate,mood='bright',tempo=tempo,seed=13,cancelled=lambda:False,direction=direction)
    a,b=tmp_path/'a.mid',tmp_path/'b.mid'
    _write_midi(a,**args); _write_midi(b,**args)
    assert a.read_bytes()==b.read_bytes()
    events=parse_score(a)
    assert events[:5]==[(0,255,81,round(60_000_000/tempo).to_bytes(3,'big')),(0,255,88,bytes((int(meter[0]),2 if meter[-1]=='4' else 3,24,8))),(0,255,89,b'\xfa\x01'),(0,192,48,None),(0,193,48,None)]
    active=set()
    for tick,status,pitch,velocity in events[5:-1]:
        key=(status&15,pitch)
        if status&240==144:
            assert velocity>0 and key not in active
            active.add(key)
        else:
            assert key in active
            active.remove(key)
    assert not active
    assert abs(events[-1][0]-round(frames/rate*tempo/60*480)) <= 1


def test_two_hour_midi_stream(tmp_path):
    path=tmp_path/'long.mid'
    _write_midi(path,frames=7200*48000,sample_rate=48000,mood='energetic',tempo=173.5,seed=19,cancelled=lambda:False,direction=MusicDirection(meter='6/8',genre='electronic'))
    events=parse_score(path)
    assert abs(Fraction(events[-1][0] * round(60_000_000 / 173.5), 480_000_000) - 7200) <= Fraction(round(60_000_000 / 173.5), 480_000_000)
    assert 100000 < path.stat().st_size < 5000000


@pytest.mark.parametrize('rate,tempo', [(8000,123.51),(22050,137.3),(48000,173.4567),(96000,239.99)])
def test_two_hour_wire_duration(tmp_path, rate, tempo):
    path = tmp_path / 'long.mid'
    frames = round(rate * 7200.125)
    direction = MusicDirection(meter='6/8', genre='electronic')
    _write_midi(path, frames=frames, sample_rate=rate, mood='bright', tempo=tempo,
                seed=19, cancelled=lambda:False, direction=direction)
    events = parse_score(path)
    micros = int.from_bytes(events[0][3], 'big')
    tick = Fraction(micros, 480_000_000)
    # The SMF reader sees integer microseconds, not the requested decimal BPM.
    assert abs(events[-1][0] * tick - Fraction(frames, rate)) <= tick


@pytest.mark.parametrize('rate', [8000,16000,22050,24000,44100,48000,96000])
@pytest.mark.parametrize('tempo', [123.51,137.3,173.4567,239.99])
@pytest.mark.parametrize('meter', ['4/4','6/8'])
def test_late_window_wire_ticks_match_absolute_score(tmp_path, rate, tempo, meter):
    from carr_library.audio import music
    direction = MusicDirection(meter=meter, genre='electronic')
    span = rate * direction.quarter_beats * 60 / tempo
    first = int(7200 * rate / span)
    # Start slightly before the first score bar, like a FluidSynth preroll.
    origin = round(first * span) - rate // 7
    end = round((first + 4) * span)
    path = tmp_path / 'window.mid'
    kwargs = dict(sample_rate=rate, tempo=tempo, mood='bright', seed=19, direction=direction)
    _write_midi(path, frames=end-origin, first_bar=first, start_frame=origin,
                cancelled=lambda:False, **kwargs)
    events = parse_score(path)
    micros = int.from_bytes(events[0][3], 'big')
    rate_ticks = Fraction(480_000_000, micros * rate)
    origin_tick = round(origin * rate_ticks)
    expected = []
    for note in music._notes_for_bars(first, 4, total_frames=end, **kwargs):
        if note.velocity == 0:
            continue
        on = max(0, round(note.start * rate_ticks) - origin_tick)
        off = max(on+1, round(note.end * rate_ticks) - origin_tick)
        expected.extend(((on, 144+note.channel, note.pitch, note.velocity),
                         (off, 128+note.channel, note.pitch, 0)))
    actual = [event for event in events if event[1] in (128,129,144,145)]
    assert sorted(actual) == sorted(expected)
    assert events[-1][0] == max(max(event[0] for event in expected), round(end * rate_ticks) - origin_tick)


@pytest.mark.parametrize('engine,backend', [('procedural','library'),('fluidsynth','cli'),('fluidsynth','library'),('musicgen','library'),('ace-step','library')])
@pytest.mark.parametrize('tempo', [90,120,123.51,240])
def test_wire_clock_checkpoint_identity(tmp_path, monkeypatch, engine, backend, tempo):
    import hashlib
    import json
    from types import SimpleNamespace
    from carr_library.audio import music

    class FixtureManifest:
        def __init__(self):
            self.engine = engine
            self.settings = {'backend': backend, 'chunk_seconds': 30}
        def verify(self, **kwargs):
            pass
        def cache_identity(self):
            return {'fixture': engine, 'backend': backend}

    monkeypatch.setattr(music, 'LocalModelManifest', FixtureManifest)
    monkeypatch.setattr(music, '_music_profile', lambda *args: None)
    monkeypatch.setattr(music, '_run', lambda *args, **kwargs: b'fixture version')
    binary = tmp_path / 'fixture-executable'
    binary.write_bytes(b'local test only')
    monkeypatch.setattr(music, '_binary', lambda path: binary)
    monkeypatch.setattr(music.shutil, 'disk_usage', lambda path: SimpleNamespace(free=2**50))
    def stop_before_render(*args, **kwargs):
        raise InterruptedError('fixture: stop before rendering')
    for renderer in ('_render_procedural_chunk', '_render_fluidsynth_chunk',
                     '_render_musicgen_chunk', '_render_acestep_chunk'):
        monkeypatch.setattr(music, renderer, stop_before_render)
    target = tmp_path / 'cue.wav'
    options = dict(duration=1, sample_rate=8000, tempo=tempo, engine=engine,
                   manifest=None if engine == 'procedural' else FixtureManifest(), ffmpeg=binary)
    with pytest.raises(InterruptedError, match='stop before rendering'):
        music._render_music(target, **options)
    state_path = tmp_path / 'cue.music-work' / 'state.json'
    state = json.loads(state_path.read_text(encoding='utf-8'))
    changed = engine in ('procedural','fluidsynth') and tempo in (90,123.51)
    assert state['settings'].pop('midi_wire_timing_revision', None) == (1 if changed else None)
    state['settings_sha256'] = hashlib.sha256(json.dumps(
        state['settings'], sort_keys=True, separators=(',', ':'),
        allow_nan=False).encode('utf-8')).hexdigest()
    state_path.write_text(json.dumps(state), encoding='utf-8')
    old_bytes = state_path.read_bytes()
    if changed:
        with pytest.raises(ValueError, match='another score'):
            music._render_music(target, **options)
    else:
        with pytest.raises(InterruptedError, match='stop before rendering'):
            music._render_music(target, **options)
    assert state_path.read_bytes() == old_bytes
    assert not target.exists()


@pytest.mark.parametrize('delta,expected', [
    (0x0fffffff, []),
    (0x10000000, [0x0fffffff]),
    (2 * 0x0fffffff + 3, [0x0fffffff, 2 * 0x0fffffff]),
])
def test_midi_long_delta_encoding(tmp_path, delta, expected):
    from carr_library.audio.music import _write_midi_event
    from io import BytesIO

    track = BytesIO()
    _write_midi_event(track, delta, b'\xff\x2f\x00', lambda: False)
    payload = track.getvalue()
    path = tmp_path / 'delta.mid'
    path.write_bytes(b'MThd' + struct.pack('>IHHH', 6, 0, 1, 480) +
                     b'MTrk' + struct.pack('>I', len(payload)) + payload)
    assert parse_score(path) == [(tick, 255, 1, b'') for tick in expected] + [(delta, 255, 47, b'')]


def test_midi_long_delta_cancellation():
    from carr_library.audio.music import _write_midi_event
    from io import BytesIO

    stream = BytesIO()
    calls = iter((False, True))
    with pytest.raises(InterruptedError, match='cancelled'):
        _write_midi_event(stream, 2 * 0x0fffffff + 1,
                          b'\xff\x2f\x00', lambda: next(calls))
    assert stream.getvalue() == b'\xff\xff\xff\x7f\xff\x01\x00'


def test_forty_hour_silent_score_midi(tmp_path):
    # The legal PCM budget permits this at 8 kHz. Zero musical intensity
    # intentionally generates no sounding MIDI events; the end tick must
    # nevertheless retain the full duration, even beyond one VLQ.
    path = tmp_path / 'silent.mid'
    rate, seconds = 8000, 40 * 3600
    _write_midi(path, frames=seconds * rate, sample_rate=rate, mood='calm',
                tempo=240, seed=13, cancelled=lambda: False,
                direction=MusicDirection(intensity=0))
    events = parse_score(path)
    assert events[5:] == [(0x0fffffff, 255, 1, b''),
                          (seconds * 1920, 255, 47, b'')]
    assert path.stat().st_size < 128
