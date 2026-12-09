"""Synthetic Word wire admission; no Office, Zotero or native mutation claim."""
from copy import deepcopy
import importlib.util
from pathlib import Path

import pytest

from carr_library.citations import word_records as model

_spec = importlib.util.spec_from_file_location('res11_word_fixtures', Path(__file__).with_name('word_fixtures.py'))
fixture = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fixture)


def _expanded():
    current = fixture.capture()
    value = fixture.proposal(current)
    value['interchange']['bibliography'][0]['html'] = '<i>' + '&amp;' * 4000 + '</i>'
    metadata = fixture.installed_capture(value)['metadata']
    # JSON fits; entity escaping and the envelope do not.
    worst_case = deepcopy(metadata)
    worst_case['bindings'][0]['native_id'] = chr(0x10000) * 128
    budget = max(len(model.canonical(value)), len(model.canonical(worst_case)))
    assert len(model.metadata_xml(metadata).encode('utf-8')) > budget
    return current, value, metadata, budget


def test_xml_writer_rejects_unreopenable_entity_expansion(monkeypatch):
    _, _, metadata, budget = _expanded()
    monkeypatch.setattr(model, 'MAX_BYTES', budget)
    with pytest.raises(ValueError, match='metadata XML'):
        model.metadata_xml(metadata)


def test_preview_rejects_unreopenable_metadata_before_approval(monkeypatch):
    current, value, _, budget = _expanded()
    before = deepcopy((current, value))
    monkeypatch.setattr(model, 'MAX_BYTES', budget)
    with pytest.raises(ValueError, match='metadata XML'):
        model.validate_proposal(value, current)
    assert (current, value) == before


def test_xml_exact_boundary_preserves_unicode_and_literal_markup(monkeypatch):
    metadata = fixture.installed_capture(fixture.proposal())['metadata']
    metadata['interchange']['references'][0]['title'] = 'Київ & <Praha> 😀'
    xml = model.metadata_xml(metadata)
    monkeypatch.setattr(model, 'MAX_BYTES', len(xml.encode('utf-8')))
    assert model.metadata_xml(metadata) == xml
    assert model.parse_metadata_xml(xml) == metadata
    monkeypatch.setattr(model, 'MAX_BYTES', len(xml.encode('utf-8')) - 1)
    with pytest.raises(ValueError):
        model.parse_metadata_xml(xml)


@pytest.mark.parametrize('revision', [2, 1_000_000])
def test_first_metadata_generation_must_start_at_one(revision):
    current = fixture.capture()
    value = fixture.proposal(current)
    value['revision'] = revision
    with pytest.raises(ValueError, match='generation'):
        model.validate_proposal(value, current)


def test_ordinary_first_preview_retains_unassigned_native_id():
    current = fixture.capture()
    value = fixture.proposal(current)
    before = deepcopy((current, value))
    assert model.validate_proposal(value, current) is value
    assert (current, value) == before
    assert value['operations'][0]['native_id'] is None


def test_existing_edit_retains_actual_native_binding():
    current = fixture.installed_capture(fixture.proposal())
    value = fixture.proposal(current)
    value['action'] = 'edit_citation'
    value['revision'] = 2
    value['operations'][0]['native_id'] = current['controls'][0]['native_id']
    before = deepcopy((current, value))
    assert model.validate_proposal(value, current) is value
    assert (current, value) == before


def test_new_binding_budget_handles_existing_maximal_native_id():
    current = fixture.installed_capture(fixture.proposal())
    existing_id = chr(0x10000) * 128
    current['controls'][0]['native_id'] = existing_id
    current['metadata']['bindings'][0]['native_id'] = existing_id
    value = fixture.proposal(current)
    value['revision'] = 2
    value['operations'][0]['native_id'] = existing_id
    value['action'] = 'regenerate_bibliography'
    text = value['interchange']['bibliography'][0]['text']
    value['operations'].append({'tag': model.bibliography_tag(value['document_id']),
        'native_id': None, 'text': text, 'runs': [{'text': text, 'styles': []}],
        'note': False, 'note_index': None})
    before = deepcopy((current, value))
    assert model.validate_proposal(value, current) is value
    assert (current, value) == before
