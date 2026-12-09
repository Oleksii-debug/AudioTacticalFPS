"""Selected media and durable gateway authority; synthetic data, no paid API."""
from base64 import b64decode
from dataclasses import FrozenInstanceError, replace
from hashlib import sha256
from io import BytesIO
import json
from types import SimpleNamespace

from PIL import Image
import pytest

from carr_library.provider_media import (
    MAX_OCR_IMAGE, MAX_OCR_RESPONSE, OCR_INSTRUCTION, OcrRequest,
    build_ocr_request, decode_ocr_response,
)
from carr_library.providers import BudgetLedger, JobApproval, ProviderError, ProviderGateway, ProviderProfile, ProviderRequest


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


def test_selected_file_snapshot_is_frozen_hash_bound_and_never_reread(tmp_path):
    image = tmp_path / 'персональна-сторінка.png'
    image.write_bytes(picture())
    ocr = OcrRequest.from_path(image)
    image.write_bytes(b'replaced after selection')
    assert ocr.data == picture() and ocr.image_sha256 == sha256(picture()).hexdigest()
    assert ocr.size_bytes == len(picture())
    assert str(image).encode() not in build_ocr_request(ocr_profile(), ocr)[1]
    with pytest.raises(FrozenInstanceError):
        ocr.data = b'changed'


def test_every_approved_media_semantic_changes_the_request_hash():
    request = OcrRequest('image.png', 'image/png', picture())
    initial = request.fingerprint(ocr_profile())
    assert replace(request, detail='high').fingerprint(ocr_profile()) != initial
    assert replace(request, data=picture(size=(5, 3))).fingerprint(ocr_profile()) != initial
    assert request.fingerprint(replace(ocr_profile(), model='different-model')) != initial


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


def test_entire_media_response_rejects_ambiguous_json_secret_reflection_and_resource_excess():
    decoder, base, limit = decode_ocr_response, reply(), MAX_OCR_RESPONSE
    for value in ('private-key', 'private&#45;key', 'private&amp;#45;key'):
        with pytest.raises(ProviderError) as error:
            decoder(encoded(dict(base, metadata={'nested': value})), secret='private-key')
        assert value not in str(error.value)
    for raw in (b'{"choices":[],"choices":[]}',
                encoded(base)[:-1] + b',"metadata":NaN}', b'\xff', b' ' * (limit + 1)):
        with pytest.raises(ProviderError):
            decoder(raw)


@pytest.fixture
def approved_media(tmp_path):
    selected = replace(ocr_profile(), credential_ref='url-api-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa')
    task = OcrRequest('selected.png', 'image/png', picture())
    expected = encoded(reply())
    state = SimpleNamespace(calls=[], response=expected, error=None)
    def post(profile, route, raw, headers, **options):
        assert profile == selected
        state.calls.append((route, raw, dict(headers), options))
        if state.error:
            raise state.error
        return state.response
    def credential(reference, binding):
        assert reference == selected.credential_ref and binding == selected.credential_binding
        return 'synthetic-media-secret'
    transport = SimpleNamespace(post=post)
    vault = SimpleNamespace(get=credential)
    ledger = BudgetLedger(tmp_path / 'media-operations.sqlite')
    gateway = ProviderGateway(ledger, vault=vault, transport=transport)
    approval = JobApproval('synthetic-media-job', selected.fingerprint, (task.fingerprint(selected),),
        budget_micros=100, max_calls=1, mode='LOCAL_ONLY', allow_loopback=True)
    def run(**changes):
        args = dict(profile=selected, request=task, approval=approval,
                    operation_id='exact-media-operation', estimated_micros=0)
        args.update(changes)
        return gateway.perform(**args)
    return SimpleNamespace(selected=selected, task=task, expected=expected,
        state=state, transport=transport, vault=vault, ledger=ledger, gateway=gateway,
        approval=approval, run=run)


