"""Local model response boundary, without any model or network calls."""
import json

import pytest

from carr_library.assistant.llm import _proposal_text


CONTENT = json.dumps({'schema': 'carr-assistant-plan/1', 'summary': 'Огляд',
                      'steps': [{'tool': 'audio.plan', 'arguments': {'text': 'Привіт'}}]},
                     ensure_ascii=False)


def response(message=None, **choice_fields):
    return {'choices': [{'message': {'content': CONTENT} if message is None else message,
                         **choice_fields}]}


@pytest.mark.parametrize('document', [
    response(),
    response({'role': 'assistant', 'content': CONTENT}, index=0, finish_reason='stop'),
    response({'content': CONTENT, 'tool_calls': [], 'function_call': None, 'refusal': None}),
    response({'content': CONTENT, 'tool_calls': None, 'refusal': ''}),
])
def test_text_response_preserves_exact_proposal(document):
    assert _proposal_text(json.dumps(document, ensure_ascii=False).encode()) == CONTENT


@pytest.mark.parametrize('document', [
    response([]), response('message'), response(1),
    {'choices': {'0': {'message': {'content': CONTENT}}}},
    {'choices': [None]}, {'choices': []},
    {'choices': response()['choices'] * 2},
    response(index=1), response(index=False),
    response(finish_reason='length'), response(finish_reason='tool_calls'),
    response(finish_reason='content_filter'), response(finish_reason=None),
    response({'role': 'user', 'content': CONTENT}),
    response({'content': CONTENT, 'tool_calls': False}),
    response({'content': CONTENT, 'tool_calls': {}}),
    response({'content': CONTENT, 'tool_calls': [{'id': 'synthetic'}]}),
    response({'content': CONTENT, 'function_call': {'name': 'synthetic'}}),
    response({'content': CONTENT, 'refusal': 'Cannot comply'}),
    response({'content': []}), response({'content': None}),
    {**response(), 'error': {'message': 'Failed'}},
])
def test_ambiguous_or_incomplete_response_is_rejected(document):
    with pytest.raises(ValueError, match='supported text proposal'):
        _proposal_text(json.dumps(document, ensure_ascii=False))


@pytest.mark.parametrize('raw', [
    '{', 'null', '{"choices": [], "choices": []}',
    '{"choices": [], "extra": NaN}',
])
def test_invalid_json_response_is_rejected(raw):
    with pytest.raises(ValueError, match='supported text proposal'):
        _proposal_text(raw)
