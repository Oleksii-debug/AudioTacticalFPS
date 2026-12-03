"""Native compressed interchange qualification; canonical WAV stays authoritative."""
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import wave

import pytest
from carr_library.audio import ffmpeg as audio


@pytest.fixture(scope='module')
def ffmpeg():
    binary = shutil.which('ffmpeg')
    if binary is None:
        pytest.skip('Local FFmpeg is unavailable')
    return Path(binary).absolute()


def pcm(path, rate, channels, frames):
    # Nonzero asymmetric PCM; deterministic, no microphone or private sample.
    pattern = b'\x11\x01\x22\x02' if channels == 2 else b'\x11\x01'
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(pattern * frames)
    return pattern * frames


def decode(ffmpeg, path, demuxer):
    return subprocess.run([str(ffmpeg), '-hide_banner', '-nostdin', '-loglevel', 'error',
                           '-f', demuxer, '-i', str(path), '-map', '0:a:0',
                           '-f', 's16le', '-acodec', 'pcm_s16le', '-'],
                          check=True, capture_output=True, timeout=30).stdout


@pytest.mark.parametrize('rate', [8000, 11025, 12000, 16000, 22050, 24000, 32000, 44100, 48000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('offset', [1, 37, 46, 47, 48, 575, 576, 1152, 1153])
def test_mp3_interchange_at_codec_boundaries(tmp_path, ffmpeg, rate, channels, offset):
    source = tmp_path / 'master.wav'
    pcm(source, rate, channels, offset)
    original = sha256(source.read_bytes()).hexdigest()
    output = tmp_path / 'master.mp3'
    audio.transcode(source, output, ffmpeg=ffmpeg, format='mp3')
    decoded = decode(ffmpeg, output, 'mp3')
    assert len(decoded) % (2 * channels) == 0
    frames = len(decoded) // (2 * channels)
    # Very short low-rate files overlap initial skip and terminal discard in
    # older decoders. Keep only their existing bounded interchange contract.
    # All other same-rate lengths must now match the authoritative PCM count.
    if rate < 32000 and offset < 47:
        assert 0 <= frames - offset <= 46
    else:
        assert frames == offset
    info = audio.wav_info(source)
    assert (info.frames, info.rate, info.channels) == (offset, rate, channels)
    assert sha256(source.read_bytes()).hexdigest() == original
    print(f'MP3 rate={rate} channels={channels} requested={offset} decoded={frames} padding={frames-offset}')


@pytest.mark.parametrize('rate', [8000, 16000, 44100, 48000, 96000])
@pytest.mark.parametrize('channels', [1, 2])
def test_flac_exact_reference(tmp_path, ffmpeg, rate, channels):
    source = tmp_path / 'master.wav'
    expected = pcm(source, rate, channels, 1153)
    original = sha256(source.read_bytes()).hexdigest()
    output = tmp_path / 'master.flac'
    audio.transcode(source, output, ffmpeg=ffmpeg, format='flac')
    assert decode(ffmpeg, output, 'flac') == expected
    assert sha256(source.read_bytes()).hexdigest() == original


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
@pytest.mark.parametrize('channels', [1, 2])
def test_mp3_actual_decoded_geometry_for_project_rates(tmp_path, ffmpeg, rate, channels):
    frames = rate + 37
    source = tmp_path / 'master.wav'
    pcm(source, rate, channels, frames)
    original = sha256(source.read_bytes()).hexdigest()
    output = tmp_path / 'master.mp3'
    decoded = tmp_path / 'decoded.wav'
    audio.transcode(source, output, ffmpeg=ffmpeg, format='mp3')
    subprocess.run([str(ffmpeg), '-hide_banner', '-nostdin', '-loglevel', 'error',
                    '-f', 'mp3', '-i', str(output), '-map', '0:a:0',
                    '-c:a', 'pcm_s16le', str(decoded)], check=True, capture_output=True, timeout=30)
    info = audio.wav_info(decoded)
    assert info.channels == channels
    if rate == 96000:
        assert info.rate in (32000, 44100, 48000)
    else:
        assert info.rate == rate
    # Qualify the listening duration at the actual decoded sample rate;
    # never use this number as the canonical project frame count.
    assert abs(info.frames - frames * info.rate / rate) <= 47
    master = audio.wav_info(source)
    assert (master.rate, master.frames, master.channels) == (rate, frames, channels)
    assert sha256(source.read_bytes()).hexdigest() == original
    print(f'MP3 geometry rate={rate} channels={channels} requested={frames} '
          f'decoded_rate={info.rate} decoded_frames={info.frames}')
