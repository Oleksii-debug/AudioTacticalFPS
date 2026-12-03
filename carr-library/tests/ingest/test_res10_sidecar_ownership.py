"""Exercise actual request/review publication against a real filesystem."""
from contextlib import nullcontext
import json
import os
from pathlib import Path
from types import SimpleNamespace
import pytest
from carr_library.ingest import worker

RID = 'a' * 32
TOKEN = 'b' * 32
FOREIGN = b'foreign staging bytes'

@pytest.fixture
def root(tmp_path):
    p = tmp_path / 'Бібліотека č'
    p.mkdir()
    return p

@pytest.fixture
def review(monkeypatch):
    monkeypatch.setattr(worker, 'request_lock', lambda *args: nullcontext())
    monkeypatch.setattr(worker, '_pending_review', lambda *args, **kwargs: {
        'physical': 1, 'checksum': 'c' * 64, 'raw_text': 'Ґрунт',
        'asset_sha256': 'd' * 64})
    return lambda root, **kwargs: worker.confirm_review(root, 'w', RID, 'Олена',
        confirmed=True, expected_checksum='c' * 64, **kwargs)

@pytest.mark.parametrize('kind', ['request', 'review'])
def test_failed_exclusive_create_preserves_foreign_file(root, review, monkeypatch, kind):
    monkeypatch.setattr(worker, 'uuid4', lambda: SimpleNamespace(hex=TOKEN))
    if kind == 'request':
        path = worker._path(root, RID)
        stage = path.with_name(RID + '-' + TOKEN + '.tmp')
        call = lambda: worker._store(root, RID, {'state': 'pending'}, create=True)
    else:
        path = worker._review_path(root, RID)
        stage = path.with_name(TOKEN + '.tmp')
        call = lambda: review(root)
    stage.write_bytes(FOREIGN)
    with pytest.raises(FileExistsError):
        call()
    assert stage.read_bytes() == FOREIGN
    assert not path.exists()


def test_create_race_cannot_replace_competing_request(root, monkeypatch):
    path = worker._path(root, RID)
    fsync = os.fsync
    created = []
    def race(fd):
        fsync(fd)
        if not created:
            path.write_bytes(FOREIGN)
            created.append(True)
    monkeypatch.setattr(os, 'fsync', race)
    with pytest.raises(FileExistsError):
        worker._store(root, RID, {'state': 'pending'}, create=True)
    assert path.read_bytes() == FOREIGN
    assert not list(path.parent.glob('*.tmp'))

@pytest.mark.parametrize('kind', ['request', 'review'])
def test_success_never_unlinks_reused_stage_name(root, review, monkeypatch, kind):
    if kind == 'request':
        worker._store(root, RID, {'state': 'pending'}, create=True)
        path = worker._path(root, RID)
        call = lambda: worker._store(root, RID, {'state': 'complete'})
    else:
        path = worker._review_path(root, RID)
        call = lambda: review(root)
    original = os.replace
    stages = []
    def replace(src, dst):
        original(src, dst)
        if Path(dst) == path:
            Path(src).write_bytes(FOREIGN)
            stages.append(Path(src))
    monkeypatch.setattr(os, 'replace', replace)
    call()
    assert len(stages) == 1
    assert stages[0].read_bytes() == FOREIGN
    assert json.loads(path.read_text(encoding='utf-8'))

@pytest.mark.parametrize('kind', ['request', 'review'])
def test_failed_write_preserves_old_state_and_cleans_owned_stage(root, review, monkeypatch, kind):
    if kind == 'request':
        path = worker._path(root, RID)
        worker._store(root, RID, {'state': 'pending'}, create=True)
        call = lambda: worker._store(root, RID, {'state': 'complete'})
    else:
        path = worker._review_path(root, RID)
        path.write_text('{}', encoding='utf-8')
        call = lambda: review(root)
    original = path.read_bytes()
    def fail(_):
        raise OSError('synthetic fsync failure')
    monkeypatch.setattr(os, 'fsync', fail)
    with pytest.raises(OSError, match='synthetic'):
        call()
    assert path.read_bytes() == original
    assert not list(path.parent.glob('*.tmp'))


def test_review_cancel_preserves_state_and_removes_owned_stage(root, review):
    path = worker._review_path(root, RID)
    path.write_text('{}', encoding='utf-8')
    with pytest.raises(InterruptedError):
        review(root, cancelled=lambda: True)
    assert path.read_bytes() == b'{}'
    assert not list(path.parent.glob('*.tmp'))


