"""Real large-directory continuation without growing an all-files manifest."""
from base64 import b64decode, b64encode, urlsafe_b64encode
from hashlib import sha256
import json
import os
from pathlib import Path

import pytest

from carr_library.ingest.batch_scan import scan_paths_page
from carr_library.ingest import batch_scan
from carr_library.ingest.scan_pages import (
    BATCH_SCAN_SCHEMA, _canonical, _encode, scan_page, selection_binding,
    successor_id, validate_batch_scan, validate_cursor,
)


def write(path, text='Original source.'):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')
    return path


def all_pages(paths, **options):
    rows, pages, cursor = [], [], None
    for _ in range(10000):
        page = scan_paths_page(paths, cursor=cursor, **options)
        pages.append(page)
        rows.extend(page.rows)
        cursor = page.next_cursor
        if cursor is None:
            return rows, pages
    raise AssertionError('Scan continuation did not progress.')


def test_actual_5003_files_all_reachable_beyond_old_global_limit(tmp_path):
    root = tmp_path / 'selected'
    root.mkdir()
    for number in range(5003):
        write(root / f'{number:06d}.txt', f'Unique original {number}.')
    # Explicit measured-capacity allowance; the production deadline is unchanged.
    rows, pages = all_pages([root], timeout=300)
    assert len(rows) == 5003
    assert [row['file'] for row in rows] == [f'{i:06d}.txt' for i in range(5003)]
    assert len({row['source'] for row in rows}) == 5003
    assert all(row['state'] == 'queued' for row in rows)
    assert all(page.examined_files <= 5000 and page.scanned_entries <= 20000 for page in pages)
    assert pages[0].next_cursor and pages[-1].complete
    assert (root / '000000.txt').read_text() == 'Unique original 0.'
    assert (root / '005002.txt').read_text() == 'Unique original 5002.'


def test_actual_directory_larger_than_twenty_thousand_entries_is_not_dropped(tmp_path):
    root = tmp_path / 'large'
    root.mkdir()
    for number in range(20001):
        (root / f'{number:06d}.unsupported').touch()
    write(root / 'zz-last.txt', 'Last source remains reachable.')
    rows, pages = all_pages([root])
    assert any(row['file'] == 'zz-last.txt' and row['state'] == 'queued' for row in rows)
    assert sum(page.rejected_entries for page in pages) == 20001
    assert sum(page.examined_files for page in pages) == 1
    assert len(pages) >= 2
    assert all(len(page.rows) <= 102 for page in pages)


def test_nested_and_overlapping_explicit_roots_are_not_repeated(tmp_path):
    root = tmp_path / 'selected'
    for relative in ('a.txt', 'b/a.txt', 'b/c/a.txt', 'd/a.txt'):
        write(root / relative, relative)
    selected = [root, root / 'b', root / 'b/c/a.txt']
    rows, pages = all_pages(selected, file_budget=1, entry_budget=3)
    assert {Path(row['source']).relative_to(root).as_posix() for row in rows} == {
        'a.txt', 'b/a.txt', 'b/c/a.txt', 'd/a.txt'}
    assert len(rows) == len({row['source'] for row in rows}) == 4
    assert all(page.examined_files <= 1 and page.scanned_entries <= 3 for page in pages)


def test_no_recursive_scan_reports_subfolder_without_opening_it(tmp_path):
    root = tmp_path / 'selected'
    write(root / 'a.txt')
    write(root / 'nested/b.txt')
    rows, _ = all_pages([root], recursive=False, entry_budget=1)
    assert [row['file'] for row in rows] == ['a.txt', 'nested']
    assert rows[1]['state'] == 'rejected' and 'recursive' in rows[1]['message']


def test_replaced_directory_refuses_old_position_without_opening_new_files(tmp_path, monkeypatch):
    root = tmp_path / 'selected'
    write(root / 'a.txt', 'One')
    write(root / 'b.txt', 'Two')
    first = scan_paths_page([root], file_budget=1)
    root.rename(tmp_path / 'old')
    write(root / 'a.txt', 'Different one')
    write(root / 'b.txt', 'Different two')
    monkeypatch.setattr(batch_scan, 'planned_snapshot',
                        lambda path: pytest.fail('Replacement root must not be opened.'))
    with pytest.raises(ValueError, match='folder changed'):
        scan_paths_page([root], file_budget=1, cursor=first.next_cursor)


