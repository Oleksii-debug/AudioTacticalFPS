"""Typed file/consent/response boundaries; synthetic data, no network or charge."""
from dataclasses import FrozenInstanceError, replace
from email import policy
from email.parser import BytesParser
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library import providers
from carr_library.provider_transcription import (
    AUDIO_TYPES, MAX_TRANSCRIPTION_AUDIO, MAX_TRANSCRIPTION_REQUEST,
    MAX_TRANSCRIPTION_RESPONSE, TranscriptionRequest, decode_transcription_response,
    multipart_upload,
)
from carr_library.providers import BudgetLedger, JobApproval, ProviderError, ProviderGateway, ProviderProfile, ProviderRequest


AUDIO = b'RIFF\x24\x00\x00\x00WAVEfmt synthetic private audio \x00\x01'
REPLY = json.dumps({'text': 'Exact synthetic transcript. Українська 🎵',
                    'languages': [{'code': 'uk'}], 'usage': {'seconds': 1}}, ensure_ascii=False).encode()


def profile(**changes):
    p = ProviderProfile('speech-account', 'Selected transcription account', 'openai-compatible',
                        'http://127.0.0.1:8123/v1', 'user-transcription-model', ('stt',), local=True)
    return replace(p, **changes)


def parts(raw, content_type):
    message = BytesParser(policy=policy.default).parsebytes(
        ('Content-Type: ' + content_type + '\r\nMIME-Version: 1.0\r\n\r\n').encode() + raw)
    assert message.is_multipart() and not message.defects
    result = {}
    for part in message.iter_parts():
        assert not part.defects
        name = part.get_param('name', header='Content-Disposition')
        assert name not in result
        result[name] = (part.get_filename(), part.get_content_type(), part.get_payload(decode=True))
    return result


@pytest.mark.parametrize('format', sorted(AUDIO_TYPES))
def test_each_documented_audio_format_has_exact_binary_metadata(format):
    request = TranscriptionRequest(AUDIO, format)
    raw, content_type = request.wire(profile())
    parsed = parts(raw, content_type)
    assert set(parsed) == {'model', 'response_format', 'stream', 'file'}
    assert parsed['model'][2] == b'user-transcription-model'
    assert parsed['response_format'][2] == b'json'
    assert parsed['stream'][2] == b'false'
    assert parsed['file'] == ('audio.' + format, AUDIO_TYPES[format], AUDIO)
    assert (raw, content_type) == request.wire(profile())


def test_snapshot_is_immutable_and_does_not_upload_original_path(tmp_path):
    path = tmp_path / 'приватна-нарада-учасники.WAV'
    path.write_bytes(AUDIO)
    request = TranscriptionRequest.from_path(path)
    original_hash = request.fingerprint(profile())
    path.write_bytes(b'changed after consent')
    assert request.audio == AUDIO and request.size_bytes == len(AUDIO)
    assert request.audio_sha256 == sha256(AUDIO).hexdigest()
    assert request.fingerprint(profile()) == original_hash
    raw, _ = request.wire(profile())
    assert str(path).encode() not in raw and path.name.encode() not in raw
    assert 'synthetic private audio' not in repr(request)
    with pytest.raises(FrozenInstanceError):
        request.audio = b'replaced'


@pytest.mark.parametrize('kind', ['missing', 'directory', 'empty', 'wrong-extension'])
def test_unusable_selected_source_is_refused_without_raw_path(tmp_path, kind):
    path = tmp_path / ('private.txt' if kind == 'wrong-extension' else 'private.wav')
    if kind == 'directory':
        path.mkdir()
    elif kind != 'missing':
        path.write_bytes(b'' if kind == 'empty' else AUDIO)
    with pytest.raises(ProviderError) as error:
        TranscriptionRequest.from_path(path)
    assert str(path) not in str(error.value)


@pytest.mark.parametrize('audio,format', [(b'', 'wav'), (bytearray(AUDIO), 'wav'),
    (AUDIO, 'WAV'), (AUDIO, 'txt'), (AUDIO, '../wav'), (AUDIO, None)])
def test_only_immutable_documented_audio_is_admitted(audio, format):
    with pytest.raises(ProviderError):
        TranscriptionRequest(audio, format)


