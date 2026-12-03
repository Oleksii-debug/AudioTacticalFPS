"""Bound import admission and cancellation at the bookmark publication boundary.

Uses real local files and the existing cooperative writer guard. The location
resolver is a controlled callback, not a real library/catalog integration.
"""
from dataclasses import asdict
import json
from hashlib import sha256

import pytest

from carr_library.reader import reading_state as rs
from carr_library.reader.reading_state import ReadingLocation, ReadingState


STAMP = '2026-01-01T00:00:00.000000Z'


def location(index=1, *, edition='книга', workspace='бібліотека'):
    return ReadingLocation(workspace, edition, 'revision-1', 'logical_segment', index,
                           sha256(f'Оригінал {edition}/{index}'.encode()).hexdigest(),
                           sha256(edition.encode()).hexdigest())


def exported(positions=(), bookmarks=()):
    return json.dumps({'kind': 'carr-reading-export', 'version': 1,
                       'workspace': 'бібліотека',
                       'positions': [{'location': asdict(item), 'updated_at': STAMP}
                                     for item in positions],
                       'bookmarks': [{'id': f'{i:032x}', 'label': 'Закладка čítanie',
                                      'location': asdict(item), 'created_at': STAMP,
                                      'updated_at': STAMP}
                                     for i, item in enumerate(bookmarks)]}, ensure_ascii=False)


def assert_clean(state):
    assert not list(state.root.glob('.reading-state-*.tmp'))


@pytest.mark.parametrize('action', ['replace', 'delete', 'create'])
def test_last_cancellation_callback_cannot_clobber_competing_state(tmp_path, action):
    root = tmp_path / 'Бібліотека čítanie'
    root.mkdir()
    state = ReadingState(root)
    other = tmp_path / 'інша'
    other.mkdir()
    other_state = ReadingState(other)
    other_state.remember(location(7))
    competitor = other_state.path.read_bytes()
    if action != 'create':
        state.remember(location(1))
    seen = []

    def check():
        # The final callback is deliberately placed after the temp is flushed.
        if list(root.glob('.reading-state-*.tmp')) and not seen:
            seen.append(True)
            if action == 'delete':
                state.path.unlink()
            else:
                state.path.write_bytes(competitor)
        return False

    with pytest.raises(ValueError, match='changed before saving'):
        state.remember(location(2), cancelled=check)
    assert seen == [True]
    if action == 'delete':
        assert not state.path.exists()
    else:
        assert state.path.read_bytes() == competitor
        assert state.resume('бібліотека', 'книга') == location(7)
    assert_clean(state)


@pytest.mark.parametrize('action', ['remember', 'reimport', 'empty-import'])
def test_cancelled_noop_does_not_report_success(tmp_path, monkeypatch, action):
    state = ReadingState(tmp_path)
    item = location()
    state.remember(item)
    original = state.path.read_bytes()
    text = state.export_state(item.workspace) if action == 'reimport' else exported()
    stopped = False
    real_read = state._read

    def read_then_cancel(*, cancelled=lambda: False):
        nonlocal stopped
        result = real_read(cancelled=cancelled)
        stopped = True
        return result

    monkeypatch.setattr(state, '_read', read_then_cancel)
    with pytest.raises(InterruptedError, match='cancelled'):
        if action == 'remember':
            state.remember(item, cancelled=lambda: stopped)
        else:
            state.import_state(item.workspace, text, lambda _: None, cancelled=lambda: stopped)
    assert state.path.read_bytes() == original
    assert_clean(state)


@pytest.mark.parametrize('group', ['positions', 'bookmarks'])
def test_cancelled_during_import_row_validation_stops_before_next_row(tmp_path, monkeypatch, group):
    state = ReadingState(tmp_path)
    state.remember(location(10))
    original = state.path.read_bytes()
    items = [location(i + 1, edition=f'книга-{i}') for i in range(5)]
    text = exported(**{group: items})
    visited = []
    resolver_calls = []
    real_location = rs._location

    def decode_one(row):
        visited.append(row)
        return real_location(row)

    monkeypatch.setattr(rs, '_location', decode_one)
    with pytest.raises(InterruptedError, match='cancelled'):
        state.import_state('бібліотека', text, resolver_calls.append,
                           cancelled=lambda: bool(visited))
    assert len(visited) == 1
    assert not resolver_calls
    assert state.path.read_bytes() == original
    assert_clean(state)


def test_import_rejects_character_budget_before_encoding(tmp_path, monkeypatch):
    state = ReadingState(tmp_path)
    monkeypatch.setattr(rs, 'MAX_BYTES', 128)

    class OversizedText(str):
        def encode(self, *args, **kwargs):
            pytest.fail('over-budget character count reached UTF-8 allocation')

    with pytest.raises(ValueError, match='size limit'):
        state.import_state('бібліотека', OversizedText('x' * 129), pytest.fail)
    assert not state.path.exists()


def test_import_reports_invalid_unicode(tmp_path):
    state = ReadingState(tmp_path)
    with pytest.raises(ValueError, match='UTF-8'):
        state.import_state('бібліотека', '\ud800', pytest.fail)
    assert not state.path.exists()


def test_multibyte_input_still_obeys_byte_limit(tmp_path, monkeypatch):
    state = ReadingState(tmp_path)
    monkeypatch.setattr(rs, 'MAX_BYTES', 128)
    with pytest.raises(ValueError, match='size limit'):
        state.import_state('бібліотека', 'ї' * 65, pytest.fail)
    assert not state.path.exists()


def test_cancel_after_flush_keeps_bookmark_and_cleans_temp(tmp_path, monkeypatch):
    state = ReadingState(tmp_path)
    bookmark = state.add_bookmark(location(), 'Перша назва')
    original = state.path.read_bytes()
    stopped = False
    real_fsync = rs.os.fsync

    def fsync_then_cancel(descriptor):
        nonlocal stopped
        real_fsync(descriptor)
        stopped = True

    monkeypatch.setattr(rs.os, 'fsync', fsync_then_cancel)
    with pytest.raises(InterruptedError, match='cancelled'):
        state.rename_bookmark('бібліотека', 'книга', bookmark.id, 'Нова назва',
                              cancelled=lambda: stopped)
    assert state.path.read_bytes() == original
    assert state.bookmarks('бібліотека', 'книга') == (bookmark,)
    assert_clean(state)


def test_valid_unicode_roundtrip_noop_and_scope(tmp_path):
    donor_root = tmp_path / 'Джерело'
    target_root = tmp_path / 'Одержувач'
    donor_root.mkdir()
    target_root.mkdir()
    donor, target = ReadingState(donor_root), ReadingState(target_root)
    a, b = location(1), location(2, workspace='інша')
    donor.remember(a)
    item = donor.add_bookmark(a, 'Ки́їв — čítanie')
    donor.remember(b)
    donor.add_bookmark(b, 'Інша бібліотека')
    text = donor.export_state(a.workspace)
    resolved = []
    assert target.import_state(a.workspace, text, resolved.append) == 2
    assert resolved == [a]
    assert target.resume(a.workspace, a.edition) == a
    assert target.bookmarks(a.workspace, a.edition) == (item,)
    assert target.resume(b.workspace, b.edition) is None
    before = target.path.read_bytes()
    assert target.import_state(a.workspace, text, resolved.append) == 0
    assert target.path.read_bytes() == before
    assert resolved == [a, a]
    assert_clean(target)