def test_cancelled_page_does_not_consume_saved_continuation(tmp_path, monkeypatch):
    root = tmp_path / 'selected'
    for name in ('a', 'b', 'c'):
        write(root / (name + '.txt'), name)
    first = scan_paths_page([root], file_budget=1)
    original = batch_scan.planned_snapshot
    stopped = False
    def stop_after_read(path):
        nonlocal stopped
        value = original(path)
        stopped = True
        return value
    with monkeypatch.context() as patch:
        patch.setattr(batch_scan, 'planned_snapshot', stop_after_read)
        with pytest.raises(InterruptedError, match='previous saved page'):
            scan_paths_page([root], cursor=first.next_cursor, cancelled=lambda: stopped)
    resumed = scan_paths_page([root], cursor=first.next_cursor)
    assert [row['file'] for row in resumed.rows] == ['b.txt', 'c.txt']


def test_hardlinks_and_reparse_policy_still_fail_closed(tmp_path):
    root = tmp_path / 'selected'
    a = write(root / 'a.txt')
    os.link(a, root / 'b.txt')
    rows, _ = all_pages([root], file_budget=1)
    assert len(rows) == 2 and all(row['state'] == 'rejected' for row in rows)
    assert a.read_text() == 'Original source.'


def test_duplicate_scope_uses_caller_lookup_and_page_local_bytes(tmp_path):
    root = tmp_path / 'selected'
    a = write(root / 'a.txt', 'Existing source')
    write(root / 'b.txt', 'New source')
    write(root / 'c.txt', 'New source')
    from hashlib import sha256
    known = sha256(a.read_bytes()).hexdigest()
    rows, _ = all_pages([root], existing_contains=lambda digest: digest == known)
    assert [row['state'] for row in rows] == ['duplicate', 'queued', 'duplicate']
    assert rows[0]['duplicate_of'] == 'existing:' + known
    assert rows[2]['duplicate_of'] == str(root / 'b.txt')


def test_cursor_pure_validation_never_reads_archived_paths(tmp_path, monkeypatch):
    root = tmp_path / 'selected'
    write(root / 'a.txt', 'One')
    write(root / 'b.txt', 'Two')
    first = scan_paths_page([root], file_budget=1)
    monkeypatch.setattr(Path, 'lstat', lambda *a, **k: pytest.fail('Pure cursor validation touched filesystem.'))
    row = validate_cursor(first.next_cursor, root_count=1)
    assert row['stack'][0]['after'] == 'a.txt'
    row['stack'][0]['relative'] = '../outside'
    forged = urlsafe_b64encode(_canonical(row)).decode('ascii')
    with pytest.raises(ValueError, match='continuation'):
        validate_cursor(forged, root_count=1)


def test_rejected_basename_remains_an_inert_cursor_position(tmp_path):
    root = tmp_path / 'selected'
    write(root / 'a.txt', 'One')
    write(root / 'b.txt', 'Two')
    first = scan_paths_page([root], file_budget=1)
    value = validate_cursor(first.next_cursor)
    # A marker from a rejected POSIX filename is never a path component. The
    # same metadata-only rule is portable on Windows without creating an
    # illegal local filename there.
    value['stack'][0]['after'] = 'a:rejected\\name\n.txt'
    cursor = urlsafe_b64encode(_canonical(value)).decode('ascii')
    resumed = scan_paths_page([root], cursor=cursor)
    assert [row['file'] for row in resumed.rows] == ['b.txt']


def test_continuation_requires_same_explicit_roots_and_recursion(tmp_path):
    root = tmp_path / 'selected'
    write(root / 'a.txt', 'One')
    write(root / 'b.txt', 'Two')
    first = scan_paths_page([root], file_budget=1)
    with pytest.raises(ValueError, match='source selection'):
        scan_paths_page([root], cursor=first.next_cursor, recursive=False)
    with pytest.raises(ValueError, match='source selection'):
        scan_paths_page([tmp_path / 'other'], cursor=first.next_cursor)


