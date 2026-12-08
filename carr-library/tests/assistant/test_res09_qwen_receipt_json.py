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


def _depth_extension(depth, kind):
    if kind == 'array':
        return b'[' * depth + b'0' + b']' * depth
    if kind == 'object':
        return b'{"x":' * depth + b'0' + b'}' * depth
    prefix = [b'[' if index % 2 else b'{"x":' for index in range(depth)]
    suffix = [b']' if index % 2 else b'}' for index in range(depth)]
    return b''.join(prefix) + b'0' + b''.join(reversed(suffix))


def _depth_fixture(operation):
    if operation == 'languages':
        value = discovery()
        value['data'][0]['meta']['extension'] = 'BAD_MARKER'
        return value, {'operation': operation}, 4, {'languages': qwen.languages()}
    source, target = ('en', 'uk') if operation == 'en-uk' else ('uk', 'en')
    original, translated = ('Keep QX-17.', 'Збережіть QX-17.') if source == 'en' else (
        'Збережіть QX-17.', 'Keep QX-17.')
    value = completion(source, target, original, translated)
    value['generation_settings']['extension'] = 'BAD_MARKER'
    return value, {'operation': 'text', 'text': original, 'source': source, 'target': target}, 2, {
        'text': translated, 'detected_source': None}


@pytest.mark.parametrize('operation', ['languages', 'en-uk', 'uk-en'])
@pytest.mark.parametrize('kind', ['array', 'object', 'mixed'])
@pytest.mark.parametrize('over', [1, 2, 2000])
def test_deep_valid_json_extension_refused_before_admission(operation, kind, over):
    value, kwargs, parent_depth, _ = _depth_fixture(operation)
    raw = encoded(value).replace(b'"BAD_MARKER"',
        _depth_extension(64 - parent_depth + over, kind))
    with pytest.raises(ValueError, match='JSON nesting allowance'):
        qwen.response(raw, **kwargs)


@pytest.mark.parametrize('operation', ['languages', 'en-uk', 'uk-en'])
@pytest.mark.parametrize('kind', ['array', 'object', 'mixed'])
@pytest.mark.parametrize('under', [0, 1])
def test_json_depth_boundary_preserves_valid_extensions(operation, kind, under):
    value, kwargs, parent_depth, expected = _depth_fixture(operation)
    raw = encoded(value).replace(b'"BAD_MARKER"',
        _depth_extension(64 - parent_depth - under, kind))
    assert qwen.response(raw, **kwargs) == expected


@pytest.mark.parametrize('operation', ['languages', 'en-uk', 'uk-en'])
@pytest.mark.parametrize('literal', ['[' * 2000, '}' * 2000, '{[\\"' * 200,
    '\\' * 100 + '[' * 200, 'Ґ🙂[]{}', '"' + '[' * 100, '\\u005b' * 100])
def test_json_quoted_brackets_do_not_count_toward_depth(operation, literal):
    value, kwargs, _, expected = _depth_fixture(operation)
    raw = encoded(value).replace(b'"BAD_MARKER"', encoded(literal))
    assert qwen.response(raw, **kwargs) == expected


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


def admit(source, target, original, translated):
    value = completion(source, target, original, translated)
    return qwen.response(encoded(value), operation='text', text=original, source=source, target=target)

DIRECTIONS = [('en', 'uk', 'Read ', 'Прочитайте '), ('uk', 'en', 'Прочитайте ', 'Read ')]
URL = 'https://example.org/docs?a=42&lang=en#part'


@pytest.mark.parametrize('source,target,src,dst', DIRECTIONS)
@pytest.mark.parametrize('bad', ['', 'https://other.example/docs?a=42&lang=en#part',
    'http://example.org/docs?a=42&lang=en#part', 'https://example.org/other?a=42&lang=en#part',
    'https://example.org/docs?a=43&lang=en#part', 'https://example.org/docs?a=42&lang=uk#part',
    'https://example.org/docs?a=42&lang=en#other', URL + '/extra', URL + '\u200b',
    URL + 'ї', URL + '\\extra', URL + "'suffix", URL + ' ' + URL, 'prefix' + URL])
