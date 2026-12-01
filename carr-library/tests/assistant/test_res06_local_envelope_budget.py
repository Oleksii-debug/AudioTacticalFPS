"""Bound local model envelopes before JSON decoding; no model/network claims."""
import json
from copy import deepcopy

import pytest
from carr_library.assistant import llm
from carr_library.assistant.models import Scope


# Fixed contract: enough space for escaped Unicode in a bounded text proposal,
# but not the generic 128 MiB binary-media response allowance.
LIMIT = 4 * 1024 * 1024
MODEL = 'fixture-model'
PLAN = {'schema': 'carr-assistant-plan/1', 'summary': 'Огляд / Review',
        'steps': [{'tool': 'audio.plan', 'arguments': {'text': 'Привіт. Hello.'}}]}
CONTENT = json.dumps(PLAN, ensure_ascii=False)


def envelope():
    return {'object': 'chat.completion', 'model': MODEL,
            'choices': [{'index': 0, 'finish_reason': 'stop',
                         'message': {'role': 'assistant', 'content': CONTENT}}]}


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def at_path(document, path, value):
    target = document
    for part in path[:-1]:
        target = target[part]
    target[path[-1]] = value
    return document


CONTRADICTIONS = [
    (('object',), ['chat.completion.chunk', 'text_completion', 'response', None, '', 0, [], {}]),
    (('choices', 0, 'delta'), [{}, {'content': 'another fragment'}, '', False, []]),
    (('choices', 0, 'text'), ['', 'another completion', 0, []]),
    (('choices', 0, 'message', 'audio'), [{}, {'id': 'audio-fixture'}, '', False, []]),
    (('choices', 0, 'message', 'tool_call_id'), ['', 'call-fixture', False, [], {}]),
]


@pytest.mark.parametrize('path,value', [(p, v) for p, values in CONTRADICTIONS for v in values])
def test_contradictory_response_is_not_a_text_proposal(path, value):
    document = at_path(envelope(), path, value)
    with pytest.raises(ValueError, match='supported text proposal'):
        llm._proposal_text(encode(document), expected_model=MODEL)


@pytest.mark.parametrize('value', [
    {}, {'usage': {'prompt_tokens': 100, 'completion_tokens': 50}},
    {'system_fingerprint': 'fixture'},
])
def test_completed_text_and_non_authoritative_metadata(value):
    document = {**envelope(), **value}
    document['choices'][0]['message']['reasoning_content'] = 'Not the proposal.'
    document['choices'][0]['message']['audio'] = None
    document['choices'][0]['message']['tool_call_id'] = None
    document['choices'][0]['delta'] = None
    document['choices'][0]['text'] = None
    scope = Scope()
    plan = llm.parse_local_proposal(llm._proposal_text(encode(document), expected_model=MODEL), scope)
    assert plan.scope is scope
    assert plan.steps[0].arguments == PLAN['steps'][0]['arguments']
    assert plan.summary == PLAN['summary']
    assert document['choices'][0]['message']['content'] == CONTENT


@pytest.mark.parametrize('model_present', [False, True])
@pytest.mark.parametrize('object_present', [False, True])
@pytest.mark.parametrize('finish_present', [False, True])
def test_legacy_local_response_metadata_can_be_omitted(model_present, object_present, finish_present):
    document = envelope()
    if not model_present:
        del document['model']
    if not object_present:
        del document['object']
    if not finish_present:
        del document['choices'][0]['finish_reason']
    assert llm._proposal_text(encode(document), expected_model=MODEL) == CONTENT


def padded(size, *, unicode=False):
    document = envelope()
    document['padding'] = ''
    remaining = size - len(encode(document).encode('utf-8'))
    if unicode:
        document['padding'] = 'я' * (remaining // 2) + 'x' * (remaining % 2)
    else:
        document['padding'] = 'x' * remaining
    raw = encode(document)
    assert len(raw.encode('utf-8')) == size
    return raw


@pytest.mark.parametrize('wire_type', [str, bytes, bytearray])
@pytest.mark.parametrize('unicode', [False, True])
@pytest.mark.parametrize('size', [LIMIT - 1, LIMIT])
def test_legal_wire_boundary_preserves_exact_content(wire_type, unicode, size):
    raw = padded(size, unicode=unicode)
    wire = raw if wire_type is str else wire_type(raw.encode('utf-8'))
    assert llm._proposal_text(wire, expected_model=MODEL) == CONTENT


@pytest.mark.parametrize('wire_type', [str, bytes, bytearray])
@pytest.mark.parametrize('unicode', [False, True])
@pytest.mark.parametrize('size', [LIMIT + 1, LIMIT + 65536])
def test_oversized_wire_rejected_before_decoder(wire_type, unicode, size, monkeypatch):
    raw = padded(size, unicode=unicode)
    wire = raw if wire_type is str else wire_type(raw.encode('utf-8'))
    def forbidden(*args, **kwargs):
        pytest.fail('Oversized model response reached JSON decoding.')
    monkeypatch.setattr(llm.json, 'loads', forbidden)
    with pytest.raises(ValueError, match='response exceeds its resource budget'):
        llm._proposal_text(wire, expected_model=MODEL)


@pytest.mark.parametrize('raw', [b'', '', bytearray(), None, 1, [], {}])
def test_invalid_wire_types_are_rejected(raw):
    with pytest.raises(ValueError, match='supported text proposal'):
        llm._proposal_text(raw)


def test_escaped_non_ascii_plan_keeps_full_text_budget():
    # Emoji uses two UTF-16 escape sequences in ASCII JSON; the envelope must
    # not impose a smaller accidental limit on otherwise valid multilingual plans.
    plan = deepcopy(PLAN)
    plan['steps'][0]['arguments']['text'] = '🎵' * 200000
    document = envelope()
    document['choices'][0]['message']['content'] = json.dumps(plan, ensure_ascii=False)
    raw = json.dumps(document, ensure_ascii=True).encode('ascii')
    assert len(raw) > 2 * 1024 * 1024
    proposal = llm.parse_local_proposal(llm._proposal_text(raw, expected_model=MODEL), Scope())
    assert proposal.steps[0].arguments['text'] == plan['steps'][0]['arguments']['text']
