"""Synthetic native Qwen replies; no model inference or quality claim."""
import json
import pytest
from carr_library.assistant import translation_qwen as qwen


def discovery():
    return {'models': [{'name': qwen.MODEL, 'model': qwen.MODEL,
        'type': 'model', 'capabilities': ['completion'], 'details': {'format': 'gguf'}}],
        'object': 'list', 'data': [{'id': qwen.MODEL, 'object': 'model',
        'owned_by': 'llamacpp', 'meta': {'vocab_type': 2, 'n_ctx_train': 131072}}]}


def completion(source, target, original, translated):
    body = qwen.wire(original, source, target)
    return {'index': 0, 'content': json.dumps({'translation': translated}, ensure_ascii=False),
        'model': qwen.MODEL, 'prompt': body['prompt'], 'stop': True, 'stop_type': 'eos',
        'stopping_word': '', 'truncated': False, 'tokens_evaluated': 100, 'tokens_predicted': 80,
        'generation_settings': {'max_tokens': body['n_predict'], 'seed': body['seed'],
        'temperature': body['temperature'], 'top_k': body['top_k'], 'top_p': body['top_p'],
        'min_p': body['min_p'], 'repeat_penalty': body['repeat_penalty'],
        'ignore_eos': body['ignore_eos'], 'stream': body['stream'], 'stop': body['stop']}}


def encoded(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False).encode('ascii')


@pytest.mark.parametrize('bad', [b'1e309', b'-1e309', b'"\\ud800"', b'"\\udfff"',
    b'{"\\ud800": 1}', b'[1,{"nested":"\\ud800"}]', b'{"deep":[{"x":1e999}]}'])
@pytest.mark.parametrize('operation', ['languages', 'text'])
def test_invalid_unused_json_metadata_is_not_admitted(bad, operation):
    if operation == 'languages':
        value = discovery()
        value['data'][0]['meta']['extension'] = 'BAD_MARKER'
        kwargs = {'operation': operation}
    else:
        value = completion('en', 'uk', 'Keep QX-17.', 'Збережіть QX-17.')
        value['generation_settings']['extension'] = 'BAD_MARKER'
        kwargs = {'operation': operation, 'text': 'Keep QX-17.', 'source': 'en', 'target': 'uk'}
    raw = encoded(value).replace(b'"BAD_MARKER"', bad)
    with pytest.raises(ValueError):
        qwen.response(raw, **kwargs)


@pytest.mark.parametrize('vocab_type', [b'2.0', b'2e0'])
def test_tokenizer_enum_must_be_an_integer(vocab_type):
    value = discovery()
    value['data'][0]['meta']['vocab_type'] = 'BAD_MARKER'
    with pytest.raises(ValueError, match='tokenizer'):
        qwen.response(encoded(value).replace(b'"BAD_MARKER"', vocab_type), operation='languages')


@pytest.mark.parametrize('extension', [None, False, 2, 2.0, -0.5, 'Ґ🙂', {'nested': [1.5, {'🙂': 'Ї'}]}])
def test_valid_extensions_remain_compatible(extension):
    value = discovery()
    value['models'][0]['details']['extension'] = extension
    value['data'][0]['meta']['extension'] = extension
    assert qwen.response(encoded(value), operation='languages') == {'languages': qwen.languages()}
    for source, target, original, translated in [('en','uk','Keep QX-17.','Збережіть QX-17.'),
                                                 ('uk','en','Збережіть QX-17.','Keep QX-17.')]:
        value = completion(source, target, original, translated)
        value['generation_settings']['extension'] = extension
        assert qwen.response(encoded(value), operation='text', text=original, source=source, target=target) == {
            'text': translated, 'detected_source': None}


@pytest.mark.parametrize('raw', [b'NaN', b'Infinity', b'-Infinity', b'\xff', b'{"a":1,"a":2}',
    b'['*2000+b'0'+b']'*2000, b'', b' '* (qwen.MAX_RESPONSE+1)],
    ids=['nan', 'infinity', 'negative-infinity', 'invalid-utf8', 'duplicate-key',
         'deep-nesting', 'empty', 'oversized'])
def test_malformed_or_oversized_response_has_validation_error(raw):
    with pytest.raises(ValueError):
        qwen.response(raw, operation='languages')


@pytest.mark.parametrize('source,target,head,tail', [
    ('en', 'uk', 'Keep', 'Збережіть'),
    ('uk', 'en', 'Збережіть', 'Keep'),
])
@pytest.mark.parametrize('identifier', ['QX-17', 'A_B-09'])
@pytest.mark.parametrize('embedding', [
    'https://example.test/{}', 'folder/{}', '{}.pdf', '{}:detail',
    '{}?x=1', 'https://example.test?{}', '{}#fragment', '@{}', '{}\u200d', '{}\u0301',
    '{} / {}.pdf',
])
def test_standalone_qwen_identifier_cannot_be_replaced_by_embedded_match(
        source, target, head, tail, identifier, embedding):
    # The last case retains the total token count but moves one occurrence.
    original = f'{head} {identifier}.'
    if embedding.count('{}') == 2:
        original = f'{head} {identifier} and {identifier}.'
    translated = tail + ' ' + embedding.format(*([identifier] * embedding.count('{}')))
    value = completion(source, target, original, translated)
    with pytest.raises(ValueError, match='identifier'):
        qwen.response(encoded(value), operation='text', text=original, source=source, target=target)


@pytest.mark.parametrize('source,target', [('en', 'uk'), ('uk', 'en')])
@pytest.mark.parametrize('original,translated', [
    ('Keep QX-17.', 'Збережіть QX-17!'),
    ('Keep QX-17: yes.', 'Збережіть QX-17: так.'),
    ('Keep QX-17 and A_B-09.', 'Збережіть «A_B-09», «QX-17».'),
    ('Keep `QX-17`.', 'Збережіть (QX-17).'),
    ('Keep QX-17—yes.', 'Збережіть QX-17 — так.'),
    ('Keep QX-17 and QX-17.', 'Збережіть QX-17; QX-17.'),
    ('Keep folder/QX-17 and QX-17.', 'Збережіть QX-17 і folder/QX-17.'),
    ('Keep folder/QX-17.', 'Збережіть folder/QX-17.'),
    ('Keep QX-17\nA_B-09.', 'Збережіть A_B-09\tQX-17.'),
    ('Keep QX-17?', 'Збережіть [QX-17].'),
])
def test_qwen_identifier_prose_delimiters_and_existing_embedded_context_remain_accepted(
        source, target, original, translated):
    if source == 'uk':
        original, translated = translated, original
    value = completion(source, target, original, translated)
    assert qwen.response(encoded(value), operation='text', text=original, source=source, target=target) == {
        'text': translated, 'detected_source': None}
