"""Keep the executable behind a score receipt consistent across render boundaries."""
import hashlib
import json
import os
from pathlib import Path
import shutil

import pytest
from carr_library.audio import music, music_binary
from carr_library.audio.runtime import resolve_ffmpeg


@pytest.fixture
def score(tmp_path, monkeypatch):
    monkeypatch.setattr(music_binary, '_windows_lease_enabled', lambda: False)
    original = resolve_ffmpeg()
    if not original:
        pytest.skip('Requires installed local FFmpeg.')
    binary = tmp_path / Path(original).name
    shutil.copy2(Path(original).resolve(), binary)
    target = tmp_path / 'Музика.wav'
    options = dict(duration=.2, sample_rate=8000, tempo=240, seed=3, ffmpeg=binary)
    return target, binary, options


def replace_binary(path, kind):
    replacement = path.with_name('replacement' + path.suffix)
    shutil.copy2(path, replacement)
    if kind == 'append':
        stat = replacement.stat()
        with replacement.open('ab') as stream:
            stream.write(b'\0')  # trailing byte on an isolated test copy only
        os.utime(replacement, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    os.replace(replacement, path)

def state(target):
    path = target.with_name(target.stem + '.music-work') / 'state.json'
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else None


@pytest.mark.parametrize('kind', ['replace', 'append'])
@pytest.mark.parametrize('boundary', ['version', 'chunk', 'concat', 'fade', 'receipt'])
def test_changed_executable_cannot_publish(score, monkeypatch, kind, boundary):
    target, binary, options = score
    if boundary == 'fade':
        options['direction'] = music.MusicDirection(fade_in=.01, fade_out=.01)
    changed = False
    old_run, old_render, old_json = music._run, music._render_procedural_chunk, music._atomic_json

    def mutate():
        nonlocal changed
        if not changed:
            replace_binary(binary, kind)
            changed = True

    def run(command, **kw):
        result = old_run(command, **kw)
        if boundary == 'version' and '-version' in command:
            mutate()
        if boundary == 'concat' and 'concat' in command:
            mutate()
        if boundary == 'fade' and str(command[-1]).endswith('faded.partial.wav'):
            mutate()
        return result

    def render(*args, **kw):
        result = old_render(*args, **kw)
        if boundary == 'chunk':
            mutate()
        return result

    def write(path, data):
        old_json(path, data)
        if boundary == 'receipt' and Path(path).name == 'provenance.partial.json':
            mutate()

    monkeypatch.setattr(music, '_run', run)
    monkeypatch.setattr(music, '_render_procedural_chunk', render)
    monkeypatch.setattr(music, '_atomic_json', write)
    with pytest.raises(RuntimeError, match='changed'):
        music._render_music(target, **options)
    assert changed and not target.exists()
    assert not target.with_suffix('.mid').exists()
    assert not target.with_suffix('.music.json').exists()
    if boundary == 'version':
        assert state(target) is None
    elif boundary == 'chunk':
        assert state(target)['chunks'] == {}
    else:
        assert len(state(target)['chunks']) == 1


def test_replacement_between_chunks_never_dispatches_second(score, monkeypatch):
    target, binary, options = score
    options['duration'] = 4.25
    rendered = []
    original = music._render_procedural_chunk

    def render(*args, **kw):
        rendered.append(kw['start_frame'])
        return original(*args, **kw)

    def status(message):
        if len(rendered) == 1:
            replace_binary(binary, 'replace')

    monkeypatch.setattr(music, '_render_procedural_chunk', render)
    with pytest.raises(RuntimeError, match='changed'):
        music._render_music(target, on_status=status, **options)
    assert rendered == [0] and len(state(target)['chunks']) == 1
    assert not target.exists()


def test_cached_only_resume_rechecks_binary(score, monkeypatch):
    target, binary, options = score
    first = music._render_music(target, **options)
    target.unlink()
    original_state = state(target)
    midi = first['midi'].read_bytes()
    receipt = first['manifest'].read_bytes()

    def status(message):
        replace_binary(binary, 'replace')

    def never(*args, **kw):
        raise AssertionError('Accepted chunk should not be rendered again')

    monkeypatch.setattr(music, '_render_procedural_chunk', never)
    with pytest.raises(RuntimeError, match='changed'):
        music._render_music(target, on_status=status, **options)
    assert not target.exists() and state(target) == original_state
    assert first['midi'].read_bytes() == midi and first['manifest'].read_bytes() == receipt


def test_version_probe_propagates_stop_and_offline_environment(score, monkeypatch):
    target, binary, options = score
    original = music._run
    stopped = False
    seen = []

    def cancelled():
        return stopped

    def run(command, **kw):
        nonlocal stopped
        if '-version' in command:
            seen.append(kw)
            stopped = True
        return original(command, **kw)

    monkeypatch.setattr(music, '_run', run)
    with pytest.raises(InterruptedError):
        music._render_music(target, cancelled=cancelled, **options)
    assert len(seen) == 1 and seen[0]['cancelled'] is cancelled
    assert seen[0]['env'] is not None
    assert not target.exists() and state(target) is None


def test_entry_stop_precedes_executable_admission(score, monkeypatch):
    target, _, options = score
    def forbidden(*args, **kw):
        raise AssertionError('Already cancelled request must not access FFmpeg')
    monkeypatch.setattr(music, '_binary', forbidden)
    with pytest.raises(InterruptedError):
        music._render_music(target, cancelled=lambda: True, **options)
    assert not target.exists()


def test_unchanged_executable_has_exact_receipt_and_resumes(score):
    target, binary, options = score
    first = music._render_music(target, **options)
    checkpoint = state(target)
    digest = hashlib.sha256(binary.read_bytes()).hexdigest()
    assert checkpoint['settings']['ffmpeg_sha256'] == digest
    wave_hash = hashlib.sha256(target.read_bytes()).hexdigest()
    target.unlink()
    second = music._render_music(target, **options)
    assert second['provenance']['reused_chunks'] == first['provenance']['chunks']
    assert hashlib.sha256(target.read_bytes()).hexdigest() == wave_hash


def test_same_size_rewrite_with_restored_mtime_after_receipt(score, monkeypatch):
    target, binary, options = score
    original = music._atomic_json
    before = binary.stat()

    def write(path, data):
        original(path, data)
        if Path(path).name == 'provenance.partial.json':
            # After the last native command: do not execute the modified test binary.
            with binary.open('r+b') as stream:
                stream.seek(-1, os.SEEK_END)
                last = stream.read(1)
                stream.seek(-1, os.SEEK_END)
                stream.write(bytes([last[0] ^ 1]))
            os.utime(binary, ns=(before.st_atime_ns, before.st_mtime_ns))

    monkeypatch.setattr(music, '_atomic_json', write)
    with pytest.raises(RuntimeError, match='changed'):
        music._render_music(target, **options)
    assert binary.stat().st_size == before.st_size
    assert binary.stat().st_mtime_ns == before.st_mtime_ns
    assert not target.exists() and len(state(target)['chunks']) == 1


def test_cancelled_digest_does_not_dispatch_version(score, monkeypatch):
    from carr_library.audio import jobs
    target, _, options = score
    original = jobs.sha256_file
    stopped = False
    calls = []

    def cancelled():
        return stopped

    def digest(path, **kw):
        nonlocal stopped
        stopped = True
        return original(path, **kw)

    def run(*args, **kw):
        calls.append(args)
        raise AssertionError('Cancelled digest must prevent version dispatch')

    monkeypatch.setattr(jobs, 'sha256_file', digest)
    monkeypatch.setattr(music, '_run', run)
    with pytest.raises(InterruptedError):
        music._render_music(target, cancelled=cancelled, **options)
    assert not calls and not target.exists() and state(target) is None
