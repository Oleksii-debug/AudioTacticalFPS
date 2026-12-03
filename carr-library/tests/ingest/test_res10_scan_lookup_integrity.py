"""A failed catalog lookup is not a rejected source or a saved scan page."""
from hashlib import sha256
from pathlib import Path
import sqlite3

import pytest
from carr_library.ingest import scan_pages as sp


@pytest.mark.parametrize('nested', [False, True])
@pytest.mark.parametrize('failure', ['invalid', 'value', 'os'])
def test_catalog_lookup_failure_aborts_page(tmp_path, nested, failure):
    root = tmp_path / 'джерела'
    root.mkdir()
    source = root / 'книга.txt'
    source.write_text('Українська діакритика ґ ї є', encoding='utf-8')
    def lookup(digest):
        if failure == 'invalid':
            return 1
        if failure == 'value':
            raise ValueError('private lookup details')
        raise OSError('private lookup details')
    with pytest.raises(ValueError, match='existing-asset lookup') as error:
        sp.scan_page([root if nested else source], existing_contains=lookup)
    assert 'private lookup details' not in str(error.value)
    page = sp.scan_page([root if nested else source], existing_contains=lambda _: False)
    assert [row['state'] for row in page.rows] == ['queued']


def test_lookup_cancel_propagates(tmp_path):
    source = tmp_path / 'source.txt'
    source.write_text('source', encoding='utf-8')
    def lookup(_):
        raise InterruptedError('cancelled')
    with pytest.raises(InterruptedError, match='cancelled'):
        sp.scan_page([source], existing_contains=lookup)


def test_invalid_source_still_rejected(tmp_path):
    source = tmp_path / 'invalid.txt'
    source.write_bytes(b'\x00')
    def lookup(_):
        pytest.fail('A rejected source must not reach the catalog')
    page = sp.scan_page([source], existing_contains=lookup)
    assert page.rejected_entries == 1
    assert page.rows[0]['state'] == 'rejected'


def test_rejected_entries_cannot_exceed_scanned_entries(tmp_path):
    value = dict(schema=sp.BATCH_SCAN_SCHEMA, roots=[str(tmp_path)],
                 input_cursor=None, next_cursor=None, page=1,
                 previous_batch=None, next_batch=None, resumable=True,
                 file_budget=4, entry_budget=4, timeout=30,
                 examined_files=0, scanned_entries=1, rejected_entries=2)
    with pytest.raises(ValueError, match='counters disagree'):
        sp.validate_batch_scan(value, batch_id='a' * 32, recursive=True)
    value['rejected_entries'] = 1
    assert sp.validate_batch_scan(value, batch_id='a' * 32, recursive=True) is value


def test_empty_scan_counters_are_valid(tmp_path):
    value = dict(schema=sp.BATCH_SCAN_SCHEMA, roots=[str(tmp_path)],
                 input_cursor=None, next_cursor=None, page=1,
                 previous_batch=None, next_batch=None, resumable=True,
                 file_budget=4, entry_budget=4, timeout=30,
                 examined_files=0, scanned_entries=0, rejected_entries=0)
    assert sp.validate_batch_scan(value, batch_id='a' * 32, recursive=True) is value


def test_real_scoped_lookup_retry_from_saved_cursor(tmp_path):
    root = tmp_path / 'корпус'
    root.mkdir()
    originals = {}
    for i in range(120):
        path = root / f'книга-{i:03}.txt'
        data = f'Оригінал {i}: ґ, ї, є, č'.encode()
        path.write_bytes(data)
        originals[str(path)] = sha256(data).hexdigest()
    with sqlite3.connect(tmp_path / 'lookup.sqlite') as db:
        db.execute('CREATE TABLE assets (workspace TEXT, digest TEXT, PRIMARY KEY(workspace,digest))')
        for workspace, start in [('A', 0), ('B', 60)]:
            db.executemany('INSERT INTO assets VALUES (?,?)', [(workspace, digest) for digest in list(originals.values())[start:start+30]])
        for workspace in ('A', 'B'):
            def lookup(digest):
                return db.execute('SELECT 1 FROM assets WHERE workspace=? AND digest=?', (workspace, digest)).fetchone() is not None
            first = sp.scan_page([root], file_budget=13, entry_budget=13, existing_contains=lookup)
            saved = first.next_cursor
            attempts = 0
            def interrupted(digest):
                nonlocal attempts
                attempts += 1
                if attempts == 5:
                    raise OSError('synthetic unavailable lookup')
                return lookup(digest)
            with pytest.raises(ValueError, match='existing-asset lookup'):
                sp.scan_page([root], cursor=saved, file_budget=13, entry_budget=13, existing_contains=interrupted)
            rows = list(first.rows)
            cursor = saved
            while cursor is not None:
                page = sp.scan_page([root], cursor=cursor, file_budget=13, entry_budget=13, existing_contains=lookup)
                rows.extend(page.rows)
                cursor = page.next_cursor
            assert len(rows) == len({row['source'] for row in rows}) == 120
            assert sum(row['state'] == 'duplicate' for row in rows) == 30
            assert sum(row['state'] == 'queued' for row in rows) == 90
            assert all(row['manifest']['sha256'] == originals[row['source']] for row in rows)
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    assert all(sha256(Path(path).read_bytes()).hexdigest() == digest for path, digest in originals.items())
