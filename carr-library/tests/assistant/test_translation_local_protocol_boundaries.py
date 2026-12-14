"""Pure local protocol regressions; no sockets or model inference."""
import json

import pytest

from carr_library.assistant.translation_local import (
    language, request, require_pair, response, validate_languages,
)


@pytest.mark.parametrize('code', ['auto', 'AUTO', 'Auto'])
def test_automatic_source_sentinel_is_not_a_declared_language(code):
    with pytest.raises(ValueError):
        language(code)
    with pytest.raises(ValueError):
        request('translation.text', {'q': 'Source', 'source': 'en', 'target': code})
    with pytest.raises(ValueError):
        request('translation.languages', {'target': code})
    with pytest.raises(ValueError):
        validate_languages([{'language': code, 'name': 'Automatic', 'targets': []}])
    with pytest.raises(ValueError):
        validate_languages([
            {'language': 'en', 'name': 'English', 'targets': [code]},
            {'language': code, 'name': 'Automatic', 'targets': []},
        ])
    raw = json.dumps({'translatedText': 'Result', 'detectedLanguage': {
        'language': code, 'confidence': 90}}).encode()
    with pytest.raises(ValueError):
        response(raw, 'translation.text', {'source': 'auto'}, maximum=1000)


@pytest.mark.parametrize('literal', ['9' * 400, '-' + '9' * 400, '1e999', '-1e999',
                                     'NaN', 'Infinity', '-Infinity', 'true', '101', '-0.1'])
def test_invalid_detection_confidence_is_a_validation_error(literal):
    raw = ('{"translatedText":"result","detectedLanguage":{"language":"en",'
           '"confidence":' + literal + '}}').encode()
    with pytest.raises(ValueError):
        response(raw, 'translation.text', {'source': 'auto'}, maximum=1000)


@pytest.mark.parametrize('confidence', [0, 100, 91.5])
@pytest.mark.parametrize('source,target,original,translated', [
    ('en', 'uk', 'Olena, 42: "bank" &amp; #title', 'Олена, 42: «банк» &amp; #title'),
    ('uk', 'en', 'Олена, 42: «берег» &amp; #назва', 'Olena, 42: "shore" &amp; #назва'),
])
def test_valid_bidirectional_fixture_retains_literal_and_exact_detected_source(
        confidence, source, target, original, translated):
    rows = [{'language': 'en', 'name': 'English', 'targets': ['uk']},
            {'language': 'uk', 'name': 'Ukrainian', 'targets': ['en']}]
    assert require_pair(rows, source, target) == rows
    assert require_pair(rows, 'auto', target, detected=source) == rows
    route, body, content_type = request('translation.text', {'q': original, 'target': target})
    assert route == '/translate' and content_type == 'application/json'
    assert body == {'q': original, 'source': 'auto', 'target': target, 'format': 'text'}
    raw = json.dumps({'translatedText': translated, 'detectedLanguage': {
        'language': source, 'confidence': confidence}}, ensure_ascii=False).encode()
    assert response(raw, 'translation.text', body, maximum=1000) == {
        'text': translated, 'detected_source': source}
    assert language('auto', auto=True) == 'auto'
    assert language('zh-Hant') == 'zh-Hant'


@pytest.mark.parametrize('code', ['AUTO', 'Auto'])
def test_auto_source_token_is_case_exact(code):
    with pytest.raises(ValueError):
        request('translation.text', {'q': 'Source', 'source': code, 'target': 'uk'})
