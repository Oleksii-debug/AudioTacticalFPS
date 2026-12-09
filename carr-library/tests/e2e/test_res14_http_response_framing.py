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
    monkeypatch.setattr(providers, 'MAX_TRANSLATION_RESPONSE', 64)
    tls = providers.ssl

    def invoke(data, *, adapter='libretranslate-local', method='POST', remote=False, dispatch=None):
        address, port = ('93.184.216.34', 443) if remote else ('127.0.0.1', 8765)
        endpoint = 'https://example.com/v1' if remote else 'http://127.0.0.1:8765'
        monkeypatch.setattr(providers.socket, 'getaddrinfo', lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, '', (address, port))])
        if remote:
            # Keep the real TLS policy object; replace only the handshake.
            def context(protocol):
                actual = tls.SSLContext(protocol)
                actual.wrap_socket = lambda sock, **kwargs: sock
                return actual
            monkeypatch.setattr(providers, 'ssl', SimpleNamespace(
                PROTOCOL_TLS_CLIENT=tls.PROTOCOL_TLS_CLIENT, SSLContext=context))
        profile = SimpleNamespace(provider=adapter, endpoint=endpoint, local=not remote,
                                  capabilities=('llm',) if adapter == 'openai-compatible' else ('translation',))
        state = SimpleNamespace(requests=[], closed=False, response=None)
        calls.append(state)

        expected_port = port

        class Connection:
            def __init__(self, host, port, timeout):
                assert (host, port) == (address, expected_port)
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
        if dispatch is not None:
            return dispatch(client)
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


@pytest.mark.parametrize('bad_headers', [
    [b'Content-Length : 30'], [b'Content-Length\t: 30'],
    [b'Transfer-Encoding : chunked'], [b'Transfer-Encoding\t: chunked'],
    [b'Content-Encoding : gzip'], [b'Content-Encoding\t: gzip'],
    [b'Bad Header'], [b'X\x00-Test: hello'], [b'X\x7f-Test: hello'],
    [b'X\xff-Test: hello'], [b'X-Test'], [b': no-name'],
    [b'X Test: hello'], [b'\x00'], [b'\x7f'],
    [b'X-Test: a\x00b'], [b'X-Test: a\x01b'], [b'X-Test: a\x0bb'],
    [b'X-Test: a\x0cb'], [b'X-Test: a\x1fb'], [b'X-Test: a\x7fb'],
    [b'X-Test: first\r\n second'], [b'X-Test: first\r\n\tsecond'],
    [b'X-Test: value\r\n Content-Length: 1'],
    [b'X-Test: value\r\n Transfer-Encoding: chunked'],
    [b'X-Test: value\r\n Content-Encoding: gzip'],
    [LENGTH, b'Transfer-Encoding : chunked'],
    [LENGTH, b'Content-Encoding : gzip'],
    [b'X Broken: ignored', LENGTH],
    [b'X Broken: ignored', TE + b'chunked'],
    [b'X Broken: ignored', CE + b'gzip'],
    [TE + b'chunked', b'Content-Length : 30'],
    [TE + b'chunked', b'X-Test: a\x00b'],
    [CE + b'identity', b'X-Test: a\x7fb'],
])
def test_parser_defect_cannot_hide_response_framing(transport, bad_headers):
    invoke, calls = transport
    body = chunk(PAYLOAD) if TE + b'chunked' in bad_headers else PAYLOAD
    with pytest.raises(providers.ProviderError) as error:
        invoke(wire(bad_headers, body))
    assert 'synthetic' not in str(error.value)
    assert calls[0].closed and len(calls[0].requests) == 1
    assert calls[0].response.closed and calls[0].response.fp is None


@pytest.mark.parametrize('headers,body', [
    ([b'X-Trace: ordinary', LENGTH], PAYLOAD),
    ([b'X-Trace: a\tb', LENGTH], PAYLOAD),
    ([b'X-Latin1: caf\xe9', LENGTH], PAYLOAD),
    ([b'X-Trace: first', b'X-Trace: second', LENGTH], PAYLOAD),
    ([b'X-Trace:', TE + b'chunked'], chunk(PAYLOAD)),
    ([b'X-Trace: ordinary'], PAYLOAD),
])
def test_valid_unrelated_headers_do_not_change_body_admission(transport, headers, body):
    invoke, calls = transport
    assert invoke(wire(headers, body)) == PAYLOAD
    assert calls[0].closed and calls[0].response.closed


