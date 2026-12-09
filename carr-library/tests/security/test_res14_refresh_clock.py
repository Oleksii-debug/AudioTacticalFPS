"""Synthetic clock/jitter failure injection; no live authority or private data."""
import threading
from types import SimpleNamespace

import pytest
from carr_library.security.refresh import RefreshWorker, RefreshRequest, TrustError

NOW = 1_800_000_000
MAX_UTC = 4_102_444_800
SENTINEL = 'synthetic-secret-never-log'


def broken():
    raise RuntimeError(SENTINEL)


BAD_CLOCKS = [None, True, '1800000000', -1, MAX_UTC+1, float('nan'),
              float('inf'), -float('inf'), broken]
BAD_JITTERS = [None, True, '0.5', float('nan'), float('inf'), -float('inf'), broken]


def source(value):
    return value if callable(value) else lambda: value


class Store:
    def __init__(self, root):
        self.root = root
        self.commits = 0
        self.grant = SimpleNamespace(product='carr', subject='synthetic', device=None,
                                     entitlement_id='grant', sequence=1, needs_refresh=True,
                                     issued_at=NOW-120, refresh_interval=60)

    def current(self):
        return self.grant

    def accept(self, raw, *, expected_nonce, guard):
        guard()
        assert raw == expected_nonce.encode()
        self.commits += 1
        return self.grant


class Transport:
    def __init__(self, failure):
        self.calls = 0
        self.failure = failure

    def renew(self, request, cancelled):
        self.calls += 1
        if self.failure:
            raise OSError(SENTINEL)
        return request.nonce.encode()


def make(root, monkeypatch, clock=NOW, jitter=.5, failure=False, review=False, persist=False):
    # Exercise exact worker methods with a synthetic store/transport.
    # Selected cases use the real schedule file and OS file locks.
    worker = object.__new__(RefreshWorker)
    worker.store = Store(root)
    worker.path = root / 'refresh-schedule.json'
    worker.transport = Transport(failure)
    worker.clock, worker.jitter = source(clock), source(jitter)
    worker.profile_id = 'test'
    worker.credential_reference = 'carr/provider/test/' + '1'*32
    worker.timeout_seconds = 20
    worker._guard = threading.Lock()
    worker._stop = threading.Event()
    worker._thread = None
    worker._checking = False
    worker._cancel = None
    worker._last = 'not run'
    worker._schedule = dict(version=1, failures=0, next_attempt=0, review=review)
    worker._schedule_dirty = False
    saved = []
    def save(value):
        saved.append(value.copy())
        worker._schedule = value.copy()
    if not persist:
        monkeypatch.setattr(worker, '_save', save)
    monkeypatch.setattr(worker, '_check_provider', lambda provider: None)
    monkeypatch.setattr(worker, '_reload_schedule', lambda: None)
    return worker, saved


def run(worker):
    request = RefreshRequest('carr', 'synthetic', None, 'grant', 1, 'a'*32,
                             worker.profile_id, worker.credential_reference, 20)
    worker._run(request, threading.Event())


@pytest.mark.parametrize('bad', BAD_CLOCKS)
def test_invalid_admission_clock(tmp_path, monkeypatch, bad):
    worker, saved = make(tmp_path, monkeypatch, clock=bad)
    with pytest.raises(TrustError, match='renewal UTC clock') as err:
        worker.tick(manual=True)
    assert SENTINEL not in str(err.value)
    assert worker._checking is False and worker._thread is None
    assert not saved and worker.transport.calls == 0


@pytest.mark.parametrize('bad', BAD_CLOCKS + [MAX_UTC])
@pytest.mark.parametrize('failure', [False, True])
def test_invalid_post_request_clock_keeps_review(tmp_path, monkeypatch, bad, failure):
    worker, saved = make(tmp_path, monkeypatch, clock=bad, failure=failure)
    run(worker)
    assert worker.transport.calls == 1
    assert worker.store.commits == (0 if failure else 1)
    assert saved and all(x['review'] and x['next_attempt'] == 0 for x in saved)
    assert 'Review client settings' in worker._last
    if not failure:
        assert 'was refreshed' in worker._last
    assert SENTINEL not in worker._last


