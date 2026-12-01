"""Exercise preview cache settlement with real PCM render and cache files."""
from hashlib import sha256
import os
import shutil
from types import SimpleNamespace
import wave

import pytest
from carr_library.audio import clips, jobs
from carr_library.audio.models import Clip


@pytest.fixture(params=[8000, 48000])
def fixture(tmp_path, request, monkeypatch):
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Local FFmpeg is unavailable')
    rate = request.param
    assets = tmp_path / 'assets'
    assets.mkdir()
    source = assets / 'source.wav'
    with wave.open(str(source), 'wb') as out:
        out.setparams((2, 2, rate, 1000, 'NONE', 'not compressed'))
        out.writeframes(b'\x11\x01\x22\x02' * 1000)
    clip = Clip('original', source.name, trim_start=7/rate, duration=801/rate)
    editor = object.__new__(clips.ClipEditor)
    editor.root = tmp_path
    editor.plan = SimpleNamespace(sample_rate=rate, disk_budget_bytes=1024**3)
    editor._clip = lambda identity: (0, None, clip)
    monkeypatch.setattr(clips.audio, 'ffmpeg_identity',
                        lambda path, *, cancelled: {'fixture_identity': 'local-ffmpeg'})
    return editor, source, binary, rate


def preview(fixture, cancelled=lambda: False):
    editor, _, binary, _ = fixture
    return editor.preview('original', ffmpeg=binary, cancelled=cancelled)


def change(path, mode):
    original = path.read_bytes()
    changed = original[:-2] + b'\x00\x00'
    before = path.stat()
    if mode == 'replace':
        stage = path.with_suffix('.stage')
        stage.write_bytes(changed)
        os.replace(stage, path)
    else:
        path.write_bytes(changed)
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))


@pytest.mark.parametrize('hit', [False, True])
@pytest.mark.parametrize('mode', ['replace', 'rewrite-restored-mtime'])
def test_source_change_after_cache_settlement(fixture, monkeypatch, hit, mode):
    _, source, _, _ = fixture
    if hit:
        preview(fixture)
    original = source.read_bytes()
    attempted = []
    member = 'get' if hit else 'seal'
    real = getattr(jobs.ChunkCache, member)
    def mutate(self, *args, **kwargs):
        result = real(self, *args, **kwargs)
        assert result is not None
        attempted.append(True)
        change(source, mode)
        return result
    monkeypatch.setattr(jobs.ChunkCache, member, mutate)
    with pytest.raises((RuntimeError, PermissionError)) as caught:
        preview(fixture)
    assert attempted
    if isinstance(caught.value, PermissionError):
        assert os.name == 'nt' and source.read_bytes() == original
    else:
        assert 'changed' in str(caught.value).lower()
        assert source.read_bytes() != original


@pytest.mark.parametrize('hit', [False, True])
@pytest.mark.parametrize('mode', ['replace', 'rewrite-restored-mtime'])
def test_cache_change_after_lookup_or_seal(fixture, monkeypatch, hit, mode):
    _, source, _, _ = fixture
    original = sha256(source.read_bytes()).digest()
    if hit:
        preview(fixture)
    attempted = []
    member = 'get' if hit else 'seal'
    real = getattr(jobs.ChunkCache, member)
    def mutate(self, *args, **kwargs):
        result = real(self, *args, **kwargs)
        assert result is not None
        attempted.append(True)
        change(result[0], mode)
        return result
    monkeypatch.setattr(jobs.ChunkCache, member, mutate)
    with pytest.raises(ValueError, match='preview changed'):
        preview(fixture)
    assert attempted and sha256(source.read_bytes()).digest() == original


def test_preview_cache_reuse_and_pcm(fixture, monkeypatch):
    _, source, _, rate = fixture
    original = source.read_bytes()
    first = preview(fixture)
    with wave.open(str(first), 'rb') as stream:
        assert (stream.getnframes(), stream.getframerate(), stream.getnchannels()) == (801, rate, 2)
        pcm = stream.readframes(801)
    assert pcm == b'\x11\x01\x22\x02' * 801
    def no_render(*args, **kwargs):
        raise AssertionError('Identical preview must reuse the valid cached PCM')
    monkeypatch.setattr(clips, 'process_clip', no_render)
    assert preview(fixture) == first
    assert source.read_bytes() == original
