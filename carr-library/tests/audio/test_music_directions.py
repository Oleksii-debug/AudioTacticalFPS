"""Typed composition directions: actual bounded MIDI and FFmpeg PCM, no model-quality claim."""
from array import array
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys

import pytest

from carr_library.audio import music
from carr_library.audio.ffmpeg import wav_info
from carr_library.audio.models import MusicDirection
from carr_library.audio.runtime import resolve_ffmpeg


@pytest.fixture
def ffmpeg():
    value = resolve_ffmpeg()
    assert value and Path(value).is_file(), 'The receiving gate must supply its reviewed FFmpeg runtime.'
    return value


def samples(path):
    info = wav_info(path)
    with Path(path).open('rb') as stream:
        stream.seek(info.data_offset)
        value = array('h', stream.read(info.data_size))
    if sys.byteorder != 'little':
        value.byteswap()
    return info, value


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def test_absent_direction_preserves_the_original_midi_note_request_and_settings(tmp_path, ffmpeg):
    options = dict(duration=.75, sample_rate=8000, mood='calm', tempo=120, seed=12, ffmpeg=ffmpeg)
    first = music.render_music(tmp_path / 'old.wav', **options)
    second = music.render_music(tmp_path / 'none.wav', direction=None, **options)
    assert first['path'].read_bytes() == second['path'].read_bytes()
    assert first['midi'].read_bytes() == second['midi'].read_bytes()
    assert 'direction' not in first['provenance'] and 'direction_revision' not in first['provenance']
    assert 'direction' not in json.loads((tmp_path / 'old.music-work/state.json').read_text(encoding='utf-8'))['settings']
    assert b'\x00\xc0\x04\x00\xc1\x58' in first['midi'].read_bytes()


@pytest.mark.parametrize('meter,signature,quarter_beats', [
    ('3/4', bytes((3, 2, 24, 8)), 3),
    ('4/4', bytes((4, 2, 24, 8)), 4),
    ('6/8', bytes((6, 3, 24, 8)), 3),
])
def test_actual_midi_and_pcm_keep_exact_selected_meter_key_and_instrument(tmp_path, ffmpeg, meter, signature, quarter_beats):
    direction = MusicDirection(genre='classical', instrumentation='strings', key='D',
                               mode='minor', meter=meter, intensity=.6)
    result = music.render_music(tmp_path / 'directed.wav', duration=1.125, sample_rate=8000,
                               tempo=120, seed=19, ffmpeg=ffmpeg, direction=direction)
    raw = result['midi'].read_bytes()
    assert raw[:14] == b'MThd' + struct.pack('>IHHH', 6, 0, 1, 480)
    assert struct.unpack('>I', raw[18:22])[0] == len(raw) - 22
    assert b'\x00\xff\x58\x04' + signature in raw
    assert b'\x00\xff\x59\x02\xff\x01' in raw  # D minor: one flat, minor.
    programs = music.INSTRUMENT_PROGRAMS['strings']
    assert bytes((0, 0xc0, programs[0], 0, 0xc1, programs[1])) in raw
    assert raw.endswith(b'\xff\x2f\x00')
    info, values = samples(result['path'])
    assert (info.frames, info.rate, info.channels) == (9000, 8000, 1)
    assert max(map(abs, values)) > 0
    assert direction.quarter_beats == quarter_beats
    assert result['provenance']['direction'] == asdict(direction)
    assert result['provenance']['sha256'] == digest(result['path'])


@pytest.mark.parametrize('genre', ['ambient', 'cinematic', 'classical', 'electronic'])
def test_composition_preset_and_intensity_affect_bounded_original_notes(genre):
    options = dict(sample_rate=8000, tempo=120, mood='calm', seed=7, total_frames=64000)
    direction = MusicDirection(genre=genre, key='F#', mode='minor', intensity=1)
    loud = music._notes_for_bars(0, 2, direction=direction, **options)
    quiet = music._notes_for_bars(0, 2, direction=replace(direction, intensity=.5), **options)
    assert len(loud) == 2 * (3 + {'ambient': 2, 'cinematic': 4, 'classical': 6, 'electronic': 8}[genre])
    assert [(n.start, n.end, n.pitch, n.channel) for n in loud] == [
        (n.start, n.end, n.pitch, n.channel) for n in quiet]
    assert all(q.velocity == round(n.velocity * .5) for n, q in zip(loud, quiet))
    assert all(0 <= n.start < n.end <= 64000 and 0 <= n.pitch <= 127 for n in loud)
    assert all((n.pitch - 66) % 12 in (0, 2, 3, 5, 7, 8, 10) for n in loud)


