"""Public synthetic upload/receipt controls, with every network path disabled."""
from dataclasses import replace
from email import policy
from email.parser import BytesParser
from hashlib import sha256
from io import BytesIO
import json
import socket
import struct
import wave

import pytest

from carr_library import provider_audio as audio
from carr_library.providers import (BudgetLedger, DirectTransport, JobApproval,
    ProfileStore, ProviderError, ProviderGateway, ProviderProfile, ProviderRequest)


def wav(*, frames=160, channels=1, rate=16000, payload=None):
    stream = BytesIO()
    with wave.open(stream, 'wb') as output:
        output.setnchannels(channels)
        output.setsampwidth(2)
        output.setframerate(rate)
        output.writeframes(payload if payload is not None else b'\x11\x00' * frames * channels)
    return stream.getvalue()


def task(capability, **changes):
    fields = dict(capability=capability, samples=(audio.AudioSample('sample-001.wav', wav()),),
                  rights_confirmed=True, name='Public permitted reference' if capability == 'voice_cloning' else '',
                  language='uk' if capability == 'transcription' else '')
    return audio.ProviderAudioRequest(**(fields | changes))


def profile(capability, **changes):
    cloning = capability == 'voice_cloning'
    fields = dict(id='audio-account', name='Public synthetic account',
        provider='elevenlabs' if cloning else 'openai-compatible',
        endpoint='https://api.elevenlabs.io/v1' if cloning else 'https://api.openai.com/v1',
        model=audio.VOICE_CLONING_MODEL if cloning else 'gpt-transcribe', capabilities=(capability,))
    return ProviderProfile(**(fields | changes))


def response(capability):
    return ({'voice_id': 'synthetic-new-voice', 'requires_verification': True,
             'library_voice_match': {'library_voice_id': 'matched-voice', 'public_owner_id': 'public-owner'}}
            if capability == 'voice_cloning' else
            {'text': 'Публічний синтетичний транскрипт.', 'languages': [{'code': 'uk'}],
             'usage': {'type': 'duration', 'seconds': .01}})


class Vault:
    def __init__(self):
        self.values, self.reads = {}, []

    def put(self, reference, binding, secret):
        self.values[reference, binding] = secret

    def get(self, reference, binding):
        self.reads.append((reference, binding))
        return self.values[reference, binding]

    def delete(self, reference, binding):
        self.values.pop((reference, binding), None)


class Transport:
    def __init__(self, mode):
        self.calls, self.mode, self.raw = [], mode, None

    def post(self, selected, route, payload, headers, **options):
        self.calls.append((selected, route, payload, dict(headers), options))
        if isinstance(self.raw, Exception):
            raise self.raw
        return self.raw if self.raw is not None else json.dumps(response(self.mode)).encode()


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def refuse(*args, **kwargs):
        pytest.fail('A controlled audio contract attempted a real network operation.')
    monkeypatch.setattr(socket, 'getaddrinfo', refuse)
    monkeypatch.setattr(socket, 'create_connection', refuse)


@pytest.fixture(params=['voice_cloning', 'transcription'])
def setup(tmp_path, request):
    mode = request.param
    vault, transport = Vault(), Transport(mode)
    store = ProfileStore(tmp_path / 'profiles.json', vault)
    selected = store.save(profile(mode), secret='synthetic-private-key-one')
    ledger = BudgetLedger(tmp_path / 'ledger.sqlite')
    gateway = ProviderGateway(ledger, vault=vault, transport=transport)
    return mode, store, vault, transport, selected, task(mode), ledger, gateway


def approval(selected, request, job='audio-job', **changes):
    return JobApproval(**(dict(job_id=job, profile_fingerprint=selected.fingerprint,
        request_hashes=(request.fingerprint(selected),), budget_micros=7,
        max_calls=1, mode='APPROVED_REMOTE') | changes))


