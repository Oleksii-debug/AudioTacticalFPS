"""Master bypass and cancellation at actual source admission boundaries."""
from array import array
import hashlib
import math
from pathlib import Path
import sys
import wave

import pytest

from carr_library.audio import mastering
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.models import Effect
from carr_library.audio.runtime import resolve_ffmpeg


def stereo(path, *, frames=80, rate=8000):
    values = array('h', (round(5000 * math.sin(2 * math.pi * frequency * i / rate))
                        for i in range(frames) for frequency in (311, 487)))
    if sys.byteorder != 'little':
        values.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((2, 2, rate, frames, 'NONE', 'PCM'))
        stream.writeframes(values.tobytes())
    return path


def pcm(path):
    info = mastering.audio.wav_info(path)
    with Path(path).open('rb') as stream:
        stream.seek(info.data_offset)
        return stream.read(info.frames * info.channels * 2)


@pytest.fixture
def ffmpeg():
    path = resolve_ffmpeg()
    if path is None:
        pytest.skip('Local FFmpeg is required for native PCM qualification.')
    return path


def test_cancelled_master_does_not_create_destination(tmp_path):
    source = stereo(tmp_path / 'input.wav')
    out = tmp_path / 'new' / 'output.wav'
    with pytest.raises(RenderCancelled):
        mastering.process_master(source, out, ffmpeg='unused', cancelled=lambda: True)
    assert not out.parent.exists()


@pytest.mark.parametrize('point', ['destination', 'identity', 'probe', 'compiler', 'native', 'output-probe'])
def test_master_cancel_before_following_stage(tmp_path, monkeypatch, point):
    source = stereo(tmp_path / 'input.wav')
    out = tmp_path / 'output.wav'
    stopped = False
    calls = []
    def mark(name):
        nonlocal stopped
        calls.append(name)
        if point == name:
            stopped = True
    def wrap(owner, name, label):
        original = getattr(owner, name)
        def wrapped(*args, **kwargs):
            result = original(*args, **kwargs)
            mark(label)
            return result
        monkeypatch.setattr(owner, name, wrapped)
    wrap(mastering.audio, '_destination', 'destination')
    wrap(mastering, 'file_identity', 'identity')
    real_probe = mastering.audio.wav_info
    def probe(path):
        result = real_probe(path)
        mark('probe' if Path(path) == source else 'output-probe')
        return result
    monkeypatch.setattr(mastering.audio, 'wav_info', probe)
    def compiler(*args, **kwargs):
        mark('compiler')
        return []
    monkeypatch.setattr(mastering.audio, 'effect_filters', compiler)
    def run(_ffmpeg, args, **kwargs):
        stereo(Path(args[-1]))
        mark('native')
    monkeypatch.setattr(mastering.audio, 'run_ffmpeg', run)
    with pytest.raises(RenderCancelled):
        mastering.process_master(source, out, ffmpeg='unused', cancelled=lambda: stopped)
    assert calls[-1] == point
    assert not out.exists() and not list(tmp_path.glob('.master-*'))


def test_cancelled_split_does_not_probe(tmp_path, monkeypatch):
    source = stereo(tmp_path / 'input.wav')
    called = []
    real = mastering.audio.wav_info
    monkeypatch.setattr(mastering.audio, 'wav_info', lambda p: (called.append(p), real(p))[1])
    with pytest.raises(RenderCancelled):
        mastering.split_master(source, [(0, 80)], tmp_path / 'chapters', cancelled=lambda: True)
    assert not called and not (tmp_path / 'chapters').exists()


@pytest.mark.parametrize('count', [1, 64, 4096])
def test_split_cancels_admission_after_first_destination(tmp_path, monkeypatch, count):
    source = stereo(tmp_path / 'input.wav', frames=count)
    called = []
    real = mastering.audio._destination
    monkeypatch.setattr(mastering.audio, '_destination', lambda p: (called.append(p), real(p))[1])
    with pytest.raises(RenderCancelled):
        mastering.split_master(source, [(i, i + 1) for i in range(count)], tmp_path / 'chapters',
                               cancelled=lambda: bool(called))
    assert len(called) == 1
    assert not list((tmp_path / 'chapters').iterdir())


