"""Cooperative stop propagation across retained capture and source verification."""
from pathlib import Path
from threading import Event
from types import SimpleNamespace
import sqlite3

import pytest
from carr_library.assistant import translation as service
from carr_library.assistant import translation_structure as structure
from carr_library.reader import book_source, legacy_reading
from carr_library import application


@pytest.mark.parametrize('stage', ['before', 'capture', 'last_block', 'validation', 'next_document', 'none'])
def test_retained_capture_stop_boundaries(monkeypatch, stage):
    stop, calls = Event(), []
    if stage == 'before':
        stop.set()
    count = 2 if stage == 'next_document' else 1
    sources = [dict(title=f'Synthetic {i}', source_anchor={}, source_metadata={}, source_topic=None)
               for i in range(count)]
    def capture(*args, **kwargs):
        calls.append('capture')
        if stage == 'capture':
            stop.set()
        return sources
    def pages(source):
        calls.append('pages')
        return [{'raw_text': 'Олена — Olena 42', 'location': {}, 'ordinal': 1}]
    def blocks(value, **kwargs):
        calls.append('blocks')
        if stage in ('last_block', 'next_document'):
            stop.set()
        return ([{'text': value}], None)
    def validate(value, *, cancelled=lambda: False):
        calls.append('validate')
        if stage == 'validation':
            stop.set()
        if cancelled():
            raise InterruptedError('fixture stopped')
        return value
    monkeypatch.setattr(book_source, 'capture_sources', capture)
    monkeypatch.setattr(book_source, 'source_pages', pages)
    monkeypatch.setattr(structure, '_location', lambda value: value)
    monkeypatch.setattr(structure, '_blocks', blocks)
    monkeypatch.setattr(structure, 'validate_structure', validate)
    if stage == 'none':
        result = structure.capture_library(None, [{}], cancelled=stop.is_set)
        assert result['documents'][0]['sections'] == [{'text': 'Олена — Olena 42'}]
        assert calls == ['capture', 'pages', 'blocks', 'validate']
    else:
        with pytest.raises(InterruptedError):
            structure.capture_library(None, [{} for _ in sources], cancelled=stop.is_set)
        assert calls == {'before': [], 'capture': ['capture'],
                         'last_block': ['capture', 'pages', 'blocks', 'validate'],
                         'validation': ['capture', 'pages', 'blocks', 'validate'],
                         'next_document': ['capture', 'pages', 'blocks']}[stage]


@pytest.mark.parametrize('stage', ['before', 'validation', 'after_validation', 'regular', 'open', 'none'])
def test_service_source_check_stops_before_next_expensive_boundary(monkeypatch, stage):
    stop, calls = Event(), []
    if stage == 'before':
        stop.set()
    def validate(value, *, cancelled=lambda: False):
        if cancelled():
            raise InterruptedError('fixture stopped')
        calls.append('validate')
        if stage in ('validation', 'after_validation'):
            stop.set()
        if stage == 'validation' and cancelled():
            raise InterruptedError('fixture stopped')
    def regular(path):
        calls.append('regular')
        if stage == 'regular':
            stop.set()
    def open_library(*args, **kwargs):
        calls.append('open')
        if stage == 'open':
            stop.set()
        return object()
    def current(*args, **kwargs):
        calls.append('current')
    monkeypatch.setattr(service, 'validate_structure', validate)
    monkeypatch.setattr(service, 'regular', regular)
    monkeypatch.setattr(application, 'open_existing_library', open_library)
    monkeypatch.setattr(structure, 'validate_current_sources', current)
    instance = SimpleNamespace(root=Path('synthetic-library'))
    doc = {'documents': [{'context': {}}]}
    if stage == 'none':
        service.TranslationService._verify_structure_sources(instance, doc, cancelled=stop.is_set)
        assert calls == ['validate', 'regular', 'open', 'current']
    else:
        with pytest.raises(InterruptedError):
            service.TranslationService._verify_structure_sources(instance, doc, cancelled=stop.is_set)
        assert calls == {'before': [], 'validation': ['validate'], 'after_validation': ['validate'],
                         'regular': ['validate', 'regular'], 'open': ['validate', 'regular', 'open']}[stage]


@pytest.mark.parametrize('stage', ['validation', 'anchor', 'none'])
def test_historical_stop_before_sealed_database_access(monkeypatch, stage, tmp_path):
    stop, calls = Event(), []
    raw = 'Олена — Olena 42'
    metadata = dict(author='Author', title='Title', volume='1', edition='2026')
    doc = {'documents': [{'title': 'Title', 'sections': [{'text': raw}],
                         'context': {'source_anchor': {}, 'source_metadata': metadata}}]}
    def validate(value, *, cancelled=lambda: False):
        calls.append('validate')
        if stage == 'validation':
            stop.set()
            assert cancelled(), 'structural validation lost the caller stop token'
            raise InterruptedError('fixture stopped')
    def anchor(value, content):
        calls.append('anchor')
        assert content == raw
        if stage == 'anchor':
            stop.set()
        return SimpleNamespace(workspace='w', edition='e', revision='r', positions=[
            SimpleNamespace(ordinal=1, start=0, end=len(raw))])
    def database(*args, **kwargs):
        calls.append('database')
    monkeypatch.setattr(structure, 'validate_structure', validate)
    monkeypatch.setattr(legacy_reading, 'validate_anchor', anchor)
    monkeypatch.setattr(legacy_reading, 'validate_anchor_database', database)
    path = tmp_path / 'history.sqlite'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE source_metadata(workspace,edition,revision,author,title,volume,edition_label)')
        db.execute('CREATE TABLE page(revision,ordinal,raw)')
        db.execute('INSERT INTO source_metadata VALUES (?,?,?,?,?,?,?)', ('w','e','r',*metadata.values()))
        db.execute('INSERT INTO page VALUES (?,?,?)', ('r',1,raw))
    before = path.read_bytes()
    with sqlite3.connect(path) as db:
        if stage == 'none':
            structure.validate_historical_sources(db, doc, cancelled=stop.is_set)
            assert calls == ['validate', 'anchor', 'database']
        else:
            with pytest.raises(InterruptedError):
                structure.validate_historical_sources(db, doc, cancelled=stop.is_set)
            assert calls == {'validation': ['validate'], 'anchor': ['validate', 'anchor']}[stage]
    assert path.read_bytes() == before