def perform(gateway, selected, request, consent, operation='audio-operation', estimate=7, **kwargs):
    return gateway.perform(selected, request, approval=consent, operation_id=operation,
                           estimated_micros=estimate, **kwargs)


def parse_multipart(payload, content_type):
    message = BytesParser(policy=policy.default).parsebytes(
        ('Content-Type: ' + content_type + '\r\nMIME-Version: 1.0\r\n\r\n').encode() + payload)
    assert message.is_multipart() and not message.defects
    return [(part.get_param('name', header='content-disposition'), part.get_filename(),
             part.get_content_type(), part.get_payload(decode=True)) for part in message.iter_parts()]


def test_actual_profile_consent_ledger_exact_wire_and_separate_accounts(setup):
    mode, store, vault, transport, first, request, ledger, gateway = setup
    second = store.save(replace(first, id='audio-account-two', credential_ref=None), secret='synthetic-private-key-two')
    for index, selected in enumerate((first, second), 1):
        consent = approval(selected, request, job='account-job-' + str(index))
        raw = perform(gateway, selected, request, consent, operation='account-operation-' + str(index))
        observed, route, payload, headers, options = transport.calls[-1]
        assert observed == selected
        assert route == ('/voices/add' if mode == 'voice_cloning' else '/audio/transcriptions')
        assert headers == ({'xi-api-key': 'synthetic-private-key-' + ('one' if index == 1 else 'two')}
            if mode == 'voice_cloning' else {'Authorization': 'Bearer synthetic-private-key-' + ('one' if index == 1 else 'two')})
        parts = parse_multipart(payload, options['content_type'])
        files = [(key, name, mime, body) for key, name, mime, body in parts if name is not None]
        assert files == [('files' if mode == 'voice_cloning' else 'file',
                          'sample-001.wav', 'audio/wav', request.samples[0].data)]
        fields = {key: body.decode('utf-8') for key, name, mime, body in parts if name is None}
        assert fields == ({'name': request.name, 'remove_background_noise': 'false'} if mode == 'voice_cloning'
                          else {'model': 'gpt-transcribe', 'response_format': 'json', 'language': 'uk'})
        assert audio.decode_audio_response(request, raw) == response(mode)
        row = ledger.report(consent.job_id)[0]
        assert row['state'] == 'complete' and row['estimate_micros'] == 7
        assert row['output_sha256'] == sha256(raw).hexdigest()
        reopened = ProviderGateway(BudgetLedger(ledger.path), vault=vault, transport=transport)
        before = len(transport.calls), len(vault.reads)
        with pytest.raises(ProviderError):
            perform(reopened, selected, request, consent, operation=row['id'])
        assert (len(transport.calls), len(vault.reads)) == before
    raw_ledger = ledger.path.read_bytes()
    assert b'synthetic-private-key' not in raw_ledger and b'Public permitted reference' not in raw_ledger


@pytest.mark.parametrize('change', ['bytes', 'file-name', 'task-fields', 'model', 'account', 'local-only', 'unknown-cost'])
def test_changed_upload_or_authority_refuses_before_vault_or_transport(setup, change):
    mode, store, vault, transport, selected, request, ledger, gateway = setup
    consent, estimate = approval(selected, request), 7
    if change == 'bytes':
        request = replace(request, samples=(audio.AudioSample('sample-001.wav', wav(frames=161)),))
    elif change == 'file-name':
        request = replace(request, samples=(audio.AudioSample('sample-002.wav', wav()),))
    elif change == 'task-fields':
        request = replace(request, **({'name': 'Different permitted name'} if mode == 'voice_cloning' else {'language': 'en'}))
    elif change == 'model':
        # A clone's fixed model is refused at profile construction itself.
        if mode == 'voice_cloning':
            with pytest.raises(ProviderError):
                replace(selected, model='different-model')
            return
        selected = replace(selected, model='another-exact-model')
    elif change == 'account':
        selected = replace(selected, id='other-account')
    elif change == 'local-only':
        consent = replace(consent, mode='LOCAL_ONLY')
    else:
        estimate = None
    with pytest.raises(ProviderError):
        perform(gateway, selected, request, consent, estimate=estimate)
    assert not vault.reads and not transport.calls and not ledger.report(consent.job_id)