def test_audio_bound_is_separate_from_existing_json_limit():
    request = TranscriptionRequest(b'\x00' * MAX_TRANSCRIPTION_AUDIO, 'wav')
    raw, _ = request.wire(profile())
    assert MAX_TRANSCRIPTION_AUDIO < len(raw) <= MAX_TRANSCRIPTION_REQUEST
    with pytest.raises(ProviderError):
        TranscriptionRequest(b'\x00' * (MAX_TRANSCRIPTION_AUDIO + 1), 'wav')
    with pytest.raises(ProviderError):
        ProviderRequest('llm', 'x' * (providers.MAX_REQUEST // 2 + 1))


def test_text_prompt_cannot_impersonate_file_transcription():
    with pytest.raises(ProviderError):
        ProviderRequest('stt', 'This must never go to chat or sound-generation.')
    for wrong in ('tts', 'music', 'sound_effects', 'translation'):
        with pytest.raises(ProviderError):
            profile(capabilities=(wrong,))


@pytest.mark.parametrize('field,files', [
    ((('model\r\nInjected', 'x'),), (('file', 'audio.wav', 'audio/wav', AUDIO),)),
    ((('model', 'x'),), (('file', '../private.wav', 'audio/wav', AUDIO),)),
    ((('model', 'x'),), (('file', 'audio.wav', 'audio/wav\r\nX: y', AUDIO),)),
    ((('model', 'x'), ('model', 'y')), (('file', 'audio.wav', 'audio/wav', AUDIO),)),
    ((('file', 'x'),), (('file', 'audio.wav', 'audio/wav', AUDIO),)),
])
def test_multipart_header_and_field_ambiguity_is_refused(field, files):
    with pytest.raises(ProviderError):
        multipart_upload(profile(), 'a' * 64, field, files)


def test_multipart_boundary_collision_is_refused_before_any_transmission():
    marker = b'resonance-upload-' + b'a' * 48
    with pytest.raises(ProviderError):
        multipart_upload(profile(), 'a' * 64, (('model', 'x'),),
                         (('file', 'audio.wav', 'audio/wav', b'before' + marker + b'after'),))


@pytest.mark.parametrize('text', ['', 'Український текст.\nSecond line.', 'literal &amp; <data>'])
def test_complete_json_text_and_documented_metadata_are_accepted_literally(text):
    raw = json.dumps({'text': text, 'languages': [], 'logprobs': [],
                      'usage': {'input_tokens': 2}}, ensure_ascii=False).encode()
    assert decode_transcription_response(raw) == text


@pytest.mark.parametrize('raw', [b'{}', b'[]', b'{"text":null}', b'{"text":12}',
    b'{"text":"first","text":"second"}', b'{"text":"x","usage":NaN}',
    b'{"text":"x","usage":1e9999}', b'{"text":"x","error":{"message":"refused"}}',
    b'{"text":"x","type":"transcript.text.delta"}', b'{"text":"x","finish_reason":"length"}',
    b'{"text":"\\ud800"}', b'{"text":"\\u0000"}', b'data: {"text":"x"}\n\n',
    b'{"text":"x"} trailing', b'\xff'])
def test_incomplete_ambiguous_or_malformed_transcript_is_refused(raw):
    with pytest.raises(ProviderError):
        decode_transcription_response(raw)


def test_oversized_response_and_secret_in_nested_metadata_are_refused():
    with pytest.raises(ProviderError):
        decode_transcription_response(b' ' * (MAX_TRANSCRIPTION_RESPONSE + 1))
    for value in ('private-key', 'private&#45;key', 'private&amp;#45;key'):
        raw = json.dumps({'text': 'Safe transcript', 'usage': {'detail': value}}).encode()
        with pytest.raises(ProviderError) as error:
            decode_transcription_response(raw, secret='private-key')
        assert value not in str(error.value)


@pytest.fixture
def gateway(tmp_path):
    p, request = profile(), TranscriptionRequest(AUDIO, 'wav')
    state = SimpleNamespace(calls=[], response=REPLY, error=None)
    def post(p, route, payload, headers, **options):
        state.calls.append((p, route, payload, dict(headers), options))
        if state.error:
            raise state.error
        return state.response
    ledger = BudgetLedger(tmp_path / 'operations.sqlite')
    transport = SimpleNamespace(post=post)
    instance = ProviderGateway(ledger, transport=transport)
    approval = JobApproval('file-transcription', p.fingerprint, (request.fingerprint(p),),
                           budget_micros=0, mode='LOCAL_ONLY', allow_loopback=True)
    def run(**changes):
        values = dict(profile=p, request=request, approval=approval,
                      operation_id='one-operation', estimated_micros=0)
        values.update(changes)
        return instance.perform(**values)
    return SimpleNamespace(profile=p, request=request, ledger=ledger, state=state,
                           approval=approval, run=run, instance=instance, transport=transport)


def test_completed_exact_audio_receipt_survives_reopen_and_never_replays(gateway):
    g = gateway
    assert g.run() == REPLY
    assert len(g.state.calls) == 1
    p, route, raw, headers, options = g.state.calls[0]
    assert p == g.profile and route == '/audio/transcriptions'
    assert set(headers) == {'Content-Type'}
    assert parts(raw, headers['Content-Type'])['file'][2] == AUDIO
    row, = g.ledger.report('file-transcription')
    assert row['state'] == 'complete' and row['output_sha256'] == sha256(REPLY).hexdigest()
    assert row['request_hash'] == g.request.fingerprint(g.profile)
    reopened = ProviderGateway(BudgetLedger(g.ledger.path), transport=g.transport)
    with pytest.raises(ProviderError):
        reopened.perform(g.profile, g.request, approval=g.approval,
                         operation_id='one-operation', estimated_micros=0)
    assert len(g.state.calls) == 1


@pytest.mark.parametrize('change', ['audio', 'format', 'model', 'account', 'endpoint', 'loopback'])
def test_modified_task_account_or_permission_is_refused_before_reservation(gateway, change):
    g = gateway
    changes = {
        'audio': dict(request=replace(g.request, audio=AUDIO + b'changed')),
        'format': dict(request=replace(g.request, format='mp3')),
        'model': dict(profile=replace(g.profile, model='other-model')),
        'account': dict(profile=replace(g.profile, id='other-account')),
        'endpoint': dict(profile=replace(g.profile, endpoint='http://127.0.0.1:9999/v1')),
        'loopback': dict(approval=replace(g.approval, allow_loopback=False)),
    }
    with pytest.raises(ProviderError):
        g.run(**changes[change])
    assert not g.state.calls and not g.ledger.report('file-transcription')


def test_local_only_blocks_remote_stt_before_vault_or_transport(gateway):
    g = gateway
    remote = replace(g.profile, endpoint='https://example.com/v1', local=False,
                     credential_ref='url-api-' + 'a' * 32)
    approval = replace(g.approval, profile_fingerprint=remote.fingerprint,
                       request_hashes=(g.request.fingerprint(remote),))
    def forbidden(*args):
        raise AssertionError('The remote secret must not be read.')
    g.instance.vault = SimpleNamespace(get=forbidden)
    with pytest.raises(ProviderError, match='LOCAL ONLY'):
        g.run(profile=remote, approval=approval)
    assert not g.state.calls and not g.ledger.report('file-transcription')


def test_cancellation_before_send_leaves_no_request_or_charge(gateway):
    with pytest.raises(ProviderError):
        gateway.run(cancelled=lambda: True)
    assert not gateway.state.calls and not gateway.ledger.report('file-transcription')


@pytest.mark.parametrize('failure', ['transport', 'malformed', 'partial', 'binary'])
def test_accepted_upload_failure_is_uncertain_durable_and_not_automatically_retried(gateway, failure):
    g = gateway
    if failure == 'transport':
        g.state.error = RuntimeError('private request leaked into third party error')
    else:
        g.state.response = {'malformed': b'{', 'partial': b'{"text":"x","finish_reason":"length"}',
                            'binary': b'\x00\x01'}[failure]
    with pytest.raises(ProviderError) as error:
        g.run()
    assert 'private request' not in str(error.value)
    assert len(g.state.calls) == 1
    row, = BudgetLedger(g.ledger.path).report('file-transcription')
    assert row['state'] == 'uncertain' and row['output_sha256'] is None
    with pytest.raises(ProviderError):
        g.run()
    assert len(g.state.calls) == 1