def test_changed_dropped_duplicated_or_embedded_url_rejected(source, target, src, dst, bad):
    with pytest.raises(ValueError, match='URL'):
        admit(source, target, src + URL + '.', dst + bad + '.')


@pytest.mark.parametrize('source,target,src,dst', DIRECTIONS)
def test_invented_url_rejected(source, target, src, dst):
    with pytest.raises(ValueError, match='URL'):
        admit(source, target, src + '42.', dst + '42. ' + URL)


@pytest.mark.parametrize('source,target,src,dst', DIRECTIONS)
def test_exact_url_multiplicity_rejected(source, target, src, dst):
    with pytest.raises(ValueError, match='URL'):
        admit(source, target, src + URL + ' ' + URL, dst + URL)


@pytest.mark.parametrize('source,target,src,dst', DIRECTIONS)
@pytest.mark.parametrize('before,after', [(URL + '.', URL + '!'), ('(' + URL + ').', '«' + URL + '»'),
    ('https://example.org/x(foo).', '(https://example.org/x(foo)).'),
    ('https://[::1]:8080/x.', '«https://[::1]:8080/x»'),
    ('<https://example.org/a.>', '<https://example.org/a.>'),
    ('"https://example.org/a?"', '«https://example.org/a?»'),
    ('https://example.org/їжак', 'https://example.org/їжак'),
    ('HTTPS://example.org/A%20B', 'HTTPS://example.org/A%20B'),
    ("'https://example.org/a?'", '«https://example.org/a?»'),
    ('`https://example.org/a.`', '<https://example.org/a.>'),
    (URL + ' http://example.net/', 'http://example.net/ ' + URL),
    (URL + ' ' + URL, URL + ' ' + URL), ('42.', '42!')])
def test_exact_urls_accept_prose_punctuation_order_and_unicode(source, target, src, dst, before, after):
    translated = dst + after
    assert admit(source, target, src + before, translated) == {'text': translated, 'detected_source': None}


@pytest.mark.parametrize('source,target,src,dst', DIRECTIONS)
@pytest.mark.parametrize('before,after', [('<https://example.org/a.>', '<https://example.org/a>'),
    ('"https://example.org/a?"', '«https://example.org/a»'),
    ('https://example.org/x(foo)', 'https://example.org/x(foo'),
    ('https://example.org/A%20B', 'https://example.org/A%20b'),
    ('`https://example.org/a.`', '`https://example.org/a`'),
    ("'https://example.org/a?'", "'https://example.org/a'")])
def test_exact_url_internal_punctuation_and_percent_encoding(source, target, src, dst, before, after):
    with pytest.raises(ValueError, match='URL'):
        admit(source, target, src + before, dst + after)


@pytest.mark.parametrize('source,target,original', [
    ('en', 'uk', 'Olena read 42 books.'),
    ('uk', 'en', 'Олена прочитала 42 книжки.'),
])
@pytest.mark.parametrize('translated', ['...', '—', '🙂', '\u200b', '\u2060', '42',
                                       '42, 17', 'Ⅻ', '42\u200d'])
def test_nonempty_qwen_result_cannot_erase_all_source_letters(
        source, target, original, translated):
    with pytest.raises(ValueError, match='erased all source lexical content'):
        admit(source, target, original, translated)


@pytest.mark.parametrize('source,target', [('en', 'uk'), ('uk', 'en')])
@pytest.mark.parametrize('translated', ['…', '🙂', '\u200b', '−'])
def test_numeric_source_cannot_be_replaced_by_non_alphanumeric_symbols(
        source, target, translated):
    with pytest.raises(ValueError, match='erased all source lexical content'):
        admit(source, target, '42', translated)


