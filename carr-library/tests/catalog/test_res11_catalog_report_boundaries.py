"""RES-11 catalog report boundary regressions; real SQLite, synthetic rows."""
from contextlib import closing
import sqlite3

import pytest

from carr_library.catalog.catalog_reports import _Budget, _STATES, _WHITESPACE


@pytest.mark.parametrize('timeout', [10**1000, -10**1000, float('nan'), float('inf'), True])
def test_invalid_timeout_is_domain_error(timeout):
    with pytest.raises(ValueError, match='report timeout'):
        _Budget(None, timeout)


class FalseyCancel:
    def __init__(self, error=None):
        self.calls = 0
        self.error = error

    def __bool__(self):
        return False

    def __call__(self):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return True


def test_falsey_callable_is_not_replaced():
    callback = FalseyCancel()
    with pytest.raises(TimeoutError, match='cancelled'):
        _Budget(callback, 10).check()
    assert callback.calls == 1


def test_falsey_callback_failure_is_preserved():
    error = RuntimeError('stop callback failed')
    callback = FalseyCancel(error)
    with pytest.raises(RuntimeError) as caught:
        _Budget(callback, 10).check()
    assert caught.value is error


@pytest.mark.parametrize('raw', ['\x00', '\x00текст', ' \t\x00text', '\u2003\x00Žan',
                                 'before\x00after', 'Україна', '', ' \t\n\u2003'])
def test_catalog_state_counts_nonblank_raw_without_nul_truncation(raw):
    # Exercise the actual production CTE, not a separately implemented query.
    # Minimal SQLite tables model its read contract, not the full storage schema.
    with closing(sqlite3.connect(':memory:')) as db:
        db.executescript('''
            CREATE TABLE catalog_edition(workspace,id,work,asset,language,edition,volume);
            CREATE TABLE catalog_work(workspace,id,title);
            CREATE TABLE catalog_asset(digest,mime,size);
            CREATE TABLE catalog_membership(workspace,edition,collection);
            CREATE TABLE catalog_collection(workspace,id,archived);
            CREATE TABLE catalog_author(workspace,work,name);
            CREATE TABLE active(workspace,edition,revision);
            CREATE TABLE revision(workspace,edition,id,asset);
            CREATE TABLE sealed(revision);
            CREATE TABLE page(id,revision,raw,verified,digest,physical);
            CREATE TABLE indexed(id,raw);
            CREATE TABLE source_page_review(workspace,edition,revision,physical,active,raw_sha256);
            CREATE TABLE source_metadata(workspace,edition,revision);
            INSERT INTO catalog_asset VALUES('a','text/plain',1);
            INSERT INTO catalog_work VALUES('w','work','Title'),('other','work','Private');
            INSERT INTO catalog_edition VALUES('w','e','work','a','uk',NULL,NULL),
                                              ('other','e','work','a','en',NULL,NULL);
            INSERT INTO active VALUES('w','e','r'),('other','e','private-r');
            INSERT INTO revision VALUES('w','e','r','a'),('other','e','private-r','a');
            INSERT INTO sealed VALUES('r'),('private-r');
            INSERT INTO page VALUES('private','private-r','secret',0,'p',1);
            INSERT INTO indexed VALUES('private','secret');
        ''')
        db.execute("INSERT INTO page VALUES('p','r',?,0,'d',1)", (raw,))
        db.execute("INSERT INTO indexed VALUES('p',?)", (raw,))
        rows = db.execute(_STATES + ' SELECT id,pages,text_pages,indexed_pages FROM states',
                          dict(workspace='w', collection=None, scope_limit=-1,
                               whitespace=_WHITESPACE)).fetchall()
        assert rows == [('e', 1, int(bool(raw.strip())), 1)]
        assert db.execute("SELECT raw FROM page WHERE id='p'").fetchone()[0] == raw
