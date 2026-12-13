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


@pytest.fixture
def checkpoint_ffmpeg():
    import shutil
    from pathlib import Path
    from carr_library.audio.runtime import resolve_ffmpeg
    binary = resolve_ffmpeg() or shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Actual local FFmpeg required.')
    return Path(binary).resolve()


def _accepted_first_checkpoint(tmp_path, checkpoint_ffmpeg):
    target = tmp_path / 'score.wav'
    options = dict(duration=1, sample_rate=8000, tempo=120, seed=19,
                   ffmpeg=checkpoint_ffmpeg)
    def stop(message):
        raise InterruptedError('Stop after accepted checkpoint.')
    with pytest.raises(InterruptedError, match='Stop after accepted'):
        music.render_music(target, on_status=stop, **options)
    return target, options, tmp_path / 'score.music-work'


@pytest.mark.parametrize('name', ['state.json', 'part-00000000.wav'])
def test_resume_refuses_linked_checkpoint_without_mutation(tmp_path, checkpoint_ffmpeg, name):
    target, options, work = _accepted_first_checkpoint(tmp_path, checkpoint_ffmpeg)
    source = work / name
    alias = tmp_path / 'independent-file'
    try:
        os.link(source, alias)
    except OSError:
        pytest.skip('Hard links unavailable.')
    before = {p.name: p.read_bytes() for p in work.iterdir()}
    with pytest.raises(ValueError, match='hard-link'):
        music.render_music(target, **options)
    assert os.path.samefile(source, alias)
    assert alias.read_bytes() == before[name]
    assert {p.name: p.read_bytes() for p in work.iterdir()} == before
    assert not target.exists() and not target.with_suffix('.mid').exists()
    assert not target.with_suffix('.music.json').exists()


@pytest.mark.parametrize('bad_frames', [8000.0, '8000', True])
def test_resume_requires_integer_checkpoint_frame_count(tmp_path, checkpoint_ffmpeg, bad_frames):
    target, options, work = _accepted_first_checkpoint(tmp_path, checkpoint_ffmpeg)
    state_path = work / 'state.json'
    state = json.loads(state_path.read_text(encoding='utf-8'))
    state['chunks']['0']['frames'] = bad_frames
    music._atomic_json(state_path, state)
    result = music.render_music(target, **options)
    assert result['provenance']['reused_chunks'] == 0
    repaired = json.loads(state_path.read_text(encoding='utf-8'))['chunks']['0']['frames']
    assert type(repaired) is int and repaired == 8000


def test_resume_refuses_alias_added_after_status_callback(tmp_path, checkpoint_ffmpeg):
    target, options, work = _accepted_first_checkpoint(tmp_path, checkpoint_ffmpeg)
    source = work / 'part-00000000.wav'
    alias = tmp_path / 'late-alias'
    original = source.read_bytes()
    # Test hard-link support before exercising the callback.
    try:
        os.link(source, alias)
    except OSError:
        pytest.skip('Hard links unavailable.')
    alias.unlink()
    def link_after_reuse(message):
        os.link(source, alias)
    with pytest.raises(ValueError, match='no longer readable'):
        music.render_music(target, **options, on_status=link_after_reuse)
    assert os.path.samefile(source, alias)
    assert alias.read_bytes() == original
    assert not target.exists() and not target.with_suffix('.music.json').exists()


@pytest.mark.parametrize('kind', ['midi', 'manifest'])
@pytest.mark.parametrize('fault', ['existing-link', 'late-link', 'late-replacement'])
def test_retained_companion_must_keep_private_identity(tmp_path, checkpoint_ffmpeg,
                                                       monkeypatch, kind, fault):
    target = tmp_path / 'Музика.wav'
    options = dict(duration=.2, sample_rate=8000, tempo=120, seed=19,
                   ffmpeg=checkpoint_ffmpeg)
    first = music.render_music(target, **options)
    target.unlink()  # Simulate interruption after publication of companions.
    path = first[kind]
    original = path.read_bytes()
    alias = tmp_path / 'independent-file'
    if fault != 'late-replacement':
        try:
            os.link(path, alias)
        except OSError:
            pytest.skip('Hard links unavailable.')
        if fault == 'late-link':
            alias.unlink()

    publish = music._publish_wave_and_receipts
    fired = []
    def intercept(*args, **kwargs):
        fired.append(True)
        if fault == 'late-link':
            os.link(path, alias)
        elif fault == 'late-replacement':
            alias.write_bytes(original)
            os.replace(alias, path)
        return publish(*args, **kwargs)

    monkeypatch.setattr(music, '_publish_wave_and_receipts', intercept)
    with pytest.raises(FileExistsError):
        music.render_music(target, **options)
    assert bool(fired) == (fault != 'existing-link')
    assert not target.exists()
    assert path.read_bytes() == original
    if fault != 'late-replacement':
        assert os.path.samefile(path, alias)
        assert alias.read_bytes() == original
    other = first['manifest' if kind == 'midi' else 'midi']
    assert other.is_file()


