"""Regression tests for live and saved scan metadata (no private data)."""
from base64 import urlsafe_b64encode
import json
from pathlib import Path
import pytest

from carr_library.ingest.scan_pages import (
    SCHEMA, BATCH_SCAN_SCHEMA, selected_paths, validate_cursor,
    validate_batch_scan,
)


def cursor(*positions):
    relative = ''
    stack = []
    for depth, after in enumerate(positions):
        if depth:
            relative = '/'.join(x for x in ('папка', 'chapter')[:depth])
        stack.append(dict(relative=relative, after=after, identity=[1]*7))
    return urlsafe_b64encode(json.dumps(dict(schema=SCHEMA, binding='0'*64,
        root=0, stack=stack)).encode()).decode()


@pytest.mark.parametrize('positions', [(None, 'a.txt'), ('a', 'a.txt'),
    ('z', 'a.txt'), ('папка', None, 'a.txt'), ('папка', 'other', 'a.txt')])
def test_nested_cursor_parent_matches_active_child(positions):
    with pytest.raises(ValueError, match='continuation'):
        validate_cursor(cursor(*positions))


@pytest.mark.parametrize('positions', [('папка', 'a.txt'),
    ('папка', 'chapter', 'a.txt'), ('папка', None), ('a:rejected\\name\n.txt',)])
def test_real_descent_and_inert_leaf_positions_remain_valid(positions):
    assert validate_cursor(cursor(*positions))['stack'][-1]['after'] == positions[-1]


@pytest.mark.parametrize('suffix', ['bad\nroot', 'bad\troot', 'bad\x01root', 'bad\udcffroot'])
def test_live_roots_reject_unpersistable_paths(tmp_path, suffix):
    with pytest.raises(ValueError):
        selected_paths([tmp_path / suffix], True)


def test_live_unicode_root_and_dedup(tmp_path):
    p = tmp_path / 'Українська бібліотека'
    assert selected_paths([p, p], True) == (p,)


def test_selection_total_metadata_budget(tmp_path):
    roots = [tmp_path / (str(i) + 'a'*3000) for i in range(200)]
    with pytest.raises(ValueError, match='metadata budget'):
        selected_paths(roots, True)


def record(root, timeout):
    return dict(schema=BATCH_SCAN_SCHEMA, roots=[str(root)], input_cursor=None,
        next_cursor=None, page=1, previous_batch=None, next_batch=None,
        resumable=True, file_budget=10, entry_budget=20, timeout=timeout,
        examined_files=0, scanned_entries=0, rejected_entries=0)


@pytest.mark.parametrize('timeout', [10**1000, float('inf'), float('nan'), -1, True])
def test_saved_scan_timeout_rejects_invalid_values(tmp_path, timeout):
    with pytest.raises(ValueError):
        validate_batch_scan(record(tmp_path, timeout), batch_id='a'*32, recursive=True)


@pytest.mark.parametrize('timeout', [0.5, 3600])
def test_saved_scan_valid_timeout(tmp_path, timeout):
    value = record(tmp_path, timeout)
    assert validate_batch_scan(value, batch_id='a'*32, recursive=True) == value


def test_saved_scan_root_surrogate_rejected(tmp_path):
    with pytest.raises(ValueError, match='scan root'):
        validate_batch_scan(record(tmp_path / 'bad\udcffroot', 1),
                            batch_id='a'*32, recursive=True)


def test_live_timeout_fails_before_filesystem(tmp_path):
    from carr_library.ingest.scan_pages import scan_page
    with pytest.raises(ValueError, match='budgets'):
        scan_page([tmp_path], timeout=10**1000)


def test_actual_nested_cursor_retry_no_duplicate_paths(tmp_path):
    from carr_library.ingest.scan_pages import scan_page
    root = tmp_path / 'library'
    sub = root / 'папка'
    sub.mkdir(parents=True)
    for i, p in enumerate((root/'a.txt', sub/'a.txt', sub/'b.txt', root/'я.txt')):
        p.write_text(f'Український матеріал {i}', encoding='utf-8')
    first = scan_page([root], file_budget=2)
    assert first.next_cursor is not None
    value = validate_cursor(first.next_cursor)
    assert len(value['stack']) == 2
    value['stack'][0]['after'] = 'a.txt'
    forged = urlsafe_b64encode(json.dumps(value).encode()).decode()
    with pytest.raises(ValueError, match='continuation'):
        scan_page([root], cursor=forged)
    with pytest.raises(InterruptedError):
        scan_page([root], cursor=first.next_cursor, cancelled=lambda: True)
    second = scan_page([root], cursor=first.next_cursor)
    assert second.complete
    assert [row['file'] for row in first.rows + second.rows] == [
        'a.txt', 'папка/a.txt', 'папка/b.txt', 'я.txt']


@pytest.mark.parametrize('method', ['continue_scan', 'run'])
def test_batch_guard_rejects_large_integer_before_storage(method):
    from carr_library.ingest.batches import ImportBatchStore
    with pytest.raises(ValueError, match='budget|options'):
        getattr(ImportBatchStore, method)(None, 'workspace', 'a'*32, timeout=10**1000)
