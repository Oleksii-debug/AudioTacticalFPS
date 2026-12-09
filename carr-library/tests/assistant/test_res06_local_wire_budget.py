"""Local chat has one byte budget across real transport and injected responses."""
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from types import SimpleNamespace

import pytest
from carr_library import providers
from carr_library.providers import (BudgetLedger, DirectTransport, JobApproval,
                                    ProviderError, ProviderGateway, ProviderProfile,
                                    ProviderRequest)


LIMIT = 4 * 1024 * 1024
ROUTE = '/chat/completions'


def response_bytes(size):
    start = b'{"choices":[{"message":{"content":"review"}}],"padding":"'
    end = b'"}'
    assert size >= len(start) + len(end)
    return start + b'x' * (size - len(start) - len(end)) + end


def profile(endpoint='http://127.0.0.1:8080/v1'):
    return ProviderProfile('local-fixture', 'Local fixture', 'openai-compatible',
                           endpoint, 'fixture-model', ('llm',), local=True)


@pytest.mark.parametrize('framing', ['length', 'close', 'chunked'])
@pytest.mark.parametrize('size', [LIMIT - 1, LIMIT, LIMIT + 1, LIMIT + 65536])
def test_real_local_http_response_limit(framing, size):
    data = response_bytes(size)
    calls = []
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def do_POST(self):
            calls.append((self.path, self.rfile.read(int(self.headers['Content-Length']))))
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            if framing == 'length':
                self.send_header('Content-Length', str(size))
            elif framing == 'chunked':
                self.send_header('Transfer-Encoding', 'chunked')
            else:
                self.send_header('Connection', 'close')
            self.end_headers()
            try:
                if framing == 'chunked':
                    for offset in range(0, len(data), 65536):
                        block = data[offset:offset+65536]
                        self.wfile.write(f'{len(block):x}\r\n'.encode() + block + b'\r\n')
                    self.wfile.write(b'0\r\n\r\n')
                else:
                    self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                # A bounded reader may disconnect before the server finishes.
                pass
    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
        thread = Thread(target=lambda: server.serve_forever(poll_interval=.01), daemon=True)
        thread.start()
        selected = profile(f'http://127.0.0.1:{server.server_port}/v1')
        try:
            if size > LIMIT:
                with pytest.raises(ProviderError, match='response exceeds its resource budget'):
                    DirectTransport().post(selected, ROUTE, b'{}', {})
            else:
                assert DirectTransport().post(selected, ROUTE, b'{}', {}) == data
        finally:
            server.shutdown()
            thread.join(timeout=3)
        assert calls == [('/v1/chat/completions', b'{}')]


@pytest.mark.parametrize('size', [LIMIT - 1, LIMIT, LIMIT + 1, LIMIT + 65536])
def test_injected_transport_cannot_bypass_local_llm_budget(tmp_path, size, monkeypatch):
    selected = profile()
    request = ProviderRequest('llm', 'Synthetic local review')
    approval = JobApproval('budget-test', selected.fingerprint,
                           (request.fingerprint(selected),), allow_loopback=True)
    ledger = BudgetLedger(tmp_path / 'ledger.sqlite')
    data = response_bytes(size)
    calls = []
    class Transport:
        def post(self, profile, route, payload, headers, **kwargs):
            calls.append(route)
            return data
    gateway = ProviderGateway(ledger, transport=Transport())
    kwargs = dict(approval=approval, operation_id='local-budget', estimated_micros=0)
    if size > LIMIT:
        decoder_calls = []
        def forbidden(*args, **kwargs):
            decoder_calls.append(True)
            raise AssertionError('Oversized injected response reached LLM JSON admission.')
        monkeypatch.setattr(providers, '_validate_llm_response', forbidden)
        with pytest.raises(ProviderError, match='uncertain'):
            gateway.perform(selected, request, **kwargs)
        row, = ledger.report('budget-test')
        assert row['state'] == 'uncertain' and row['output_sha256'] is None
        assert decoder_calls == []
    else:
        assert gateway.perform(selected, request, **kwargs) == data
        row, = ledger.report('budget-test')
        assert row['state'] == 'complete' and row['output_sha256'] == sha256(data).hexdigest()
    assert row['estimate_micros'] == 0
    with pytest.raises(ProviderError):
        gateway.perform(selected, request, **kwargs)
    assert calls == [ROUTE]


