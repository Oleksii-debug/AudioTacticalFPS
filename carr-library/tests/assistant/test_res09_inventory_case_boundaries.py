"""Local inventory case ambiguity and malformed JSON admission, no inference."""
import json

import pytest

from carr_library.assistant.translation_local import request, response, require_pair, validate_languages


def row(code, *targets):
    return dict(language=code, name=code, targets=list(targets))


def wire(rows):
    return json.dumps([dict(code=r['language'], name=r['name'], targets=r['targets'])
                       for r in rows]).encode('utf-8')


@pytest.mark.parametrize('first,alias', [('en', 'EN'), ('uk', 'UK'), ('en-US', 'EN-us'),
                                         ('zh-Hant-TW', 'ZH-hant-tw')])
@pytest.mark.parametrize('reverse', [False, True])
def test_catalog_rejects_case_aliases(first, alias, reverse):
    rows = [row(first, alias), row(alias, first)]
    if reverse:
        rows.reverse()
    with pytest.raises(ValueError, match='Duplicate local translation language'):
        validate_languages(rows)
    with pytest.raises(ValueError, match='Duplicate local translation language'):
        response(wire(rows), 'translation.languages', {}, maximum=1000)


@pytest.mark.parametrize('source,target', [('en','EN'), ('EN','en'), ('auto','en'), ('auto','EN')])
def test_case_aliases_cannot_create_a_direction(source, target):
    with pytest.raises(ValueError):
        require_pair([row('en','EN'), row('EN','en')], source, target)


@pytest.mark.parametrize('targets', [('en','EN'), ('en-US','EN-us')])
def test_case_duplicate_targets_rejected_before_target_resolution(targets):
    with pytest.raises(ValueError, match='Duplicate local translation target'):
        validate_languages([row('uk',*targets), row(targets[0])])


@pytest.mark.parametrize('operation', ['translation.languages','translation.text'])
def test_deep_malformed_json_is_protocol_error(operation):
    depth = 10000
    raw = b'[' * depth + b'0' + b']' * depth
    # The parser's native recursion limit varies by Python version. Either
    # a bounded parser failure or a schema rejection is a protocol ValueError.
    with pytest.raises(ValueError):
        response(raw, operation, {'source':'uk'}, maximum=1000)


@pytest.mark.parametrize('source,target', [('uk','en-US'), ('en-US','uk'), ('zh-Hant','zh-Hans')])
def test_unique_mixed_case_and_distinct_subtags_preserved(source, target):
    rows = [row(source,target), row(target,source)]
    assert validate_languages(rows) is rows
    assert response(wire(rows),'translation.languages',{},maximum=1000) == {'languages':rows}
    assert require_pair(rows,source,target) is rows
    _, body, _ = request('translation.text', {'q':'Олена 17 &amp; QX-17','source':source,'target':target})
    assert (body['source'],body['target']) == (source,target)


@pytest.mark.parametrize('source,target', [('UK','en-US'), ('uk','en-us'), ('auto','en-us')])
def test_no_silent_rewriting_of_exact_wire_tags(source,target):
    with pytest.raises(ValueError):
        require_pair([row('uk','en-US'),row('en-US','uk')],source,target)


def test_nested_brackets_inside_text_are_not_json_nesting():
    value = '[' * 1200 + 'Олена' + ']' * 1200
    raw = json.dumps({'translatedText':value},ensure_ascii=False).encode()
    assert response(raw,'translation.text',{'source':'en'},maximum=3000)['text'] == value


def test_auto_detected_tag_must_match_exact_inventory():
    rows=[row('uk','en-US'),row('en-US','uk')]
    assert require_pair(rows,'auto','uk',detected='en-US') is rows
    with pytest.raises(ValueError):
        require_pair(rows,'auto','uk',detected='en-us')


@pytest.mark.parametrize('operation', ['translation.languages','translation.text'])
def test_decoder_recursion_error_mapped_to_protocol_failure(monkeypatch, operation):
    def exhausted(*args, **kwargs):
        raise RecursionError('decoder limit')
    monkeypatch.setattr(json, 'loads', exhausted)
    with pytest.raises(ValueError, match='nesting') as exc:
        response(b'[]', operation, {'source':'uk'}, maximum=1000)
    assert isinstance(exc.value.__cause__, RecursionError)
