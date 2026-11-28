"""Typed Gateway/transport contracts with actual files and SQLite, without paid calls."""
from copy import deepcopy
from dataclasses import replace
from email import policy
from email.parser import BytesParser
from hashlib import sha256
import json
import os
import socket
from unittest.mock import Mock

import pytest

from carr_library import providers, transcription_remote as remote
from carr_library.providers import BudgetLedger, DirectTransport, JobApproval, ProviderError, ProviderGateway
from tests.remote_transcription_fixture import environment, request_for, RecordingTransport, RESPONSE, RESPONSE_VALUE, AUDIO, TOKEN


def gate(tmp_path):
    prepared = environment(tmp_path)
    request = request_for(prepared.source)
    ledger = BudgetLedger(prepared.root / 'api-operations.sqlite')
    transport = RecordingTransport()
    approval = JobApproval('one-job', prepared.profile.fingerprint, (request.fingerprint(prepared.profile),),
                            budget_micros=12500, mode='APPROVED_REMOTE')
    gateway = ProviderGateway(ledger, vault=prepared.vault, transport=transport)
    return prepared, request, ledger, transport, approval, gateway


def call(values, **changes):
    prepared, request, ledger, transport, approval, gateway = values
    options = dict(approval=approval, operation_id='one-operation', estimated_micros=12500,
                   upload=remote.AudioUpload(prepared.source), review_expires_at=remote.time() + 200)
    options.update(changes)
    return gateway.perform(prepared.profile, request, **options)


@pytest.mark.parametrize('case', ('mixed', 'model', 'provider', 'ordinary-text', 'url'))
def test_transcription_requires_a_dedicated_typed_audio_profile(tmp_path, case):
    prepared = environment(tmp_path)
    with pytest.raises((ValueError, ProviderError)):
        if case == 'mixed':
            replace(prepared.profile, capabilities=('transcription', 'tts'))
        elif case == 'model':
            replace(prepared.profile, model='eleven_multilingual_v2')
        elif case == 'provider':
            replace(prepared.profile, provider='openai-compatible')
        elif case == 'ordinary-text':
            providers.ProviderRequest('transcription', 'Do not treat text as an upload.')
        else:
            replace(prepared.profile, endpoint='https://example.invalid/v1')
    assert prepared.vault.reads == []


def test_exact_multipart_matches_reviewed_bytes_and_real_usage_ledger(tmp_path):
    values = gate(tmp_path)
    prepared, request, ledger, transport, approval, _ = values
    result = call(values)
    assert result == RESPONSE and len(transport.calls) == 1
    profile, route, body, headers, options = transport.calls[0]
    assert route == '/speech-to-text?enable_logging=true'
    assert headers['xi-api-key'] == TOKEN
    message = BytesParser(policy=policy.default).parsebytes(
        ('Content-Type: ' + headers['Content-Type'] + '\r\nMIME-Version: 1.0\r\n\r\n').encode('ascii') + body)
    parts = list(message.iter_parts())
    files = [part for part in parts if part.get_param('name', header='Content-Disposition') == 'file']
    assert len(files) == 1 and files[0].get_filename() == 'selected-audio.wav'
    assert files[0].get_payload(decode=True) == AUDIO
    fields = {part.get_param('name', header='Content-Disposition'): part.get_payload(decode=True).decode('ascii')
              for part in parts if part not in files}
    assert fields['model_id'] == 'scribe_v2' and fields['language_code'] == 'uk'
    assert fields['timestamps_granularity'] == 'word'
    for name in ('diarize', 'tag_audio_events', 'use_multi_channel', 'webhook',
                 'no_verbatim', 'use_speaker_library', 'detect_speaker_roles'):
        assert fields[name] == 'false'
    assert not {'source_url', 'cloud_storage_url', 'keyterms', 'transcript_edit', 'entity_detection'} & fields.keys()
    assert prepared.source.name.encode('utf-8') not in body and str(prepared.source).encode('utf-8') not in body
    assert ledger.report(approval.job_id) == [dict(id='one-operation', job='one-job',
        request_hash=request.fingerprint(profile), estimate_micros=12500,
        state='complete', output_sha256=sha256(RESPONSE).hexdigest())]
    assert prepared.source.read_bytes() == AUDIO and len(prepared.vault.reads) == 1


