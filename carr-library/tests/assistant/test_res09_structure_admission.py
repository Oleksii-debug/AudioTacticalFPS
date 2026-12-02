"""Cancellation and deadline admission for the existing structured translation path."""
from threading import Event

import pytest
from carr_library.assistant import translation_structure as structure
from carr_library.reader import book_source


def document(*parts):
    return {'schema': structure.SCHEMA, 'documents': [
        {'title': 'Дослід — Research', 'kind': 'selected-text', 'context': None,
         'sections': [{'kind': 'paragraph', 'level': 0, 'text': part, 'origin': None}
                      for part in parts]}]}


def test_already_cancelled_before_structure_admission():
    with pytest.raises(InterruptedError):
        structure.validate_structure(None, cancelled=lambda: True)


@pytest.mark.parametrize('count', [1, 3, 1000])
def test_cancel_after_first_fragment_does_not_read_more_or_context(monkeypatch, count):
    event, calls, contexts = Event(), [], []
    original = structure._origin
    def origin(value, fragment):
        calls.append(fragment)
        original(value, fragment)
        event.set()
    def context(*args, **kwargs):
        contexts.append(args)
    monkeypatch.setattr(structure, '_origin', origin)
    monkeypatch.setattr(structure, '_validate_context', context)
    with pytest.raises(InterruptedError):
        structure.validate_structure(document(*['Оригінал 123 — original.\r\n'] * count),
                                     cancelled=event.is_set)
    assert len(calls) == 1 and not contexts


def test_cancel_after_source_reconstruction(monkeypatch):
    event = Event()
    original = structure.source_text
    def source_text(value):
        result = original(value)
        event.set()
        return result
    monkeypatch.setattr(structure, 'source_text', source_text)
    with pytest.raises(InterruptedError):
        structure.validate_structure(document('Ім’я, 123, “цитата”.'), cancelled=event.is_set)


def retained():
    item = document('Оригінал', ' original')['documents'][0]
    item['kind'] = 'document'
    item['context'] = {'source_anchor': {}, 'source_metadata': {'title': item['title']}, 'source_topic': None}
    cursor = 0
    for section in item['sections']:
        section['origin'] = {'location': {'fixture': True}, 'ordinal': 1,
                             'start': cursor, 'end': cursor + len(section['text'])}
        cursor += len(section['text'])
    return item


def fake_context(value, anchor, metadata, topic):
    return {'source_anchor': anchor, 'source_metadata': metadata, 'source_topic': topic}


def fake_pages(source):
    return ({'ordinal': 1, 'location': {'fixture': True}, 'source_start': 0,
             'raw_text': source['text']},)


@pytest.mark.parametrize('stage', ['before', 'context', 'pages'])
def test_retained_context_cancellation_boundaries(monkeypatch, stage):
    event, calls = Event(), []
    if stage == 'before':
        event.set()
    def context(*args):
        calls.append('context')
        result = fake_context(*args)
        if stage == 'context':
            event.set()
        return result
    def pages(source):
        calls.append('pages')
        if stage == 'pages':
            event.set()
        return fake_pages(source)
    monkeypatch.setattr(book_source, 'source_context', context)
    monkeypatch.setattr(book_source, 'source_pages', pages)
    with pytest.raises(InterruptedError):
        structure._validate_context(retained(), cancelled=event.is_set)
    assert calls == {'before': [], 'context': ['context'], 'pages': ['context', 'pages']}[stage]


def test_retained_context_keeps_exact_geometry(monkeypatch):
    monkeypatch.setattr(book_source, 'source_context', fake_context)
    monkeypatch.setattr(book_source, 'source_pages', fake_pages)
    item = retained()
    structure._validate_context(item)
    item['sections'][1]['origin']['start'] += 1
    with pytest.raises(ValueError, match='retained page context'):
        structure._validate_context(item)


def test_current_source_cancel_before_shape_validation(monkeypatch):
    calls = []
    original = structure.validate_structure
    def validate(*args, **kwargs):
        calls.append('shape')
        return original(*args, **kwargs)
    monkeypatch.setattr(structure, 'validate_structure', validate)
    with pytest.raises(InterruptedError):
        structure.validate_current_sources(None, document('Українська'), cancelled=lambda: True)
    assert not calls


@pytest.mark.parametrize('elapsed', [0.1, 0.2, 1.0])
def test_current_source_deadline_includes_shape_validation(monkeypatch, elapsed):
    clock = [0.0]
    original = structure.validate_structure
    def validate(*args, **kwargs):
        result = original(*args, **kwargs)
        clock[0] = elapsed
        return result
    monkeypatch.setattr(structure, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(structure, 'validate_structure', validate)
    with pytest.raises(TimeoutError):
        structure.validate_current_sources(None, document('Текст — text'), timeout=0.1)


def test_current_source_deadline_remaining_budget(monkeypatch):
    clock = [0.0]
    item = retained()
    value = {'schema': structure.SCHEMA, 'documents': [item]}
    def validate(*args, **kwargs):
        clock[0] = 0.4
        return value
    observed = []
    def validate_source(*args, timeout, cancelled, **kwargs):
        observed.append(timeout)
        assert cancelled() is False
    monkeypatch.setattr(structure, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(structure, 'validate_structure', validate)
    monkeypatch.setattr(book_source, 'validate_source', validate_source)
    assert structure.validate_current_sources(None, value, timeout=1.0) is value
    assert observed == [pytest.approx(0.6)]


@pytest.mark.parametrize('stage', ['before', 'after'])
def test_capture_text_cancels_before_parse_or_final_validation(monkeypatch, stage):
    event, calls = Event(), []
    if stage == 'before':
        event.set()
    def blocks(value, **kwargs):
        calls.append(value)
        event.set()
        return document(value)['documents'][0]['sections']
    monkeypatch.setattr(structure, 'blocks', blocks)
    with pytest.raises(InterruptedError):
        structure.capture_text('Назва 123 — name', cancelled=event.is_set)
    assert len(calls) == (0 if stage == 'before' else 1)


def test_success_and_original_text_contract_unchanged():
    value = document('Ім’я: Марія.\r\n', '“Exact quote” — 123.\n')
    original = structure.source_text(value)
    assert structure.validate_structure(value, original) is value
    assert structure.validate_current_sources(None, value) is value
    with pytest.raises(ValueError, match='immutable selected text'):
        structure.validate_structure(value, original + '!')
