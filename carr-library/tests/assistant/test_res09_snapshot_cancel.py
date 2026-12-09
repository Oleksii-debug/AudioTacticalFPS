"""Cancellation at translation snapshot boundaries, with no external provider."""
from pathlib import Path
from types import SimpleNamespace
import sqlite3

import pytest
from carr_library.assistant import translation_state as state
from carr_library.assistant import translation_structure as structure
from carr_library.reader import legacy_reading

JOB = 'a' * 32 + '.json'


def make_state(root, variant):
    folder = root / 'state' / 'translation'
    if variant != 'absent':
        folder.mkdir(parents=True)
    if variant == 'job':
        (folder / JOB).write_bytes(b'{"synthetic":true}')
    if variant == 'transient':
        (folder / '.state.lock').touch()
    return folder


@pytest.mark.parametrize('variant', ['absent', 'empty', 'job', 'transient'])
def test_already_cancelled_inventory(tmp_path, variant):
    make_state(tmp_path, variant)
    with pytest.raises(InterruptedError):
        state.state_paths(tmp_path, cancelled=lambda: True)


@pytest.mark.parametrize('variant', ['absent', 'empty'])
def test_cancel_during_directory_lookup(tmp_path, monkeypatch, variant):
    make_state(tmp_path, variant)
    stopped = False
    original = state.optional_present

    def lookup(path):
        nonlocal stopped
        result = original(path)
        stopped = True
        return result

    monkeypatch.setattr(state, 'optional_present', lookup)
    with pytest.raises(InterruptedError):
        state.state_paths(tmp_path, cancelled=lambda: stopped)


@pytest.mark.parametrize('variant', ['job', 'transient'])
def test_cancel_after_final_entry(tmp_path, monkeypatch, variant):
    make_state(tmp_path, variant)
    stopped = False
    original = state.regular

    def inspect(path):
        nonlocal stopped
        result = original(path)
        stopped = True
        return result

    monkeypatch.setattr(state, 'regular', inspect)
    with pytest.raises(InterruptedError):
        state.state_paths(tmp_path, cancelled=lambda: stopped)


@pytest.mark.parametrize('variant', ['absent', 'empty', 'job', 'transient'])
def test_inventory_control(tmp_path, variant):
    folder = make_state(tmp_path, variant)
    assert state.state_paths(tmp_path) == ((folder / JOB,) if variant == 'job' else ())


@pytest.mark.parametrize('stage', ['inventory', 'read', 'validate', 'lineage'])
def test_snapshot_validation_cancel(tmp_path, monkeypatch, stage):
    folder = make_state(tmp_path, 'job')
    path = folder / JOB
    original = path.read_bytes()
    stopped = False
    calls = []

    def inventory(root, *, cancelled):
        nonlocal stopped
        if stage == 'inventory':
            stopped = True
        return (path,)

    def read(path, *, maximum):
        nonlocal stopped
        calls.append('read')
        data = path.read_bytes()
        assert len(data) <= maximum
        if stage == 'read':
            stopped = True
        return data

    def validate(name, data):
        nonlocal stopped
        calls.append('validate')
        assert name == JOB and data == original
        if stage == 'validate':
            stopped = True
        return {'schema': state.LOCAL_SCHEMA, 'structure': {}}

    def lineage(db, document, *, cancelled):
        nonlocal stopped
        calls.append('lineage')
        if stage == 'lineage':
            stopped = True

    monkeypatch.setattr(state, 'state_paths', inventory)
    monkeypatch.setattr(state, 'read_bytes', read)
    monkeypatch.setattr(state, 'validate_state_document', validate)
    monkeypatch.setattr(structure, 'validate_historical_sources', lineage)
    with pytest.raises(InterruptedError):
        state.validate_state_tree(None, tmp_path, cancelled=lambda: stopped)
    assert calls == {'inventory': [], 'read': ['read'], 'validate': ['read', 'validate'],
                     'lineage': ['read', 'validate', 'lineage']}[stage]
    assert path.read_bytes() == original


@pytest.mark.parametrize('stage', ['before', 'anchor', 'size', 'raw', 'none'])
def test_historical_lineage_cancel(tmp_path, monkeypatch, stage):
    raw = 'Ґанок, Олена, 42 — quotation.'
    meta = dict(author='Author', title='Title', volume='1', edition='2026')
    doc = {'documents': [{'title': 'Title', 'sections': [{'text': raw}],
                         'context': {'source_anchor': {}, 'source_metadata': meta}}]}
    anchor = SimpleNamespace(workspace='w', edition='e', revision='r', positions=[
        SimpleNamespace(ordinal=1, start=0, end=len(raw))])
    db_path = tmp_path / 'history.sqlite'
    with sqlite3.connect(db_path) as db:
        db.execute('CREATE TABLE source_metadata(workspace,edition,revision,author,title,volume,edition_label)')
        db.execute('CREATE TABLE page(revision,ordinal,raw)')
        db.execute('INSERT INTO source_metadata VALUES (?,?,?,?,?,?,?)', ('w','e','r',*meta.values()))
        db.execute('INSERT INTO page VALUES (?,?,?)', ('r',1,raw))
    before = db_path.read_bytes()
    stopped = stage == 'before'
    calls = []

    def validate_document(document, *, cancelled=lambda: False):
        calls.append('document')
        return document

    def validate_anchor(value, content):
        assert content == raw
        return anchor

    def validate_database(db, anchor, *, cancelled):
        nonlocal stopped
        calls.append('anchor')
        if stage == 'anchor':
            stopped = True

    monkeypatch.setattr(structure, 'validate_structure', validate_document)
    monkeypatch.setattr(legacy_reading, 'validate_anchor', validate_anchor)
    monkeypatch.setattr(legacy_reading, 'validate_anchor_database', validate_database)
    with sqlite3.connect(db_path) as db:
        class Probe:
            def execute(self, query, args):
                nonlocal stopped
                kind = 'size' if query.startswith('SELECT length') else 'raw' if query.startswith('SELECT raw') else 'metadata'
                calls.append(kind)
                cursor = db.execute(query, args)
                if stage == kind:
                    stopped = True
                return cursor
        if stage == 'none':
            structure.validate_historical_sources(Probe(), doc, cancelled=lambda: stopped)
            assert calls == ['document','anchor','metadata','size','raw']
        else:
            with pytest.raises(InterruptedError):
                structure.validate_historical_sources(Probe(), doc, cancelled=lambda: stopped)
            assert calls == {'before': [], 'anchor': ['document','anchor'],
                             'size': ['document','anchor','metadata','size'],
                             'raw': ['document','anchor','metadata','size','raw']}[stage]
    assert db_path.read_bytes() == before
