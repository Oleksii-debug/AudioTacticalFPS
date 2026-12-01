"""Bind EPUB labels to the exact captured source before building Book parts."""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from carr_library.audio import book_plan as module
from carr_library.audio.book_plan import SplitOptions
from carr_library.audio.models import Role


@pytest.fixture
def scenario(monkeypatch):
    source = {'text': 'one\n\ntwo', 'source_anchor': {
        'workspace': 'library', 'edition': 'book', 'revision': 'rev', 'asset_sha256': 'a' * 64,
        'positions': [{'ordinal': 2, 'kind': 'logical_segment', 'start': 0, 'end': 3,
                       'text_sha256': 'b' * 64},
                      {'ordinal': 3, 'kind': 'logical_segment', 'start': 5, 'end': 8,
                       'text_sha256': 'c' * 64}]}}
    contents = {'workspace': 'library', 'edition_id': 'book', 'revision': 'rev',
                'asset_sha256': 'a' * 64, 'chapters': [
                    {'ordinal': 1, 'title': 'Not selected', 'characters': 4, 'text_sha256': 'd' * 64},
                    {'ordinal': 2, 'title': 'Розділ 2', 'characters': 3, 'text_sha256': 'b' * 64},
                    {'ordinal': 3, 'title': 'Chapter 3', 'characters': 3, 'text_sha256': 'c' * 64}]}
    calls = []
    monkeypatch.setattr(module, 'capture_source', lambda *args, **kw: source)
    monkeypatch.setattr(module, 'open_ebook', lambda *args, **kw: contents)
    def split(captured, options, *, chapter_labels, **kw):
        calls.append(('split', chapter_labels, captured))
        return ('part1', 'part2')
    monkeypatch.setattr(module, 'split_parts', split)
    monkeypatch.setattr(module, 'BookPlan', lambda *args: SimpleNamespace(
        project=lambda index: calls.append(('project', index))))
    def capture(**kw):
        return module.capture_plan(None, 'library', 'book', options=SplitOptions(mode='chapters'),
                                   role=Role('Narrator', voice='fixture:uk', language='uk'), **kw)
    return SimpleNamespace(source=source, contents=contents, calls=calls, capture=capture)


@pytest.mark.parametrize('field,value', [
    ('workspace', 'other'), ('edition_id', 'other'), ('revision', 'other'), ('asset_sha256', 'e' * 64),
])
def test_source_identity_mismatch_never_reaches_split(scenario, field, value):
    scenario.contents[field] = value
    with pytest.raises(ValueError):
        scenario.capture()
    assert scenario.calls == []


@pytest.mark.parametrize('fault', ['missing', 'duplicate', 'length', 'hash', 'physical'])
def test_chapter_geometry_mismatch_never_reaches_split(scenario, fault):
    rows = scenario.contents['chapters']
    if fault == 'missing':
        rows.pop(2)
    elif fault == 'duplicate':
        rows.append(dict(rows[1], title='Unreviewed replacement'))
    elif fault == 'length':
        rows[1]['characters'] = 4
    elif fault == 'hash':
        rows[2]['text_sha256'] = 'e' * 64
    else:
        scenario.source['source_anchor']['positions'][0]['kind'] = 'physical_page'
    with pytest.raises(ValueError):
        scenario.capture()
    assert scenario.calls == []


def test_selected_chapter_labels_and_source_remain_exact(scenario):
    before = deepcopy(scenario.source)
    scenario.capture()
    _, labels, captured = scenario.calls[0]
    assert labels[2] == 'Розділ 2' and labels[3] == 'Chapter 3'
    assert captured == before == scenario.source
    assert scenario.calls[1:] == [('project', 1), ('project', 2)]


@pytest.mark.parametrize('phase', ['opened', 'inventory', 'selected'])
def test_stop_before_split_after_inventory_work(scenario, monkeypatch, phase):
    stopped = False
    class Stops(list):
        def __iter__(self):
            nonlocal stopped
            for row in super().__iter__():
                stopped = True
                yield row
    if phase == 'opened':
        def open_book(*args, **kw):
            nonlocal stopped
            stopped = True
            return scenario.contents
        monkeypatch.setattr(module, 'open_ebook', open_book)
    elif phase == 'inventory':
        scenario.contents['chapters'] = Stops(scenario.contents['chapters'])
    else:
        scenario.source['source_anchor']['positions'] = Stops(scenario.source['source_anchor']['positions'])
    with pytest.raises(InterruptedError):
        scenario.capture(cancelled=lambda: stopped)
    assert scenario.calls == []


def test_guard_revocation_after_open_never_reaches_split(scenario, monkeypatch):
    revoked = False
    def open_book(*args, **kw):
        nonlocal revoked
        revoked = True
        return scenario.contents
    def guard():
        if revoked:
            raise ValueError('revoked')
    monkeypatch.setattr(module, 'open_ebook', open_book)
    with pytest.raises(ValueError, match='revoked'):
        scenario.capture(guard=guard)
    assert scenario.calls == []