@pytest.mark.parametrize('source,target,original,translated', [
    ('en', 'uk', '42', 'сорок два'),
    ('uk', 'en', '42', 'forty-two'),
    ('en', 'uk', '1.25', '1,25'),
    ('uk', 'en', '1,25', '1.25'),
    ('en', 'uk', 'Olena', 'Олена'),
    ('uk', 'en', 'Олена', 'Olena'),
    ('en', 'uk', '🙂', '🙂'),
    ('uk', 'en', '—', '—'),
    ('en', 'uk', '...', '…'),
    ('uk', 'en', '§', 'section'),
    ('en', 'uk', '42 books', '42 книжки'),
    ('uk', 'en', '42 книжки', '42 books'),
])
def test_lexical_guard_keeps_numeric_localization_and_symbol_only_input(
        source, target, original, translated):
    assert admit(source, target, original, translated) == {
        'text': translated, 'detected_source': None}


@pytest.mark.parametrize('source,target', [('en', 'uk'), ('uk', 'en')])
@pytest.mark.parametrize('original,translated', [
    ('42', '17'), ('-42', '42'), ('42', '−42'),
    ('1.25', '1,26'), ('1,25', '1.26'), ('0.01', '0'),
    ('+12', '13.0'), ('999999999999999999999999', '999999999999999999999998'),
    ('0.0001', '0.0002'), ('−0.5', '0.5'),
])
def test_unambiguous_scalar_value_cannot_change(source, target, original, translated):
    with pytest.raises(ValueError, match='changed an unambiguous numeric value'):
        admit(source, target, original, translated)


@pytest.mark.parametrize('source,target', [('en', 'uk'), ('uk', 'en')])
@pytest.mark.parametrize('original,translated', [
    ('42', '+42.0'), ('1.25', '1,2500'), ('−1,2', '-1.20'),
    ('-0', '0.00'), ('0.5', '0,50'), (' 42 ', '42'),
    ('1,000', '1000'), ('0012', '12'), ('42', 'forty-two'),
    ('42', 'сорок два'), ('1 000', '1,000'),
    ('999999999999999999999999', '999999999999999999999999.0'),
])
def test_scalar_guard_preserves_localization_and_ambiguous_forms(source, target, original, translated):
    assert admit(source, target, original, translated) == {
        'text': translated, 'detected_source': None}


@pytest.mark.parametrize('source,target,src,dst', DIRECTIONS)
@pytest.mark.parametrize('literal', ['QX-17', 'A_B-09', URL, URL + ' QX-17',
                                     '<https://example.org/a.>', 'QX-17 QX-17'])
def test_protected_literal_alone_cannot_mask_total_prose_loss(source, target, src, dst, literal):
    with pytest.raises(ValueError, match='erased all prose outside protected literals'):
        admit(source, target, src + literal, literal + ' 42!')


@pytest.mark.parametrize('source,target,src,dst', DIRECTIONS)
@pytest.mark.parametrize('literal', ['QX-17', 'A_B-09', URL, URL + ' QX-17',
                                     '<https://example.org/a.>', 'QX-17 QX-17'])
def test_protected_literal_only_input_and_translated_prose_remain_accepted(source, target, src, dst, literal):
    for original, translated in [(literal, literal), (src + literal, dst + literal)]:
        assert admit(source, target, original, translated) == {
            'text': translated, 'detected_source': None}


@pytest.mark.parametrize('source,target,original,translated', [
    ('en', 'uk', 'Number 42', '№42'),
    ('en', 'uk', 'No. 0042', '№ 0042'),
    ('uk', 'en', 'Номер 42', '#42'),
    ('uk', 'en', 'номер 0042', '# 0042'),
    ('en', 'uk', 'QX-17 and A_B-09.', 'QX-17, A_B-09.'),
    ('uk', 'en', 'QX-17 і A_B-09', 'QX-17, A_B-09'),
    ('uk', 'en', 'QX-17 й A_B-09', 'QX-17,A_B-09'),
    ('uk', 'en', 'QX-17 та A_B-09.', 'QX-17, A_B-09'),
])
def test_exact_symbolic_rewrites_are_not_total_prose_loss(source, target, original, translated):
    assert admit(source, target, original, translated) == {
        'text': translated, 'detected_source': None}


