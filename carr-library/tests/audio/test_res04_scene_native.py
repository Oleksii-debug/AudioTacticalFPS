"""Synthetic multitrack qualification; real FFmpeg, no TTS or recording device."""
from array import array
import json
import hashlib
import math
from pathlib import Path
import shutil
import subprocess
import sys
import wave
import pytest
from carr_library.audio import ffmpeg as audio
from carr_library.audio.clip_audio import mix_tracks


@pytest.fixture(scope='module')
def ffmpeg():
    binary = shutil.which('ffmpeg')
    if binary is None:
        pytest.skip('Local FFmpeg is unavailable')
    return Path(binary).absolute()


def tone(path, rate, frames, freq=0, left=0, right=0, *, mono=False, start=0, end=None):
    end = frames if end is None else end
    samples = array('h')
    for i in range(frames):
        value = math.sin(2 * math.pi * freq * i / rate) if start <= i < end else 0
        samples.append(round(32767 * left * value))
        if not mono:
            samples.append(round(32767 * right * value))
    if sys.byteorder != 'little':
        samples.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1 if mono else 2, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(samples.tobytes())
    return path


def read(path):
    info = audio.wav_info(path)
    with path.open('rb') as stream:
        stream.seek(info.data_offset)
        pcm = stream.read(info.data_size)
    samples = array('h', pcm)
    if sys.byteorder != 'little':
        samples.byteswap()
    return info, samples, pcm


def amplitude(samples, rate, freq, start, end, channel):
    a, b = round(start * rate), round(end * rate)
    real = imag = 0.0
    for i in range(a, b):
        value = samples[2*i+channel]/32768
        real += value * math.cos(2 * math.pi * freq * i / rate)
        imag += value * math.sin(2 * math.pi * freq * i / rate)
    return 2 * math.hypot(real, imag) / (b-a)


def geometry(path, rate, frames):
    info, samples, pcm = read(path)
    assert (info.rate, info.frames, info.channels) == (rate, frames, 2)
    return samples, pcm


