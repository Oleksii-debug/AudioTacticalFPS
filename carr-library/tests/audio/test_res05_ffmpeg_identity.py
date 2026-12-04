"""Keep the executable behind a score receipt consistent across render boundaries."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import time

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
    if os.name == 'nt':
        from carr_library.audio import engines
        started = []
        original_start, original_replace = engines.start_owned_process, replace_binary

        def start(*args, **kwargs):
            process = original_start(*args, **kwargs)
            started.append(process)
            return process

        def replace(path, kind):
            return original_replace(path, kind,
                check_closed=lambda: _assert_closed_test_processes(started))

        # Observe the real owner; never close it or replace native execution.
        monkeypatch.setattr(engines, 'start_owned_process', start)
        monkeypatch.setitem(globals(), 'replace_binary', replace)
    return target, binary, options


def _assert_closed_test_processes(processes):
    assert processes, 'No owned FFmpeg process was observed before mutation.'
    for process in processes:
        assert process.returncode is not None, 'Owned FFmpeg has not exited.'
        assert process._carr_family_quiescent is True, 'Owned FFmpeg family is not settled.'
        assert process._job is None, 'Owned FFmpeg job handle remains open.'
        assert not process._members, 'Owned FFmpeg member handles remain open.'
        assert not process._verified_members, 'Owned FFmpeg member identities remain retained.'
        assert process._process.hProcess is None, 'Owned FFmpeg process handle remains open.'
        assert process._process.hThread is None, 'Owned FFmpeg thread handle remains open.'


def replace_binary(path, kind, *, check_closed=lambda: None):
    check_closed()
    replacement = path.with_name('replacement' + path.suffix)
    shutil.copy2(path, replacement)
    if kind == 'append':
        stat = replacement.stat()
        with replacement.open('ab') as stream:
            stream.write(b'\0')  # trailing byte on an isolated test copy only
        os.utime(replacement, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    # Mutation setup must succeed before the unchanged executable guard is tested.
    # Windows can still refuse this operation after every owned handle is closed.
    deadline = time.monotonic() + 2
    for attempt in range(41):
        check_closed()
        try:
            os.replace(replacement, path)
            return
        except PermissionError as error:
            remaining = deadline - time.monotonic()
            if (os.name != 'nt' or getattr(error, 'winerror', None) != 5
                    or attempt == 40 or remaining <= 0):
                raise
            time.sleep(min(.05, remaining))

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


def _closed_native_test_owner():
    from types import SimpleNamespace
    return SimpleNamespace(returncode=0, _carr_family_quiescent=True, _job=None,
        _members={}, _verified_members=set(),
        _process=SimpleNamespace(hProcess=None, hThread=None))


@pytest.mark.parametrize('unclosed', ['missing', 'running', 'family', 'job', 'members',
                                      'identities', 'process', 'thread'])
def test_mutation_refuses_each_unclosed_owned_process(tmp_path, monkeypatch, unclosed):
    from types import SimpleNamespace
    binary = tmp_path / 'ffmpeg.exe'
    binary.write_bytes(b'original')
    owner = _closed_native_test_owner()
    owners = [owner]
    if unclosed == 'missing':
        owners.clear()
    elif unclosed == 'running':
        owner.returncode = None
    elif unclosed == 'family':
        owner._carr_family_quiescent = False
    elif unclosed == 'job':
        owner._job = 17
    elif unclosed == 'members':
        owner._members = {11: 17}
    elif unclosed == 'identities':
        owner._verified_members = {11}
    elif unclosed == 'process':
        owner._process.hProcess = 17
    else:
        owner._process.hThread = 17
    calls = []
    monkeypatch.setitem(globals(), 'os', SimpleNamespace(
        name='nt', utime=os.utime, replace=lambda *args: calls.append(args)))
    with pytest.raises(AssertionError, match='[Oo]wned FFmpeg'):
        replace_binary(binary, 'replace',
            check_closed=lambda: _assert_closed_test_processes(owners))
    assert calls == [] and binary.read_bytes() == b'original'
    assert not binary.with_name('replacement.exe').exists()


def test_mutation_retries_only_windows_error5_and_replaces_real_copy(tmp_path, monkeypatch):
    from types import SimpleNamespace
    binary = tmp_path / 'ffmpeg.exe'
    binary.write_bytes(b'original')
    owner = _closed_native_test_owner()
    original_replace = os.replace
    calls, sleeps, checks = [], [], []
    error = PermissionError('Synthetic Windows mutation lock')
    error.winerror = 5

    def replace(source, target):
        calls.append((source, target))
        if len(calls) == 1:
            raise error
        return original_replace(source, target)

    def closed():
        _assert_closed_test_processes([owner])
        checks.append(True)

    monkeypatch.setitem(globals(), 'os', SimpleNamespace(
        name='nt', utime=os.utime, replace=replace))
    monkeypatch.setitem(globals(), 'time', SimpleNamespace(
        monotonic=lambda: 100., sleep=sleeps.append))
    replace_binary(binary, 'append', check_closed=closed)
    assert len(calls) == 2 and calls[0] == calls[1]
    assert sleeps == [.05] and len(checks) == 3
    assert binary.read_bytes() == b'original\0'
    assert not binary.with_name('replacement.exe').exists()


@pytest.mark.parametrize('platform,winerror', [('posix', 5), ('nt', 32), ('nt', None)])
def test_mutation_other_platform_or_error_never_retries(tmp_path, monkeypatch, platform, winerror):
    from types import SimpleNamespace
    binary = tmp_path / 'ffmpeg.exe'
    binary.write_bytes(b'original')
    owner = _closed_native_test_owner()
    calls, sleeps = [], []
    error = PermissionError('Synthetic mutation refusal')
    if winerror is not None:
        error.winerror = winerror

    def replace(*args):
        calls.append(args)
        raise error

    monkeypatch.setitem(globals(), 'os', SimpleNamespace(
        name=platform, utime=os.utime, replace=replace))
    monkeypatch.setitem(globals(), 'time', SimpleNamespace(
        monotonic=lambda: 100., sleep=sleeps.append))
    with pytest.raises(PermissionError) as caught:
        replace_binary(binary, 'replace',
            check_closed=lambda: _assert_closed_test_processes([owner]))
    assert caught.value is error and len(calls) == 1 and sleeps == []
    assert binary.read_bytes() == b'original'


@pytest.mark.parametrize('bound', ['time', 'attempts'])
def test_mutation_persistent_lock_is_bounded_and_preserves_target(tmp_path, monkeypatch, bound):
    from types import SimpleNamespace
    binary = tmp_path / 'ffmpeg.exe'
    binary.write_bytes(b'original')
    owner = _closed_native_test_owner()
    calls, sleeps, clock = [], [], [100.]
    error = PermissionError('Synthetic persistent Windows mutation lock')
    error.winerror = 5

    def replace(*args):
        calls.append(args)
        raise error

    def sleep(seconds):
        sleeps.append(seconds)
        if bound == 'time':
            clock[0] += 2

    monkeypatch.setitem(globals(), 'os', SimpleNamespace(
        name='nt', utime=os.utime, replace=replace))
    monkeypatch.setitem(globals(), 'time', SimpleNamespace(
        monotonic=lambda: clock[0], sleep=sleep))
    with pytest.raises(PermissionError) as caught:
        replace_binary(binary, 'replace',
            check_closed=lambda: _assert_closed_test_processes([owner]))
    assert caught.value is error
    assert len(calls) == (2 if bound == 'time' else 41)
    assert len(sleeps) == (1 if bound == 'time' else 40)
    assert all(0 < seconds <= .05 for seconds in sleeps)
    assert sum(sleeps) <= 2.000000000000001
    assert binary.read_bytes() == b'original'
    assert binary.with_name('replacement.exe').read_bytes() == b'original'


def test_mutation_rechecks_owner_before_replacing_after_wait(tmp_path, monkeypatch):
    from types import SimpleNamespace
    binary = tmp_path / 'ffmpeg.exe'
    binary.write_bytes(b'original')
    owner = _closed_native_test_owner()
    calls, sleeps = [], []
    error = PermissionError('Synthetic Windows mutation lock')
    error.winerror = 5

    def replace(*args):
        calls.append(args)
        raise error

    def sleep(seconds):
        sleeps.append(seconds)
        owner._job = 17

    monkeypatch.setitem(globals(), 'os', SimpleNamespace(
        name='nt', utime=os.utime, replace=replace))
    monkeypatch.setitem(globals(), 'time', SimpleNamespace(
        monotonic=lambda: 100., sleep=sleep))
    with pytest.raises(AssertionError, match='job handle'):
        replace_binary(binary, 'replace',
            check_closed=lambda: _assert_closed_test_processes([owner]))
    assert len(calls) == 1 and sleeps == [.05]
    assert binary.read_bytes() == b'original'
