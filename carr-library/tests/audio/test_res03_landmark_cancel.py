"""Book review cancellation must interrupt retained heading and bookmark walks."""
from copy import deepcopy
from dataclasses import asdict
import json
from types import SimpleNamespace
import pytest
from carr_library.audio import book_landmarks as landmarks
from carr_library.reader import reading_desk, reading_state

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
        monkeypatch.setattr(landmarks, 'open_ebook', lambda *a, **k: dict(workspace='workspace', edition_id='edition', revision='revision',asset_sha256=DIGEST,chapters=chapters()))
        ids = None
    else:
        monkeypatch.setattr(landmarks, 'ReadingState', lambda *a: SimpleNamespace(bookmarks=lambda *b, **kw: bookmarks()))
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


@pytest.mark.parametrize('route', ['capture', 'discovery'])
def test_stop_during_real_retained_bookmark_decode(tmp_path, monkeypatch, route):
    source, snapshot = fixture('bookmarks')
    state = reading_state.ReadingState(tmp_path)
    state.path.write_text(json.dumps(dict(kind='carr-reading-state', version=1,
                                         positions=[], bookmarks=snapshot['records'])),
                          encoding='utf-8')
    before = state.path.read_bytes()
    visited = []
    real_location = reading_state._location

    def decode_one(row):
        visited.append(row)
        return real_location(row)

    monkeypatch.setattr(reading_state, '_location', decode_one)
    library = SimpleNamespace(root=tmp_path)
    if route == 'discovery':
        monkeypatch.setattr(reading_desk, 'ReadingDesk',
                            lambda *a, **k: SimpleNamespace(
                                revision='revision', identity=SimpleNamespace(asset_sha256=DIGEST)))
    with pytest.raises(InterruptedError, match='cancelled'):
        if route == 'capture':
            landmarks.capture(library, source, 'bookmarks',
                              bookmark_ids=[row['id'] for row in snapshot['records']],
                              cancelled=lambda: bool(visited))
        else:
            landmarks.available_bookmarks(library, 'workspace', 'edition',
                                          cancelled=lambda: bool(visited))
    assert len(visited) == 1
    assert state.path.read_bytes() == before
    assert not list(tmp_path.glob('.reading-state-*.tmp'))


def test_bookmark_inventory_preserves_scope_order_and_cancels_after_read(tmp_path, monkeypatch):
    state = reading_state.ReadingState(tmp_path)
    def loc(index, workspace='workspace'):
        return reading_state.ReadingLocation(workspace, 'edition', 'revision',
                                             'logical_segment', index, DIGEST, DIGEST)
    late = state.add_bookmark(loc(2), 'Second')
    early = state.add_bookmark(loc(1), 'First')
    state.add_bookmark(loc(1, 'other'), 'Outside')
    before = state.path.read_bytes()
    assert state.bookmarks('workspace', 'edition') == (early, late)
    original_read = state._read
    stopped = False

    def read_then_stop(*, cancelled=lambda: False):
        nonlocal stopped
        result = original_read(cancelled=cancelled)
        stopped = True
        return result

    monkeypatch.setattr(state, '_read', read_then_stop)
    with pytest.raises(InterruptedError, match='cancelled'):
        state.bookmarks('workspace', 'edition', cancelled=lambda: stopped)
    assert state.path.read_bytes() == before


def _heading_inventory(snapshot):
    return dict(workspace='workspace', edition_id='edition', revision='revision',
                asset_sha256=DIGEST, chapters=deepcopy(snapshot['records']))


@pytest.mark.parametrize('field', ['workspace', 'edition_id', 'revision', 'asset_sha256'])
def test_heading_capture_rejects_mismatched_identity(monkeypatch, field):
    source, snapshot = fixture('headings')
    contents = _heading_inventory(snapshot)
    contents[field] = 'wrong'
    monkeypatch.setattr(landmarks, 'open_ebook', lambda *a, **k: contents)
    monkeypatch.setattr(landmarks, 'entries', lambda *a, **k: pytest.fail('Must reject before review'))
    with pytest.raises(ValueError, match='changed'):
        landmarks.capture(None, source, 'headings')


@pytest.mark.parametrize('identical', [True, False])
def test_heading_capture_rejects_duplicate_ordinal(monkeypatch, identical):
    source, snapshot = fixture('headings')
    contents = _heading_inventory(snapshot)
    duplicate = deepcopy(contents['chapters'][0])
    if not identical:
        duplicate['title'] = 'Неправильний розділ'
    contents['chapters'].append(duplicate)
    monkeypatch.setattr(landmarks, 'open_ebook', lambda *a, **k: contents)
    monkeypatch.setattr(landmarks, 'entries', lambda *a, **k: pytest.fail('Must reject before review'))
    with pytest.raises(ValueError, match='duplicate'):
        landmarks.capture(None, source, 'headings')