@pytest.mark.parametrize('options', [
    {'file_budget': 5001}, {'entry_budget': 20001}, {'file_budget': True},
    {'entry_budget': 0}, {'timeout': float('inf')}, {'cancelled': None},
], ids=['file-bound', 'entry-bound', 'boolean-bound', 'zero-bound', 'infinite-time', 'callback'])
def test_page_guards_remain_explicit_and_before_file_reads(tmp_path, options):
    with pytest.raises(ValueError):
        scan_paths_page([tmp_path], **options)


def test_expired_page_after_real_snapshot_keeps_exact_continuation_retryable(tmp_path, monkeypatch):
    from carr_library.ingest import scan_pages
    root = tmp_path / 'selected'
    for name in ('a', 'b', 'c'):
        write(root / (name + '.txt'), name)
    first = scan_paths_page([root], file_budget=1)
    saved = first.next_cursor
    read = batch_scan.planned_snapshot
    clock, observed = [0.0], []
    def delayed(path):
        value = read(path)
        observed.append(Path(path).name)
        clock[0] = 2.0
        return value
    with monkeypatch.context() as patch:
        patch.setattr(scan_pages, 'monotonic', lambda: clock[0])
        patch.setattr(batch_scan, 'planned_snapshot', delayed)
        with pytest.raises(TimeoutError, match='unchanged continuation'):
            scan_paths_page([root], cursor=saved, timeout=1)
    assert observed == ['b.txt'] and first.next_cursor == saved
    retry = scan_paths_page([root], cursor=saved)
    assert [row['file'] for row in retry.rows] == ['b.txt', 'c.txt']
    assert retry.complete


def test_rejected_entries_do_not_force_quadratic_directory_refills(tmp_path, monkeypatch):
    from carr_library.ingest import scan_pages
    root = tmp_path / 'mixed'
    root.mkdir()
    for number in range(2048):
        (root / f'{number:06d}.unsupported').touch()
    good = [write(root / f'zz-{i:03d}-книга-Žilina.txt', f'Оригінал {i}') for i in range(3)]
    before = [p.read_bytes() for p in good]
    observed = []
    original = scan_pages._names

    def counted(path, after, maximum, expected, check):
        observed.append(maximum)
        return original(path, after, maximum, expected, check)

    monkeypatch.setattr(scan_pages, '_names', counted)
    first = scan_paths_page([root], file_budget=1, entry_budget=3000, timeout=300)
    assert first.examined_files == 1 and first.rejected_entries == 2048
    assert first.scanned_entries == 2049 and first.next_cursor
    assert observed[0] == 1
    assert len(observed) <= 16
    assert max(observed) <= 3000
    rows = [r for r in first.rows if r['state'] == 'queued']
    cursor = first.next_cursor
    for _ in range(5):
        if cursor is None:
            break
        page = scan_paths_page([root], cursor=cursor, file_budget=1, entry_budget=3000)
        rows.extend(r for r in page.rows if r['state'] == 'queued')
        assert page.rejected_entries == 0
        cursor = page.next_cursor
    assert cursor is None
    assert [r['source'] for r in rows] == [str(p) for p in good]
    from hashlib import sha256
    assert [r['manifest']['sha256'] for r in rows] == [sha256(raw).hexdigest() for raw in before]
    assert [p.read_bytes() for p in good] == before


def test_supported_only_page_keeps_first_lexical_window_small(tmp_path, monkeypatch):
    from carr_library.ingest import scan_pages
    root = tmp_path / 'selected'
    for i in range(20):
        write(root / f'{i:03d}.txt', str(i))
    calls = []
    original = scan_pages._names

    def counted(path, after, maximum, expected, check):
        calls.append(maximum)
        return original(path, after, maximum, expected, check)

    monkeypatch.setattr(scan_pages, '_names', counted)
    first = scan_paths_page([root], file_budget=1, entry_budget=100)
    assert calls == [1]
    assert first.examined_files == first.scanned_entries == 1


