"""Reject changed directory inventories instead of returning stale ready rows."""
from hashlib import sha256
import os

import pytest

from carr_library.ingest import batch_scan


def _write(path, text='Ґанок, ľúbim, book'):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')
    return path


@pytest.mark.parametrize('operation', ['add', 'remove', 'rename', 'replace'])
@pytest.mark.parametrize('location', ['current', 'earlier-root', 'earlier-child'])
def test_changed_enumerated_directory_refuses_entire_plan(tmp_path, monkeypatch,
                                                         operation, location):
    root = tmp_path / 'Бібліотека'
    target = root if location == 'current' else root / 'А-колекція'
    keep = _write(target / 'a.txt')
    old = _write(target / 'z.txt', 'old')
    if location == 'current':
        trigger = keep
        roots = [root]
    elif location == 'earlier-root':
        trigger = _write(tmp_path / 'Я-бібліотека' / 'b.txt', 'later')
        roots = [target, trigger.parent]
    else:
        trigger = _write(root / 'Я-колекція' / 'b.txt', 'later')
        roots = [root]
    real = batch_scan.planned_snapshot
    fired = False

    def mutate(path):
        nonlocal fired
        result = real(path)
        if path == trigger and not fired:
            fired = True
            if operation == 'add':
                _write(target / 'new.txt', 'new')
            elif operation == 'remove':
                old.unlink()
            elif operation == 'rename':
                old.rename(target / 'renamed.txt')
            else:
                # Move the old directory aside before recreating its path.
                target.rename(target.with_name(target.name + '-old'))
                _write(target / 'new.txt', 'replacement')
            # Make the inventory stamp change deterministic even on coarse
            # timestamp filesystems, without relying on sleep.
            info = target.stat()
            os.utime(target, ns=(info.st_atime_ns, info.st_mtime_ns + 2_000_000_000))
        return result

    monkeypatch.setattr(batch_scan, 'planned_snapshot', mutate)
    with pytest.raises(ValueError, match='Folder changed during the scan'):
        batch_scan.scan_paths(roots)
    assert fired


def test_stable_unicode_roots_and_scoped_duplicates(tmp_path):
    first = _write(tmp_path / 'А' / 'а.txt')
    second = _write(tmp_path / 'Б' / 'б.txt')
    different = _write(tmp_path / 'Б' / 'в.txt', 'different')
    digest = sha256(first.read_bytes()).hexdigest()
    rows = batch_scan.scan_paths([second.parent, first.parent, first.parent])
    assert [(r['source'], r['state'], r['duplicate_of']) for r in rows] == [
        (str(first), 'queued', None), (str(second), 'duplicate', str(first)),
        (str(different), 'queued', None)]
    scoped = batch_scan.scan_paths([second.parent], existing_assets=[digest])
    assert [r['duplicate_of'] for r in scoped] == ['existing:' + digest, None]
    assert batch_scan.scan_paths([second.parent])[0]['state'] == 'queued'


def test_cancel_after_final_directory_recheck(tmp_path, monkeypatch):
    root = tmp_path / 'books'
    _write(root / 'a.txt')
    original = batch_scan._parents
    real_snapshot = batch_scan.planned_snapshot
    scanned = cancelled = False

    def snapshot(path):
        nonlocal scanned
        result = real_snapshot(path)
        scanned = True
        return result

    def parents(path):
        nonlocal cancelled
        original(path)
        if path == root and scanned:
            cancelled = True

    monkeypatch.setattr(batch_scan, 'planned_snapshot', snapshot)
    monkeypatch.setattr(batch_scan, '_parents', parents)
    with pytest.raises(InterruptedError, match='cancelled'):
        batch_scan.scan_paths([root], cancelled=lambda: cancelled)


def test_rejected_nonrecursive_child_is_not_an_enumerated_inventory(tmp_path):
    root = tmp_path / 'books'
    _write(root / 'a.txt')
    _write(root / 'nested' / 'b.txt')
    rows = batch_scan.scan_paths([root], recursive=False)
    assert [r['state'] for r in rows] == ['queued', 'rejected']


@pytest.mark.parametrize('signal', [InterruptedError, TimeoutError])
def test_final_directory_control_signal_is_preserved(tmp_path, monkeypatch, signal):
    root = tmp_path / 'books'
    _write(root / 'a.txt')
    original = batch_scan._parents
    real_snapshot = batch_scan.planned_snapshot
    scanned = False

    def snapshot(path):
        nonlocal scanned
        result = real_snapshot(path)
        scanned = True
        return result

    def parents(path):
        original(path)
        if path == root and scanned:
            raise signal('controlled stop')

    monkeypatch.setattr(batch_scan, 'planned_snapshot', snapshot)
    monkeypatch.setattr(batch_scan, '_parents', parents)
    with pytest.raises(signal, match='controlled stop'):
        batch_scan.scan_paths([root])


def test_stable_large_inventory_reaches_file_limit_without_losing_rows(tmp_path):
    # 5,000 synthetic texts, ten folders, 4,500 distinct byte identities.
    root = tmp_path / 'Корпус'
    for i in range(5000):
        _write(root / f'{i // 500:02}' / f'{i:05}.txt',
               f'Ґанок, ľúbim, book {i % 4500}')
    rows = batch_scan.scan_paths([root])
    assert len(rows) == 5000
    assert sum(r['state'] == 'queued' for r in rows) == 4500
    assert sum(r['state'] == 'duplicate' for r in rows) == 500
    assert len({r['source'] for r in rows}) == 5000
    first = {r['source']: r['manifest'] for r in rows if r['state'] == 'queued'}
    assert all(r['manifest'] == first[r['duplicate_of']] for r in rows
               if r['state'] == 'duplicate')
