"""Synthetic SQLite and Unicode regression cases for catalog report admission."""
from contextlib import closing
import sqlite3

import pytest

from carr_library.catalog import insights


@pytest.fixture
def db():
    with closing(sqlite3.connect(':memory:')) as connection:
        connection.execute('''CREATE TABLE research_topic(
            workspace TEXT, id TEXT, parent TEXT, name TEXT, archived INTEGER,
            PRIMARY KEY(workspace,id))''')
        yield connection


def insert(db, *rows):
    db.executemany('INSERT INTO research_topic VALUES(?,?,?,?,?)', rows)


def forbidden_rows(*args):
    pytest.fail('Raw topic records were requested before SQL admission')


def test_topic_byte_budget_before_transfer(db, monkeypatch):
    insert(db, ('a', 'root', None, 'ї' * 100_000, 0))
    monkeypatch.setattr(insights, 'MAX_METADATA_BYTES', 150_000)
    monkeypatch.setattr(insights, '_rows', forbidden_rows)
    with pytest.raises(ValueError, match='metadata exceeds'):
        insights._topics(db, 'a', lambda: None, insights._TextBudget())


def test_topic_budget_accounts_for_previous_metadata(db, monkeypatch):
    insert(db, ('a', 'root', None, 'ї' * 20, 0))
    monkeypatch.setattr(insights, 'MAX_METADATA_BYTES', 60)
    budget = insights._TextBudget()
    budget.add('x' * 20)
    monkeypatch.setattr(insights, '_rows', forbidden_rows)
    with pytest.raises(ValueError, match='metadata exceeds'):
        insights._topics(db, 'a', lambda: None, budget)
    assert budget.used == 20


def test_topic_count_before_transfer(db, monkeypatch):
    insert(db, ('a', 'one', None, 'One', 0), ('a', 'two', None, 'Two', 0))
    monkeypatch.setattr(insights, 'MAX_TOPICS', 1)
    monkeypatch.setattr(insights, '_rows', forbidden_rows)
    with pytest.raises(ValueError, match='Too many research topics'):
        insights._topics(db, 'a', lambda: None, insights._TextBudget())


@pytest.mark.parametrize('name', [None, b'not text'])
def test_malformed_topic_name_before_transfer(db, monkeypatch, name):
    insert(db, ('a', 'root', None, name, 0))
    monkeypatch.setattr(insights, '_rows', forbidden_rows)
    with pytest.raises(ValueError, match='Invalid catalog topic'):
        insights._topics(db, 'a', lambda: None, insights._TextBudget())


def test_cancelled_before_topic_transfer(db, monkeypatch):
    insert(db, ('a', 'root', None, 'Research', 0))
    monkeypatch.setattr(insights, '_rows', forbidden_rows)
    failure = InterruptedError('cancelled by reader')

    def check():
        raise failure

    with pytest.raises(InterruptedError) as exc:
        insights._topics(db, 'a', check, insights._TextBudget())
    assert exc.value is failure


def test_preflight_scope_preserves_exact_visible_labels_and_database(db, monkeypatch):
    insert(db, ('a', 'root', None, 'Дослідження', 0),
           ('a', 'leaf', 'root', 'železnica', 0),
           ('a', 'archived', None, 'x' * 100_000, 1),
           ('a', 'hidden', 'archived', 'x' * 100_000, 0),
           ('b', 'root', None, 'x' * 100_000, 0))
    monkeypatch.setattr(insights, 'MAX_METADATA_BYTES', 512)
    before = db.execute('SELECT * FROM research_topic ORDER BY workspace,id').fetchall()
    assert insights._topics(db, 'a', lambda: None, insights._TextBudget()) == {
        'root': 'Дослідження [topic root]',
        'leaf': 'Дослідження / železnica [topic leaf]',
    }
    assert db.execute('SELECT * FROM research_topic ORDER BY workspace,id').fetchall() == before


def test_empty_visible_scope(db):
    insert(db, ('a', 'hidden', None, 'Archived', 1))
    budget = insights._TextBudget()
    assert insights._topics(db, 'a', lambda: None, budget) == {}
    assert budget.used == 0


@pytest.mark.parametrize('control', ['\u2028', '\u2029', '\u061c', '\u200e', '\u200f'])
def test_catalog_display_exposes_separator_or_bidi_control(control):
    original = 'Київ' + control + 'železnica'
    assert insights.display_value(original) == 'Київ' + f'\\u{ord(control):04x}' + 'železnica'
    assert original == 'Київ' + control + 'železnica'


@pytest.mark.parametrize('formatter', [insights.format_overview, insights.format_checklist])
def test_reports_render_warnings_as_one_line(formatter):
    warning = 'Stored link\nSource ID: fake\u2028next\u200f'
    report = insights.CatalogAnalysis('a', 'Бібліотека', None, None, (), (warning,))
    output = formatter(report)
    assert 'Stored link Source ID: fake\\u2028next\\u200f' in output
    assert warning == report.warnings[0]


def test_display_preserves_language_text_joiners_and_existing_conventions():
    original = 'Київ — हिन्दी क्\u200dष — العربية — 研究'
    assert insights.display_value(original) == original
    assert insights.display_value('a\r\n\tb\x00\u202e') == 'a   b\\u0000\\u202e'
    assert insights.display_value(None) == ''
