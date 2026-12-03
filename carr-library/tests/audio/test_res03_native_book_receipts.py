"""Real filesystem and native atomic publication, controlled typed metadata."""
from contextlib import nullcontext
from hashlib import sha256
import errno
from pathlib import Path

import pytest
from carr_library.audio import book_store as m, jobs


class Plan:
    def __init__(self, number=1, title='Розділ — príbeh'):
        self.id = f'{number:032x}'
        self.title = title

    def to_dict(self):
        return {'id': self.id, 'title': self.title}

    @classmethod
    def from_dict(cls, value):
        return cls(int(value['id'], 16), value['title'])

    @property
    def fingerprint(self):
        return sha256(m.encode(self.to_dict())).hexdigest()


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(m, 'BookPlan', Plan)
    monkeypatch.setattr(m, 'exclusive_writer', lambda *a: nullcontext())
    root = tmp_path / 'Бібліотека'
    root.mkdir()
    return m.BookStore(root)


def test_retry_after_native_rename_and_failed_directory_sync(store, monkeypatch):
    value = Plan()
    target = store.path(value.id, 'plans')
    sync = jobs._sync_directory
    faults = []

    def fail_after_move(path):
        if Path(path) == target.parent and target.exists() and not faults:
            faults.append(target.read_bytes())
            raise OSError(errno.ENOSPC, 'injected directory flush failure')
        return sync(path)

    monkeypatch.setattr(jobs, '_sync_directory', fail_after_move)
    with pytest.raises(OSError) as exc:
        store.save(value)
    assert exc.value.errno == errno.ENOSPC
    assert target.exists() and target.read_bytes() == faults[0]
    identity = target.stat().st_ino
    digest = sha256(target.read_bytes()).hexdigest()
    assert store.save(value) is value
    assert store.load(value.id).fingerprint == value.fingerprint
    assert target.stat().st_ino == identity
    assert sha256(target.read_bytes()).hexdigest() == digest
    assert m.state_paths(store.library_root) == (target,)
    assert not list(target.parent.glob('.book-write-*'))
    with pytest.raises(ValueError):
        store.save(Plan(title='Інше видання'))
    assert sha256(target.read_bytes()).hexdigest() == digest


def test_cancel_observed_after_commit_is_not_false_failure(store, monkeypatch):
    value = Plan()
    target = store.path(value.id, 'plans')
    sync = jobs._sync_directory
    stopped = False

    def stop_after_move(path):
        nonlocal stopped
        if Path(path) == target.parent and target.exists():
            stopped = True
        return sync(path)

    monkeypatch.setattr(jobs, '_sync_directory', stop_after_move)
    assert store.save(value, cancelled=lambda: stopped) is value
    assert stopped
    assert store.load(value.id).fingerprint == value.fingerprint
    assert m.state_paths(store.library_root) == (target,)
    assert not list(target.parent.glob('.book-write-*'))


def test_native_inventory_multiple_reviews(store):
    values = tuple(Plan(i, f'Глава {i} — діалог') for i in range(1, 65))
    for value in values:
        store.save(value)
    before = {p.name: (p.stat().st_ino, sha256(p.read_bytes()).hexdigest())
              for p in m.state_paths(store.library_root)}
    assert len(before) == 64
    for value in values:
        store.save(value)
        assert store.load(value.id).fingerprint == value.fingerprint
    after = {p.name: (p.stat().st_ino, sha256(p.read_bytes()).hexdigest())
             for p in m.state_paths(store.library_root)}
    assert before == after
