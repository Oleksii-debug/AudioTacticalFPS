"""No network: exercise the standard library's actual HTTP wire parser."""
from io import BytesIO
from types import SimpleNamespace
import http.client
import socket

import pytest
from carr_library import providers


PAYLOAD = b'{"translatedText":"synthetic"}'


def chunk(data):
    return b'%x\r\n' % len(data) + data + b'\r\n0\r\n\r\n'


def wire(headers, body=PAYLOAD, status=b'200 OK'):
    return (b'HTTP/1.1 ' + status + b'\r\nContent-Type: application/json\r\n'
            b'Connection: close\r\n' + b''.join(h + b'\r\n' for h in headers)
            + b'\r\n' + body)


class WireSocket:
    def __init__(self, data):
        self.stream = BytesIO(data)

    def makefile(self, mode):
        assert mode == 'rb'
        return self.stream

    def settimeout(self, value):
        assert value > 0


@pytest.fixture
def transport(monkeypatch):
    calls = []
    monkeypatch.setattr(providers.socket, 'getaddrinfo', lambda *args, **kwargs: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', 8765))])
    monkeypatch.setattr(providers, 'MAX_TRANSLATION_RESPONSE', 64)

    def invoke(data, *, adapter='libretranslate-local', method='POST'):
        profile = SimpleNamespace(provider=adapter, endpoint='http://127.0.0.1:8765', local=True)
        state = SimpleNamespace(requests=[], closed=False, response=None)
        calls.append(state)

        class Connection:
            def __init__(self, host, port, timeout):
                assert (host, port) == ('127.0.0.1', 8765)
                self.sock = WireSocket(data)

            def connect(self):
                pass

            def request(self, method, route, body, headers):
                state.requests.append((method, route, body, headers))

            def getresponse(self):
                response = http.client.HTTPResponse(self.sock, method=method)
                response.begin()
                state.response = response
                # The standard HTTPConnection detaches close-delimited
                # responses. Its close alone cannot close this response.
                if response.will_close:
                    self.sock = None
                return response

            def close(self):
                state.closed = True

        monkeypatch.setattr(providers.http.client, 'HTTPConnection', Connection)
        client = providers.DirectTransport()
        if method == 'GET':
            return client.get(profile, '/languages', {})
        route = '/translate' if adapter == 'libretranslate-local' else '/chat/completions'
        return client.post(profile, route, b'{}', {})

    return invoke, calls


LENGTH = b'Content-Length: ' + str(len(PAYLOAD)).encode()
TE = b'Transfer-Encoding: '
CE = b'Content-Encoding: '


@pytest.mark.parametrize('headers,body', [
    ([LENGTH], PAYLOAD),
    ([b'content-length: 0' + str(len(PAYLOAD)).encode()], PAYLOAD),
    ([TE + b'chunked'], chunk(PAYLOAD)),
    ([TE + b'CHUNKED'], chunk(PAYLOAD)),
    ([], PAYLOAD),
    ([CE + b'identity', LENGTH], PAYLOAD),
    ([CE + b'Identity', TE + b'chunked'], chunk(PAYLOAD)),
    ([CE + b'IDENTITY'], PAYLOAD),
])
def test_supported_wire_framing(transport, headers, body):
    invoke, calls = transport
    assert invoke(wire(headers, body)) == PAYLOAD
    assert len(calls[0].requests) == 1 and calls[0].closed


@pytest.mark.parametrize('headers,body', [
    ([TE + b'chunked', LENGTH], chunk(PAYLOAD)),
    ([LENGTH, TE + b'chunked'], chunk(PAYLOAD)),
    ([TE + b'CHUNKED', LENGTH], chunk(PAYLOAD)),
    ([TE + b'identity'], PAYLOAD),
    ([TE + b'gzip'], PAYLOAD),
    ([TE + b'deflate'], PAYLOAD),
    ([TE + b'br'], PAYLOAD),
    ([TE + b'compress'], PAYLOAD),
    ([TE + b'gzip, chunked'], chunk(PAYLOAD)),
    ([TE + b'chunked, gzip'], PAYLOAD),
    ([TE + b'chunked, chunked'], PAYLOAD),
    ([TE + b'chunked', TE + b'chunked'], chunk(PAYLOAD)),
    ([TE + b'chunked', TE + b'gzip'], chunk(PAYLOAD)),
    ([TE + b'gzip', TE + b'chunked'], PAYLOAD),
    ([TE], PAYLOAD),
    ([TE + b'chunked '], PAYLOAD),
    ([CE + b'gzip', LENGTH], PAYLOAD),
    ([CE + b'br', LENGTH], PAYLOAD),
    ([CE + b'deflate', LENGTH], PAYLOAD),
    ([CE + b'compress', LENGTH], PAYLOAD),
    ([CE + b'zstd', LENGTH], PAYLOAD),
    ([CE + b'identity, gzip', LENGTH], PAYLOAD),
    ([CE + b'identity', CE + b'identity', LENGTH], PAYLOAD),
    ([CE + b'gzip', CE + b'identity', LENGTH], PAYLOAD),
    ([CE, LENGTH], PAYLOAD),
    ([b'Content-Length:'], PAYLOAD),
    ([b'Content-Length: ' + b'0' * 21 + str(len(PAYLOAD)).encode()], PAYLOAD),
    ([LENGTH, LENGTH], PAYLOAD),
    ([LENGTH, b'Content-Length: 1'], PAYLOAD),
    ([b'Content-Length: +30'], PAYLOAD),
    ([b'Content-Length: -1'], PAYLOAD),
    ([b'Content-Length: 30, 30'], PAYLOAD),
    ([b'Content-Length: 64.0'], PAYLOAD),
    ([b'Content-Length: 65'], b'x' * 65),
    ([TE + b'chunked'], chunk(b'x' * 65)),
    ([], b'x' * 65),
    ([b'Content-Length: 0'], b''),
    ([b'Content-Length: 64'], PAYLOAD),
    ([TE + b'chunked'], b'20\r\nshort'),
    ([TE + b'chunked'], b'garbage\r\n'),
])
def test_reject_ambiguous_unsupported_or_incomplete_wire(transport, headers, body):
    invoke, calls = transport
    with pytest.raises(providers.ProviderError) as error:
        invoke(wire(headers, body))
    assert 'synthetic' not in str(error.value)
    assert len(calls) == 1 and len(calls[0].requests) == 1 and calls[0].closed


@pytest.mark.parametrize('adapter,method', [
    ('libretranslate-local', 'GET'),
    ('libretranslate-local', 'POST'),
    ('openai-compatible', 'POST'),
])
def test_ambiguous_wire_rejected_for_all_local_routes(transport, adapter, method):
    invoke, calls = transport
    with pytest.raises(providers.ProviderError):
        invoke(wire([TE + b'chunked', LENGTH], chunk(PAYLOAD)), adapter=adapter, method=method)
    assert len(calls[0].requests) == 1 and calls[0].closed


@pytest.mark.parametrize('headers,body,status', [
    ([b'Content-Length: 65'], PAYLOAD, b'200 OK'),
    ([LENGTH], PAYLOAD, b'503 Service Unavailable'),
    ([LENGTH], PAYLOAD, b'302 Found'),
    ([TE + b'gzip'], PAYLOAD, b'200 OK'),
    ([CE + b'gzip'], PAYLOAD, b'200 OK'),
    ([TE + b'chunked', LENGTH], chunk(PAYLOAD), b'200 OK'),
])
def test_response_is_closed_on_rejection_even_after_detach(transport, headers, body, status):
    invoke, calls = transport
    with pytest.raises(providers.ProviderError):
        invoke(wire(headers, body, status))
    assert calls[0].response.closed and calls[0].response.fp is None
    assert calls[0].closed and len(calls[0].requests) == 1