@pytest.mark.parametrize('source,target,original,translated', [
    ('en', 'uk', 'Number 42', '№17'),
    ('uk', 'en', 'Номер 0042', '#42'),
    ('en', 'uk', 'Not number 42', '№42'),
    ('uk', 'en', 'Не номер 42', '#42'),
    ('en', 'uk', 'Number 42', '42'),
    ('uk', 'en', 'Номер 42', '42'),
    ('en', 'uk', 'QX-17 or A_B-09', 'QX-17, A_B-09'),
    ('uk', 'en', 'QX-17 або A_B-09', 'QX-17, A_B-09'),
    ('en', 'uk', 'Not QX-17 and A_B-09', 'QX-17, A_B-09'),
    ('uk', 'en', 'Не QX-17 та A_B-09', 'QX-17, A_B-09'),
    ('en', 'uk', 'QX-17 and A_B-09', 'A_B-09, QX-17'),
    ('uk', 'en', 'QX-17 і A_B-09', 'QX-17, A_B-09 42'),
])
def test_symbolic_exception_cannot_hide_other_prose_or_modified_label(source, target, original, translated):
    with pytest.raises(ValueError, match='erased all (source lexical content|prose outside protected literals)'):
        admit(source, target, original, translated)


@pytest.mark.parametrize('source,target', [('en', 'uk'), ('uk', 'en')])
@pytest.mark.parametrize('original,translated', [
    ('42.', '17.'), ('42', '17!'), ('42?', '17'),
    ('1.25.', '1,26.'), ('−42!', '42?'), ('0.01?', '0.02!'),
])
def test_sentence_terminator_does_not_hide_changed_scalar(source, target, original, translated):
    with pytest.raises(ValueError, match='changed an unambiguous numeric value'):
        admit(source, target, original, translated)


@pytest.mark.parametrize('source,target', [('en', 'uk'), ('uk', 'en')])
@pytest.mark.parametrize('original,translated', [
    ('42.', '42!'), ('42?', '42'), ('1.25.', '1,2500!'),
    ('−42!', '-42.0?'), ('1,000.', '1000!'),
])
def test_sentence_terminator_preserves_equal_and_ambiguous_scalar(source, target, original, translated):
    assert admit(source, target, original, translated) == {
        'text': translated, 'detected_source': None}


@pytest.mark.parametrize('source,target', [('en', 'uk'), ('uk', 'en')])
@pytest.mark.parametrize('original,translated', [
    ('42', '1,000'), ('1.000', '42'), ('1,000', '2,000'),
    ('−1,250', '1.250'), ('1.234?', '1.235!'), ('0.001', '2'),
    # Historical 0.001 -> 1 acceptance was a thousandfold false positive.
    ('0.001', '1'), ('0.000', '1'), ('1.2', '1,300'), ('999999999999999999999999', '1,000'),
    ('42.', '-42,000!'), ('12,345', '12.346'), ('1,010', '1.011'),
])
def test_disjoint_numeric_interpretations_rejected(source, target, original, translated):
    with pytest.raises(ValueError, match='changed an unambiguous numeric value'):
        admit(source, target, original, translated)