@pytest.mark.parametrize('failure', ['timeout', 'credential-echo', 'html-credential-echo', 'duplicate-json', 'utf16', 'wrong-schema'])
def test_unaccepted_audio_result_remains_uncertain_and_never_replays(setup, failure):
    mode, store, vault, transport, selected, request, ledger, gateway = setup
    consent = approval(selected, request)
    if failure == 'timeout':
        transport.raw = TimeoutError('synthetic-private-key-one')
    elif failure in ('credential-echo', 'html-credential-echo'):
        secret = 'synthetic-private-key-one'
        if failure == 'html-credential-echo':
            secret = ''.join('&#' + str(ord(char)) + ';' for char in secret)
        value = response(mode)
        value['voice_id' if mode == 'voice_cloning' else 'text'] = secret
        transport.raw = json.dumps(value).encode()
    elif failure == 'duplicate-json':
        transport.raw = b'{"text":"one","text":"two"}'
    elif failure == 'utf16':
        transport.raw = json.dumps(response(mode)).encode('utf-16')
    else:
        transport.raw = b'{"result":"untyped"}'
    with pytest.raises(ProviderError, match='uncertain') as error:
        perform(gateway, selected, request, consent)
    assert 'synthetic-private-key' not in str(error.value)
    assert ledger.report(consent.job_id)[0]['state'] == 'uncertain'
    reopened = ProviderGateway(BudgetLedger(ledger.path), vault=vault, transport=transport)
    for identity in ('audio-operation', 'different-operation'):
        with pytest.raises(ProviderError):
            perform(reopened, selected, request, consent, operation=identity)
    assert len(transport.calls) == len(vault.reads) == 1
    assert ledger.report(consent.job_id)[0]['estimate_micros'] == 7


def test_cancellation_before_send_never_reads_audio_credentials(setup):
    mode, store, vault, transport, selected, request, ledger, gateway = setup
    consent = approval(selected, request)
    with pytest.raises(ProviderError, match='cancelled'):
        perform(gateway, selected, request, consent, cancelled=lambda: True)
    assert not vault.reads and not transport.calls and not ledger.report(consent.job_id)


@pytest.mark.parametrize('rights', [False, None, 1, 'yes'])
def test_typed_audio_requires_literal_rights_confirmation(rights):
    with pytest.raises(audio.AudioRequestError, match='permission'):
        task('voice_cloning', rights_confirmed=rights)


@pytest.mark.parametrize('payload', [b'not-wav', wav(frames=0), wav()[:-1], wav() + b'x',
                                    wav(channels=3), wav(rate=7999)])
def test_invalid_wav_never_becomes_an_upload(payload):
    with pytest.raises(audio.AudioRequestError):
        audio.AudioSample('sample-001.wav', payload)


def test_selected_file_snapshot_is_immutable_generic_and_path_free(tmp_path):
    path = tmp_path / 'private-speaker-name.wav'
    original = wav()
    path.write_bytes(original)
    samples = audio.read_audio_samples([path])
    path.write_bytes(wav(frames=180))
    assert samples[0].data == original
    assert samples[0].inventory == {'name': 'sample-001.wav', 'bytes': len(original),
        'sha256': sha256(original).hexdigest(), 'frames': 160, 'sample_rate': 16000,
        'channels': 1, 'duration_seconds': .01}
    request = task('voice_cloning', samples=samples)
    wire = audio.audio_wire(profile('voice_cloning'), request)[1]
    assert b'private-speaker-name' not in wire and str(tmp_path).encode() not in wire