def test_split_cancel_after_input_probe(tmp_path, monkeypatch):
    source = stereo(tmp_path / 'input.wav')
    called = []
    real = mastering.audio.wav_info
    monkeypatch.setattr(mastering.audio, 'wav_info', lambda p: (called.append(p), real(p))[1])
    with pytest.raises(RenderCancelled):
        mastering.split_master(source, [(0, 80)], tmp_path / 'chapters', cancelled=lambda: bool(called))
    assert not (tmp_path / 'chapters').exists()


def test_zero_mix_does_not_invoke_native_filter_compiler(tmp_path, monkeypatch, ffmpeg):
    source = stereo(tmp_path / 'input.wav')
    def forbidden(*args, **kwargs):
        raise AssertionError('dry chain must not enter the native filter compiler')
    monkeypatch.setattr(mastering.audio, 'effect_filters', forbidden)
    out = mastering.process_master(source, tmp_path / 'dry.wav', ffmpeg=ffmpeg,
                                  effects=(Effect('gain'),), mix=0)
    assert len(pcm(out)) == len(pcm(source))


@pytest.mark.parametrize('effects', [(object(),), (Effect('tempo'),)])
def test_zero_mix_keeps_structural_and_timeline_validation(tmp_path, effects):
    source = stereo(tmp_path / 'input.wav')
    with pytest.raises(ValueError):
        mastering.process_master(source, tmp_path / 'dry.wav', ffmpeg='unused', effects=effects, mix=0)
    assert not (tmp_path / 'dry.wav').exists()


def test_native_dry_master_retains_dormant_high_frequency_effect(tmp_path, ffmpeg):
    source = stereo(tmp_path / 'input.wav', frames=800)
    effects = (Effect('highshelf', (('frequency', 5000), ('gain_db', 6))),)
    dry = mastering.process_master(source, tmp_path / 'dry.wav', ffmpeg=ffmpeg, effects=effects, mix=0)
    baseline = mastering.process_master(source, tmp_path / 'empty.wav', ffmpeg=ffmpeg)
    assert pcm(dry) == pcm(baseline)
    with pytest.raises(ValueError, match='frequency'):
        mastering.process_master(source, tmp_path / 'wet.wav', ffmpeg=ffmpeg, effects=effects, mix=1)
    assert not (tmp_path / 'wet.wav').exists()


@pytest.mark.parametrize('rate', [8000, 16000, 44100, 48000, 96000])
@pytest.mark.parametrize('mix', [0, .5, 1])
def test_native_master_gain_and_chapter_roundtrip(tmp_path, ffmpeg, rate, mix):
    frames = rate // 10 + 3
    source = stereo(tmp_path / 'Вхід.wav', frames=frames, rate=rate)
    original = hashlib.sha256(source.read_bytes()).digest()
    out = mastering.process_master(source, tmp_path / 'Майстер.wav', ffmpeg=ffmpeg,
                                  effects=(Effect('gain', (('gain_db', -6),)),), mix=mix)
    info = mastering.audio.wav_info(out)
    assert (info.frames, info.rate, info.channels) == (frames, rate, 2)
    a, b = array('h', pcm(source)), array('h', pcm(out))
    if sys.byteorder != 'little':
        a.byteswap(); b.byteswap()
    ratio = math.sqrt(sum(x*x for x in b) / sum(x*x for x in a))
    assert ratio == pytest.approx((1 - mix) + mix * 10**(-6/20), abs=.003)
    split = mastering.split_master(out, [(0, 1), (1, frames-1), (frames-1, frames)], tmp_path / 'Розділи')
    assert [mastering.audio.wav_info(p).frames for p in split] == [1, frames-2, 1]
    assert b''.join(pcm(p) for p in split) == pcm(out)
    assert hashlib.sha256(source.read_bytes()).digest() == original
