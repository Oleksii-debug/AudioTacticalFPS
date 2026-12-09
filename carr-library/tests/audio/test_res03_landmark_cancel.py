"""Book review cancellation must interrupt retained heading and bookmark walks."""
from copy import deepcopy
from dataclasses import asdict
from types import SimpleNamespace
import pytest
from carr_library.audio import book_landmarks as landmarks
from carr_library.reader import reading_desk

DIGEST = '1' * 64
STAMP = '2026-11-30T00:00:00.000000Z'


def fixture(kind):
    positions = [dict(kind='logical_segment', ordinal=i+1, index=i+1, start=i*100, end=(i+1)*100,
                      text_sha256=DIGEST) for i in range(3)]
    anchor = dict(workspace='workspace', edition='edition', revision='revision', asset_sha256=DIGEST,
                  positions=positions)
    source = dict(source_anchor=anchor, source_topic=None)
    if kind == 'headings':
        rows = [dict(ordinal=i+1, title=f'Розділ {i}', member=f'chapter-{i}.xhtml', characters=100,
                     text_sha256=DIGEST, headings=[dict(title=f'Підрозділ {j}', offset=j*5, level=2)
                                                   for j in range(10)]) for i in range(3)]
    else:
        rows = [asdict(landmarks.Bookmark(f'{i+1:032x}', f'Мітка {i}',
                    landmarks.ReadingLocation('workspace', 'edition', 'revision', 'logical_segment', i+1, DIGEST, DIGEST),
                    STAMP, STAMP)) for i in range(3)]
    return source, dict(schema='carr-book-landmarks/1', kind=kind, records=rows)


@pytest.mark.parametrize('kind,count', [('headings',30), ('bookmarks',3)])
def test_uncancelled_exact_offsets(kind, count):
    source, snapshot = fixture(kind)
    before = deepcopy(snapshot)
    result = landmarks.entries(source, snapshot)
    assert len(result) == count and snapshot == before
    assert result[0]['start'] == 0
    assert result[-1]['start'] == (245 if kind == 'headings' else 200)
    assert len(set(row['id'] for row in result)) == count


@pytest.mark.parametrize('kind,stop', [('headings',1),('headings',5),('headings',30),('bookmarks',1),('bookmarks',5),('bookmarks',8)])
def test_passive_entries_cancellation(kind,stop):
    source, snapshot = fixture(kind)
    before = deepcopy(snapshot)
    calls = []
    def cancelled():
        calls.append(None)
        return len(calls) >= stop
    with pytest.raises(InterruptedError):
        landmarks.entries(source, snapshot, cancelled=cancelled)
    assert len(calls) == stop and snapshot == before


@pytest.mark.parametrize('kind', ['headings','bookmarks'])
def test_capture_interrupts_during_catalog_iteration(monkeypatch, kind):
    source, snapshot = fixture(kind)
    walked = []
    def chapters():
        for row in snapshot['records']:
            walked.append(row)
            yield row
    def bookmarks():
        for row in snapshot['records']:
            walked.append(row)
            yield landmarks.Bookmark(row['id'], row['label'], landmarks.ReadingLocation(**row['location']), STAMP, STAMP)
    if kind == 'headings':
        monkeypatch.setattr(landmarks, 'open_ebook', lambda *a, **k: dict(revision='revision',asset_sha256=DIGEST,chapters=chapters()))
        ids = None
    else:
        monkeypatch.setattr(landmarks, 'ReadingState', lambda *a: SimpleNamespace(bookmarks=lambda *b: bookmarks()))
        ids = [row['id'] for row in snapshot['records']]
    with pytest.raises(InterruptedError):
        landmarks.capture(SimpleNamespace(root='unused'), source, kind, bookmark_ids=ids,
                          cancelled=lambda: len(walked) >= 1)
    assert len(walked) == 1


def test_discovery_cancels_before_opening_reader(monkeypatch):
    opened = []
    monkeypatch.setattr(reading_desk, 'ReadingDesk', lambda *a, **k: opened.append(True))
    with pytest.raises(InterruptedError):
        landmarks.available_bookmarks(SimpleNamespace(root='unused'),'workspace','edition',cancelled=lambda: True)
    assert not opened


def test_validate_current_checks_cancel_before_encoding(monkeypatch):
    source, snapshot = fixture('headings')
    def unexpected(*args):
        pytest.fail('A stopped review must not hash heading metadata.')
    monkeypatch.setattr(landmarks, 'encode', unexpected)
    with pytest.raises(InterruptedError):
        landmarks.validate_current(SimpleNamespace(root='unused'), source, snapshot, cancelled=lambda: True)