def test_loader_refuses_changed_file_and_cancel_before_any_read(tmp_path, monkeypatch):
    path = tmp_path / 'voice.wav'; path.write_bytes(wav())
    with pytest.raises(audio.AudioRequestError, match='cancelled'):
        audio.read_audio_samples([path], cancelled=lambda: True)
    from carr_library.audio import jobs
    actual = jobs.verified_reader
    from contextlib import contextmanager
    @contextmanager
    def changed(*args, **kwargs):
        with actual(*args, **kwargs) as stream:
            yield stream
            path.write_bytes(wav(frames=200))
    monkeypatch.setattr(jobs, 'verified_reader', changed)
    with pytest.raises(audio.AudioRequestError, match='changed'):
        audio.read_audio_samples([path])


def test_total_byte_and_file_limits_and_wrong_typed_request_refuse(monkeypatch):
    sample = audio.AudioSample('sample-001.wav', wav())
    monkeypatch.setattr(audio, 'MAX_AUDIO_BYTES', len(sample.data))
    with pytest.raises(audio.AudioRequestError, match='limits'):
        task('voice_cloning', samples=(sample, replace(sample, name='sample-002.wav')))
    with pytest.raises(audio.AudioRequestError):
        task('transcription', samples=(sample, replace(sample, name='sample-002.wav')))
    with pytest.raises(ProviderError):
        ProviderRequest('voice_cloning', 'A text string cannot stand in for consented files.')
    with pytest.raises(ProviderError):
        profile('transcription', capabilities=('llm', 'transcription'))
    with pytest.raises(ProviderError):
        profile('voice_cloning', capabilities=('tts', 'voice_cloning'))


@pytest.mark.parametrize('value', [
    {'voice_id': 'id'}, {'voice_id': 'id', 'requires_verification': 1},
    {'voice_id': 'id', 'requires_verification': False,
     'library_voice_match': {'library_voice_id': 'library', 'public_owner_id': 'owner'}},
    {'voice_id': '../path', 'requires_verification': False},
    {'voice_id': 'id', 'requires_verification': True, 'library_voice_match': {'url': 'https://example.invalid'}}])
def test_registration_cannot_hide_missing_verification_or_substitute_a_voice(value):
    with pytest.raises(audio.AudioRequestError):
        audio.decode_audio_response(task('voice_cloning'), json.dumps(value).encode())


def test_completed_empty_transcript_and_current_language_usage_schema():
    request = task('transcription')
    value = {'text': '', 'languages': [], 'usage': {'type': 'tokens',
             'input_tokens': 2, 'output_tokens': 0, 'total_tokens': 2,
             'input_token_details': {'audio_tokens': 2}}}
    assert audio.decode_audio_response(request, json.dumps(value).encode()) == value


@pytest.mark.parametrize('language', ['eng', 'en-US'])
def test_official_transcription_wire_requires_two_letter_language_hint(language):
    with pytest.raises(audio.AudioRequestError, match='two-letter ISO 639-1'):
        task('transcription', language=language)


@pytest.mark.parametrize('content_type', ['application/json', 'multipart/form-data; boundary=arbitrary',
    'multipart/form-data; boundary=carr-audio-' + 'a' * 48 + '\r\nX: injected'])
def test_direct_transport_refuses_untyped_media_before_dns(content_type):
    with pytest.raises(ProviderError, match='multipart'):
        DirectTransport().post(profile('voice_cloning'), '/voices/add', b'not-typed', {}, content_type=content_type)


def test_versioned_manifest_retains_local_default_and_no_automatic_authority():
    value = audio.audio_adapter_manifest()
    assert value['schema'] == 'carr-provider-audio-adapters/1'
    assert value['formats'] == ['PCM WAV'] and value['maximum_audio_bytes'] == 20 * 1024 * 1024
    assert value['rights_confirmation_required'] and value['exact_transfer_approval_required']
    assert not value['automatic_retry'] and not value['automatic_provider_fallback']
    assert not value['profiles_and_spending_authority_in_portable_backup']
    assert value['adapters']['voice_cloning']['verification_may_be_required']
    assert not value['adapters']['voice_cloning']['automatic_synthesis']