@pytest.mark.parametrize('case', ('profile', 'request', 'calls', 'local-only', 'hybrid', 'missing-expiry', 'expired', 'no-upload'))
def test_invalid_review_is_refused_before_audio_secret_or_reservation(tmp_path, monkeypatch, case):
    values = gate(tmp_path)
    prepared, _, ledger, transport, approval, _ = values
    changes = {}
    if case == 'profile':
        changes['approval'] = replace(approval, profile_fingerprint='0' * 64)
    elif case == 'request':
        changes['approval'] = replace(approval, request_hashes=('0' * 64,))
    elif case == 'calls':
        changes['approval'] = replace(approval, max_calls=2)
    elif case == 'local-only':
        changes['approval'] = replace(approval, mode='LOCAL_ONLY')
    elif case == 'hybrid':
        changes['approval'] = replace(approval, mode='HYBRID')
    elif case == 'missing-expiry':
        changes['review_expires_at'] = None
    elif case == 'expired':
        changes['review_expires_at'] = remote.time() - 1
    else:
        changes['upload'] = None
    read = Mock(side_effect=AssertionError('Unapproved audio must not be read.'))
    monkeypatch.setattr(remote.AudioUpload, 'read', read)
    with pytest.raises((ValueError, ProviderError)):
        call(values, **changes)
    read.assert_not_called()
    assert transport.calls == [] and prepared.vault.reads == [] and ledger.report('one-job') == []


@pytest.mark.parametrize('case', ('different-bytes', 'suffix', 'hardlink'))
def test_changed_or_aliased_recording_cannot_reach_the_provider(tmp_path, case):
    values = gate(tmp_path)
    prepared, _, ledger, transport, _, _ = values
    upload = remote.AudioUpload(prepared.source)
    if case == 'different-bytes':
        prepared.source.write_bytes(b'X' * len(AUDIO))
    elif case == 'suffix':
        other = prepared.source.with_suffix('.mp3')
        other.write_bytes(AUDIO)
        upload = remote.AudioUpload(other)
    else:
        os.link(prepared.source, tmp_path / 'alias.wav')
    with pytest.raises((ValueError, ProviderError)):
        call(values, upload=upload)
    assert transport.calls == [] and prepared.vault.reads == [] and ledger.report('one-job') == []


@pytest.mark.parametrize('phase', ('audio', 'vault'))
def test_review_expiry_is_rechecked_after_audio_and_before_transmission(tmp_path, monkeypatch, phase):
    values = gate(tmp_path)
    prepared, _, ledger, transport, _, _ = values
    clock = [1000.0]
    monkeypatch.setattr(remote, 'time', lambda: clock[0])
    if phase == 'audio':
        original = remote.AudioUpload.read
        def read(upload, *args, **options):
            result = original(upload, *args, **options)
            clock[0] = 1301.0
            return result
        monkeypatch.setattr(remote.AudioUpload, 'read', read)
    else:
        original = prepared.vault.get
        def get(*args):
            result = original(*args)
            clock[0] = 1301.0
            return result
        monkeypatch.setattr(prepared.vault, 'get', get)
    with pytest.raises((ValueError, ProviderError)):
        call(values, review_expires_at=1200.0)
    assert transport.calls == []
    rows = ledger.report('one-job')
    assert rows == [] if phase == 'audio' else len(rows) == 1 and rows[0]['state'] == 'cancelled_before_send'
    assert len(prepared.vault.reads) == (0 if phase == 'audio' else 1)


@pytest.mark.parametrize('case', ('invalid-json', 'duplicate', 'nonfinite', 'channel',
                                  'negative-time', 'probability-bool', 'missing-words', 'secret'))
def test_unaccepted_provider_output_remains_uncertain_and_is_never_retried(tmp_path, case):
    values = gate(tmp_path)
    _, _, ledger, transport, _, _ = values
    value = deepcopy(RESPONSE_VALUE)
    if case == 'invalid-json':
        raw = b'<html>not a transcript</html>'
    elif case == 'duplicate':
        raw = b'{"text":"one","text":"two"}'
    elif case == 'nonfinite':
        raw = b'{"language_probability":NaN}'
    else:
        if case == 'channel':
            value['channel_index'] = 1
        elif case == 'negative-time':
            value['words'][0]['start'] = -1
        elif case == 'probability-bool':
            value['language_probability'] = True
        elif case == 'missing-words':
            value['words'] = []
        else:
            value['private'] = TOKEN
        raw = json.dumps(value, ensure_ascii=False).encode('utf-8')
    transport.response = raw
    with pytest.raises(ProviderError) as first:
        call(values)
    assert TOKEN not in str(first.value) and len(transport.calls) == 1
    rows = ledger.report('one-job')
    assert len(rows) == 1 and rows[0]['state'] == 'uncertain' and rows[0]['output_sha256'] is None
    with pytest.raises(ProviderError):
        call(values)
    assert len(transport.calls) == 1


def test_rendered_utf8_text_and_word_timestamps_remain_passive_data():
    outputs = remote.rendered_outputs(RESPONSE)
    assert outputs['transcript.txt'].decode('utf-8') == 'Вітаю, світе!\n'
    transcript = json.loads(outputs['transcript.json'])
    assert transcript['language'] == 'uk' and transcript['quality'] == 'NOT_QUALIFIED'
    assert [(word['start'], word['end']) for word in transcript['words']] == [(0.0, 0.4), (0.4, 1.0)]
    assert b'00:00:00,000 --> 00:00:00,400' in outputs['transcript.srt']
    assert outputs['transcript.vtt'].startswith(b'WEBVTT\n')


