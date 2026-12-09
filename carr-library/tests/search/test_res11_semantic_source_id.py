"""Semantic active-snapshot identity admission on actual SQLite, no MiniLM."""
from contextlib import closing
from hashlib import sha256
import sqlite3

import pytest
from carr_library import semantic


def row(page=1, revision='rev', raw='railway archive', workspace='w', edition='e'):
    return (page, workspace, edition, revision, 'a'*64, page, page, None, 0,
            raw, sha256(raw.encode()).hexdigest())


def database(rows):
    db = sqlite3.connect(':memory:')
    db.execute('CREATE TABLE active_page(id,workspace,edition,revision,asset,ordinal,physical,printed,verified,raw,digest)')
    db.executemany('INSERT INTO active_page VALUES (?,?,?,?,?,?,?,?,?,?,?)', rows)
    return db


@pytest.fixture
def runtime(monkeypatch):
    calls = []
    ranker = object.__new__(semantic.OfflineSemanticRanker)
    ranker.tokenizer = object()
    def windows(workspace, passages, query, **kwargs):
        calls.append(('semantic', len(passages)))
        return []
    def lexical(*args, **kwargs):
        calls.append(('lexical',))
        return []
    monkeypatch.setattr(semantic, 'search_windowed', windows)
    monkeypatch.setattr(semantic, 'search_active', lexical)
    return ranker, calls


def run(runtime, rows, workspace='w', allowed=None):
    if allowed is None:
        allowed = {'e':'work'}
    with closing(database(rows)) as db:
        return semantic.search_snapshot(db, workspace, allowed, 'railway', runtime[0])


@pytest.mark.parametrize('revision', [None, 0, b'rev', '', ' ', '\t\n', 'bad\0id', 'r'*257])
@pytest.mark.parametrize('raw', ['', 'railway archive'])
def test_invalid_revision_rejected_before_window_or_fallback(runtime, revision, raw):
    with pytest.raises(ValueError, match='Invalid active semantic source identity'):
        run(runtime, [row(revision=revision, raw=raw)])
    assert runtime[1] == []


@pytest.mark.parametrize('identity', ['', ' ', '\t\n', 'bad\0id', '\ud800', 'x'*257, None, 7])
@pytest.mark.parametrize('field', ['workspace', 'edition', 'work'])
def test_invalid_scope_rejected_before_source_query(runtime, identity, field):
    workspace = identity if field == 'workspace' else 'w'
    allowed = {identity:'work'} if field == 'edition' else {'e':identity} if field == 'work' else {'e':'work'}
    with closing(database([row()])) as db:
        statements = []
        db.set_trace_callback(statements.append)
        with pytest.raises(ValueError, match='authorized snapshot'):
            semantic.search_snapshot(db, workspace, allowed, 'railway', runtime[0])
        assert not any('FROM active_page' in s for s in statements)
    assert runtime[1] == []


@pytest.mark.parametrize('revision', ['r'*256, 'ревізія', 'vydanie-číslo'])
def test_valid_unicode_and_boundary_identity(runtime, revision):
    assert run(runtime, [row(revision=revision)]) == []
    assert runtime[1] == [('semantic', 1)]


def test_late_blank_invalid_revision_blocks_fallback(runtime):
    rows = [row(i) for i in range(1,502)] + [row(502, revision=' ', raw='')]
    with pytest.raises(ValueError, match='Invalid active semantic source identity'):
        run(runtime, rows)
    assert runtime[1] == []
