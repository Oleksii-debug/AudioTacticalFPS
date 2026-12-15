"""Selected-image admission and protocol contracts; no model or vendor call."""
from base64 import b64decode
from dataclasses import FrozenInstanceError, replace
from hashlib import sha256
from io import BytesIO
import json
from types import SimpleNamespace

from PIL import Image
import pytest

from carr_library import provider_capabilities as catalog
from carr_library import provider_ocr as media
from carr_library.provider_ocr import (
    MAX_OCR_IMAGE, MAX_OCR_RESPONSE, OCR_INSTRUCTION, OcrRequest,
    build_ocr_request, decode_ocr_response,
)
from carr_library.providers import (BudgetLedger, JobApproval, ProviderError,
    ProviderGateway, ProviderProfile, ProviderRequest)


def picture(format='PNG', size=(4, 3)):
    target = BytesIO()
    with Image.new('RGB', size, 'white') as image:
        image.save(target, format=format)
    return target.getvalue()


def ocr_profile():
    return ProviderProfile('image-account', 'Selected vision model', 'openai-compatible',
        'http://127.0.0.1:8123/v1', 'user-vision-model', ('ocr',), local=True)


def reply(text='Visible text. Український оригінал.'):
    return {'choices': [{'finish_reason': 'stop',
                         'message': {'role': 'assistant', 'content': text}}]}


def encoded(value):
    return json.dumps(value, ensure_ascii=False).encode('utf-8')


def test_selected_snapshot_is_frozen_hash_bound_and_never_reread(tmp_path):
    source = tmp_path / 'приватна-сторінка.png'
    original = picture()
    source.write_bytes(original)
    request = OcrRequest.from_path(source)
    before = request.fingerprint(ocr_profile())
    source.write_bytes(b'changed after selection')
    assert request.data == original and request.size_bytes == len(original)
    assert request.image_sha256 == sha256(original).hexdigest()
    assert request.fingerprint(ocr_profile()) == before
    assert str(source).encode() not in build_ocr_request(ocr_profile(), request)[1]
    with pytest.raises(FrozenInstanceError):
        request.data = b'changed'


def test_every_selected_image_semantic_and_profile_changes_the_request_hash():
    request = OcrRequest('image.png', 'image/png', picture())
    original = request.fingerprint(ocr_profile())
    assert len({replace(request, detail=level).fingerprint(ocr_profile())
                for level in media.OCR_DETAIL_LEVELS}) == len(media.OCR_DETAIL_LEVELS)
    for changed in (replace(request, filename='another.png'),
                    replace(request, data=picture(size=(5, 3)))):
        assert changed.fingerprint(ocr_profile()) != original
    assert request.fingerprint(replace(ocr_profile(), id='another-account')) != original
    assert request.fingerprint(replace(ocr_profile(), model='another-vision-model')) != original


@pytest.mark.parametrize('bad_detail', [True, None, 1, '', 'automatic', [], {}])
def test_image_detail_requires_a_supported_literal(bad_detail):
    with pytest.raises(ProviderError):
        OcrRequest('image.png', 'image/png', picture(), detail=bad_detail)


@pytest.mark.parametrize('filename,mime,data', [
    ('../private.png', 'image/png', b'x'), ('image.png', 'image/jpeg', b'x'),
    ('image.gif', 'image/gif', b'x'), ('image.png', 'image/png', b''),
    ('image.png', 'image/png', bytearray(b'x')),
])
def test_image_input_identity_format_and_immutability_are_required(filename, mime, data):
    with pytest.raises(ProviderError):
        OcrRequest(filename, mime, data)