def test_retained_private_companions_are_preserved(tmp_path, checkpoint_ffmpeg):
    target = tmp_path / 'score.wav'
    options = dict(duration=.2, sample_rate=8000, tempo=120, seed=19,
                   ffmpeg=checkpoint_ffmpeg)
    first = music.render_music(target, **options)
    target.unlink()
    # Semantically identical JSON, including reformatting before the new run,
    # remains eligible. The original bytes and inode must not be rewritten.
    receipt = first['manifest']
    data = json.loads(receipt.read_text(encoding='utf-8'))
    data['reused_chunks'] = data['chunks']
    receipt.write_text(json.dumps(data, indent=2), encoding='utf-8')
    companions = [first['midi'], receipt]
    before = [(p.read_bytes(), p.stat()) for p in companions]
    result = music.render_music(target, **options)
    assert target.is_file() and result['provenance']['reused_chunks'] == 1
    for p, (raw, info) in zip(companions, before):
        assert p.read_bytes() == raw
        assert os.path.samestat(info, p.stat())


@pytest.mark.parametrize('pure_stop', [False, True])
def test_checkpoint_postflush_content_fence(tmp_path, checkpoint_ffmpeg, monkeypatch, pure_stop):
    """Actual FFmpeg PCM: no legacy observer after the final checkpoint digest."""
    from pathlib import Path
    from threading import Event
    from carr_library.audio import jobs

    target = tmp_path / 'score.wav'
    work = tmp_path / 'score.music-work'
    partial = work / 'part-00000000.partial.wav'
    checkpoint = work / 'part-00000000.wav'
    stop = Event()
    original_publish = music._publish
    original_fsync = jobs.os.fsync
    original_hash = jobs.sha256_file
    publishing = False
    flushed = False
    reviewed = False
    mutated = False

    def publish(source, destination, **kwargs):
        nonlocal publishing
        if Path(source) == partial:
            publishing = True
        try:
            return original_publish(source, destination, **kwargs)
        finally:
            publishing = False

    def fsync(fd):
        nonlocal flushed
        result = original_fsync(fd)
        if publishing and partial.exists() and os.path.samestat(os.fstat(fd), partial.stat()):
            flushed = True
        return result

    def digest(path, **kwargs):
        nonlocal reviewed
        if publishing and flushed and Path(path) == partial and pure_stop:
            stop.set()
        result = original_hash(path, **kwargs)
        if publishing and flushed and Path(path) == partial:
            reviewed = True
        return result

    def observer():
        nonlocal mutated
        if publishing and reviewed and partial.exists():
            mutated = True
            raw = partial.read_bytes()
            partial.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
        return False

    monkeypatch.setattr(music, '_publish', publish)
    monkeypatch.setattr(jobs.os, 'fsync', fsync)
    monkeypatch.setattr(jobs, 'sha256_file', digest)
    options = dict(duration=.2, sample_rate=8000, tempo=120, seed=19,
                   ffmpeg=checkpoint_ffmpeg, cancelled=observer,
                   content_cancelled=stop.is_set)
    if pure_stop:
        with pytest.raises(InterruptedError):
            music.render_music(target, **options)
        assert flushed and stop.is_set() and not checkpoint.exists()
        assert not partial.exists() and not target.exists()
        assert json.loads((work / 'state.json').read_text(encoding='utf-8'))['chunks'] == {}
    else:
        music.render_music(target, **options)
        assert flushed and reviewed and not mutated and target.is_file()
        state = json.loads((work / 'state.json').read_text(encoding='utf-8'))
        assert state['chunks']['0']['sha256'] == original_hash(checkpoint)