@pytest.mark.parametrize('rate', [8000, 16000, 48000])
def test_scene_tracks_ducking_and_synchronized_stems(tmp_path, ffmpeg, rate):
    n = 3*rate + 37
    voice = tone(tmp_path/'dialogue.wav', rate, n, 400, .35, .35, start=rate, end=2*rate)
    bed = tone(tmp_path/'music.wav', rate, n, 1000, .10, .10, mono=True)
    ambient = tone(tmp_path/'ambience.wav', rate, n, 200, .06, .06)
    reaction = tone(tmp_path/'reaction.wav', rate, rate//4, 1500, 0, .20)
    mic = tone(tmp_path/'microphone.wav', rate, rate//4, 700, .12, 0)
    zero = tone(tmp_path/'silence.wav', rate, n)
    rows = [(ambient, 0, 'ambience'), (reaction, 9*rate//4, 'sfx'), (mic, rate//8, 'microphone')]
    ducked, dry = tmp_path/'master.wav', tmp_path/'dry.wav'
    mix_tracks(voice, rows, ducked, ffmpeg=ffmpeg, music=bed, music_gain=.5)
    mix_tracks(voice, rows, dry, ffmpeg=ffmpeg, music=bed, music_gain=.5, duck=False)
    d, duck_pcm = geometry(ducked, rate, n)
    u, dry_pcm = geometry(dry, rate, n)
    music_before = amplitude(d, rate, 1000, .6, .9, 0)
    music_during = amplitude(d, rate, 1000, 1.4, 1.7, 0)
    music_after = amplitude(d, rate, 1000, 2.8, 2.95, 0)
    music_dry = amplitude(u, rate, 1000, 1.4, 1.7, 0)
    assert music_dry > .025
    assert music_before > .85*music_dry
    assert music_during < .50*music_dry
    assert music_after > .75*music_dry
    assert abs(amplitude(d, rate, 400, 1.4, 1.7, 0) - .35) < .002
    assert amplitude(d, rate, 1500, 2.3, 2.4, 1) > .19
    assert amplitude(d, rate, 1500, 2.3, 2.4, 0) < .002
    assert amplitude(d, rate, 700, .17, .27, 0) > .11
    assert amplitude(d, rate, 700, .17, .27, 1) < .002
    stems = {}
    for path, start, track in rows:
        output = tmp_path/f'stem-{track}.wav'
        mix_tracks(zero, [(path, start, track)], output, ffmpeg=ffmpeg, duck=False)
        samples, _ = geometry(output, rate, n)
        assert all(v == 0 for v in samples[:2*start])
        source_info = audio.wav_info(path)
        assert all(v == 0 for v in samples[2*(start+source_info.frames):])
        stems[track] = str(output)
    music_stem = tmp_path/'stem-music.wav'
    mix_tracks(zero, [], music_stem, ffmpeg=ffmpeg, music=bed, music_gain=.5, duck=False)
    geometry(music_stem, rate, n)
    geometry(voice, rate, n)
    levels = audio.measure_peak(ducked)
    levels.update(audio.measure_loudness(ducked, ffmpeg=ffmpeg))
    assert not levels['clipped'] and levels['true_peak_dbfs'] < 0 and levels['integrated_lufs'] < 0
    print(json.dumps({'rate':rate,'frames':n,'channels':2,'music_before':music_before,
        'music_during':music_during,'music_after':music_after,'music_dry':music_dry,
        'duck_db':20*math.log10(music_during/music_dry),'levels':levels,'stems':5,
        'duck_pcm_sha256':hashlib.sha256(duck_pcm).hexdigest(),'dry_pcm_sha256':hashlib.sha256(dry_pcm).hexdigest()},sort_keys=True))


@pytest.mark.parametrize('rate', [8000, 16000, 48000])
@pytest.mark.parametrize('mono', [False, True])
def test_unpositioned_scene_and_lossless_reopen(tmp_path, ffmpeg, rate, mono):
    n = 3*rate + 37
    voice = tone(tmp_path/'dialogue.wav', rate, n, 400, .35, .35, start=rate, end=2*rate)
    bed = tone(tmp_path/'music.wav', rate, n, 1000, .10, .10, mono=mono)
    result = tmp_path/'master.wav'
    audio.mix_scene(voice, bed, result, ffmpeg=ffmpeg, music_gain=.5)
    samples, raw = geometry(result, rate, n)
    before = amplitude(samples, rate, 1000, .6, .9, 0)
    during = amplitude(samples, rate, 1000, 1.4, 1.7, 0)
    assert during < .50*before
    assert abs(amplitude(samples, rate, 400, 1.4, 1.7, 0)-.35) < .002
    metadata = tmp_path/'chapters.ffmeta'
    metadata.write_text(';FFMETADATA1\ntitle=RES-04 fixture\n[CHAPTER]\nTIMEBASE=1/'+str(rate)+'\nSTART=0\nEND='+str(n)+'\ntitle=Scene\n',encoding='utf-8')
    output = tmp_path/'master.flac'
    audio.transcode(result, output, ffmpeg=ffmpeg, format='flac', metadata=metadata)
    decoded = subprocess.run([str(ffmpeg),'-hide_banner','-nostdin','-loglevel','error','-i',str(output),'-map','0:a:0','-f','s16le','-acodec','pcm_s16le','-'],check=True,capture_output=True,timeout=30).stdout
    assert decoded == raw
    print(json.dumps({'rate':rate,'frames':n,'mono_music':mono,'flac_pcm_identical':True,'duck_db':20*math.log10(during/before),
        'pcm_sha256':hashlib.sha256(raw).hexdigest()},sort_keys=True))


@pytest.mark.parametrize('format', ['flac', 'mp3'])
def test_master_and_stems_decode_after_export(tmp_path, ffmpeg, format):
    rate = 48000
    frames = 3*rate + 37
    zero = tone(tmp_path/'silence.wav', rate, frames)
    dialog = tone(tmp_path/'dialogue.wav', rate, frames, 400, .30, .30, start=rate, end=2*rate)
    music = tone(tmp_path/'music.wav', rate, frames, 1000, .12, .12)
    ambience = tone(tmp_path/'ambience.wav', rate, frames, 200, .08, .08)
    reaction = tone(tmp_path/'reaction.wav', rate, rate//4, 1500, 0, .2)
    rows = [(ambience, 0, 'ambience'), (reaction, 9*rate//4, 'sfx')]
    master = tmp_path/'master.wav'
    mix_tracks(dialog, rows, master, ffmpeg=ffmpeg, music=music, music_gain=.5)
    stem_paths = [dialog]
    for path, start, track in rows:
        stem = tmp_path/f'stem-{track}.wav'
        mix_tracks(zero, [(path, start, track)], stem, ffmpeg=ffmpeg, duck=False)
        stem_paths.append(stem)
    stem_music = tmp_path/'stem-music.wav'
    mix_tracks(zero, [], stem_music, ffmpeg=ffmpeg, music=music, music_gain=.5, duck=False)
    stem_paths.append(stem_music)
    offsets = {}
    for path in [master, *stem_paths]:
        _, pcm = geometry(path, rate, frames)
        output = path.with_suffix('.'+format)
        audio.transcode(path, output, ffmpeg=ffmpeg, format=format)
        reopened = tmp_path/('decoded-'+path.name)
        subprocess.run([str(ffmpeg),'-hide_banner','-nostdin','-loglevel','error','-i',str(output),'-map','0:a:0','-c:a','pcm_s16le','-f','wav','-n',str(reopened)],check=True,capture_output=True,timeout=30)
        info, _, decoded = read(reopened)
        assert (info.rate, info.channels) == (rate, 2)
        offsets[path.name] = info.frames - frames
        if format == 'flac':
            assert info.frames == frames and decoded == pcm
        else:
            # MPEG-1 Layer III uses 1152-sample codec frames. This is a
            # bounded interchange test, not exact timeline qualification.
            assert abs(info.frames - frames) <= 1152
    print(json.dumps({'format':format,'files':5,'source_frames_per_file':frames,'channels':2,'lossless':format=='flac','decoded_frame_offsets':offsets},sort_keys=True))