@pytest.mark.parametrize('source,target', [('en', 'uk'), ('uk', 'en')])
@pytest.mark.parametrize('original,translated', [
    ('1,000', '1000'), ('1000', '1.000'), ('1,000', '1'), ('1.000', '1,0'),
    ('−1,250', '-1.25'), ('-1,250', '−1250'), ('1.234?', '1,234!'),
    ('0.000', '-0'), ('1,000', '1000.000'),
    ('1234.567', '1234567'), ('0012', '12'), ('1 000', '1,000'),
    ('1,000', 'one thousand'), ('1,000', 'тисяча'), ('1.250', '1,25'),
    ('42', '+42.0'), ('-0', '0.00'), ('0.5', '0,50'), ('42.', '42!'),
])
def test_possible_equivalents_and_unparsed_forms_accepted(source, target, original, translated):
    assert admit(source, target, original, translated) == {
        'text': translated, 'detected_source': None}


@pytest.mark.parametrize('source,target,original,translated', [
    ('en', 'uk', 'Number 42', 'Номер 43'),
    ('uk', 'en', 'Номер 42', 'Number 43'),
    ('en', 'uk', 'No. 0042', 'Номер 42'),
    ('uk', 'en', 'Номер 0042', 'No. 42'),
    ('en', 'uk', '#42', '№43'),
    ('uk', 'en', '№42', '#43'),
    ('en', 'uk', '#0042', 'Номер 42'),
    ('uk', 'en', '№0042', 'No. 42'),
    ('en', 'uk', 'Number 42?', 'Номер 43?'),
    ('uk', 'en', 'Номер 42!', 'Number 43!'),
    ('en', 'uk', '#42.', '№43.'),
    ('uk', 'en', '№42.', '#43.'),
])
def test_complete_numbered_label_cannot_change_exact_digits(source, target, original, translated):
    with pytest.raises(ValueError, match='changed an exact numbered label'):
        admit(source, target, original, translated)


@pytest.mark.parametrize('source,target,original,translated', [
    ('en', 'uk', 'Number 42', 'Номер 42'),
    ('uk', 'en', 'Номер 42', 'No. 42'),
    ('en', 'uk', 'No. 0042.', '№0042.'),
    ('uk', 'en', 'Номер 0042.', '#0042.'),
    ('en', 'uk', 'Number 42?', '№42?'),
    ('uk', 'en', 'Номер 42!', '#42!'),
    ('en', 'uk', '#42', '№42'),
    ('uk', 'en', '№42', '#42'),
    ('en', 'uk', '#0042', 'Номер 0042'),
    ('uk', 'en', '№0042', 'Number 0042'),
    ('en', 'uk', ' Number 42 ', 'номер 42'),
    ('uk', 'en', 'номер 42', 'NUMBER 42'),
    ('en', 'uk', 'Number forty-two', 'Номер сорок два'),
    ('uk', 'en', 'Номер сорок два', 'Number forty-two'),
    ('en', 'uk', 'Not number 42', 'Не номер 42'),
    ('uk', 'en', 'Не номер 42', 'Not number 42'),
])
def test_complete_numbered_label_preserves_exact_and_nonnumeric_prose(source, target, original, translated):
    assert admit(source, target, original, translated) == {
        'text': translated, 'detected_source': None}


@pytest.mark.parametrize('source,target,original,translated', [
    ('en', 'uk', 'Not number 42.', '№42.'),
    ('uk', 'en', 'Не номер 42.', '#42.'),
    ('en', 'uk', 'Number 42?', '№42'),
    ('uk', 'en', 'Номер 42?', '#42'),
])
def test_numbered_label_exception_does_not_remove_negation_or_question(source, target, original, translated):
    with pytest.raises(ValueError, match='erased all source lexical content'):
        admit(source, target, original, translated)


