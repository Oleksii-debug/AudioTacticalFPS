"""Frame-accurate crossfade with existing outer fades and retained WAV sources."""
from array import array
from contextlib import ExitStack
from hashlib import sha256
import shutil
import subprocess
import sys
from types import SimpleNamespace
import wave

import pytest
from carr_library.audio.clips import ClipEditor
from carr_library.audio.clip_audio import clip_window, mix_tracks, process_clip
from carr_library.audio.ffmpeg import wav_info
from carr_library.audio.models import Clip


def write_pcm(path, rate, frames, value):
    pcm = array('h', [value, value]) * frames
    if sys.byteorder != 'little':
        pcm.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((2, 2, rate, frames, 'NONE', 'not compressed'))
        stream.writeframes(pcm.tobytes())


def test_exact_decimal_fades():
    clip = Clip('a', 'a.wav', duration=.3, fade_in=.1, fade_out=.2)
    assert (clip.fade_in, clip.fade_out) == (.1, .2)
    with pytest.raises(ValueError, match='fades'):
        Clip('a', 'a.wav', duration=.3, fade_in=.1, fade_out=.2 + 1/192000)


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
@pytest.mark.parametrize('reverse', [False, True])
def test_crossfade_outer_fades_native(tmp_path, rate, reverse):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('Local FFmpeg is unavailable')
    a, b = tmp_path / 'a.wav', tmp_path / 'b.wav'
    core = tmp_path / 'core.wav'
    n, outer, overlap = 3*rate//10, rate//10, rate//5
    write_pcm(a, rate, n, 4096)
    write_pcm(b, rate, n, 8192)
    write_pcm(core, rate, 2*n, 0)
    hashes = [sha256(p.read_bytes()).digest() for p in (a, b, core)]
    first = Clip('a', a.name, duration=.3, fade_in=.1)
    second = Clip('b', b.name, start=.3, duration=.3, fade_out=.1)
    editor = object.__new__(ClipEditor)
    editor.plan = SimpleNamespace(sample_rate=rate)
    def retained(clip, *, cancelled, readers):
        path = tmp_path / clip.asset
        return path, None, wav_info(path)
    editor._retained = retained
    with ExitStack() as readers:
        x, y = (second, first) if reverse else (first, second)
        old_a, old_b, left, right, extent = editor._crossfaded(
            x, y, .2, cancelled=lambda: False, readers=readers)
    assert (old_a, old_b, extent) == (first, second, .6)
    assert left.duration == right.duration == .3
    assert left.fade_out == right.fade_in == .2
    rows = []
    for path, clip in ((a, left), (b, right)):
        window = clip_window(clip, wav_info(path), rate)
        assert window.frames == n
        target = tmp_path / (clip.id + '-processed.wav')
        process_clip(path, target, clip, ffmpeg=ffmpeg, sample_rate=rate)
        rows.append((target, window.start_frame, clip.track))
    assert rows[1][1] == outer
    target = tmp_path / 'mixed.wav'
    mix_tracks(core, rows, target, ffmpeg=ffmpeg, duck=False)
    info = wav_info(target)
    assert (info.frames, info.rate, info.channels) == (2*n, rate, 2)
    # Python 3.11 wave does not admit WAVE_FORMAT_EXTENSIBLE at 96 kHz.
    # Decode independently without rate/channel overrides; geometry checked above.
    result = subprocess.run([
        ffmpeg, '-hide_banner', '-loglevel', 'error', '-f', 'wav', '-i', str(target),
        '-map', '0:a:0', '-c:a', 'pcm_s16le', '-f', 's16le', 'pipe:1'],
        capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr.decode(errors='replace')
    assert len(result.stdout) == info.frames * info.channels * 2
    pcm = array('h', result.stdout)
    if sys.byteorder != 'little':
        pcm.byteswap()
    assert pcm[::2] == pcm[1::2]
    left_channel = pcm[::2]
    assert left_channel[0] == 0
    assert abs(left_channel[outer] - 4096) <= 2
    assert abs(left_channel[outer + overlap//2] - 6144) <= 2
    assert abs(left_channel[n] - 8192) <= 2
    assert all(value == 0 for value in left_channel[outer+n:])
    # Independently predict every sample, not only the transition checkpoints.
    def expected(frame):
        if frame < outer:
            return 4096 * frame / outer
        if frame < n:
            return 4096 + (8192 - 4096) * (frame - outer) / overlap
        if frame < outer + n:
            return 8192 * (outer + n - frame) / outer
        return 0
    max_error = max(abs(value - expected(frame))
                    for frame, value in enumerate(left_channel))
    assert max_error <= 2, (rate, reverse, max_error)
    print('maximum per-frame PCM error', max_error)
    assert [sha256(p.read_bytes()).digest() for p in (a, b, core)] == hashes
    print(rate, reverse, 'frames', info.frames, 'crossfade checkpoints',
          left_channel[outer], left_channel[outer + overlap//2], left_channel[n])
