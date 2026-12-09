"""Actual owned TCP/multipart exchange; authored JSON is not model inference."""
from email import policy
from email.parser import BytesParser
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
from threading import Event, Thread
from time import monotonic
from types import SimpleNamespace
import wave

import pytest

from carr_library.provider_audio import AudioSample, ProviderAudioRequest
from carr_library.providers import BudgetLedger, JobApproval, ProviderError, ProviderGateway, ProviderProfile


def wav():
    stream = BytesIO()
    with wave.open(stream, 'wb') as output:
        output.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        output.writeframes(b'\x11\x00' * 16000)
    return stream.getvalue()


@pytest.fixture
def peer(tmp_path):
    state = SimpleNamespace(calls=[], errors=[], entered=Event(), release=Event(), quiet=False,
                            code=200, content_type='application/json',
                            raw=json.dumps({'text': 'Synthetic public transcript.'}).encode())
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def do_POST(self):
            try:
                size = int(self.headers['Content-Length'])
                if not 0 < size < 21 * 1024 * 1024:
                    raise ValueError('Wrong declared length.')
                body = self.rfile.read(size)
                if len(body) != size:
                    raise ValueError('Partial fixture request.')
                state.calls.append((self.path, dict(self.headers), body))
                state.entered.set()
                if state.quiet and not state.release.wait(5):
                    raise ValueError('Fixture release timed out.')
                self.send_response(state.code)
                self.send_header('Content-Type', state.content_type)
                self.send_header('Content-Length', str(len(state.raw)))
                self.end_headers()
                self.wfile.write(state.raw)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError) as error:
                if not state.quiet:
                    state.errors.append(type(error).__name__)
            except Exception as error:
                state.errors.append(type(error).__name__)
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = True
    thread = Thread(target=lambda: server.serve_forever(poll_interval=.01), daemon=True)
    thread.start()
    selected = ProviderProfile('local-asr', 'Owned synthetic transcription peer',
        'openai-compatible', f'http://127.0.0.1:{server.server_port}/v1',
        'synthetic-transcriber', ('transcription',), local=True)
    request = ProviderAudioRequest('transcription', (AudioSample('sample-001.wav', wav()),), True,
                                   language='uk')
    consent = JobApproval('synthetic-audio-job', selected.fingerprint,
        (request.fingerprint(selected),), 0, max_calls=1, mode='LOCAL_ONLY', allow_loopback=True)
    ledger = BudgetLedger(tmp_path / 'ledger.sqlite')
    gateway = ProviderGateway(ledger)
    try:
        yield SimpleNamespace(state=state, profile=selected, request=request,
                              approval=consent, ledger=ledger, gateway=gateway)
    finally:
        state.release.set()
        server.shutdown()
        server.server_close()
        thread.join(3)
        assert not thread.is_alive() and not state.errors


def perform(peer, *, gateway=None, operation='owned-audio-operation', **changes):
    return (gateway or peer.gateway).perform(peer.profile, peer.request, approval=peer.approval,
        operation_id=operation, estimated_micros=0, **changes)


def test_real_numeric_loopback_transmits_exact_multipart_and_settles_once(peer):
    raw = perform(peer)
    assert raw == peer.state.raw and len(peer.state.calls) == 1
    route, headers, body = peer.state.calls[0]
    assert route == '/v1/audio/transcriptions'
    assert headers['Accept'] == 'application/json' and 'Authorization' not in headers
    assert headers['Content-Length'] == str(len(body)) and 'Transfer-Encoding' not in headers
    message = BytesParser(policy=policy.default).parsebytes(
        ('Content-Type: ' + headers['Content-Type'] + '\r\n\r\n').encode() + body)
    assert message.is_multipart() and not message.defects
    parts = list(message.iter_parts())
    fields = {part.get_param('name', header='content-disposition'): part.get_payload(decode=True)
              for part in parts if part.get_filename() is None}
    assert fields == {'model': b'synthetic-transcriber', 'response_format': b'json', 'language': b'uk'}
    files = [part for part in parts if part.get_filename() is not None]
    assert len(files) == 1 and files[0].get_filename() == 'sample-001.wav'
    assert files[0].get_content_type() == 'audio/wav'
    assert files[0].get_payload(decode=True) == peer.request.samples[0].data
    row = peer.ledger.report(peer.approval.job_id)[0]
    assert row['state'] == 'complete' and row['output_sha256'] == sha256(raw).hexdigest()
    reopened = ProviderGateway(BudgetLedger(peer.ledger.path))
    with pytest.raises(ProviderError):
        perform(peer, gateway=reopened)
    assert len(peer.state.calls) == 1


def test_actual_sent_upload_cancels_waiting_reply_and_retains_uncertain_reservation(peer):
    peer.state.quiet = True
    started = monotonic()
    with pytest.raises(ProviderError, match='uncertain'):
        perform(peer, cancelled=peer.state.entered.is_set)
    assert monotonic() - started < 3
    assert peer.state.entered.is_set() and len(peer.state.calls) == 1
    row = peer.ledger.report(peer.approval.job_id)[0]
    assert row['state'] == 'uncertain' and row['output_sha256'] is None
    reopened = ProviderGateway(BudgetLedger(peer.ledger.path))
    for operation in ('owned-audio-operation', 'different-operation'):
        with pytest.raises(ProviderError):
            perform(peer, gateway=reopened, operation=operation)
    assert len(peer.state.calls) == 1


@pytest.mark.parametrize('bad_response', ['wrong-content-type', 'quota-refusal'])
def test_actual_invalid_or_rate_limited_reply_cannot_be_saved_or_retried(peer, bad_response):
    if bad_response == 'wrong-content-type':
        peer.state.content_type = 'audio/mpeg'
    else:
        peer.state.code = 429
        peer.state.raw = b'fixture-sensitive-provider-error'
    with pytest.raises(ProviderError, match='uncertain') as error:
        perform(peer)
    assert 'fixture-sensitive-provider-error' not in str(error.value)
    assert peer.ledger.report(peer.approval.job_id)[0]['state'] == 'uncertain'
    assert len(peer.state.calls) == 1
    with pytest.raises(ProviderError):
        perform(peer, gateway=ProviderGateway(BudgetLedger(peer.ledger.path)))
    assert len(peer.state.calls) == 1
