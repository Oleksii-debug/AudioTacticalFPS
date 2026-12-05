"""MusicGen profile rejection must precede durable score ownership."""
import pytest

from carr_library.audio import music


class _Manifest:
    engine = 'musicgen'

    def __init__(self, root, settings):
        self.root = root
        self.settings = settings

    def verify(self, *, cancelled, require_complete):
        assert require_complete and not cancelled()

    def asset(self, name):
        path = self.root / name
        if not path.is_file():
            raise music.ModelManifestError('Missing manifest asset')
        return path


class _ReachedBinary(Exception):
    pass


def _render_until_binary(monkeypatch, target, manifest):
    monkeypatch.setattr(music, 'LocalModelManifest', _Manifest)
    monkeypatch.setattr(music, '_binary', lambda path: path)

    def reached_binary():
        raise _ReachedBinary()

    return music._render_music_bound(
        target, binary='not-launched', binary_digest='not-used',
        check_binary=reached_binary, finish_binary=reached_binary,
        frames=8000, mood='calm', tempo=90, seed=7, engine='musicgen',
        gain=.18, sample_rate=8000, manifest=manifest,
        cancelled=lambda: False, on_status=lambda phase: None,
        description='', direction=None, direction_options={},
        fade_in_frames=0, fade_out_frames=0, max_output_bytes=1024**3)


@pytest.mark.parametrize('bad, message', [
    ('revision', 'Pin the reviewed AudioCraft'),
    ('device', 'explicitly supported local MusicGen device'),
    ('python_missing', 'manifest-listed Python executable'),
    ('python_unlisted', 'Missing manifest asset'),
    ('cache_missing', 'local text-encoder cache'),
    ('cache_is_file', 'local text-encoder cache'),
])
def test_bad_musicgen_profile_does_not_reach_binary_or_workspace(tmp_path, monkeypatch, bad, message):
    root = tmp_path / 'model'
    root.mkdir()
    (root / 'python').write_bytes(b'synthetic; never executed')
    if bad == 'cache_is_file':
        (root / 'hf-cache').write_bytes(b'not a directory')
    elif bad != 'cache_missing':
        (root / 'hf-cache').mkdir()
    settings = {'source_revision': music.MUSICGEN_SOURCE, 'python': 'python', 'device': 'cpu'}
    if bad == 'revision':
        settings['source_revision'] = 'unreviewed'
    elif bad == 'device':
        settings['device'] = 'mps'
    elif bad == 'python_missing':
        del settings['python']
    elif bad == 'python_unlisted':
        settings['python'] = 'missing-python'
    target = tmp_path / 'score.wav'
    manifest = _Manifest(root, settings)
    with pytest.raises(music.ModelManifestError, match=message):
        _render_until_binary(monkeypatch, target, manifest)
    assert not target.exists()
    assert not (tmp_path / 'score.music-work').exists()

    # Correcting the invalid profile must allow the same destination.
    cache = root / 'hf-cache'
    if cache.is_file():
        cache.unlink()
    cache.mkdir(exist_ok=True)
    manifest.settings = {'source_revision': music.MUSICGEN_SOURCE,
                         'python': 'python', 'device': 'cpu'}
    with pytest.raises(_ReachedBinary):
        _render_until_binary(monkeypatch, target, manifest)
    assert not (tmp_path / 'score.music-work').exists()


@pytest.mark.parametrize('device', ['cpu', 'cuda', None])
def test_valid_profile_reaches_existing_binary_boundary(tmp_path, monkeypatch, device):
    (tmp_path / 'python').write_bytes(b'synthetic; never executed')
    (tmp_path / 'hf-cache').mkdir()
    settings = {'source_revision': music.MUSICGEN_SOURCE, 'python': 'python'}
    if device is not None:
        settings['device'] = device
    with pytest.raises(_ReachedBinary):
        _render_until_binary(monkeypatch, tmp_path / 'score.wav', _Manifest(tmp_path, settings))


def test_chunk_preflight_preserves_cancellation_before_cache_validation(tmp_path, monkeypatch):
    (tmp_path / 'python').write_bytes(b'synthetic; never executed')
    monkeypatch.setattr(music, '_binary', lambda path: path)
    manifest = _Manifest(tmp_path, {'source_revision': music.MUSICGEN_SOURCE, 'python': 'python'})
    with pytest.raises(InterruptedError, match='before cache validation'):
        music._render_musicgen_chunk(
            tmp_path / 'out.wav', frame_count=8000, sample_rate=8000,
            mood='calm', tempo=90, seed=0, gain=.18, ffmpeg='not-launched',
            manifest=manifest, previous=None, cancelled=lambda: True)
    assert not (tmp_path / 'out.wav').exists()


@pytest.mark.parametrize('separate_transformers', [False, True])
def test_neural_cache_selectors_are_case_insensitive_and_do_not_mutate_parent(tmp_path, separate_transformers):
    cache = tmp_path / 'hf-cache'
    separate = tmp_path / 'transformers-cache' if separate_transformers else None
    aliases = ('HF_HOME', 'HF_HUB_CACHE', 'HUGGINGFACE_HUB_CACHE', 'TRANSFORMERS_CACHE',
               'PYTORCH_TRANSFORMERS_CACHE', 'PYTORCH_PRETRAINED_BERT_CACHE',
               'HF_MODULES_CACHE', 'HF_ASSETS_CACHE', 'HUGGINGFACE_ASSETS_CACHE', 'HF_XET_CACHE')
    parent = {key.lower(): 'outside' for key in aliases}
    parent.update({key: 'outside-uppercase' for key in aliases})
    parent['PATH'] = 'kept'
    parent['HF_HUB_OFFLINE'] = '1'
    before = parent.copy()
    result = music._neural_cache_environment(parent, cache, transformers_cache=separate)
    assert parent == before
    assert result['PATH'] == 'kept' and result['HF_HUB_OFFLINE'] == '1'
    assert all(key.lower() not in result for key in aliases)
    assert result['HF_HOME'] == str(cache)
    assert result['HF_HUB_CACHE'] == result['HUGGINGFACE_HUB_CACHE'] == str(cache / 'hub')
    assert result['TRANSFORMERS_CACHE'] == result['PYTORCH_TRANSFORMERS_CACHE'] == (
        result['PYTORCH_PRETRAINED_BERT_CACHE']) == str(separate or cache / 'hub')
    assert result['HF_MODULES_CACHE'] == str(cache / 'modules')
    assert result['HF_ASSETS_CACHE'] == result['HUGGINGFACE_ASSETS_CACHE'] == str(cache / 'assets')
    assert result['HF_XET_CACHE'] == str(cache / 'xet')
