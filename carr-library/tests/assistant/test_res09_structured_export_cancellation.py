"""Stop structured export before further receipt/render work or output publication."""
from copy import deepcopy
from hashlib import sha256
from threading import Event
from types import SimpleNamespace
import html
import json

import pytest
from carr_library.assistant import translation_structure as structure
from carr_library.assistant import translation_state as state


def digest(value):
    return sha256(value.encode('utf-8')).hexdigest()


@pytest.mark.parametrize('count', [1, 2, 8])
@pytest.mark.parametrize('stage', ['before', 'validation', 'receipt_first', 'receipt_last', 'render', 'json', 'none'])
def test_structured_export_stop_boundaries(monkeypatch, count, stage):
    stop, calls, seen = Event(), [], []
    sections = [dict(kind='paragraph', level=0, text=f'Олена {i} <tag>', origin=None)
                for i in range(count)]
    doc = {'schema': structure.SCHEMA, 'documents': [
        {'title': 'Synthetic', 'kind': 'selected-text', 'context': None, 'sections': sections}]}
    outputs = [f'Olena {i} <tag>' for i in range(count)]
    receipts = [dict(index=i, source_sha256=digest(section['text']), text=outputs[i],
                     translation_sha256=digest(outputs[i]), detected_source=None,
                     operation_id='synthetic', request_hash=None, response_sha256=None)
                for i, section in enumerate(sections)]
    before = deepcopy((doc, receipts))
    def validate(value, *, cancelled=lambda: False):
        calls.append('validate')
        if stage == 'validation':
            stop.set()
        if cancelled():
            raise InterruptedError('fixture stopped')
        return value
    section_parts = structure.section_parts
    def parts(section, *, splitter=None):
        calls.append('parts')
        return section_parts(section, splitter=splitter)
    def hash_text(value):
        seen.append(value)
        if (stage == 'receipt_first' and len(seen) == 2
                or stage == 'receipt_last' and len(seen) == 2 * count):
            stop.set()
        return digest(value)
    def escape(value):
        calls.append('escape')
        if stage == 'render':
            stop.set()
        return html.escape(value)
    canonical = structure.canonical
    def encode(value):
        calls.append('json')
        result = canonical(value)
        if stage == 'json':
            stop.set()
        return result
    monkeypatch.setattr(structure, 'validate_structure', validate)
    monkeypatch.setattr(structure, 'section_parts', parts)
    monkeypatch.setattr(state, 'text_hash', hash_text)
    monkeypatch.setattr(structure, 'html', SimpleNamespace(escape=escape))
    monkeypatch.setattr(structure, 'canonical', encode)
    if stage == 'before':
        stop.set()
    if stage == 'none':
        result = structure.export_structure(doc, receipts, cancelled=stop.is_set)
        payload = json.loads(result['structured-translation.json'])
        assert payload['source_is_immutable'] is True and payload['quotation_authority'] is False
        assert [x['translated'] for x in payload['documents'][0]['sections']] == outputs
        assert '<tag>' not in result['structured-bilingual.html']
        assert '&lt;tag&gt;' in result['structured-bilingual.html']
    else:
        with pytest.raises(InterruptedError):
            structure.export_structure(doc, receipts, cancelled=stop.is_set)
        if stage == 'before':
            assert calls == []
        if stage == 'validation':
            assert calls == ['validate']
        if stage == 'receipt_first':
            assert len(seen) == 2 and 'escape' not in calls
        if stage == 'receipt_last':
            assert len(seen) == 2 * count and 'escape' not in calls
        if stage == 'render':
            assert calls.count('escape') == 1 and 'json' not in calls
        if stage == 'json':
            assert calls[-1] == 'json'
    assert (doc, receipts) == before
