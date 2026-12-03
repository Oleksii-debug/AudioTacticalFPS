"""Reject escaped unpaired UTF-16 surrogates, including ignored metadata."""
import json
from copy import deepcopy

import pytest
from carr_library.assistant import llm
from carr_library.assistant.models import Scope

MODEL = 'fixture-model'
PLAN = {'schema': 'carr-assistant-plan/1', 'summary': 'Огляд / Review',
        'steps': [{'tool': 'audio.plan', 'arguments': {'text': 'Привіт. Hello.'}}]}
CONTENT = json.dumps(PLAN, ensure_ascii=False)


def envelope():
    return {'object': 'chat.completion', 'model': MODEL,
            'choices': [{'index': 0, 'finish_reason': 'stop',
                         'message': {'role': 'assistant', 'content': CONTENT}}]}


def wire(value, kind):
    raw = json.dumps(value, ensure_ascii=True)
    return raw if kind is str else kind(raw.encode('ascii'))


@pytest.mark.parametrize('bad', ['\ud800', '\udfff', '\udc00\ud800'])
@pytest.mark.parametrize('kind', [str, bytes, bytearray])
@pytest.mark.parametrize('location', ['metadata-value', 'metadata-key', 'nested-array', 'reasoning', 'content'])
def test_escaped_surrogates_are_invalid_in_every_envelope_string(bad, kind, location):
    document = envelope()
    if location == 'metadata-value':
        document['usage'] = {'extra': bad}
    elif location == 'metadata-key':
        document['usage'] = {bad: 1}
    elif location == 'nested-array':
        document['usage'] = {'extra': [0, {'nested': [bad]}]}
    elif location == 'reasoning':
        document['choices'][0]['message']['reasoning_content'] = bad
    else:
        document['choices'][0]['message']['content'] = bad
    with pytest.raises(ValueError, match='supported text proposal'):
        llm._proposal_text(wire(document, kind), expected_model=MODEL)


@pytest.mark.parametrize('bad', ['\ud800', '\udfff'])
@pytest.mark.parametrize('location', ['summary', 'narration', 'argument-key', 'nested-array', 'clarification'])
def test_inner_plan_rejects_non_scalar_strings_at_json_boundary(bad, location):
    plan = deepcopy(PLAN)
    if location == 'summary':
        plan['summary'] = bad
    elif location == 'narration':
        plan['steps'][0]['arguments']['text'] = bad
    elif location == 'argument-key':
        plan['steps'][0]['arguments'][bad] = 1
    elif location == 'nested-array':
        plan['steps'][0]['arguments']['metadata'] = [0, [bad]]
    else:
        plan['summary'] = bad
        plan['steps'] = []
    raw = json.dumps(plan, ensure_ascii=True)
    with pytest.raises(ValueError, match='valid bounded JSON plan'):
        llm.parse_local_proposal(raw, Scope())


@pytest.mark.parametrize('kind', [str, bytes, bytearray])
@pytest.mark.parametrize('character', ['🎵', '\U00010000', '\U0010ffff', 'ї\u0301'])
def test_valid_unicode_scalars_and_paired_escapes_remain_exact(kind, character):
    plan = deepcopy(PLAN)
    plan['steps'][0]['arguments']['text'] = 'Голос ' + character
    document = envelope()
    document['usage'] = {character: [character, {'value': character}]}
    document['choices'][0]['message']['content'] = json.dumps(plan, ensure_ascii=True)
    proposal = llm.parse_local_proposal(llm._proposal_text(wire(document, kind), expected_model=MODEL), Scope())
    assert proposal.steps[0].arguments['text'] == plan['steps'][0]['arguments']['text']
