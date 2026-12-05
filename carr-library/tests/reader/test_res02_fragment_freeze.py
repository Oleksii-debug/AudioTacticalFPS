"""Callback mutations must not change the reviewed source fragment selection."""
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