def test_adaptive_window_keeps_entry_budget_and_retry_cursor(tmp_path, monkeypatch):
    from carr_library.ingest import scan_pages
    root = tmp_path / 'bounded'
    root.mkdir()
    for i in range(12):
        (root / f'{i:03d}.unsupported').touch()
    first_source = write(root / 'zz-1.txt', 'One')
    second_source = write(root / 'zz-2.txt', 'Two')
    calls = []
    original = scan_pages._names

    def counted(path, after, maximum, expected, check):
        calls.append(maximum)
        return original(path, after, maximum, expected, check)

    monkeypatch.setattr(scan_pages, '_names', counted)
    first = scan_paths_page([root], file_budget=1, entry_budget=7)
    assert first.scanned_entries == first.rejected_entries == 7
    assert first.examined_files == 0 and first.next_cursor
    assert calls == [1, 2, 4]
    saved = first.next_cursor
    with pytest.raises(InterruptedError, match='previous saved page'):
        scan_paths_page([root], cursor=saved, file_budget=1, entry_budget=7,
                        cancelled=lambda: True)
    second = scan_paths_page([root], cursor=saved, file_budget=1, entry_budget=7)
    assert second.rejected_entries == 5 and second.examined_files == 1
    assert [r['source'] for r in second.rows if r['state'] == 'queued'] == [str(first_source)]
    third = scan_paths_page([root], cursor=second.next_cursor, file_budget=1, entry_budget=7)
    assert [r['source'] for r in third.rows if r['state'] == 'queued'] == [str(second_source)]


def test_adaptive_window_resets_on_descent(tmp_path, monkeypatch):
    from carr_library.ingest import scan_pages
    root = tmp_path / 'nested'
    root.mkdir()
    for i in range(5):
        (root / f'{i:03d}.unsupported').touch()
    child = root / 'папка'
    source = write(child / 'a.txt', 'One')
    write(child / 'b.txt', 'Two')
    calls = []
    original = scan_pages._names

    def counted(path, after, maximum, expected, check):
        calls.append((path, maximum))
        return original(path, after, maximum, expected, check)

    monkeypatch.setattr(scan_pages, '_names', counted)
    page = scan_paths_page([root], file_budget=1, entry_budget=100)
    assert any(path == root and maximum > 1 for path, maximum in calls)
    assert [maximum for path, maximum in calls if path == child] == [1]
    assert [r['source'] for r in page.rows if r['state'] == 'queued'] == [str(source)]


def state(after='Ґрунт.txt'):
    binding = sha256(b'synthetic selection').hexdigest()
    stack = [dict(relative='', after=after, identity=[1, 2, 3, 4, 5, 6, 7])]
    value = _encode(binding, 0, stack)
    return value, json.loads(b64decode(value, altchars=b'-_'))


def encoded(raw):
    return urlsafe_b64encode(raw).decode('ascii')


def json_aliases(row):
    canonical = _canonical(row)
    return (
        encoded(b' ' + canonical),
        encoded(json.dumps(row, ensure_ascii=False, indent=2).encode('utf-8')),
        encoded(json.dumps(dict(reversed(list(row.items()))),
                           ensure_ascii=False, separators=(',', ':')).encode('utf-8')),
        encoded(json.dumps(row, ensure_ascii=True, sort_keys=True,
                           separators=(',', ':')).encode('utf-8')),
        encoded(canonical.decode('utf-8').encode('utf-16')),
        encoded(b'\xef\xbb\xbf' + canonical),
    )


@pytest.mark.parametrize('index', range(6))
def test_json_alias_cannot_mint_another_successor(index):
    value, row = state()
    alias = json_aliases(row)[index]
    assert alias != value
    assert json.loads(b64decode(alias, altchars=b'-_')) == row
    assert validate_cursor(value) == row
    assert len(successor_id('a' * 32, value)) == 32
    with pytest.raises(ValueError, match='Invalid import scan continuation'):
        validate_cursor(alias)
    with pytest.raises(ValueError, match='Invalid import scan continuation'):
        successor_id('a' * 32, alias)


