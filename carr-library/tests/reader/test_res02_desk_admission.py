"""Component regressions against real SQLite; catalog/attestor are explicit doubles."""
from contextlib import contextmanager
from hashlib import sha256
import sqlite3
from types import SimpleNamespace

import pytest

from carr_library.citations.anchors import Identity, Metadata
from carr_library.ingest import source_profiles
from carr_library.reader import reading_desk as module


class Budget:
    def __init__(self):
        self.cancelled = False

    def check(self):
        if self.cancelled:
            raise TimeoutError('cancelled')

    def stopped(self):
        return self.cancelled


class Cursor:
    def __init__(self, owner, cursor, statement):
        self.owner, self.cursor, self.statement = owner, cursor, statement

    def fetchone(self):
        return self.cursor.fetchone()

    def fetchall(self):
        if 'ORDER BY ordinal LIMIT' in self.statement:
            self.owner.bulk_inventory = True
        return self.cursor.fetchall()

    def __iter__(self):
        return iter(self.cursor)


class Library:
    def __init__(self, db):
        self.db = db
        self.budget = Budget()
        self.queries = []
        self.retained = 0
        self.attested = 0
        self.loader_calls = 0
        self.bulk_inventory = False
        self.cancel_at = None

    def execute(self, statement, params):
        self.queries.append(statement)
        cursor = self.db.execute(statement, params)
        if self.cancel_at and self.cancel_at in statement:
            self.budget.cancelled = True
        return Cursor(self, cursor, statement)

    @contextmanager
    def _search_read(self, *args):
        self.budget.check()
        yield self, self.budget

    def _retained_source(self, *args, **kwargs):
        self.retained += 1
        return None, 'text/plain', None

    def _loaders(self, *args, **kwargs):
        self.loader_calls += 1
        if self.cancel_at == 'loaders':
            self.budget.cancelled = True
        return None, None, self.attest

    def attest(self, *args):
        self.attested += 1
        return True


@pytest.fixture
def context(monkeypatch):
    db = sqlite3.connect(':memory:')
    db.row_factory = sqlite3.Row
    db.executescript('CREATE TABLE revision(id,config); '
                     'CREATE TABLE page(revision,ordinal,physical,printed,verified,digest,raw);')
    db.execute('INSERT INTO revision VALUES (?,?)', ('r', '{}'))
    raw = 'За́мок, New York 42.\r\nҐанок 😀.'
    h = sha256(raw.encode()).hexdigest()
    db.executemany('INSERT INTO page VALUES (?,?,?,?,?,?,?)',
                   [('r', 1, None, None, 0, h, raw),
                    ('r', 2, None, None, 0, sha256(b'').hexdigest(), '')])
    lib = Library(db)
    identity = Identity('w', 'e', 'a' * 64, 'r')
    monkeypatch.setattr(module.ReadingDesk, '_header',
                        lambda self, db: (identity, Metadata('Автор', 'Книга')))
    parsed = []
    def parse(value):
        parsed.append(value)
        return None
    monkeypatch.setattr(source_profiles, 'profile_from_config', parse)
    try:
        yield SimpleNamespace(db=db, lib=lib, parsed=parsed, raw=raw, hash=h,
                              open=lambda: module.ReadingDesk(lib, 'w', 'e'))
    finally:
        db.close()


@pytest.mark.parametrize('bad', ['x\0y', '\ud800'])
@pytest.mark.parametrize('field', ['workspace', 'edition', 'topic', 'revision'])
def test_invalid_identity_is_rejected_before_io(context, field, bad):
    args = dict(workspace='w', edition='e', topic=None, revision=None)
    args[field] = bad
    with pytest.raises(ValueError, match='Invalid'):
        module.ReadingDesk(context.lib, **args)
    assert context.lib.queries == [] and context.lib.retained == 0


@pytest.mark.parametrize('value', [b'{}', '{}\0', 'я' * (2 * 1024 * 1024 + 1), None],
                         ids=['blob', 'nul', 'oversized-utf8', 'null'])
def test_invalid_config_never_reaches_parser(context, value):
    context.db.execute('UPDATE revision SET config=?', (value,))
    with pytest.raises(ValueError, match='configuration'):
        context.open()
    assert context.parsed == [] and context.lib.retained == 0


def test_missing_config_cannot_fallback_to_ordinary_profile(context):
    context.db.execute('DELETE FROM revision')
    with pytest.raises(ValueError, match='configuration'):
        context.open()
    assert context.parsed == [] and context.lib.retained == 0


def test_config_cancellation_precedes_parsing(context):
    context.lib.cancel_at = 'FROM revision WHERE id='
    with pytest.raises(TimeoutError):
        context.open()
    assert context.parsed == [] and context.lib.retained == 0


def test_inventory_streams_rows_instead_of_fetchall(context):
    desk = context.open()
    assert len(desk.pages) == 2
    assert not context.lib.bulk_inventory


@pytest.mark.parametrize('value', [b'a' * 64, 'a' * 65, 'я' * 64, 'a' * 1000000],
                         ids=['bytes', 'overlong-ascii', 'non-ascii', 'oversized-ascii'])
def test_invalid_digest_is_not_transferred_to_python(context, value):
    seen = []
    def capture(cursor, row):
        names = [col[0] for col in cursor.description]
        if 'digest' in names:
            seen.append(row[names.index('digest')])
        return sqlite3.Row(cursor, row)
    context.db.row_factory = capture
    context.db.execute('UPDATE page SET digest=? WHERE ordinal=1', (value,))
    with pytest.raises(ValueError, match='digest'):
        context.open()
    assert seen == [None] and context.lib.retained == 0


def test_cancelled_page_metadata_does_not_read_raw(context):
    desk = context.open()
    context.lib.cancel_at = 'length(raw) AS size'
    with pytest.raises(TimeoutError):
        desk.page(1)
    assert not any(q.startswith('SELECT raw FROM page') for q in context.lib.queries)
    assert context.lib.attested == 0


def test_cancelled_loader_does_not_call_attestor(context):
    desk = context.open()
    context.lib.cancel_at = 'loaders'
    with pytest.raises(TimeoutError):
        desk.page(1)
    assert context.lib.loader_calls == 1 and context.lib.attested == 0


def test_exact_unicode_empty_segment_and_saved_location(context):
    desk = context.open()
    page = desk.page(1)
    assert page.raw_text == context.raw and page.location.text_sha256 == context.hash
    assert desk.validate(page.location) == page
    assert desk.page(2).raw_text == ''
    assert page.verified is True and 'Segment 1' in page.description
    assert context.parsed == ['{}']


def test_empty_and_over_budget_inventory_still_rejected(context, monkeypatch):
    monkeypatch.setattr(module, 'MAX_PAGES', 1)
    with pytest.raises(ValueError, match='page limit'):
        context.open()
    context.db.execute('DELETE FROM page')
    with pytest.raises(ValueError, match='page limit'):
        context.open()