@pytest.mark.parametrize('local', [False, True])
def test_image_manifest_is_actual_passive_private_and_matches_current_request_contract(local, monkeypatch):
    from carr_library import providers
    profile = ProviderProfile('vision', 'Selected vision', 'openai-compatible',
        'http://127.0.0.1:8123/v1' if local else 'https://example.com/v1',
        'selected-vision-model', ('ocr',), credential_ref='url-api-' + 'a' * 32, local=local)
    def forbidden(*args, **kwargs):
        raise AssertionError('Passive metadata performed active work')
    for name in ('ProfileStore', 'BudgetLedger', 'WindowsCredentialVault', 'DirectTransport'):
        monkeypatch.setattr(providers, name, forbidden)
    monkeypatch.setattr(providers.socket, 'getaddrinfo', forbidden)
    monkeypatch.setattr(media.OcrRequest, '__post_init__', forbidden)
    record = catalog.capability_record(profile, 'ocr')
    assert 'ocr' in catalog.supported_capabilities()
    assert record['operations'][0]['route'] == '/chat/completions'
    assert record['operations'][0]['request_schema']['validator'] == 'carr_library.provider_ocr.OcrRequest'
    assert record['limits']['request_bytes'] == media.MAX_OCR_REQUEST
    assert record['limits']['image_bytes'] == media.MAX_OCR_IMAGE
    assert record['limits']['image_pixels'] == media.MAX_OCR_PIXELS
    assert record['limits']['image_dimension'] == media.MAX_OCR_DIMENSION
    assert record['limits']['response_bytes'] == media.MAX_OCR_RESPONSE
    assert record['parameters']['detail']['allowed_client_values'] == list(media.OCR_DETAIL_LEVELS)
    assert record['parameters']['instruction']['fixed'] == media.OCR_INSTRUCTION
    assert record['languages']['supported'] is None
    assert record['operations'][0]['response']['text_is_unverified_derivative'] is True
    assert record['authorization']['manifest_grants_permission'] is False
    assert record['cost']['price'] is None and not record['cost']['free_service_claim']
    raw = json.dumps(record, ensure_ascii=False, allow_nan=False)
    assert profile.credential_ref not in raw and 'credential_ref' not in raw
    record['parameters']['detail']['allowed_client_values'].clear()
    assert catalog.manifest_for(profile, 'ocr')['parameters']['detail']['allowed_client_values']


def test_registered_image_profile_does_not_change_existing_audio_or_prompt_protocols():
    from carr_library import providers
    from carr_library.provider_audio import AUDIO_CAPABILITIES, ProviderAudioRequest
    assert providers.ProviderAudioRequest is ProviderAudioRequest
    assert AUDIO_CAPABILITIES == {'voice_cloning', 'transcription'}
    assert not {'stt', 'voice_clone'} & providers.CAPABILITIES
    with pytest.raises(ProviderError):
        ProviderRequest('ocr', 'A text prompt cannot impersonate an image')
    for capabilities in (('llm', 'ocr'), ('transcription', 'ocr')):
        with pytest.raises(ProviderError, match='dedicated'):
            replace(ocr_profile(), capabilities=capabilities)
    remote_llm = replace(ocr_profile(), capabilities=('llm',), local=False,
                         endpoint='https://example.com/v1')
    assert providers._response_budget(remote_llm, '/chat/completions') == providers.MAX_RESPONSE
    assert providers._response_budget(ocr_profile(), '/chat/completions') == media.MAX_OCR_RESPONSE


@pytest.mark.parametrize('secret_text', ['private-key', 'private&#45;key', 'private&amp;#45;key'])
def test_image_response_rejects_secret_reflection_in_non_text_metadata(secret_text):
    with pytest.raises(ProviderError) as error:
        decode_ocr_response(encoded(dict(reply(), metadata={'nested': secret_text})), secret='private-key')
    assert secret_text not in str(error.value)


@pytest.mark.parametrize('raw', [b'{"choices":[],"choices":[]}', b'{"choices":[],"metadata":NaN}',
    b'\xff', b' ' * (MAX_OCR_RESPONSE + 1)],
    ids=['duplicate-key', 'non-finite-number', 'invalid-utf8', 'response-too-large'])