@pytest.mark.parametrize('provider,local,route,expected,capability', [
    ('openai-compatible', True, ROUTE, LIMIT, 'llm'),
    ('openai-compatible', False, ROUTE, 128 * 1024 * 1024, 'llm'),
    ('elevenlabs', False, '/music', 128 * 1024 * 1024, 'music'),
    ('elevenlabs', False, '/text-to-speech/id', 128 * 1024 * 1024, 'tts'),
    ('elevenlabs', False, '/sound-generation', 128 * 1024 * 1024, 'sound_effects'),
    ('libretranslate-local', True, '/translate', 1024 * 1024, 'translation'),
    ('google-translation-v2', False, '', 1024 * 1024, 'translation'),
    ('google-translation-v3', False, ':translateText', 1024 * 1024, 'translation'),
])
def test_shared_limit_does_not_reduce_other_capability_budgets(provider, local, route, expected, capability):
    selected = SimpleNamespace(provider=provider, local=local, capabilities=(capability,))
    assert providers._response_budget(selected, route) == expected


# A successful local planning response must have a single unambiguous HTTP
# framing. http.client ignores unsupported Transfer-Encoding values and can
# otherwise prefer chunked over an inconsistent Content-Length.
@pytest.mark.parametrize('transfer,length,chunked,accepted', [
    ((), (), False, True),
    ((), ('exact',), False, True),
    (('chunked',), (), True, True),
    (('CHUNKED',), (), True, True),
    (('chunked',), ('exact',), True, False),
    (('CHUNKED',), ('exact',), True, False),
    (('chunked',), ('zero',), True, False),
    (('chunked',), ('empty',), True, False),
    (('identity',), (), False, False),
    (('gzip',), (), False, False),
    (('gzip, chunked',), (), False, False),
    (('chunked, gzip',), (), False, False),
    (('chunked, chunked',), (), False, False),
    (('chunked', 'chunked'), (), True, False),
    (('chunked', 'identity'), (), True, False),
    (('identity', 'chunked'), (), False, False),
    (('',), (), False, False),
    (('identity',), ('exact',), False, False),
    ((), ('empty',), False, False),
    ((), ('exact', 'exact'), False, False),
    ((), ('comma',), False, False),
    ((), ('short',), False, False),
    ((), ('long',), False, False),
    ((), ('negative',), False, False),
    ((), ('signed',), False, False),
])
def test_local_http_framing_has_no_ambiguous_completion(tmp_path, transfer, length, chunked, accepted):
    data = b'{"choices":[{"message":{"content":"review"}}]}'
    lengths = {'exact': str(len(data)), 'zero': '0', 'empty': '',
               'comma': f'{len(data)}, {len(data)}', 'short': str(len(data) - 1),
               'long': str(len(data) + 1), 'negative': '-1', 'signed': f'+{len(data)}'}
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            calls.append(self.rfile.read(int(self.headers['Content-Length'])))
            self.send_response(200)
            self.send_header('Connection', 'close')
            self.send_header('Content-Type', 'application/json')
            for value in transfer:
                self.send_header('Transfer-Encoding', value)
            for value in length:
                self.send_header('Content-Length', lengths[value])
            self.end_headers()
            try:
                self.wfile.write(f'{len(data):x}\r\n'.encode() + data + b'\r\n0\r\n\r\n' if chunked else data)
            except (BrokenPipeError, ConnectionResetError):
                pass

    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
        thread = Thread(target=lambda: server.serve_forever(poll_interval=.01), daemon=True)
        thread.start()
        selected = profile(f'http://127.0.0.1:{server.server_port}/v1')
        request = ProviderRequest('llm', 'Synthetic local review')
        approval = JobApproval('framing-test', selected.fingerprint,
                               (request.fingerprint(selected),), allow_loopback=True)
        ledger = BudgetLedger(tmp_path / 'ledger.sqlite')
        gateway = ProviderGateway(ledger)
        kwargs = dict(approval=approval, operation_id='local-framing', estimated_micros=0)
        try:
            if accepted:
                assert gateway.perform(selected, request, **kwargs) == data
            else:
                with pytest.raises(ProviderError, match='uncertain'):
                    gateway.perform(selected, request, **kwargs)
            row, = ledger.report('framing-test')
            assert row['state'] == ('complete' if accepted else 'uncertain')
            assert row['output_sha256'] == (sha256(data).hexdigest() if accepted else None)
            assert row['estimate_micros'] == 0
            with pytest.raises(ProviderError):
                gateway.perform(selected, request, **kwargs)
            assert len(calls) == 1
        finally:
            server.shutdown()
            thread.join(timeout=3)