def test_actual_gateway_media_success_is_durable_and_completed_operation_cannot_replay(approved_media):
    g = approved_media
    assert g.run() == g.expected
    assert len(g.state.calls) == 1
    route, raw, headers, options = g.state.calls[0]
    assert route == '/chat/completions'
    # The canonical transport owns its default JSON header. The loopback
    # suite separately checks the actual HTTP Content-Type and Accept bytes.
    assert options.get('content_type', 'application/json') == 'application/json'
    assert headers['Authorization'] == 'Bearer synthetic-media-secret'
    row, = BudgetLedger(g.ledger.path).report('synthetic-media-job')
    assert row['state'] == 'complete' and row['output_sha256'] == sha256(g.expected).hexdigest()
    assert row['request_hash'] == g.task.fingerprint(g.selected)
    reopened = ProviderGateway(BudgetLedger(g.ledger.path), vault=g.vault, transport=g.transport)
    with pytest.raises(ProviderError):
        reopened.perform(g.selected, g.task, approval=g.approval,
                         operation_id='exact-media-operation', estimated_micros=0)
    assert len(g.state.calls) == 1


@pytest.mark.parametrize('variant', ['changed-data', 'changed-account', 'no-network-authority', 'before-cancel'])
def test_actual_gateway_refuses_changed_media_or_authority_before_reservation(approved_media, variant):
    g = approved_media
    changes = {}
    if variant == 'changed-data':
        changes['request'] = replace(g.task, data=picture(size=(5, 3)))
    elif variant == 'changed-account':
        changes['profile'] = replace(g.selected, id='different-account')
    elif variant == 'no-network-authority':
        changes['approval'] = replace(g.approval, mode='LOCAL_ONLY', allow_loopback=False)
    else:
        changes['cancelled'] = lambda: True
    with pytest.raises(ProviderError):
        g.run(**changes)
    assert not g.state.calls and g.ledger.report('synthetic-media-job') == []


@pytest.mark.parametrize('variant', ['malformed', 'partial', 'secret-metadata', 'transport'])
def test_actual_gateway_bad_media_result_stays_uncertain_after_reopen_without_resend(approved_media, variant):
    g = approved_media
    if variant == 'malformed':
        g.state.response = b'{"choices":[],"choices":[]}'
    elif variant == 'partial':
        g.state.response = encoded({
            'choices': [{'finish_reason': 'length', 'message': {'content': 'Partial text'}}]})
    elif variant == 'secret-metadata':
        value = json.loads(g.expected)
        value['metadata'] = {'private': 'synthetic-media&#45;secret'}
        g.state.response = encoded(value)
    else:
        g.state.error = RuntimeError('Synthetic interrupted transport')
    with pytest.raises(ProviderError):
        g.run()
    row, = BudgetLedger(g.ledger.path).report('synthetic-media-job')
    assert row['state'] == 'uncertain' and row['output_sha256'] is None
    reopened = ProviderGateway(BudgetLedger(g.ledger.path), vault=g.vault, transport=g.transport)
    with pytest.raises(ProviderError):
        reopened.perform(g.selected, g.task, approval=g.approval,
                         operation_id='exact-media-operation', estimated_micros=0)
    assert len(g.state.calls) == 1


def test_media_cannot_impersonate_a_text_prompt_or_use_an_unselected_capability():
    for capability in ('voice_cloning', 'transcription', 'ocr'):
        with pytest.raises(ProviderError):
            ProviderRequest(capability, 'No selected binary file was approved.')
    image = OcrRequest('image.png', 'image/png', picture())
    wrong_provider = ProviderProfile('voice-account', 'Selected clone account', 'elevenlabs',
        'https://api.elevenlabs.io/v1', 'instant-voice-cloning', ('voice_cloning',))
    with pytest.raises(ProviderError):
        build_ocr_request(wrong_provider, image)
    with pytest.raises(ProviderError):
        build_ocr_request(replace(ocr_profile(), capabilities=('llm',)), image)
