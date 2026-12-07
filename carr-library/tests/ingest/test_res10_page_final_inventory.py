"""Directory identities must survive a completed traversal frame until page return."""
import os
from hashlib import sha256

import pytest

from carr_library.ingest import batch_scan, scan_pages


def _write(path, text='Ґанок, ľúbim, book'):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')
    return path


@pytest.mark.parametrize('operation', ['add', 'remove', 'rename', 'replace'])
@pytest.mark.parametrize('location', ['earlier-root', 'earlier-child'])
@pytest.mark.parametrize('partial', [False, True])
def test_completed_directory_change_refuses_page(tmp_path, monkeypatch, operation, location, partial):
    target = tmp_path / 'А-бібліотека'
    old = _write(target / 'a.txt')
    trigger = _write(tmp_path / 'Я-бібліотека' / 'b.txt', 'Later source.')
    roots = [target, trigger.parent] if location == 'earlier-root' else [tmp_path]
    actual = batch_scan.planned_snapshot
    fired = False

    def mutate(path):
        nonlocal fired
        result = actual(path)
        if path == trigger and not fired:
            fired = True
            if operation == 'add':
                _write(target / 'new.txt')
            elif operation == 'remove':
                old.unlink()
            elif operation == 'rename':
                old.rename(target / 'renamed.txt')
            else:
                target.rename(target.with_name(target.name + '-old'))
                _write(target / 'new.txt')
            info = target.stat()
            os.utime(target, ns=(info.st_atime_ns, info.st_mtime_ns + 2_000_000_000))
        return result

    monkeypatch.setattr(batch_scan, 'planned_snapshot', mutate)
    with pytest.raises(ValueError, match='folder changed'):
        scan_pages.scan_page(roots, file_budget=2 if partial else 5000)
    assert fired


@pytest.mark.parametrize('control', ['cancel', 'timeout'])
def test_control_after_last_active_frame_check(tmp_path, monkeypatch, control):
    root = tmp_path / 'books'
    _write(root / 'a.txt')
    actual = scan_pages._directory
    checked = 0
    stopped = False

    def verify(path, expected=None):
        nonlocal checked, stopped
        result = actual(path, expected)
        if path == root:
            checked += 1
            if checked == 4:
                stopped = True
        return result

    monkeypatch.setattr(scan_pages, '_directory', verify)
    monkeypatch.setattr(scan_pages, 'monotonic', lambda: 10.0 if stopped else 0.0)
    with pytest.raises(InterruptedError if control == 'cancel' else TimeoutError):
        scan_pages.scan_page([root], file_budget=1, timeout=1.0,
                             cancelled=lambda: stopped and control == 'cancel')
    assert stopped


def test_unchanged_roots_preserve_unicode_scope_and_cursor(tmp_path):
    first = _write(tmp_path / 'А' / 'а.txt')
    second = _write(tmp_path / 'Б' / 'б.txt')
    different = _write(tmp_path / 'Б' / 'в.txt', 'different')
    roots = [second.parent, first.parent]
    whole = scan_pages.scan_page(roots)
    assert whole.complete
    assert [(r['source'], r['state'], r['duplicate_of']) for r in whole.rows] == [
        (str(first), 'queued', None), (str(second), 'duplicate', str(first)),
        (str(different), 'queued', None)]
    digest = sha256(first.read_bytes()).hexdigest()
    page = scan_pages.scan_page(roots, file_budget=2, existing_assets=[digest])
    assert not page.complete and [r['duplicate_of'] for r in page.rows] == ['existing:' + digest] * 2
    resumed = scan_pages.scan_page(roots, cursor=page.next_cursor, existing_assets=[digest])
    assert resumed.complete and [r['source'] for r in resumed.rows] == [str(different)]