def test_actual_zero_intensity_and_exact_frame_fades_are_explicit_not_normalized(tmp_path, ffmpeg):
    base = MusicDirection(intensity=.8)
    options = dict(duration=1, sample_rate=8000, tempo=120, seed=4, ffmpeg=ffmpeg)
    dry = music.render_music(tmp_path / 'dry.wav', direction=base, **options)
    faded = music.render_music(tmp_path / 'fade.wav',
                               direction=replace(base, fade_in=.2, fade_out=.2), **options)
    silent = music.render_music(tmp_path / 'zero.wav', direction=replace(base, intensity=0), **options)
    dry_info, a = samples(dry['path'])
    fade_info, b = samples(faded['path'])
    zero_info, c = samples(silent['path'])
    assert (dry_info.frames, fade_info.frames, zero_info.frames) == (8000, 8000, 8000)
    assert max(map(abs, c)) == 0 and max(map(abs, a)) > 0
    assert b[0] == 0
    assert sum(abs(x) for x in b[:800]) < sum(abs(x) for x in a[:800]) * .6
    assert sum(abs(x) for x in b[-800:]) < sum(abs(x) for x in a[-800:]) * .6
    assert max(abs(x-y) for x,y in zip(a[2400:5600], b[2400:5600])) <= 1
    assert faded['provenance']['fade_frames'] == {'in': 1600, 'out': 1600}
    assert digest(dry['path']) != digest(faded['path'])


def test_direction_changes_cannot_reuse_another_score_checkpoint(tmp_path, ffmpeg):
    target = tmp_path / 'score.wav'
    direction = MusicDirection(key='C')
    result = music.render_music(target, duration=.6, sample_rate=8000, ffmpeg=ffmpeg, direction=direction)
    before = (tmp_path / 'score.music-work/state.json').read_bytes()
    for path in (result['path'], result['midi'], result['manifest']):
        path.unlink()
    with pytest.raises(ValueError, match='another score'):
        music.render_music(target, duration=.6, sample_rate=8000, ffmpeg=ffmpeg,
                           direction=replace(direction, key='D'))
    assert (tmp_path / 'score.music-work/state.json').read_bytes() == before
    assert not target.exists()


def test_directed_cancel_and_resume_reuse_real_completed_pcm_chunk(tmp_path, ffmpeg):
    target = tmp_path / 'resume.wav'
    direction = MusicDirection(meter='3/4', genre='ambient', fade_in=.01, fade_out=.01)
    cancelled = False
    def status(message):
        nonlocal cancelled
        cancelled = True
    options = dict(duration=6.25, sample_rate=8000, tempo=120, seed=8,
                   ffmpeg=ffmpeg, direction=direction)
    with pytest.raises(InterruptedError):
        music.render_music(target, **options, cancelled=lambda: cancelled, on_status=status)
    state = tmp_path / 'resume.music-work/state.json'
    saved = json.loads(state.read_text(encoding='utf-8'))
    assert len(saved['chunks']) == 1 and not target.exists()
    chunk = (state.parent / 'part-00000000.wav').read_bytes()
    result = music.render_music(target, **options)
    assert result['provenance']['reused_chunks'] == 1
    assert (state.parent / 'part-00000000.wav').read_bytes() == chunk
    assert wav_info(result['path']).frames == 50000


def test_excessive_fades_refuse_before_starting_any_native_process(tmp_path, ffmpeg, monkeypatch):
    monkeypatch.setattr(music, '_run', lambda *a, **k: pytest.fail('Invalid fades reached a native process.'))
    with pytest.raises(ValueError, match='exceed'):
        music.render_music(tmp_path / 'refused.wav', duration=.1, sample_rate=8000, ffmpeg=ffmpeg,
                           direction=MusicDirection(fade_in=.1, fade_out=.1))
    assert not (tmp_path / 'refused.wav').exists()
