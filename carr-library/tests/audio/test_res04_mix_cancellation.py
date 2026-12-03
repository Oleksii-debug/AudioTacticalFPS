"""Stop a positioned scene mix at external I/O boundaries; no device claim."""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import shutil
import wave

import pytest
from carr_library.audio import clip_audio as dsp
from carr_library.audio.jobs import RenderCancelled


def pcm(path, frames=8000):
    with wave.open(str(path), 'wb') as w:
        w.setparams((2, 2, 8000, frames, 'NONE', 'PCM'))
        w.writeframes(b'\x00\x10\x00\x08' * frames)
    return path


PHASES = ('destination', 'core_stat', 'core_enter', 'core_probe',
          'clip_stat', 'clip_enter', 'clip_probe', 'music_stat', 'music_enter',
          'music_probe', 'native_return', 'output_probe', 'core_recheck',
          'clip_recheck', 'music_recheck', 'lease_exit')


@pytest.mark.parametrize('stop_at', PHASES)
def test_mix_stop_at_io_boundary(tmp_path, monkeypatch, stop_at):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('Native FFmpeg is unavailable')
    core = pcm(tmp_path / 'core.wav')
    clip = pcm(tmp_path / 'clip.wav', 2000)
    music = pcm(tmp_path / 'music.wav')
    output = tmp_path / 'out' / 'scene.wav'
    sources = (core, clip, music)
    hashes = [sha256(p.read_bytes()).digest() for p in sources]
    names = {p: p.stem for p in sources}
    events, seen = [], set()
    stopped = False

    def mark(phase):
        nonlocal stopped
        events.append(phase)
        if phase == stop_at:
            stopped = True

    original_dest = dsp.audio._destination
    def destination(path):
        result = original_dest(path)
        mark('destination')
        return result

    original_stat = dsp.regular_file
    def regular(path):
        result = original_stat(path)
        p = Path(path)
        mark(names[p] + ('_recheck' if p in seen else '_stat'))
        seen.add(p)
        return result

    original_reader = dsp.verified_reader
    @contextmanager
    def reader(path, **kwargs):
        with original_reader(path, **kwargs) as stream:
            mark(names[Path(path)] + '_enter')
            yield stream
        if not stopped:
            mark('lease_exit')

    original_probe = dsp.audio.wav_info
    def probe(path, **kwargs):
        result = original_probe(path, **kwargs)
        mark(names.get(Path(path), 'output') + '_probe')
        return result

    original_native = dsp.audio.run_ffmpeg
    def native(*args, **kwargs):
        result = original_native(*args, **kwargs)
        mark('native_return')
        return result

    original_publish = dsp.publish_noreplace
    def publish(*args, **kwargs):
        mark('publication')
        return original_publish(*args, **kwargs)

    monkeypatch.setattr(dsp.audio, '_destination', destination)
    monkeypatch.setattr(dsp, 'regular_file', regular)
    monkeypatch.setattr(dsp, 'verified_reader', reader)
    monkeypatch.setattr(dsp.audio, 'wav_info', probe)
    monkeypatch.setattr(dsp.audio, 'run_ffmpeg', native)
    monkeypatch.setattr(dsp, 'publish_noreplace', publish)
    with pytest.raises(RenderCancelled):
        dsp.mix_tracks(core, [(clip, 3000, 'sfx')], output, ffmpeg=ffmpeg,
                       music=music, cancelled=lambda: stopped)
    assert stop_at in events
    assert events[-1] == stop_at, events
    assert not output.exists()
    assert not list(output.parent.glob('.clip-mix-*'))
    assert hashes == [sha256(p.read_bytes()).digest() for p in sources]


def test_scene_success_and_no_replace(tmp_path):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('Native FFmpeg is unavailable')
    core, clip, music = (pcm(tmp_path / 'core.wav'), pcm(tmp_path / 'clip.wav', 2000),
                         pcm(tmp_path / 'music.wav'))
    output = tmp_path / 'scene.wav'
    assert dsp.mix_tracks(core, [(clip, 3000, 'sfx')], output, ffmpeg=ffmpeg,
                          music=music) == output
    info = dsp.audio.wav_info(output)
    assert (info.frames, info.rate, info.channels) == (8000, 8000, 2)
    digest = sha256(output.read_bytes()).digest()
    with pytest.raises(FileExistsError):
        dsp.mix_tracks(core, [], output, ffmpeg=ffmpeg)
    assert sha256(output.read_bytes()).digest() == digest