@pytest.mark.parametrize('source,target', [('en', 'uk'), ('uk', 'en')])
@pytest.mark.parametrize('original,translated', [
    ('1 000', '2 000'), ('1\u00a0000', '2000'), ('1000', '2\u202f000'),
    ('1,234.56', '1,234.57'), ('1.234,56', '1.234,57'),
    ('−1 234,56', '1,234.56'), ('1 234 567', '1 234 568'),
    ('1,234,567', '1.234.568'), ('1.234.567', '1234568'),
    ('1\u202f234\u202f567,001', '1234567.002'),
    ('999,999,999,999,999,999', '999999999999999998'),
    ('1,234.000', '1234000'), ('1 234,567', '1234567'),
    ('1,234,567?', '1.234.568!'), ('42', '1,000,000'),
    ('1\u00a0234.00', '1235'),
])
def test_grouped_numeric_values_cannot_change(source, target, original, translated):
    with pytest.raises(ValueError, match='changed an unambiguous numeric value'):
        admit(source, target, original, translated)


@pytest.mark.parametrize('source,target', [('en', 'uk'), ('uk', 'en')])
@pytest.mark.parametrize('original,translated', [
    ('1 000', '1000'), ('1\u00a0000', '1,000'), ('1000', '1\u202f000'),
    ('1,234.56', '1.234,56'), ('1.234,56', '1234.5600'),
    ('−1 234,56', '-1,234.56'), ('1 234 567', '1,234,567'),
    ('1,234,567', '1.234.567'), ('1.234.567', '1234567'),
    ('1\u202f234\u202f567,001', '1234567.0010'),
    ('999,999,999,999,999,999', '999999999999999999'),
    ('1,234.000', '1234'), ('1 234,567', '1234.567'),
    ('1,234,567?', '1.234.567!'), ('1,000,000', '1000000'),
    ('1\u00a0234.00', '1234'), ('1,000', '1'), ('1.000', '1000'),
    ('1 000', 'one thousand'), ('1 000', 'тисяча'),
])
def test_grouped_numeric_values_keep_exact_localization(source, target, original, translated):
    assert admit(source, target, original, translated) == {
        'text': translated, 'detected_source': None}


@pytest.mark.parametrize('source,target', [('en', 'uk'), ('uk', 'en')])
@pytest.mark.parametrize('original', [
    '1 00', '1,23,456', '1,234 567', '1.234.56', '01 000',
    '1\u00a0234 567', '1234 567', '1\t000', '1\n000',
])
def test_grouped_numeric_guard_does_not_infer_malformed_formats(source, target, original):
    assert admit(source, target, original, '42') == {
        'text': '42', 'detected_source': None}


@pytest.mark.parametrize('source,target', [('en', 'uk'), ('uk', 'en')])
@pytest.mark.parametrize('original,translated', [
    ('0.001', '1'), ('0,123', '123'), ('0.999', '999'), ('0,010', '10'),
    ('−0.123', '-123'), ('+0,250', '+250'), ('-0,001', '−1'),
    ('0.001?', '1.000!'), ('0.123', '123.000'), ('0.100', '100'),
])
@pytest.mark.parametrize('reverse', [False, True])
def test_zero_integer_part_cannot_be_a_thousands_group(source, target, original, translated, reverse):
    if reverse:
        original, translated = translated, original
    with pytest.raises(ValueError, match='changed an unambiguous numeric value'):
        admit(source, target, original, translated)


@pytest.mark.parametrize('source,target', [('en', 'uk'), ('uk', 'en')])
@pytest.mark.parametrize('original,translated', [
    ('0.001', '0,001'), ('0,123', '0.1230'), ('0.000', '0'),
    ('−0.123', '-0,1230'), ('+0,250', '0.25'), ('-0,001', '−0.001'),
    ('0.001?', '0,001!'), ('1,000', '1000'), ('1.000', '1'),
    ('1234.567', '1234567'), ('1,234.000', '1234'), ('1 000', '1000'),
])
@pytest.mark.parametrize('reverse', [False, True])
def test_zero_fraction_preserves_equal_values_and_nonzero_ambiguity(source, target, original, translated, reverse):
    if reverse:
        original, translated = translated, original
    assert admit(source, target, original, translated) == {
        'text': translated, 'detected_source': None}
