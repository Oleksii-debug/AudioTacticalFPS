"""Pure local wire admission tests; no model, gateway or external service."""
import json
import pytest
from carr_library.assistant.translation_local import request, response, require_pair

ROWS = [dict(language='uk', name='Українська', targets=['en']),
        dict(language='en', name='English', targets=['uk']),
        dict(language='de', name='Deutsch', targets=[])]


def decode(raw, *, source='uk', operation='translation.text'):
    return response(raw, operation, {'source': source}, maximum=1000)


@pytest.mark.parametrize('operation', ['translation.unknown', 'translation.files', 'assistant.plan', None])
def test_response_requires_reviewed_operation(operation):
    with pytest.raises(ValueError):
        decode(b'{"translatedText":"text"}', operation=operation)


@pytest.mark.parametrize('encoding', ['utf-16', 'utf-16-le', 'utf-16-be', 'utf-32', 'utf-32-le', 'utf-32-be'])
@pytest.mark.parametrize('operation', ['translation.text', 'translation.languages'])
def test_non_utf8_http_json_rejected(encoding, operation):
    payload = ({'translatedText': 'Ґанок'} if operation == 'translation.text' else
               [dict(code='uk', name='Українська', targets=['en']),
                dict(code='en', name='English', targets=['uk'])])
    with pytest.raises(ValueError):
        decode(json.dumps(payload, ensure_ascii=False).encode(encoding), operation=operation)


@pytest.mark.parametrize('source', ['uk', 'en'])
def test_explicit_source_rejects_null_detection_receipt(source):
    with pytest.raises(ValueError):
        decode(b'{"translatedText":"text","detectedLanguage":null}', source=source)


@pytest.mark.parametrize('source,target,detected', [('uk','en','uk'), ('en','uk','en'), ('uk','en','de'), ('uk','en',[])])
def test_explicit_pair_cannot_accept_a_detection_receipt(source, target, detected):
    with pytest.raises(ValueError):
        require_pair(ROWS, source, target, detected=detected)


@pytest.mark.parametrize('source,target', [('uk','en'),('en','uk')])
@pytest.mark.parametrize('encoding', ['utf-8','utf-8-sig'])
def test_valid_wire_and_literal_unicode(source, target, encoding):
    original = 'Олена, 42: «замок» / “bank” &amp; **ґанок**\r\n'
    _, body, _ = request('translation.text', dict(q=original,source=source,target=target))
    require_pair(ROWS,source,target)
    raw = json.dumps({'translatedText':original},ensure_ascii=False).encode(encoding)
    assert response(raw,'translation.text',body,maximum=1000) == {'text':original,'detected_source':None}
    assert body['q'] == original


@pytest.mark.parametrize('detected,target', [('uk','en'),('en','uk')])
def test_valid_automatic_detection(detected,target):
    raw = json.dumps({'translatedText':'test','detectedLanguage':{'language':detected,'confidence':95}}).encode()
    result=decode(raw,source='auto')
    assert result['detected_source']==detected
    assert require_pair(ROWS,'auto',target,detected=detected)==ROWS


@pytest.mark.parametrize('source,target,detected', [('uk','de',None),('auto','de',None),('auto','en','de'),('auto','en','en')])
def test_directional_inventory_remains_closed(source,target,detected):
    with pytest.raises(ValueError):
        require_pair(ROWS,source,target,detected=detected)


@pytest.mark.parametrize('raw', [b'{"translatedText":"a","translatedText":"b"}', b'{"translatedText":"a","detectedLanguage":{"language":"uk","confidence":NaN}}'])
def test_duplicate_and_nonfinite_still_fail(raw):
    with pytest.raises(ValueError):
        decode(raw,source='auto')
