"""Saved scan pages must advance even if a cursor is serialized differently."""
from base64 import urlsafe_b64encode
import json

import pytest
from carr_library.ingest import scan_pages as sp


def _cursor(roots, root):
    return sp._encode(sp.selection_binding(roots, True), root, [])


def _saved(roots, input_cursor, next_cursor):
    parent = 'a' * 32
    batch_id = sp.successor_id(parent, input_cursor)
    value = dict(schema=sp.BATCH_SCAN_SCHEMA, roots=roots,
                 input_cursor=input_cursor, next_cursor=next_cursor, page=2,
                 previous_batch=parent, next_batch=None, resumable=True,
                 file_budget=4, entry_budget=4, timeout=30,
                 examined_files=1, scanned_entries=1, rejected_entries=0)
    return batch_id, value


@pytest.mark.parametrize('encoding', ['pretty', 'utf16', 'unsorted'])
def test_equivalent_cursor_does_not_count_as_progress(tmp_path, encoding):
    roots = [str(tmp_path / 'one'), str(tmp_path / 'two')]
    first = _cursor(roots, 0)
    state = sp.validate_cursor(first)
    if encoding == 'pretty':
        data = json.dumps(state, indent=2).encode('utf-8')
    elif encoding == 'utf16':
        data = json.dumps(state).encode('utf-16')
    else:
        data = json.dumps({key: state[key] for key in reversed(state)},
                          separators=(',', ':')).encode('utf-8')
    alias = urlsafe_b64encode(data).decode('ascii')
    assert alias != first
    # Alternate serialized identities must be refused before progress comparison.
    with pytest.raises(ValueError, match='Invalid import scan continuation'):
        sp.validate_cursor(alias)
    batch_id, value = _saved(roots, first, alias)
    with pytest.raises(ValueError, match='Invalid import scan continuation'):
        sp.validate_batch_scan(value, batch_id=batch_id, recursive=True)
    # The canonical identical position still reaches the monotonicity guard.
    batch_id, value = _saved(roots, first, first)
    with pytest.raises(ValueError, match='did not make forward progress'):
        sp.validate_batch_scan(value, batch_id=batch_id, recursive=True)


def test_saved_page_cannot_rewind_to_previous_root(tmp_path):
    roots = [str(tmp_path / 'one'), str(tmp_path / 'two')]
    batch_id, value = _saved(roots, _cursor(roots, 1), _cursor(roots, 0))
    with pytest.raises(ValueError, match='did not make forward progress'):
        sp.validate_batch_scan(value, batch_id=batch_id, recursive=True)


@pytest.mark.parametrize('finish', [False, True])
def test_saved_page_accepts_real_forward_root_or_completion(tmp_path, finish):
    roots = [str(tmp_path / 'one'), str(tmp_path / 'two')]
    batch_id, value = _saved(roots, _cursor(roots, 0), None if finish else _cursor(roots, 1))
    assert sp.validate_batch_scan(value, batch_id=batch_id, recursive=True) is value


def test_saved_page_accepts_real_forward_nested_position(tmp_path):
    root = tmp_path / 'джерела'
    root.mkdir()
    for i in range(5):
        (root / f'книга-{i}.txt').write_text(f'Оригінал {i}', encoding='utf-8')
    first = sp.scan_page([root], file_budget=1, entry_budget=1)
    second = sp.scan_page([root], cursor=first.next_cursor, file_budget=1, entry_budget=1)
    assert first.rows[0]['source'] != second.rows[0]['source']
    batch_id, value = _saved([str(root)], first.next_cursor, second.next_cursor)
    assert sp.validate_batch_scan(value, batch_id=batch_id, recursive=True) is value


def test_saved_page_cannot_rewind_within_directory(tmp_path):
    root = tmp_path / 'sources'
    root.mkdir()
    for i in range(4):
        (root / f'book-{i}.txt').write_text(f'Book {i}', encoding='utf-8')
    first = sp.scan_page([root], file_budget=1, entry_budget=1)
    second = sp.scan_page([root], cursor=first.next_cursor, file_budget=1, entry_budget=1)
    batch_id, value = _saved([str(root)], second.next_cursor, first.next_cursor)
    with pytest.raises(ValueError, match='did not make forward progress'):
        sp.validate_batch_scan(value, batch_id=batch_id, recursive=True)


def test_changed_identity_is_not_forward_progress(tmp_path):
    root = tmp_path / 'sources'
    root.mkdir()
    (root / 'one.txt').write_text('One', encoding='utf-8')
    first = sp.scan_page([root], file_budget=1, entry_budget=1)
    state = sp.validate_cursor(first.next_cursor)
    state['stack'][0]['identity'][0] += 1
    alias = sp._encode(state['binding'], state['root'], state['stack'])
    batch_id, value = _saved([str(root)], first.next_cursor, alias)
    with pytest.raises(ValueError, match='did not make forward progress'):
        sp.validate_batch_scan(value, batch_id=batch_id, recursive=True)


@pytest.mark.parametrize('budget', [1, 2, 3, 5, 11])
def test_real_nested_traversal_is_monotone(tmp_path, budget):
    roots = [tmp_path / 'a', tmp_path / 'b']
    files = set()
    for root in roots:
        for folder in ('', 'A', 'A/inner', 'A/empty', 'a', 'z'):
            parent = root / folder
            parent.mkdir(parents=True, exist_ok=True)
            if folder == 'A/empty':
                continue
            for i in range(3):
                path = parent / f'книга-{i}.txt'
                # Case-insensitive Windows may alias A and a; use final paths.
                path.write_text(str(path), encoding='utf-8')
                files.add(str(path.resolve()))
    files = {str(p) for root in roots for p in root.rglob('*.txt')}
    cursor = None
    seen = []
    for _ in range(200):
        page = sp.scan_page(roots, cursor=cursor, file_budget=budget, entry_budget=budget)
        seen.extend(row['source'] for row in page.rows if row['state'] == 'queued')
        if cursor is not None:
            batch_id, value = _saved([str(r) for r in roots], cursor, page.next_cursor)
            assert sp.validate_batch_scan(value, batch_id=batch_id, recursive=True) is value
        cursor = page.next_cursor
        if cursor is None:
            break
    assert cursor is None
    assert set(seen) == files
    assert len(seen) == len(files)
