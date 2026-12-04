"""Active-source adapter must defer nonempty digest work to canonical admission."""
from hashlib import sha256
import sqlite3

import pytest
from carr_library.search import thematic as t


@pytest.fixture
def source():
    db = sqlite3.connect(':memory:')
    db.execute('''CREATE TABLE active_page(id, workspace, edition, revision,
        asset, ordinal, physical, printed, verified, raw, digest)''')
    try:
        yield db
    finally:
        db.close()


def add(db, *, page_id=1, edition='e', ordinal=1, physical=1, printed=None,
        verified=0, raw='Railway — Київ. Cafe\u0301.', digest=None):
    db.execute('INSERT INTO active_page VALUES (?,?,?,?,?,?,?,?,?,?,?)',
               (page_id, 'w', edition, 'r', 'a'*64, ordinal, physical,
                printed, verified, raw,
                sha256(raw.encode()).hexdigest() if digest is None else digest))


def run(db, **kwargs):
    return t.search_active(db, 'w', {'e': 'work', 'f': 'other'}, 'railway', **kwargs)


def observe_hash(monkeypatch, *, on_hash=lambda: None):
    calls = []

    def hashing(data):
        calls.append(data)
        on_hash()
        return sha256(data)

    monkeypatch.setattr(t, 'sha256', hashing)
    return calls


@pytest.mark.parametrize('bad', ['ordinal', 'duplicate', 'digest', 'label', 'nul', 'budget'])
def test_late_structural_failure_before_nonempty_hash(source, monkeypatch, bad):
    add(source, raw='Railway')
    args = dict(page_id=2, ordinal=2, raw='Railway')
    if bad == 'ordinal':
        # Sort by edition first to ensure this invalid ordinal is a late row.
        args.update(edition='f', ordinal=0)
    elif bad == 'duplicate':
        args.update(page_id=1)
    elif bad == 'digest':
        args.update(digest='not a sha256')
    elif bad == 'label':
        args.update(printed='\u2800', verified=1)
    elif bad == 'nul':
        args.update(raw='Rail\x00way')
    elif bad == 'budget':
        monkeypatch.setattr(t, '_MAX_SCOPE_CHARS', 10)
    add(source, **args)
    calls = observe_hash(monkeypatch)
    with pytest.raises(ValueError):
        run(source)
    assert calls == []
    assert source.in_transaction


def test_hash_each_nonempty_page_once_and_preserve_sources(source, monkeypatch):
    a = 'Railway — Київ. Cafe\u0301.'
    b = 'Railway — Žilina.'
    add(source, raw=a, physical=7, printed='iv', verified=1)
    add(source, page_id=2, edition='f', ordinal=2, physical=None, raw=b)
    add(source, page_id=3, edition='f', ordinal=3, raw='')
    original = source.execute('SELECT * FROM active_page ORDER BY id').fetchall()
    calls = observe_hash(monkeypatch)
    hits = {hit['page_id']: hit for hit in run(source)}
    assert calls == [a.encode(), b.encode()]
    assert hits[1]['raw_quote'] == a and hits[2]['raw_quote'] == b
    assert hits[1]['printed_label'] == 'iv' and hits[1]['printed_label_verified']
    assert hits[2]['locator_kind'] == 'logical_segment' and hits[2]['segment_index'] == 2
    for hit in hits.values():
        assert hit['raw_text_sha256'] == sha256(hit['raw_quote'].encode()).hexdigest()
    assert source.execute('SELECT * FROM active_page ORDER BY id').fetchall() == original
    assert source.in_transaction


@pytest.mark.parametrize('corrupt', [False, True])
def test_stop_during_source_hash_precedes_digest_failure(source, monkeypatch, corrupt):
    add(source, digest='0'*64 if corrupt else None)
    stopped = False

    def stop():
        nonlocal stopped
        stopped = True

    calls = observe_hash(monkeypatch, on_hash=stop)
    with pytest.raises(TimeoutError):
        run(source, cancelled=lambda: stopped)
    assert len(calls) == 1
    assert source.in_transaction


def test_corrupt_empty_source_rejected_without_nonempty_hash(source, monkeypatch):
    add(source)
    add(source, page_id=2, ordinal=2, raw='', digest='0'*64)
    calls = observe_hash(monkeypatch)
    with pytest.raises(ValueError):
        run(source)
    assert calls == []


def test_valid_empty_only_source_has_no_hits(source, monkeypatch):
    add(source, raw='')
    calls = observe_hash(monkeypatch)
    assert run(source) == []
    assert calls == []


def test_valid_shape_wrong_digest_fails_even_for_nonmatching_page(source, monkeypatch):
    add(source, raw='Orchard.', digest='0'*64)
    calls = observe_hash(monkeypatch)
    with pytest.raises(ValueError):
        run(source)
    assert calls == [b'Orchard.']
    assert source.in_transaction
    source.execute('UPDATE active_page SET digest=?', (sha256(b'Orchard.').hexdigest(),))
    assert run(source) == []