@pytest.mark.parametrize('bad', BAD_JITTERS)
def test_invalid_retry_jitter_keeps_review(tmp_path, monkeypatch, bad):
    worker, saved = make(tmp_path, monkeypatch, jitter=bad, failure=True)
    run(worker)
    assert all(x['review'] for x in saved)
    assert worker.store.commits == 0
    assert 'Review client settings' in worker._last
    assert SENTINEL not in worker._last


@pytest.mark.parametrize('bad', BAD_CLOCKS + [MAX_UTC])
def test_review_acknowledgement_cannot_save_invalid_clock(tmp_path, monkeypatch, bad):
    worker, saved = make(tmp_path, monkeypatch, clock=bad, review=True)
    with pytest.raises(TrustError):
        worker.acknowledge_review()
    assert not saved and worker._schedule['review'] and not worker._checking


@pytest.mark.parametrize('failure', [False, True])
@pytest.mark.parametrize('jitter', [0., .5, 1.])
def test_valid_clock_preserves_success_and_backoff(tmp_path, monkeypatch, failure, jitter):
    worker, saved = make(tmp_path, monkeypatch, failure=failure, jitter=jitter)
    run(worker)
    assert saved[0]['review'] and not saved[-1]['review']
    assert saved[-1]['failures'] == int(failure)
    assert saved[-1]['next_attempt'] == NOW + (int(60*(.8+.4*jitter)) if failure else 60)
    assert worker.store.commits == int(not failure)
    assert SENTINEL not in worker._last


def test_valid_review_acknowledgement(tmp_path, monkeypatch):
    worker, saved = make(tmp_path, monkeypatch, review=True)
    worker.acknowledge_review()
    assert saved[-1] == dict(version=1, failures=0, next_attempt=NOW+60, review=False)


@pytest.mark.parametrize('bad', [-1, MAX_UTC, broken])
@pytest.mark.parametrize('failure', [False, True])
def test_invalid_clock_reopens_real_review_schedule(tmp_path, monkeypatch, bad, failure):
    worker, _ = make(tmp_path, monkeypatch, clock=bad, failure=failure, persist=True)
    run(worker)
    reopened, _ = make(tmp_path, monkeypatch, persist=True)
    assert reopened._load() == dict(version=1, failures=0, next_attempt=0, review=True)
    assert worker.store.commits == int(not failure)
    assert SENTINEL.encode() not in worker.path.read_bytes()


def test_invalid_jitter_reopens_real_review_schedule(tmp_path, monkeypatch):
    worker, _ = make(tmp_path, monkeypatch, jitter=broken, failure=True, persist=True)
    run(worker)
    assert worker._load()['review']
    assert SENTINEL.encode() not in worker.path.read_bytes()


def test_invalid_review_ack_preserves_real_schedule_bytes(tmp_path, monkeypatch):
    worker, _ = make(tmp_path, monkeypatch, clock=MAX_UTC, review=True, persist=True)
    worker._save(worker._schedule)
    before = worker.path.read_bytes()
    with pytest.raises(TrustError):
        worker.acknowledge_review()
    assert worker.path.read_bytes() == before and worker._load()['review']
    assert not worker._checking


@pytest.mark.parametrize('failure', [False, True])
def test_normal_schedule_reopens_from_real_file(tmp_path, monkeypatch, failure):
    worker, _ = make(tmp_path, monkeypatch, failure=failure, persist=True)
    run(worker)
    reopened, _ = make(tmp_path, monkeypatch, persist=True)
    assert reopened._load() == dict(version=1, failures=int(failure), next_attempt=NOW+60, review=False)
