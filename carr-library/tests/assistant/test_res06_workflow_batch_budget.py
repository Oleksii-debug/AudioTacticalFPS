"""Bound aggregate inert workflow expansion before loading further drafts."""
import json

import pytest

from carr_library.assistant.models import Step
from carr_library.assistant import templates


def _template(index, text):
    return templates.WorkflowTemplate(
        f'{index:032x}', str(index),
        (Step('audio.plan', {'text': text, 'input_kind': 'narration'}),))


def _track_drafts(monkeypatch):
    accessed = []
    original = templates.WorkflowTemplate.draft.fget

    def read(value):
        accessed.append(value.name)
        return original(value)

    monkeypatch.setattr(templates.WorkflowTemplate, 'draft', property(read))
    return accessed


def test_overcount_does_not_expand_next_template(monkeypatch):
    values = tuple(_template(i, 'text') for i in range(4))
    accessed = _track_drafts(monkeypatch)
    monkeypatch.setattr(templates, 'MAX_TEMPLATE_STEPS', 2)
    with pytest.raises(ValueError, match='128 steps'):
        templates.combine_instructions(values)
    assert accessed == ['0', '1']


@pytest.mark.parametrize('text', ['a' * 800, 'ї' * 400], ids=['ascii', 'utf8'])
def test_byte_budget_stops_before_reading_more_templates(monkeypatch, text):
    values = tuple(_template(i, text) for i in range(4))
    accessed = _track_drafts(monkeypatch)
    monkeypatch.setattr(templates, 'MAX_TEMPLATE_BYTES', 1400)
    with pytest.raises(ValueError, match='8 MiB'):
        templates.combine_instructions(values)
    assert accessed == ['0', '1']


def test_valid_batch_preserves_unicode_order_duplicates_and_inert_scope(monkeypatch):
    first, second = _template(1, 'ї🙂'), _template(2, 'line')
    before = first.fingerprint, second.fingerprint
    expected = [first.steps[0].to_dict(), second.steps[0].to_dict(), first.steps[0].to_dict()]
    accessed = _track_drafts(monkeypatch)
    result = json.loads(templates.combine_instructions((first, second, first)))
    assert result == {'schema': 'carr-assistant-plan/1', 'summary': '1\n2\n1', 'steps': expected}
    assert accessed == ['1', '2', '1']
    assert (first.fingerprint, second.fingerprint) == before


def test_empty_batch_never_reads_a_draft(monkeypatch):
    accessed = _track_drafts(monkeypatch)
    with pytest.raises(ValueError, match='Choose one'):
        templates.combine_instructions([])
    assert accessed == []
