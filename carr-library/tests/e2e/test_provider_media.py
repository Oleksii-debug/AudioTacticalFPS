"""Selected media and durable gateway authority; synthetic data, no paid API."""
from base64 import b64decode
from dataclasses import FrozenInstanceError, replace
from email import policy
from email.parser import BytesParser
from hashlib import sha256
from io import BytesIO
import json
from types import SimpleNamespace
import wave

from PIL import Image
import pytest

from carr_library.provider_media import (
    MAX_CLONE_AUDIO, MAX_CLONE_RESPONSE, MAX_OCR_IMAGE, MAX_OCR_RESPONSE,
    OCR_INSTRUCTION, OcrRequest, VoiceCloneRequest, VoiceSample,
    build_ocr_request, build_voice_clone_request,
    decode_ocr_response, decode_voice_clone_response,
)
from carr_library.providers import BudgetLedger, JobApproval, ProviderError, ProviderGateway, ProviderProfile, ProviderRequest


def audio():
    target = BytesIO()
    with wave.open(target, 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(16000)
        stream.writeframes(b'\x00\x01' * 160)
    return target.getvalue()


def picture(format='PNG', size=(4, 3)):
    target = BytesIO()
    with Image.new('RGB', size, 'white') as image:
        image.save(target, format=format)
    return target.getvalue()


def clone_profile():
    return ProviderProfile('voice-account', 'Selected clone account', 'elevenlabs',
        'https://api.elevenlabs.io/v1', 'ivc', ('voice_clone',), credential_ref='url-api-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa')


def ocr_profile():
    return ProviderProfile('image-account', 'Selected vision model', 'openai-compatible',
        'http://127.0.0.1:8123/v1', 'user-vision-model', ('ocr',), local=True)


def sample():
    return VoiceSample('приватний-оригінал.wav', 'audio/wav', audio())


def reply(text='Visible text. Український оригінал.'):
    return {'choices': [{'finish_reason': 'stop',
                         'message': {'role': 'assistant', 'content': text}}]}


def encoded(value):
    return json.dumps(value, ensure_ascii=False).encode('utf-8')


def test_clone_multipart_retains_exact_multiple_samples_but_omits_original_names():
    request = VoiceCloneRequest('My authorized voice', (sample(), sample()), True)
    route, raw, content_type = build_voice_clone_request(clone_profile(), request)
    assert route == '/voices/add'
    message = BytesParser(policy=policy.default).parsebytes(
        ('Content-Type: ' + content_type + '\r\nMIME-Version: 1.0\r\n\r\n').encode() + raw)
    assert message.is_multipart() and not message.defects
    parts = list(message.iter_parts())
    assert [part.get_param('name', header='Content-Disposition') for part in parts] == ['name', 'files[]', 'files[]']
    assert parts[0].get_payload(decode=True) == b'My authorized voice'
    for index, part in enumerate(parts[1:], start=1):
        assert not part.defects and part.get_content_type() == 'audio/wav'
        assert part.get_filename() == f'sample-{index}.wav'
        assert part.get_payload(decode=True) == request.samples[index - 1].data
    assert request.samples[0].filename.encode() not in raw
    assert (route, raw, content_type) == build_voice_clone_request(clone_profile(), request)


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
    voice = tmp_path / 'приватний-голос.WAV'
    voice.write_bytes(audio())
    request = VoiceCloneRequest.from_path(voice, name='Authorized voice', rights_confirmed=True)
    before = request.fingerprint(clone_profile())
    voice.write_bytes(b'changed after approval')
    assert request.samples[0].data == audio() and request.fingerprint(clone_profile()) == before
    assert request.samples[0].metadata['sha256'] == sha256(audio()).hexdigest()
    assert str(voice).encode() not in build_voice_clone_request(clone_profile(), request)[1]
    with pytest.raises(FrozenInstanceError):
        request.samples[0].data = b'changed'
    image = tmp_path / 'персональна-сторінка.png'
    image.write_bytes(picture())
    ocr = OcrRequest.from_path(image)
    image.write_bytes(b'replaced after selection')
    assert ocr.data == picture() and ocr.image_sha256 == sha256(picture()).hexdigest()
    assert ocr.size_bytes == len(picture())
    assert str(image).encode() not in build_ocr_request(ocr_profile(), ocr)[1]


@pytest.mark.parametrize('confirmation', [False, 1, 'yes', None])
def test_voice_rights_require_exact_explicit_confirmation(confirmation):
    with pytest.raises(ProviderError):
        VoiceCloneRequest('Voice', (sample(),), confirmation)


def test_every_approved_media_semantic_changes_the_request_hash():
    clone = VoiceCloneRequest('Voice', (sample(),), True)
    original = clone.fingerprint(clone_profile())
    for changed in (replace(clone, name='Other voice'),
                    replace(clone, samples=(replace(sample(), data=audio() + b'changed'),)),
                    replace(clone, samples=(replace(sample(), filename='different.wav'),))):
        assert changed.fingerprint(clone_profile()) != original
    assert clone.fingerprint(replace(clone_profile(), id='different-account')) != original
    request = OcrRequest('image.png', 'image/png', picture())
    initial = request.fingerprint(ocr_profile())
    assert replace(request, detail='high').fingerprint(ocr_profile()) != initial
    assert replace(request, data=picture(size=(5, 3))).fingerprint(ocr_profile()) != initial
    assert request.fingerprint(replace(ocr_profile(), model='different-model')) != initial


@pytest.mark.parametrize('filename,mime,data', [('../private.wav', 'audio/wav', b'x'),
    ('C:\\private.wav', 'audio/wav', b'x'), ('voice.wav', 'audio/mpeg', b'x'),
    ('voice.wav', 'audio/wav\r\nInjected: yes', b'x'), ('voice.mp3', 'audio/mpeg', bytearray(b'x')),
    ('voice.wav', 'audio/wav', b'')])
def test_voice_file_identity_and_header_inputs_are_bounded(filename, mime, data):
    with pytest.raises(ProviderError):
        VoiceSample(filename, mime, data)


def test_voice_total_sample_count_and_binary_budget_are_enforced():
    for samples in ((), [sample()], (sample(),) * 11):
        with pytest.raises(ProviderError):
            VoiceCloneRequest('Voice', samples, True)
    large = VoiceSample('sample.wav', 'audio/wav', b'x' * MAX_CLONE_AUDIO)
    with pytest.raises(ProviderError):
        VoiceCloneRequest('Voice', (large, sample()), True)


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


def test_clone_response_preserves_verification_and_protected_library_match():
    assert decode_voice_clone_response(encoded({'voice_id': 'voice-1', 'requires_verification': False})) == {
        'voice_id': 'voice-1', 'requires_verification': False, 'library_voice_match': None}
    value = {'voice_id': 'voice-2', 'requires_verification': True, 'library_voice_match': {'voice_id': 'protected-1'}}
    assert decode_voice_clone_response(encoded(value)) == value


@pytest.mark.parametrize('value', [{}, {'voice_id': 'v'}, {'voice_id': 'v', 'requires_verification': 0},
    {'voice_id': '../v', 'requires_verification': False},
    {'voice_id': 'v', 'requires_verification': False, 'library_voice_match': {}},
    {'voice_id': 'v', 'requires_verification': True, 'library_voice_match': 'untyped'}])
def test_clone_does_not_invent_voice_readiness_from_incomplete_response(value):
    with pytest.raises(ProviderError):
        decode_voice_clone_response(encoded(value))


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


@pytest.mark.parametrize('decoder,base,limit', [
    (decode_voice_clone_response, {'voice_id': 'voice-1', 'requires_verification': True}, MAX_CLONE_RESPONSE),
    (decode_ocr_response, reply(), MAX_OCR_RESPONSE)])
def test_entire_media_response_rejects_ambiguous_json_secret_reflection_and_resource_excess(decoder, base, limit):
    for value in ('private-key', 'private&#45;key', 'private&amp;#45;key'):
        with pytest.raises(ProviderError) as error:
            decoder(encoded(dict(base, metadata={'nested': value})), secret='private-key')
        assert value not in str(error.value)
    for raw in (b'{"voice_id":"one","voice_id":"two","requires_verification":false}',
                encoded(base)[:-1] + b',"metadata":NaN}', b'\xff', b' ' * (limit + 1)):
        with pytest.raises(ProviderError):
            decoder(raw)


@pytest.fixture(params=['clone', 'ocr'])
def approved_media(request, tmp_path):
    kind = request.param
    selected = (clone_profile() if kind == 'clone' else
                replace(ocr_profile(), credential_ref='url-api-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'))
    task = (VoiceCloneRequest('Authorized synthetic voice', (sample(),), True) if kind == 'clone'
            else OcrRequest('selected.png', 'image/png', picture()))
    expected = encoded({'voice_id': 'synthetic-voice', 'requires_verification': True}) if kind == 'clone' else encoded(reply())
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
        budget_micros=100, max_calls=1, mode='APPROVED_REMOTE' if kind == 'clone' else 'LOCAL_ONLY',
        allow_loopback=kind == 'ocr')
    def run(**changes):
        args = dict(profile=selected, request=task, approval=approval,
                    operation_id='exact-media-operation', estimated_micros=1 if kind == 'clone' else 0)
        args.update(changes)
        return gateway.perform(**args)
    return SimpleNamespace(kind=kind, selected=selected, task=task, expected=expected,
        state=state, transport=transport, vault=vault, ledger=ledger, gateway=gateway,
        approval=approval, run=run)


