"""Typed remote STT contracts; synthetic provider replies, never paid network."""
from contextlib import contextmanager
from dataclasses import asdict, replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import struct
from threading import Event, Thread
import wave

import pytest

from carr_library import provider_speech as speech
from carr_library.audio.ffmpeg import wav_info, wav_info_bytes
from carr_library.operations.broker import ResourceBroker
from carr_library.operations.models import ResourceLimits, ResourceRequest, ResourceTimeout
from carr_library.providers import (AudioTranscriptionRequest, BudgetLedger, JobApproval,
    ProviderError, ProviderGateway, ProviderProfile, ProviderRequest, _transcription_wire,
    MAX_TRANSCRIPTION_AUDIO, MAX_TRANSCRIPTION_RESPONSE)
from carr_library.ui.api_connections import ConnectionsController


def pcm(*, channels=1, rate=8000, frames=8000, rf64=False):
    data = struct.pack('<h', 1200) * frames * channels
    if rf64:
        fmt = struct.pack('<HHIIHH', 1, channels, rate, rate * channels * 2, channels * 2, 16)
        # RF64 has an 80-byte header with one ds64 and no table entries.
        return (b'RF64' + struct.pack('<I', 0xffffffff) + b'WAVEds64' + struct.pack('<I', 28)
                + struct.pack('<QQQI', len(data) + 72, len(data), frames, 0)
                + b'fmt ' + struct.pack('<I', 16) + fmt
                + b'data' + struct.pack('<I', 0xffffffff) + data)
    out = BytesIO()
    with wave.open(out, 'wb') as writer:
        writer.setparams((channels, 2, rate, frames, 'NONE', 'not compressed'))
        writer.writeframes(data)
    return out.getvalue()


def response(**changes):
    value = {'language_code': 'uk', 'language_probability': .9, 'text': 'Вітаю світ!',
        'words': [{'text': 'Вітаю', 'type': 'word', 'start': 0, 'end': .3, 'logprob': -.1},
                  {'text': ' ', 'type': 'spacing', 'start': None, 'end': None},
                  {'text': 'світ!', 'type': 'word', 'start': .3, 'end': .8, 'logprob': -.2}],
        'transcription_id': 'synthetic_123', 'audio_duration_secs': 1}
    value.update(changes)
    return value