LLM_BODY = b'{"choices":[{"message":{"content":"Synthetic result"}}]}'
LLM_LENGTH = b'Content-Length: ' + str(len(LLM_BODY)).encode()


def approved_job(tmp_path, remote):
    profile = providers.ProviderProfile('wire-review', 'Synthetic wire review', 'openai-compatible',
        'https://example.com/v1' if remote else 'http://127.0.0.1:8765', 'synthetic', ('llm',),
        credential_ref='url-api-' + '1' * 32 if remote else None, local=not remote)
    request = providers.ProviderRequest('llm', 'Synthetic request')
    approval = providers.JobApproval('wire-job', profile.fingerprint, (request.fingerprint(profile),),
        budget_micros=15 if remote else 0, max_calls=2,
        mode='APPROVED_REMOTE' if remote else 'LOCAL_ONLY', allow_loopback=not remote)
    ledger = providers.BudgetLedger(tmp_path / 'wire-budget.sqlite')
    vault = SimpleNamespace(get=lambda reference, binding: 'synthetic-token')
    estimate = 7 if remote else 0

    def dispatch(client, *, operation='first', amount=estimate):
        # Re-open the real ledger for each attempt to exercise persisted state.
        gateway = providers.ProviderGateway(providers.BudgetLedger(ledger.path), vault=vault, transport=client)
        return gateway.perform(profile, request, approval=approval, operation_id=operation,
                               estimated_micros=amount)

    return ledger, dispatch, estimate


@pytest.mark.parametrize('remote', [False, True], ids=['local-zero-budget', 'remote-reservation'])
@pytest.mark.parametrize('headers,body', [
    ([TE + b'chunked', LLM_LENGTH], chunk(LLM_BODY)),
    ([TE + b'gzip'], LLM_BODY),
    ([TE + b'identity'], LLM_BODY),
    ([CE + b'gzip', LLM_LENGTH], LLM_BODY),
    ([CE + b'br'], LLM_BODY),
    ([b'Content-Length : 1'], LLM_BODY),
    ([b'Transfer-Encoding : chunked'], LLM_BODY),
    ([b'X-Trace: a\x00b', LLM_LENGTH], LLM_BODY),
    ([b'X-Trace: first\r\n second', LLM_LENGTH], LLM_BODY),
    ([b'Content-Length:'], LLM_BODY),
])
def test_ledger_keeps_uncertain_reservation_after_rejected_wire(transport, tmp_path, remote, headers, body):
    invoke, calls = transport
    ledger, dispatch, estimate = approved_job(tmp_path, remote)
    with pytest.raises(providers.ProviderError, match='uncertain charge') as error:
        invoke(wire(headers, body), adapter='openai-compatible', remote=remote, dispatch=dispatch)
    assert 'synthetic-token' not in str(error.value)
    row, = ledger.report('wire-job')
    assert row['state'] == 'uncertain' and row['estimate_micros'] == estimate
    assert row['output_sha256'] is None
    assert len(calls[0].requests) == 1 and calls[0].closed
    # Even though the new response is valid and another reservation fits the
    # budget, the interrupted job cannot send another request automatically.
    with pytest.raises(providers.ProviderError, match='Reconcile the previous'):
        invoke(wire([LLM_LENGTH], LLM_BODY), adapter='openai-compatible', remote=remote,
               dispatch=lambda client: dispatch(client, operation='second'))
    assert not calls[1].requests
    ledger.reconcile_no_charge('first', confirmed=True)
    assert invoke(wire([LLM_LENGTH], LLM_BODY), adapter='openai-compatible', remote=remote,
                  dispatch=lambda client: dispatch(client, operation='second')) == LLM_BODY
    rows = ledger.report('wire-job')
    assert [row['state'] for row in rows] == ['reconciled_no_charge', 'complete']
    assert rows[1]['output_sha256'] == providers.sha256(LLM_BODY).hexdigest()
    assert len(calls[2].requests) == 1 and calls[2].closed


@pytest.mark.parametrize('remote', [False, True], ids=['local-zero-budget', 'remote-reservation'])
def test_ledger_budget_rejection_precedes_any_wire_request(transport, tmp_path, remote):
    invoke, calls = transport
    ledger, dispatch, _ = approved_job(tmp_path, remote)
    with pytest.raises(providers.ProviderError, match='budget'):
        invoke(wire([LLM_LENGTH], LLM_BODY), adapter='openai-compatible', remote=remote,
               dispatch=lambda client: dispatch(client, amount=16))
    assert not calls[0].requests and ledger.report('wire-job') == []