def test_create_update_and_review_roundtrip(root, review):
    path = worker._path(root, RID)
    worker._store(root, RID, {'state': 'pending', 'name': 'Ґанок č'}, create=True)
    with pytest.raises(FileExistsError):
        worker._store(root, RID, {'state': 'other'}, create=True)
    assert json.loads(path.read_text(encoding='utf-8'))['name'] == 'Ґанок č'
    worker._store(root, RID, {'state': 'complete'})
    assert json.loads(path.read_text(encoding='utf-8'))['state'] == 'complete'
    assert review(root)['state'] == 'reviewed'
    assert worker.load_reviews(root, RID)['1']['reviewer'] == 'Олена'
    assert not list(root.rglob('*.tmp'))

@pytest.mark.skipif(os.name == 'nt', reason='POSIX directory fsync observation')
def test_review_syncs_directory_after_publish(root, review, monkeypatch):
    import stat
    observed = []
    fsync = os.fsync
    def track(fd):
        observed.append(stat.S_ISDIR(os.fstat(fd).st_mode))
        fsync(fd)
    monkeypatch.setattr(os, 'fsync', track)
    review(root)
    assert observed == [False, True]


def _contender(root, value, barrier, results):
    """Both processes pass initial admission before either publishes."""
    original = os.fsync
    first = True
    def synchronized(fd):
        nonlocal first
        original(fd)
        if first:
            first = False
            barrier.wait(timeout=15)
    os.fsync = synchronized
    try:
        worker._store(root, RID, {'state': value}, create=True)
    except FileExistsError:
        results.put(('exists', value))
    else:
        results.put(('published', value))
    finally:
        os.fsync = original


def test_two_actual_processes_create_exactly_once(root):
    import multiprocessing as mp
    ctx = mp.get_context('spawn')
    barrier, results = ctx.Barrier(2), ctx.Queue()
    children = [ctx.Process(target=_contender, args=(root, v, barrier, results))
                for v in ('one', 'two')]
    try:
        for child in children:
            child.start()
        for child in children:
            child.join(20)
            assert child.exitcode == 0
        outcomes = [results.get(timeout=5) for _ in children]
        assert sorted(state for state, _ in outcomes) == ['exists', 'published']
        winner = next(value for state, value in outcomes if state == 'published')
        assert json.loads(worker._path(root, RID).read_text(encoding='utf-8')) == {'state': winner}
        assert not list(root.rglob('*.tmp'))
    finally:
        for child in children:
            if child.is_alive():
                child.terminate()
            if child.pid is not None:
                child.join(5)
        results.close()
        results.join_thread()


def _crash_before_publish(root):
    original = os.fsync
    def crash(fd):
        original(fd)
        os._exit(73)
    os.fsync = crash
    worker._store(root, RID, {'state': 'abandoned'}, create=True)


def test_actual_crash_before_publish_allows_fresh_request(root):
    import multiprocessing as mp
    ctx = mp.get_context('spawn')
    child = ctx.Process(target=_crash_before_publish, args=(root,))
    child.start()
    try:
        child.join(20)
        assert child.exitcode == 73
    finally:
        if child.is_alive():
            child.terminate()
            child.join(5)
    path = worker._path(root, RID)
    assert not path.exists()
    abandoned, = path.parent.glob('*.tmp')
    previous = abandoned.read_bytes()
    worker._store(root, RID, {'state': 'pending'}, create=True)
    assert json.loads(path.read_text(encoding='utf-8')) == {'state': 'pending'}
    assert abandoned.read_bytes() == previous  # not our staging file
    with pytest.raises(FileExistsError):
        worker._store(root, RID, {'state': 'duplicate'}, create=True)
    assert len(list(path.parent.glob('*.json'))) == 1


@pytest.mark.skipif(os.name == 'nt', reason='POSIX post-publication directory fsync observation')
def test_create_sync_failure_does_not_remove_reused_stage_name(root, monkeypatch):
    from carr_library.audio import jobs
    monkeypatch.setattr(worker, 'uuid4', lambda: SimpleNamespace(hex=TOKEN))
    path = worker._path(root, RID)
    stage = path.with_name(RID + '-' + TOKEN + '.tmp')
    def fail_after_publish(parent):
        assert path.exists() and not stage.exists()
        stage.write_bytes(FOREIGN)
        raise OSError('synthetic directory sync failure')
    # The original implementation invokes fsync directly; intercept that too.
    original_fsync = os.fsync
    import stat
    def fail_directory(fd):
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            fail_after_publish(path.parent)
        original_fsync(fd)
    monkeypatch.setattr(jobs, '_sync_directory', fail_after_publish)
    monkeypatch.setattr(os, 'fsync', fail_directory)
    with pytest.raises(OSError, match='synthetic directory'):
        worker._store(root, RID, {'state': 'pending'}, create=True)
    assert stage.read_bytes() == FOREIGN
    assert json.loads(path.read_text(encoding='utf-8')) == {'state': 'pending'}