def test_standard_base64_alphabet_cannot_alias_urlsafe_cursor():
    # One alignment of the three-byte UTF-8 character produces a '+' sextet.
    for prefix in ('', 'a', 'aa'):
        value, row = state(prefix + '\u083e.txt')
        alternate = b64encode(_canonical(row)).decode('ascii')
        if alternate != value:
            break
    else:
        pytest.fail('Fixture did not exercise alternate base64 alphabet.')
    assert b64decode(alternate, altchars=b'-_') == _canonical(row)
    assert validate_cursor(value) == row
    with pytest.raises(ValueError, match='Invalid import scan continuation'):
        successor_id('b' * 32, alternate)


def test_nonzero_base64_padding_bits_cannot_alias_cursor():
    alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_'
    for prefix in ('', 'a', 'aa'):
        value, row = state(prefix + 'Ґрунт.txt')
        if value.endswith('='):
            break
    else:
        pytest.fail('Fixture did not produce base64 padding.')
    position = len(value.rstrip('=')) - 1
    digit = alphabet.index(value[position])
    assert digit % 4 == 0
    alias = value[:position] + alphabet[digit + 1] + value[position + 1:]
    assert alias != value
    assert b64decode(alias, altchars=b'-_', validate=True) == _canonical(row)
    assert validate_cursor(value) == row
    with pytest.raises(ValueError, match='Invalid import scan continuation'):
        successor_id('c' * 32, alias)


def test_real_unicode_scan_rejects_alias_before_opening_next_source(tmp_path, monkeypatch):
    root = tmp_path / 'Бібліотека'
    root.mkdir()
    for name in ('Ґрунт.txt', 'Їжак.txt', 'Єдність.txt'):
        (root / name).write_text(name, encoding='utf-8')
    page = scan_page([root], file_budget=1)
    assert page.next_cursor is not None
    original = validate_cursor(page.next_cursor)
    alias = encoded(b' ' + _canonical(original))
    with monkeypatch.context() as patch:
        patch.setattr(batch_scan, 'planned_snapshot',
                      lambda *args: pytest.fail('Aliased cursor opened another source.'))
        with pytest.raises(ValueError, match='Invalid import scan continuation'):
            scan_page([root], cursor=alias, file_budget=1)
    rows = list(page.rows)
    for _ in range(4):
        if page.next_cursor is None:
            break
        page = scan_page([root], cursor=page.next_cursor, file_budget=1)
        rows.extend(page.rows)
        assert len(rows) <= 3
    assert page.complete
    assert sorted(row['file'] for row in rows) == sorted(p.name for p in root.iterdir())
    assert len({row['manifest']['sha256'] for row in rows}) == 3


@pytest.mark.parametrize('which', ['input_cursor', 'next_cursor'])
def test_saved_scan_metadata_cannot_authorize_alias(tmp_path, which):
    roots = [str(tmp_path)]
    binding = selection_binding(roots, True)
    stack = [dict(relative='', after='Ґрунт.txt', identity=[1, 2, 3, 4, 5, 6, 7])]
    cursor = _encode(binding, 0, stack)
    previous = 'd' * 32
    first = dict(schema=BATCH_SCAN_SCHEMA, roots=roots,
                 input_cursor=None, next_cursor=cursor, page=1,
                 previous_batch=None, next_batch=None, resumable=True,
                 file_budget=1, entry_budget=1, timeout=30,
                 examined_files=1, scanned_entries=1, rejected_entries=0)
    if which == 'input_cursor':
        first.update(input_cursor=cursor, next_cursor=None,
                     previous_batch=previous, page=2)
        identity = successor_id(previous, cursor)
    else:
        identity = previous
    assert validate_batch_scan(first, batch_id=identity, recursive=True) is first
    alias = encoded(b' ' + _canonical(validate_cursor(cursor)))
    first[which] = alias
    if which == 'input_cursor':
        # Reproduce the old raw-spelling identity calculation so this test
        # cannot pass merely because the supplied batch ID differs.
        identity = sha256(_canonical(
            ['carr-import-scan-successor/1', previous, alias])).hexdigest()[:32]
    with pytest.raises(ValueError, match='Invalid import scan continuation'):
        validate_batch_scan(first, batch_id=identity, recursive=True)
