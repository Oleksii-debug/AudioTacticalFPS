"""Preflight source fragments without opening books or changing originals."""
from dataclasses import dataclass
from hashlib import sha256
from types import SimpleNamespace

import pytest
from carr_library.reader import book_source as source


TEXT = 'За́мок\r\nSmith 123. 字'


def origin(edition='e', **changes):
    row = dict(location=dict(workspace='w', edition=edition, revision='r',
        kind='logical_segment', index=1, text_sha256=sha256(TEXT.encode()).hexdigest(),
        asset_sha256='a' * 64), ordinal=1, start=0, end=3)
    row.update(changes)
    return row


@dataclass
class Metadata:
    title: str = 'Book'
    author: str | None = None
    volume: str | None = None
    edition: str | None = None


@pytest.fixture
def desk(monkeypatch):
    calls = []

    class Desk:
        def __init__(self, library, workspace, edition, **kwargs):
            calls.append(('open', edition))
            self.metadata = Metadata()

        def validate(self, location):
            calls.append(('validate', location.edition))
            return SimpleNamespace(ordinal=1, raw_text=TEXT)

    monkeypatch.setattr(source, 'ReadingDesk', Desk)
    return calls


@pytest.mark.parametrize('bad', [dict(ordinal=0), dict(ordinal=-1), dict(ordinal=True),
    dict(ordinal=1.0), dict(start=-1), dict(start=True), dict(end=2.5),
    dict(start=4, end=3), dict(text=None), dict(text=['З', 'а', '́']),
    dict(text='different'), dict(extra='unexpected')])
def test_invalid_later_fragment_never_opens_first_book(desk, bad):
    with pytest.raises(ValueError):
        source.validate_fragments(None, [origin(), origin('other', **bad)])
    assert desk == []


def test_aggregate_character_budget_before_any_source_io(desk):
    with pytest.raises(ValueError, match='character budget'):
        source.validate_fragments(None, [origin(), origin('other')], max_characters=5)
    assert desk == []


def test_document_count_before_any_source_io(desk):
    with pytest.raises(ValueError, match='document count'):
        source.validate_fragments(None, [origin(str(i)) for i in range(source.MAX_DOCUMENTS + 1)])
    assert desk == []


def test_exact_unicode_order_empty_and_repeated_page(desk):
    rows = [origin(end=3, text=TEXT[:3]), origin(start=3, end=3, text=''),
            origin('other', start=6, end=11), origin(start=0, end=3)]
    assert source.validate_fragments(None, rows) == (TEXT[:3], '', TEXT[6:11], TEXT[:3])
    assert desk.count(('validate', 'e')) == 2  # one cached read, one final verification
    assert desk.count(('validate', 'other')) == 2


def test_same_length_false_claim_still_rejected(desk):
    with pytest.raises(ValueError, match='differs'):
        source.validate_fragments(None, [origin(text='xxx')])
    assert desk


def test_cancellation_during_inert_preflight(desk):
    stopped = [False]
    checks = [0]

    def guard():
        checks[0] += 1
        if checks[0] == 2:
            stopped[0] = True

    with pytest.raises(InterruptedError):
        source.validate_fragments(None, [origin(), origin('other')],
                                  guard=guard, cancelled=lambda: stopped[0])
    assert desk == []


def test_admitted_offsets_do_not_change_in_source_callback(desk, monkeypatch):
    rows = [origin(), origin('other', start=3, end=6)]
    original = source.ReadingDesk

    class MutatingDesk(original):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            rows[1]['start'] = 0
            rows[1]['end'] = 1

    monkeypatch.setattr(source, 'ReadingDesk', MutatingDesk)
    assert source.validate_fragments(None, rows) == (TEXT[:3], TEXT[3:6])


@pytest.mark.parametrize('callback', ['guard', 'cancelled'])
@pytest.mark.parametrize('mutation', ['retarget', 'offset', 'claim', 'append', 'remove', 'reverse', 'clear'])
def test_freeze_origins_before_callbacks(desk, callback, mutation):
    rows = [origin(text=TEXT[:3]), origin('other', start=3, end=6)]
    changed = False

    def mutate():
        nonlocal changed
        if changed:
            return False
        changed = True
        if mutation == 'retarget':
            rows[1]['location']['edition'] = 'unreviewed'
        elif mutation == 'offset':
            rows[1]['start'], rows[1]['end'] = 0, 1
        elif mutation == 'claim':
            rows[0]['text'] = 'xxx'
        elif mutation == 'append':
            rows.append(origin('unreviewed'))
        elif mutation == 'remove':
            rows.pop()
        elif mutation == 'reverse':
            rows.reverse()
        else:
            rows.clear()
        return False

    assert source.validate_fragments(None, rows, **{callback: mutate}) == (TEXT[:3], TEXT[3:6])
    assert changed
    assert [edition for action, edition in desk if action == 'open'] == ['e', 'other']


@pytest.mark.parametrize('callback', ['guard', 'cancelled'])
@pytest.mark.parametrize('mutation', ['clear', 'replace', 'nested'])
def test_freeze_metadata_before_callbacks(desk, callback, mutation):
    key = ('w', 'e', 'r')
    metadata = {key: dict(title='Book', author=None, volume=None, edition=None)}
    changed = False

    def mutate():
        nonlocal changed
        if changed:
            return False
        changed = True
        if mutation == 'clear':
            metadata.clear()
        elif mutation == 'replace':
            metadata[key] = dict(title='Other', author=None, volume=None, edition=None)
        else:
            metadata[key]['title'] = 'Other'
        return False

    assert source.validate_fragments(None, [origin()], metadata=metadata,
                                     **{callback: mutate}) == (TEXT[:3],)
    assert changed


def test_callback_cannot_approve_originally_wrong_metadata(desk):
    key = ('w', 'e', 'r')
    metadata = {key: dict(title='Wrong', author=None, volume=None, edition=None)}

    def mutate():
        metadata[key]['title'] = 'Book'

    with pytest.raises(ValueError, match='metadata changed'):
        source.validate_fragments(None, [origin()], metadata=metadata, guard=mutate)


def test_cancelled_before_source_io(desk):
    with pytest.raises(InterruptedError):
        source.validate_fragments(None, [origin()], cancelled=lambda: True)
    assert desk == []


def test_callback_cannot_inflate_zero_length_fragment_count(desk, monkeypatch):
    monkeypatch.setattr(source, 'MAX_POSITIONS', 1)
    rows = [origin(end=0)]
    changed = False

    def mutate():
        nonlocal changed
        if not changed:
            changed = True
            rows.extend([origin(end=0)] * 4)

    assert source.validate_fragments(None, rows, guard=mutate) == ('',)
    assert changed