def encoded(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8')


class Vault:
    def __init__(self):
        self.values, self.reads = {}, []
    def put(self, reference, binding, secret):
        self.values[reference, binding] = secret
    def get(self, reference, binding):
        self.reads.append((reference, binding))
        return self.values[reference, binding]
    def delete(self, reference, binding):
        self.values.pop((reference, binding))


class Transport:
    def __init__(self):
        self.calls, self.reply, self.before = [], encoded(response()), None
    def post(self, profile, route, payload, headers, **options):
        self.calls.append((profile, route, payload, dict(headers), options))
        if self.before:
            self.before()
        return self.reply


@pytest.fixture
def task(tmp_path):
    root = tmp_path / 'private'
    root.mkdir()
    vault, transport = Vault(), Transport()
    controller = ConnectionsController(root, vault=vault, transport=transport)
    profile = controller.store.save(ProviderProfile('stt', 'Reviewed account', 'elevenlabs',
        'https://api.elevenlabs.io/v1', 'scribe_v2', ('stt',)),
        secret='synthetic_STT_key_0123456789')
    source = tmp_path / 'exact-source.wav'
    source.write_bytes(pcm())
    return type('Task', (), dict(root=root, vault=vault, transport=transport,
        controller=controller, profile=profile, source=source,
        output=tmp_path / 'transcript.json'))()


def approved(profile, request):
    return JobApproval('synthetic-reviewed-job', profile.fingerprint,
        (request.fingerprint(profile),), budget_micros=123, mode='APPROVED_REMOTE')


@pytest.mark.parametrize('channels,rf64', [(1, False), (2, False), (1, True), (2, True)])
def test_immutable_request_uses_exact_existing_pcm_parser(tmp_path, channels, rf64):
    raw = pcm(channels=channels, rf64=rf64)
    path = tmp_path / 'source.wav'
    path.write_bytes(raw)
    assert wav_info_bytes(raw) == wav_info(path)
    request = AudioTranscriptionRequest(raw, 'uk')
    assert request.source == {'sha256': sha256(raw).hexdigest(), 'bytes': len(raw),
        'format': 'pcm16-wav', 'sample_rate': 8000, 'channels': channels, 'frames': 8000}
    assert request._info.seconds == 1
    assert 'audio=' not in repr(request)
    with pytest.raises(Exception):
        request.language = 'en'


@pytest.mark.parametrize('raw', [
    b'', b'not WAV', pcm()[:-1], pcm(frames=799), bytearray(pcm()),
    pcm(rate=4000), b'x' * (MAX_TRANSCRIPTION_AUDIO + 1),
])
def test_audio_request_refuses_unbounded_unsupported_or_too_short_input(raw):
    with pytest.raises(ProviderError):
        AudioTranscriptionRequest(raw)


@pytest.mark.parametrize('language', ['', 'UK', 'uk-UA', 'auto\n', None, True, 'a', 'engl'])
def test_audio_request_requires_explicit_bounded_language(language):
    with pytest.raises(ProviderError):
        AudioTranscriptionRequest(pcm(), language)


def test_old_text_request_and_profile_wire_shapes_are_unchanged():
    request = ProviderRequest('tts', 'Exact old text', voice='old-voice')
    assert asdict(request) == {'capability': 'tts', 'text': 'Exact old text',
                              'voice': 'old-voice', 'duration_seconds': None}
    with pytest.raises(ProviderError):
        ProviderRequest('stt', 'A path is not approved audio')
    old = ProviderProfile('old', 'Old', 'elevenlabs',
        'https://api.elevenlabs.io/v1', 'old-synthesis-model', ('tts',))
    assert list(asdict(old)) == ['id', 'name', 'provider', 'endpoint', 'model',
                                'capabilities', 'credential_ref', 'local']
    assert set(asdict(old)) == set(ProviderProfile.__dataclass_fields__)


@pytest.mark.parametrize('changes', [
    {'model': 'unreviewed-model'}, {'capabilities': ('stt', 'tts')},
    {'provider': 'openai-compatible'}, {'local': True},
    {'endpoint': 'https://other.example/v1'}, {'endpoint': 'http://api.elevenlabs.io/v1'},
    {'endpoint': 'https://api.elevenlabs.io/v1?key=synthetic'},
])
def test_transcription_profile_cannot_broaden_official_host_or_old_capabilities(task, changes):
    with pytest.raises(ProviderError):
        replace(task.profile, **changes)


def test_multipart_is_exact_source_and_declared_model_without_local_path(task):
    request = AudioTranscriptionRequest(task.source.read_bytes(), 'uk')
    route, raw, boundary = _transcription_wire(task.profile, request)
    assert route == '/speech-to-text'
    assert raw.count(request.audio) == 1
    assert raw.startswith(('--' + boundary + '\r\n').encode())
    assert raw.endswith(('--' + boundary + '--\r\n').encode())
    assert b'filename="audio.wav"' in raw and b'Content-Type: audio/wav' in raw
    assert str(task.source).encode() not in raw
    for name, value in [('model_id', 'scribe_v2'), ('language_code', 'uk'),
                        ('diarize', 'false'), ('webhook', 'false'),
                        ('use_multi_channel', 'false'), ('timestamps_granularity', 'word')]:
        assert (f'name="{name}"\r\n\r\n{value}\r\n').encode() in raw
    assert b'language_code' not in _transcription_wire(
        task.profile, AudioTranscriptionRequest(request.audio))[1]


def test_response_has_finite_provider_times_and_exact_raw_hash(task):
    request = AudioTranscriptionRequest(task.source.read_bytes(), 'uk')
    raw = encoded(response())
    decoded = speech.decode_transcription_response(request, raw)
    assert decoded['text'] == 'Вітаю світ!'
    assert decoded['words'][0]['start'] == 0
    assert decoded['words'][-1]['end'] == .8
    result = json.loads(speech.transcription_result(task.profile, request, raw))
    assert result['source'] == request.source
    assert result['requested_model'] == 'scribe_v2'
    assert result['request_fingerprint'] == request.fingerprint(task.profile)
    assert result['response_sha256'] == sha256(raw).hexdigest()
    assert result['model_attestation'] == 'not supplied by this endpoint'
    assert 'not authenticated quotation evidence' in result['notice']


@pytest.mark.parametrize('changes', [
    {'language_code': 'uk-UA'}, {'language_code': 'UK'}, {'language_probability': True},
    {'language_probability': -1}, {'language_probability': 1.01},
    {'text': '\x00'}, {'text': 'x' * (speech.MAX_TRANSCRIPTION_TEXT + 1)},
    {'text': '', 'words': response()['words']}, {'text': 'text', 'words': []},
    {'words': {}}, {'words': response()['words'] * (speech.MAX_TRANSCRIPTION_WORDS // 3 + 1)},
    {'transcription_id': 'https://invalid.example/key'}, {'audio_duration_secs': 2},
    {'channel_index': 0}, {'edited_transcript': {'text': 'unapproved edit'}},
    {'additional_formats': [{'content': 'unapproved output'}]},
    {'entities': [{'text': 'unrequested extraction'}]},
    {'transcripts': []}, {'command': 'never execute'},
])
def test_response_rejects_unsupported_shape_or_bounds(changes):
    with pytest.raises(ProviderError):
        speech.decode_transcription_response(AudioTranscriptionRequest(pcm()), encoded(response(**changes)))


@pytest.mark.parametrize('changes', [
    {'start': None}, {'end': None}, {'start': True}, {'end': False},
    {'start': -.01}, {'end': 1.01}, {'start': .5, 'end': .4},
    {'start': .31, 'end': .5}, {'logprob': 1}, {'type': 'command'},
    {'text': '\x00'}, {'channel_index': 1}, {'characters': [{'text': 'x'}]},
    {'speaker_id': 'https://invalid.example'},
])
def test_word_timing_and_unrequested_variants_are_bounded(changes):
    value = response()
    # The third entry begins at .3: first start .31 also violates ordering.
    value['words'][0].update(changes)
    with pytest.raises(ProviderError):
        speech.decode_transcription_response(AudioTranscriptionRequest(pcm()), encoded(value))


@pytest.mark.parametrize('raw', [
    b'{"text":"a","text":"b"}', b'{"language_probability":NaN}', b'\xff',
    b'[' * 1200 + b']' * 1200, b'x' * (MAX_TRANSCRIPTION_RESPONSE + 1),
])
def test_response_rejects_duplicate_nonfinite_nonutf8_deep_and_excessive_data(raw):
    with pytest.raises(ProviderError):
        speech.decode_transcription_response(AudioTranscriptionRequest(pcm()), raw)


def test_empty_transcript_remains_a_reviewed_empty_derivative():
    decoded = speech.decode_transcription_response(AudioTranscriptionRequest(pcm()),
        encoded(response(text='', words=[])))
    assert decoded['text'] == '' and decoded['words'] == []


def test_gateway_and_ledger_bind_exact_request_response_and_account(task):
    request = AudioTranscriptionRequest(task.source.read_bytes(), 'uk')
    ledger = BudgetLedger(task.root / 'test-operations.sqlite')
    gateway = ProviderGateway(ledger, vault=task.vault, transport=task.transport)
    permit = approved(task.profile, request)
    assert gateway.perform(task.profile, request, approval=permit,
        operation_id='exact-operation', estimated_micros=123) == task.transport.reply
    profile, route, payload, headers, options = task.transport.calls[0]
    assert profile is task.profile and route == '/speech-to-text'
    assert headers['xi-api-key'] == 'synthetic_STT_key_0123456789'
    assert options['speech_boundary'] == 'carr-' + request.audio_sha256
    assert task.vault.reads == [(profile.credential_ref, profile.credential_binding)]
    row = ledger.report(permit.job_id)[0]
    assert row['request_hash'] == request.fingerprint(profile)
    assert row['state'] == 'complete'
    assert row['output_sha256'] == sha256(task.transport.reply).hexdigest()
    with pytest.raises(ProviderError, match='already recorded'):
        gateway.perform(profile, request, approval=permit,
            operation_id='exact-operation', estimated_micros=123)
    assert len(task.transport.calls) == 1


@pytest.mark.parametrize('change', ['source', 'language', 'model', 'local_only', 'budget'])
def test_unapproved_transcription_never_reads_key_or_transmits(task, change):
    request = AudioTranscriptionRequest(task.source.read_bytes(), 'uk')
    permit = approved(task.profile, request)
    profile = task.profile
    if change == 'source':
        request = AudioTranscriptionRequest(pcm(frames=8001), 'uk')
    elif change == 'language':
        request = replace(request, language='en')
    elif change == 'model':
        profile = replace(profile, model='scribe_v3')
    elif change == 'local_only':
        permit = replace(permit, mode='LOCAL_ONLY')
    else:
        permit = replace(permit, budget_micros=122)
    ledger = BudgetLedger(task.root / 'test-operations.sqlite')
    with pytest.raises(ProviderError):
        ProviderGateway(ledger, vault=task.vault, transport=task.transport).perform(
            profile, request, approval=permit, operation_id='no-send', estimated_micros=123)
    assert task.transport.calls == [] and task.vault.reads == []


@pytest.mark.parametrize('reflected', ['literal', 'json_escape', 'html_escape'])
def test_invalid_or_reflected_response_is_uncertain_without_secret_error_echo(task, reflected):
    secret = 'synthetic_STT_key_0123456789'
    value = response(text=secret)
    value['words'][0]['text'] = secret
    raw = encoded(value)
    if reflected == 'json_escape':
        raw = raw.replace(secret.encode(), ''.join(f'\\u{ord(c):04x}' for c in secret).encode())
    elif reflected == 'html_escape':
        raw = raw.replace(secret.encode(), ''.join(f'&#{ord(c)};' for c in secret).encode())
    task.transport.reply = raw
    request = AudioTranscriptionRequest(task.source.read_bytes())
    ledger = BudgetLedger(task.root / 'test-operations.sqlite')
    permit = approved(task.profile, request)
    with pytest.raises(ProviderError) as caught:
        ProviderGateway(ledger, vault=task.vault, transport=task.transport).perform(
            task.profile, request, approval=permit, operation_id='uncertain', estimated_micros=123)
    assert secret not in str(caught.value) and 'uncertain charge' in str(caught.value)
    assert ledger.report(permit.job_id)[0]['state'] == 'uncertain'
    assert ledger.report(permit.job_id)[0]['output_sha256'] is None
    assert len(task.transport.calls) == 1


def test_service_preview_uses_actual_broker_but_never_retrieves_credentials(task):
    broker = ResourceBroker.for_app(task.root)
    service = speech.TranscriptionService(task.controller, broker=broker)
    preview = service.inspect(task.profile, task.source, language='uk')
    assert preview.source_sha256 == sha256(task.source.read_bytes()).hexdigest()
    assert preview.source_bytes == task.source.stat().st_size and preview.seconds == 1
    assert task.transport.calls == [] and task.vault.reads == []
    assert not (task.root / 'api-operations.sqlite').exists()
    assert broker.snapshot()['leases'] == []
    assert 'audio' not in vars(preview)


def test_service_captures_under_actual_lease_and_exports_one_verified_derivative(task):
    broker = ResourceBroker.for_app(task.root)
    service = speech.TranscriptionService(task.controller, broker=broker)
    preview = service.inspect(task.profile, task.source, language='uk')
    observations = []
    def within_request():
        leases = broker.snapshot()['leases']
        assert len(leases) == 1
        request = leases[0]['request']
        assert request['cpu_slots'] == 1 and request['memory_bytes'] == 256 * 1024 * 1024
        assert request['disk_bytes'] == 16 * 1024 * 1024
        assert Path(request['disk_path']).samefile(task.output.parent)
        assert request['gpu_device'] is None
        observations.append(task.source.read_bytes())
    task.transport.before = within_request
    result = service.run(task.profile, preview, task.output, approved=True, estimate_micros=123)
    assert result['output'] == str(task.output) and result['billed_cost'] == 'unknown'
    saved = json.loads(task.output.read_text(encoding='utf-8'))
    assert saved['source']['sha256'] == preview.source_sha256
    assert saved['transcript']['text'] == 'Вітаю світ!'
    assert saved['response_sha256'] == sha256(task.transport.reply).hexdigest()
    assert observations == [task.source.read_bytes()]
    assert len(task.transport.calls) == 1 and broker.snapshot()['leases'] == []
    assert list(task.output.parent.glob('.provider-result-*')) == []


@pytest.mark.parametrize('change', ['source', 'profile', 'cancel', 'owner'])
def test_waiting_admission_rechecks_original_source_profile_and_owner(task, monkeypatch, change):
    broker = ResourceBroker.for_app(task.root, limits=ResourceLimits(cpu_slots=1))
    service = speech.TranscriptionService(task.controller, broker=broker)
    preview = service.inspect(task.profile, task.source)
    entered, cancelled, owner = Event(), Event(), [True]
    actual_reserve = broker.reserve
    @contextmanager
    def observed(request, **kwargs):
        entered.set()
        with actual_reserve(request, **kwargs) as lease:
            yield lease
    monkeypatch.setattr(broker, 'reserve', observed)
    errors = []
    def guard():
        if not owner[0]:
            raise InterruptedError('selected owner changed')
    def worker():
        try:
            service.run(task.profile, preview, task.output, approved=True,
                estimate_micros=123, cancelled=cancelled.is_set, guard=guard)
        except BaseException as error:
            errors.append(error)
    with actual_reserve(ResourceRequest(cpu_slots=1), operation_id='unrelated-owner'):
        thread = Thread(target=worker)
        thread.start()
        assert entered.wait(3)
        if change == 'source':
            task.source.write_bytes(pcm(frames=8001))
        elif change == 'profile':
            task.controller.store.save(replace(task.profile, name='Changed account label'))
        elif change == 'cancel':
            cancelled.set()
        else:
            owner[0] = False
    thread.join(5)
    assert not thread.is_alive() and len(errors) == 1
    assert isinstance(errors[0], (ProviderError, InterruptedError))
    assert task.transport.calls == [] and task.vault.reads == []
    assert not task.output.exists() and broker.snapshot()['leases'] == []


def test_real_policy_refusal_happens_before_audio_capture_or_credentials(task, monkeypatch):
    broker = ResourceBroker.for_app(task.root, limits=ResourceLimits(memory_bytes=1))
    actual_reserve = broker.reserve
    @contextmanager
    def immediate(request, **kwargs):
        assert kwargs['timeout'] == 60 and request.memory_bytes == 256 * 1024 * 1024
        kwargs['timeout'] = 0
        with actual_reserve(request, **kwargs) as lease:
            yield lease
    monkeypatch.setattr(broker, 'reserve', immediate)
    service = speech.TranscriptionService(task.controller, broker=broker)
    with pytest.raises(ResourceTimeout):
        service.inspect(task.profile, task.source)
    assert task.transport.calls == [] and task.vault.reads == []
    assert broker.snapshot()['leases'] == []


@pytest.mark.parametrize('change', ['cancel', 'source', 'profile', 'destination'])
def test_completed_paid_result_is_retained_if_publication_is_revoked(task, monkeypatch, change):
    from carr_library.ui import api_connections
    service = speech.TranscriptionService(task.controller)
    preview = service.inspect(task.profile, task.source)
    stopped, armed = Event(), [False]
    actual_os = api_connections.os
    actual_sync = actual_os.fsync
    def sync(fd):
        actual_sync(fd)
        # The gateway's ledger has already completed before the result is fsynced.
        if armed[0]:
            return
        armed[0] = True
        if change == 'cancel':
            stopped.set()
        elif change == 'source':
            task.source.write_bytes(pcm(frames=8001))
        elif change == 'profile':
            task.controller.store.save(replace(task.profile, name='Changed after response'))
        else:
            task.output.write_bytes(b'independent output')
    class ResultOS:
        # Scope the observer to this controller's result stream. Broker/profile
        # atomic writes must keep their unmodified actual fsync implementation.
        def __getattr__(self, name):
            return getattr(actual_os, name)
        fsync = staticmethod(sync)
    monkeypatch.setattr(api_connections, 'os', ResultOS())
    with pytest.raises(ProviderError, match='do not repeat the paid request'):
        service.run(task.profile, preview, task.output, approved=True,
                    estimate_micros=123, cancelled=stopped.is_set)
    retained = list(task.output.parent.glob('.provider-result-*'))
    assert armed[0] and len(retained) == 1
    saved = json.loads(retained[0].read_text(encoding='utf-8'))
    assert saved['source']['sha256'] == preview.source_sha256
    assert saved['response_sha256'] == sha256(task.transport.reply).hexdigest()
    assert len(task.transport.calls) == 1
    if change == 'destination':
        assert task.output.read_bytes() == b'independent output'
    else:
        assert not task.output.exists()
    assert ResourceBroker.for_app(task.root).snapshot()['leases'] == []


def test_parser_cancellation_is_observed_during_large_word_validation():
    value = response(text='x' * 512, words=[
        {'text': 'x', 'type': 'word', 'start': 0, 'end': 1} for _ in range(512)])
    calls = []
    def cancelled():
        calls.append(True)
        return len(calls) == 3
    with pytest.raises(InterruptedError):
        speech.decode_transcription_response(AudioTranscriptionRequest(pcm()), encoded(value),
                                             cancelled=cancelled)
    assert len(calls) == 3


def test_source_capture_cancellation_closes_actual_reader_before_any_request(task, monkeypatch):
    stopped, reads = Event(), []
    original_reader = speech.verified_reader
    @contextmanager
    def observe(path, **kwargs):
        with original_reader(path, **kwargs) as stream:
            class Reader:
                def __getattr__(self, name):
                    return getattr(stream, name)
                def read(self, count):
                    block = stream.read(count)
                    reads.append(len(block))
                    if block:
                        stopped.set()
                    return block
            yield Reader()
    monkeypatch.setattr(speech, 'verified_reader', observe)
    service = speech.TranscriptionService(task.controller)
    with pytest.raises(InterruptedError):
        service.inspect(task.profile, task.source, cancelled=stopped.is_set)
    assert reads == [task.source.stat().st_size]
    assert task.transport.calls == [] and task.vault.reads == []
    # An actual writer can reopen it after the canceled verified-reader scope.
    with task.source.open('r+b') as stream:
        stream.seek(44)
        stream.write(b'\x00\x00')
    assert ResourceBroker.for_app(task.root).snapshot()['leases'] == []


@pytest.mark.parametrize('mismatch', ['resource-root', 'policy-path'])
def test_service_rejects_an_actual_foreign_resource_owner_before_capture(task, monkeypatch, mismatch):
    if mismatch == 'resource-root':
        other = task.root.parent / 'other-library'
        other.mkdir()
        broker = ResourceBroker.for_app(other)
    else:
        broker = ResourceBroker(task.root / 'runtime' / 'resources',
            policy_path=task.root / 'state' / 'operations' / 'another-policy.json')
    captures = []
    original = speech.TranscriptionService._capture
    def capture(*args, **kwargs):
        captures.append(True)
        return original(*args, **kwargs)
    monkeypatch.setattr(speech.TranscriptionService, '_capture', staticmethod(capture))
    service = speech.TranscriptionService(task.controller, broker=broker)
    with pytest.raises(ProviderError, match='current library resource policy'):
        service.inspect(task.profile, task.source)
    assert captures == [] and broker.snapshot()['leases'] == []
    assert task.vault.reads == [] and task.transport.calls == []
    assert not (task.root / 'api-operations.sqlite').exists()
    assert not task.output.exists()


@pytest.mark.parametrize('change', ['controller-root', 'store-path', 'both'])
@pytest.mark.parametrize('phase', ['inspect', 'run'])
def test_service_binds_controller_and_profile_store_to_captured_library(task, change, phase):
    service = speech.TranscriptionService(task.controller)
    preview = service.inspect(task.profile, task.source)
    other = task.root.parent / 'other-library'
    other.mkdir()
    other_controller = ConnectionsController(other, vault=task.vault, transport=task.transport)
    same_profile = other_controller.store.save(task.profile)
    assert same_profile.fingerprint == task.profile.fingerprint
    if change in ('controller-root', 'both'):
        task.controller.root = other
    if change in ('store-path', 'both'):
        task.controller.store = other_controller.store
    with pytest.raises(ProviderError, match='current library changed'):
        if phase == 'inspect':
            service.inspect(task.profile, task.source)
        else:
            service.run(task.profile, preview, task.output, approved=True, estimate_micros=123)
    assert task.vault.reads == [] and task.transport.calls == []
    assert not (task.root / 'api-operations.sqlite').exists()
    assert not (other / 'api-operations.sqlite').exists()
    assert not task.output.exists()
    assert ResourceBroker.for_app(task.root).snapshot()['leases'] == []


def test_live_actual_reservation_and_existing_ledger_share_one_operation_identity(task):
    import sqlite3
    broker = ResourceBroker.for_app(task.root)
    service = speech.TranscriptionService(task.controller, broker=broker)
    preview = service.inspect(task.profile, task.source)
    entered, release, result, errors = Event(), Event(), [], []
    original = task.transport.post
    def blocked(*args, **kwargs):
        entered.set()
        assert release.wait(5)
        return original(*args, **kwargs)
    task.transport.post = blocked
    def work():
        try:
            result.append(service.run(task.profile, preview, task.output,
                                      approved=True, estimate_micros=123))
        except BaseException as error:
            errors.append(error)
    thread = Thread(target=work)
    thread.start()
    try:
        assert entered.wait(3)
        leases = broker.snapshot()['leases']
        assert len(leases) == 1
        operation = leases[0]['operation_id']
        assert operation.startswith('provider:') and len(operation) == len('provider:') + 32
        with sqlite3.connect((task.root / 'api-operations.sqlite').as_uri() + '?mode=ro', uri=True) as db:
            row = db.execute('SELECT id,state FROM operation').fetchone()
        assert row == (operation.split(':', 1)[1], 'reserved')
        assert not task.output.exists()
    finally:
        release.set()
        thread.join(5)
    assert not thread.is_alive() and errors == [] and len(result) == 1
    assert result[0]['operation'] == row[0]
    assert broker.snapshot()['leases'] == [] and len(task.transport.calls) == 1


@pytest.mark.parametrize('identity', ['', 'x' * 32, 'a' * 31, 'a' * 33, '../private', 1])
def test_invalid_shared_operation_identity_never_creates_a_ledger(task, identity):
    with pytest.raises(ProviderError, match='shared operation identity'):
        task.controller.run(task.profile, AudioTranscriptionRequest(task.source.read_bytes()),
            task.output, approved=True, estimate_micros=123, operation_id=identity)
    assert not (task.root / 'api-operations.sqlite').exists()
    assert task.transport.calls == [] and task.vault.reads == []
    assert not task.output.exists()


def test_generic_provider_requests_do_not_acquire_the_new_identity_override(task):
    with pytest.raises(ProviderError, match='shared operation identity'):
        task.controller.run(task.profile, ProviderRequest('llm', 'ordinary legacy shape'),
            task.output, approved=True, estimate_micros=123, operation_id='a' * 32)
    assert not (task.root / 'api-operations.sqlite').exists()
    assert task.transport.calls == [] and task.vault.reads == []