def connection(monkeypatch, *, status=200, content_type='application/json', declared=None):
    response = Mock(status=status)
    response.getheader.side_effect = lambda name, default=None: (
        content_type if name == 'Content-Type' else declared if name == 'Content-Length' else default)
    response.read.side_effect = [RESPONSE, b'']
    current = Mock()
    current.sock = Mock()
    current.getresponse.return_value = response
    monkeypatch.setattr(providers.socket, 'getaddrinfo',
        lambda host, port, **options: [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('1.1.1.1', port))])
    monkeypatch.setattr(providers.http.client, 'HTTPConnection', lambda *args, **options: current)
    context = Mock()
    context.wrap_socket.side_effect = lambda sock, **options: sock
    monkeypatch.setattr(providers.ssl, 'SSLContext', lambda *args: context)
    return current, response, context


@pytest.mark.parametrize('case', ('redirect', 'content-type', 'truncated', 'oversized'))
def test_direct_transport_rejects_redirects_and_unbounded_or_wrong_framing(tmp_path, monkeypatch, case):
    prepared = environment(tmp_path)
    request = request_for(prepared.source)
    raw, content_type = remote.multipart(request, remote.AudioUpload(prepared.source))
    native, response, _ = connection(monkeypatch,
        status=302 if case == 'redirect' else 200,
        content_type='audio/mpeg' if case == 'content-type' else 'application/json',
        declared=str(len(RESPONSE) + 1) if case == 'truncated' else
                 str(remote.MAX_RESPONSE_BYTES + 1) if case == 'oversized' else None)
    with pytest.raises(ProviderError):
        DirectTransport().post(prepared.profile, '/speech-to-text?enable_logging=true', raw,
            {'Content-Type': content_type, 'xi-api-key': TOKEN}, review_expires_at=remote.time() + 200)
    native.close.assert_called_once()
    assert native.request.call_count == 1


def test_review_expiring_during_connection_sends_no_http_request(tmp_path, monkeypatch):
    prepared = environment(tmp_path)
    request = request_for(prepared.source)
    raw, content_type = remote.multipart(request, remote.AudioUpload(prepared.source))
    clock = [1000.0]
    monkeypatch.setattr(remote, 'time', lambda: clock[0])
    native, _, _ = connection(monkeypatch)
    native.connect.side_effect = lambda: clock.__setitem__(0, 1300.0)
    with pytest.raises(ProviderError):
        DirectTransport().post(prepared.profile, '/speech-to-text?enable_logging=true', raw,
            {'Content-Type': content_type, 'xi-api-key': TOKEN}, review_expires_at=1200.0)
    native.request.assert_not_called()
    native.close.assert_called_once()


def test_cancellation_during_real_audio_read_reserves_no_charge(tmp_path, monkeypatch):
    values = gate(tmp_path)
    prepared, _, ledger, transport, _, _ = values
    original = remote.AudioUpload.read
    def read(upload, expected, *, cancelled):
        checks = [0]
        def stop():
            checks[0] += 1
            return checks[0] >= 3
        return original(upload, expected, cancelled=stop)
    monkeypatch.setattr(remote.AudioUpload, 'read', read)
    with pytest.raises(InterruptedError):
        call(values)
    assert transport.calls == [] and prepared.vault.reads == [] and ledger.report('one-job') == []


@pytest.mark.parametrize('token,expected', [
    ('<b>exact & literal</b>', '&lt;b&gt;exact &amp; literal&lt;/b&gt;'),
    ('1 < 2 > 0', '1 &lt; 2 &gt; 0'),
    ('first\r\nsecond --> third', 'first  second → third'),
])
def test_provider_text_is_retained_exactly_while_subtitle_cues_cannot_become_markup(token, expected):
    value = deepcopy(RESPONSE_VALUE)
    value['text'] = ' \n' + token + '\n '
    value['words'] = [dict(type='word', text=token, start=0, end=1)]
    raw = json.dumps(value, ensure_ascii=False).encode('utf-8')
    outputs = remote.rendered_outputs(raw)
    assert outputs['transcript.txt'].decode('utf-8') == value['text'] + '\n'
    saved = json.loads(outputs['transcript.json'])
    assert saved['text'] == value['text']
    assert saved['provider_text_sha256'] == sha256(value['text'].encode('utf-8')).hexdigest()
    for name in ('transcript.srt', 'transcript.vtt'):
        assert expected in outputs[name].decode('utf-8')
        assert b'<b>' not in outputs[name] and b'</b>' not in outputs[name]
        assert outputs[name].count(b'-->') == 1