def test_image_response_refuses_ambiguous_or_excessive_json(raw):
    with pytest.raises(ProviderError):
        decode_ocr_response(raw)


@pytest.mark.parametrize('format,filename,mime', [('PNG', 'приватна.png', 'image/png'), ('JPEG', 'private.jpg', 'image/jpeg')])
def test_ocr_wire_has_one_exact_image_fixed_extraction_instruction_and_selected_model(format, filename, mime):
    request = OcrRequest(filename, mime, picture(format))
    route, raw, content_type = build_ocr_request(ocr_profile(), request)
    assert route == '/chat/completions' and content_type == 'application/json'
    body = json.loads(raw)
    assert body['model'] == 'user-vision-model' and body['stream'] is False
    assert len(body['messages']) == 1 and body['messages'][0]['role'] == 'user'
    text, image = body['messages'][0]['content']
    assert text == {'type': 'text', 'text': OCR_INSTRUCTION}
    assert image['type'] == 'image_url' and image['image_url']['detail'] == 'auto'
    prefix, data = image['image_url']['url'].split(',', 1)
    assert prefix == 'data:' + mime + ';base64'
    assert b64decode(data, validate=True) == request.data
    assert filename.encode() not in raw


@pytest.mark.parametrize('kind', ['corrupt', 'mime', 'animated', 'byte-budget', 'pixels', 'dimension'])
def test_ocr_refuses_invalid_multiframe_mismatched_and_excessive_images(kind):
    data = picture()
    if kind == 'corrupt':
        data = data[:-15]
    elif kind == 'mime':
        data = picture('JPEG')
    elif kind == 'animated':
        target = BytesIO()
        with Image.new('RGB', (2, 2), 'white') as one, Image.new('RGB', (2, 2), 'black') as two:
            one.save(target, format='PNG', save_all=True, append_images=[two], duration=100)
        data = target.getvalue()
    elif kind == 'byte-budget':
        data = b'x' * (MAX_OCR_IMAGE + 1)
    elif kind == 'pixels':
        data = picture(size=(4001, 4000))
    else:
        data = picture(size=(8193, 1))
    with pytest.raises(ProviderError):
        OcrRequest('image.png', 'image/png', data)


@pytest.mark.parametrize('missing_tail_bytes', [1, 2, 5, 10, 20])
def test_ocr_refuses_jpeg_that_passes_header_verification_but_cannot_decode(missing_tail_bytes):
    data = picture('JPEG', size=(32, 32))[:-missing_tail_bytes]
    # Pillow's JPEG verify() inspects the container without decoding pixels.
    # Establish the selected fixture is unusable before testing admission.
    with Image.open(BytesIO(data)) as image:
        image.verify()
    with pytest.raises(OSError):
        with Image.open(BytesIO(data)) as image:
            image.load()
    with pytest.raises(ProviderError):
        OcrRequest('image.jpg', 'image/jpeg', data)


@pytest.mark.parametrize('text', ['', 'Український текст.\nLiteral &amp; <data>.'])
def test_ocr_retains_literal_complete_text_including_no_visible_text(text):
    assert decode_ocr_response(encoded(reply(text))) == {'text': text}


@pytest.mark.parametrize('kind', ['length', 'content_filter', 'missing-finish', 'tool', 'refusal', 'multiple', 'missing-text'])
def test_ocr_never_accepts_incomplete_filtered_ambiguous_or_tool_output(kind):
    value = reply()
    choice = value['choices'][0]
    if kind in ('length', 'content_filter'):
        choice['finish_reason'] = kind
    elif kind == 'missing-finish':
        del choice['finish_reason']
    elif kind == 'tool':
        choice['message']['tool_calls'] = [{'id': 'untrusted'}]
    elif kind == 'refusal':
        choice['message']['refusal'] = 'Cannot process this image'
    elif kind == 'multiple':
        value['choices'].append(choice)
    else:
        choice['message']['content'] = None
    with pytest.raises(ProviderError):
        decode_ocr_response(encoded(value))