def test_actual_gateway_media_success_is_durable_and_completed_operation_cannot_replay(approved_media):
    g = approved_media
    assert g.run() == g.expected
    assert len(g.state.calls) == 1
    route, raw, headers, _ = g.state.calls[0]
    expected_route = '/voices/add' if g.kind == 'clone' else '/chat/completions'
    assert route == expected_route
    if g.kind == 'clone':
        assert headers['Content-Type'].startswith('multipart/form-data; boundary=')
        assert headers['xi-api-key'] == 'synthetic-media-secret'
    else:
        assert headers['Content-Type'] == 'application/json'
        assert headers['Authorization'] == 'Bearer synthetic-media-secret'
    row, = BudgetLedger(g.ledger.path).report('synthetic-media-job')
    assert row['state'] == 'complete' and row['output_sha256'] == sha256(g.expected).hexdigest()
    assert row['request_hash'] == g.task.fingerprint(g.selected)
    reopened = ProviderGateway(BudgetLedger(g.ledger.path), vault=g.vault, transport=g.transport)
    with pytest.raises(ProviderError):
        reopened.perform(g.selected, g.task, approval=g.approval,
                         operation_id='exact-media-operation', estimated_micros=1 if g.kind == 'clone' else 0)
    assert len(g.state.calls) == 1


