"""Music-specific checkpoint, cancellation and shared work-directory regressions."""
import errno
import json
import os
from filelock import FileLock
import pytest

from carr_library.audio import music


@pytest.mark.parametrize('existing', [False, True])
@pytest.mark.parametrize('fault', ['nan', 'fsync', 'replace'])
def test_checkpoint_failure_has_no_stage_or_data_loss(tmp_path, monkeypatch, existing, fault):
    target = tmp_path / 'state.json'
    if existing:
        target.write_bytes(b'{"old": true}')
    value = {'new': float('nan') if fault == 'nan' else 1}

    def fail(*args):
        raise OSError(errno.ENOSPC, 'synthetic disk full')

    if fault == 'fsync':
        monkeypatch.setattr(os, 'fsync', fail)
    elif fault == 'replace':
        # The POSIX replacement is used on Linux; the Windows helper has its own tests.
        if os.name == 'nt':
            pytest.skip('POSIX os.replace injection')
        monkeypatch.setattr(os, 'replace', fail)
    with pytest.raises(ValueError if fault == 'nan' else OSError):
        music._atomic_json(target, value)
    assert target.exists() == existing
    if existing:
        assert target.read_bytes() == b'{"old": true}'
    assert sorted(p.name for p in tmp_path.iterdir()) == (['state.json'] if existing else [])


def test_checkpoint_unicode_roundtrip(tmp_path):
    target = tmp_path / 'state.json'
    music._atomic_json(target, {'score': 'Музика', 'chunks': {'0': {'frames': 123}}})
    assert json.loads(target.read_text(encoding='utf-8'))['score'] == 'Музика'
    music._atomic_json(target, {'score': 'Звук'})
    assert json.loads(target.read_text(encoding='utf-8')) == {'score': 'Звук'}
    assert list(tmp_path.iterdir()) == [target]


def test_checkpoint_rejects_hardlink(tmp_path):
    target = tmp_path / 'state.json'
    alias = tmp_path / 'alias.json'
    target.write_bytes(b'{"old": true}')
    try:
        os.link(target, alias)
    except OSError:
        pytest.skip('Hard links are not supported by this test filesystem.')
    with pytest.raises(ValueError, match='hard-link'):
        music._atomic_json(target, {'new': 1})
    assert target.read_bytes() == alias.read_bytes() == b'{"old": true}'
    assert target.stat().st_ino == alias.stat().st_ino
    assert sorted(p.name for p in tmp_path.iterdir()) == ['alias.json', 'state.json']


@pytest.mark.parametrize('suffix', ['.wav', '.WAV', '.WaV'])
def test_same_stem_uses_one_lock(tmp_path, monkeypatch, suffix):
    def unexpected(*args, **kwargs):
        pytest.fail('Render must not start when another worker holds the cue lock.')
    monkeypatch.setattr(music, '_render_music', unexpected)
    with FileLock(tmp_path / 'cue.wav.music.lock', timeout=0):
        with pytest.raises(RuntimeError, match='already rendering'):
            music.render_music(tmp_path / ('cue' + suffix), duration=1, ffmpeg='unused')


@pytest.mark.parametrize('files', [0, 2])
def test_stage_budget_observes_midscan_cancel(tmp_path, files):
    for index in range(files):
        (tmp_path / f'{index}.txt').write_bytes(b'abc')
    polls = iter([False, True])
    assert music._stage_budget(tmp_path, lambda: next(polls)) is True


def test_stage_budget_rejects_oversize(tmp_path):
    (tmp_path / 'a').write_bytes(b'abc')
    with pytest.raises(ValueError, match='byte budget'):
        music._stage_budget(tmp_path, lambda: False, maximum=2)
    assert music._stage_budget(tmp_path, lambda: False, maximum=3) is False


@pytest.mark.parametrize('engine', ['fluidsynth', 'ace-step'])
def test_late_worker_cancel_stops_before_conversion(tmp_path, monkeypatch, engine):
    # Synthetic worker contract only: no model or SoundFont inference.
    class Manifest:
        root = tmp_path
        settings = {'backend': 'library', 'library': 'fake.dll', 'soundfont': 'fake.sf2',
                    'runtime_version': '2.4.4', 'python': 'python', 'package_dir': 'package',
                    'model_name': 'acestep-v15-turbo'}
        def asset(self, name):
            return self.root / name
        def directory(self, name):
            return self.root / name

    stopped = False
    def worker(*args, **kwargs):
        nonlocal stopped
        stopped = True
        return json.dumps({'engine': 'fluidsynth', 'runtime_version': '2.4.4'}).encode()

    def unexpected(*args, **kwargs):
        pytest.fail('Cancelled worker output must not reach conversion.')
    monkeypatch.setattr(music, '_run', worker)
    monkeypatch.setattr(music, '_binary', lambda path: path)
    monkeypatch.setattr(music, '_write_midi', lambda *args, **kwargs: None)
    monkeypatch.setattr(music, '_convert_music_chunk', unexpected)
    opts = dict(frame_count=8000, sample_rate=8000, tempo=90, mood='calm',
                seed=0, gain=.2, ffmpeg='unused', manifest=Manifest(), cancelled=lambda: stopped)
    with pytest.raises(InterruptedError, match='cancelled before chunk'):
        if engine == 'fluidsynth':
            music._render_fluidsynth_chunk(tmp_path / 'out.wav', first_bar=0, start_frame=0, **opts)
        else:
            music._render_acestep_chunk(tmp_path / 'out.wav', **opts)
    assert not (tmp_path / 'out.wav').exists()