@pytest.mark.parametrize('stop', ['cancel', 'guard'])
def test_heading_capture_honors_stop_after_io(monkeypatch, stop):
    source, snapshot = fixture('headings')
    contents = _heading_inventory(snapshot)
    opened = []
    def open_ebook(*a, **k):
        opened.append(True)
        contents['revision'] = 'stale'
        return contents
    def guard():
        if stop == 'guard' and opened:
            raise InterruptedError('guard')
    monkeypatch.setattr(landmarks, 'open_ebook', open_ebook)
    monkeypatch.setattr(landmarks, 'entries', lambda *a, **k: pytest.fail('Must stop before review'))
    with pytest.raises(InterruptedError):
        landmarks.capture(None, source, 'headings',
                          cancelled=lambda: stop == 'cancel' and bool(opened), guard=guard)


def test_heading_capture_preserves_valid_metadata(monkeypatch):
    source, snapshot = fixture('headings')
    contents = _heading_inventory(snapshot)
    before = deepcopy(contents)
    monkeypatch.setattr(landmarks, 'open_ebook', lambda *a, **k: contents)
    result = landmarks.capture(None, source, 'headings')
    assert result == snapshot and contents == before
    assert landmarks.entries(source, result)[-1]['start'] == 245


@pytest.mark.parametrize('kind', ['headings', 'bookmarks'])
@pytest.mark.parametrize('stop', [False, True])
def test_split_parts_propagates_stop_to_retained_landmark_walk(monkeypatch, kind, stop):
    from carr_library.audio.book_plan import SplitOptions, split_parts

    source, snapshot = fixture(kind)
    source['text'] = 'Ж' * 300
    before = deepcopy(snapshot)
    visited = []
    member = 'sha256' if kind == 'headings' else 'Bookmark'
    original = getattr(landmarks, member)

    def visit(*args, **kwargs):
        result = original(*args, **kwargs)
        visited.append(True)
        return result

    monkeypatch.setattr(landmarks, member, visit)
    cancelled = lambda: stop and bool(visited)
    if stop:
        with pytest.raises(InterruptedError, match='cancelled'):
            split_parts(source, SplitOptions(mode=kind), landmarks=snapshot,
                        cancelled=cancelled)
        assert len(visited) == 1
    else:
        parts = split_parts(source, SplitOptions(mode=kind), landmarks=snapshot,
                            cancelled=cancelled)
        assert len(parts) == (30 if kind == 'headings' else 3)
        assert len(visited) == len(parts)
        assert parts[0].start == 0 and parts[-1].end == 300
        assert all(left.end == right.start for left, right in zip(parts, parts[1:]))
    assert snapshot == before


@pytest.mark.parametrize('phase', ['desk', 'state'])
def test_bookmark_discovery_stops_between_owned_read_boundaries(tmp_path, monkeypatch, phase):
    """Stop after the catalog or state construction must not begin the next read."""
    _, snapshot = fixture('bookmarks')
    snapshot['records'][1]['location']['revision'] = 'historical-revision'
    state = reading_state.ReadingState(tmp_path)
    state.path.write_text(json.dumps(dict(kind='carr-reading-state', version=1,
                                         positions=[], bookmarks=snapshot['records']),
                                     ensure_ascii=False), encoding='utf-8')
    before = state.path.read_bytes()
    expected = state.bookmarks('workspace', 'edition')
    events = []
    stopped = False
    armed = True
    real_state = reading_state.ReadingState
    real_bookmarks = real_state.bookmarks

    def desk(*args, **kwargs):
        nonlocal stopped
        events.append('desk')
        if armed and phase == 'desk':
            stopped = True
        return SimpleNamespace(revision='revision', identity=SimpleNamespace(asset_sha256=DIGEST))

    def open_state(root):
        nonlocal stopped
        events.append('state')
        assert not stopped, 'Must not open the retained state after Stop'
        opened = real_state(root)
        if armed and phase == 'state':
            stopped = True
        return opened

    def read(owner, *args, **kwargs):
        events.append('read')
        assert not stopped, 'Must not start reading retained bookmarks after Stop'
        return real_bookmarks(owner, *args, **kwargs)

    monkeypatch.setattr(reading_desk, 'ReadingDesk', desk)
    monkeypatch.setattr(landmarks, 'ReadingState', open_state)
    monkeypatch.setattr(real_state, 'bookmarks', read)
    library = SimpleNamespace(root=tmp_path)
    with pytest.raises(InterruptedError, match='cancelled'):
        landmarks.available_bookmarks(library, 'workspace', 'edition', cancelled=lambda: stopped)
    assert events == (['desk'] if phase == 'desk' else ['desk', 'state'])
    assert state.path.read_bytes() == before

    # An explicit retry reads the same old sidecar and preserves ordering and staleness.
    armed = stopped = False
    events.clear()
    actual = landmarks.available_bookmarks(library, 'workspace', 'edition', cancelled=lambda: stopped)
    assert events == ['desk', 'state', 'read']
    assert tuple(row['bookmark'] for row in actual) == expected
    assert [row['current_revision'] for row in actual] == [
        bookmark.location.revision == 'revision' for bookmark in expected]
    assert {row['current_revision'] for row in actual} == {False, True}
    assert state.path.read_bytes() == before
    assert not list(tmp_path.glob('.reading-state-*.tmp'))