@pytest.mark.parametrize('variant', ['changed-data', 'changed-account', 'no-network-authority', 'before-cancel'])
def test_actual_gateway_refuses_changed_media_or_authority_before_reservation(approved_media, variant):
    g = approved_media
    changes = {}
    if variant == 'changed-data':
        changes['request'] = (replace(g.task, name='Different voice') if g.kind == 'clone'
                              else replace(g.task, data=picture(size=(5, 3))))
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
        g.state.response = b'{"voice_id":"x","voice_id":"y","requires_verification":false}'
    elif variant == 'partial':
        g.state.response = b'{"voice_id":"missing-verification"}' if g.kind == 'clone' else encoded({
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
                         operation_id='exact-media-operation', estimated_micros=1 if g.kind == 'clone' else 0)
    assert len(g.state.calls) == 1


def test_media_cannot_impersonate_a_text_prompt_or_use_an_unselected_capability():
    for capability in ('voice_clone', 'ocr'):
        with pytest.raises(ProviderError):
            ProviderRequest(capability, 'No selected binary file was approved.')
    clone = VoiceCloneRequest('Voice', (sample(),), True)
    image = OcrRequest('image.png', 'image/png', picture())
    with pytest.raises(ProviderError):
        build_voice_clone_request(ocr_profile(), clone)
    with pytest.raises(ProviderError):
        build_ocr_request(clone_profile(), image)
    with pytest.raises(ProviderError):
        build_ocr_request(replace(ocr_profile(), capabilities=('llm',)), image)
