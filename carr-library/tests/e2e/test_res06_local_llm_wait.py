"""A local CPU model may be quiet before its first non-streaming response byte.

Synthetic clock and socket boundary; no connection, remote call or real model.
The production transport, header parser boundary, deadline and cancellation
checks are exercised without sleeping for several minutes.
"""
from http.client import HTTPMessage
import socket
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library import providers as api


PAYLOAD = b'{"choices":[{"message":{"content":"synthetic"}}]}'


@pytest.fixture
def simulate(monkeypatch):
    state = SimpleNamespace(now=0.0, sent=0, responses=0, closed=0, polls=[])

    def invoke(delay, *, local=True, adapter='openai-compatible', method='POST',
               cancel_at=None, status=200, broken_select=False):
        address = '127.0.0.1' if local else '93.184.216.34'
        endpoint = ('http://127.0.0.1:18089/v1' if local
                    else 'https://example.com/v1')
        capabilities = (('translation',) if adapter == api.LOCAL_TRANSLATION_PROVIDER
                        else ('llm',))
        profile = SimpleNamespace(local=local, provider=adapter, endpoint=endpoint,
                                  capabilities=capabilities)
        route = ('/languages' if method == 'GET' else '/translate') if (
            adapter == api.LOCAL_TRANSLATION_PROVIDER) else '/chat/completions'
        monkeypatch.setattr(api, 'monotonic', lambda: state.now)
        monkeypatch.setattr(api.socket, 'getaddrinfo', lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, '', (address, 18089))])
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        response = Mock(status=status, headers=HTTPMessage())
        response.headers['Content-Length'] = str(len(PAYLOAD))
        response.headers['Content-Type'] = 'application/json'
        response.getheader.side_effect = lambda name, default=None: response.headers.get(name, default)
        response.read.side_effect = [PAYLOAD, b'']

        class Connection:
            def __init__(self, host, port, timeout):
                self.sock = sock
                sock.settimeout(timeout)

            def connect(self):
                pass

            def request(self, *args, **kwargs):
                state.sent += 1

            def getresponse(self):
                state.responses += 1
                gap = max(0, delay - state.now)
                if gap > sock.gettimeout():
                    state.now += sock.gettimeout()
                    raise TimeoutError('synthetic ordinary I/O timeout')
                state.now += gap
                return response

            def close(self):
                state.closed += 1
                sock.close()

        def readable(readers, writers, errors, timeout):
            assert readers == [sock] and not writers and not errors
            state.polls.append(timeout)
            assert 0 < timeout <= api._LOCAL_LLM_HEADER_POLL
            if broken_select:
                raise OSError('synthetic selector failure')
            state.now = min(delay, state.now + timeout)
            return ([sock] if state.now >= delay else [], [], [])

        monkeypatch.setattr(api.http.client, 'HTTPConnection', Connection)
        monkeypatch.setattr(api, 'select', readable, raising=False)
        if not local:
            monkeypatch.setattr(api.ssl, 'SSLContext',
                                lambda *args: Mock(wrap_socket=Mock(return_value=sock)))
        try:
            if method == 'GET':
                return api.DirectTransport().get(
                    profile, route, {},
                    cancelled=lambda: cancel_at is not None and state.now >= cancel_at)
            return api.DirectTransport().post(
                profile, route, b'{}', {},
                cancelled=lambda: cancel_at is not None and state.now >= cancel_at)
        finally:
            sock.close()

    return state, invoke


@pytest.mark.parametrize('delay', [0, 0.1, 29, 31, 90, 121, 240, 299, 300, 420, 599])
def test_local_llm_waits_for_first_bytes_with_one_transmission(simulate, delay):
    state, invoke = simulate
    assert invoke(delay) == PAYLOAD
    assert state.now == pytest.approx(delay)
    assert state.sent == state.responses == state.closed == 1
    assert state.polls and max(state.polls) <= 0.2


@pytest.mark.parametrize('delay', [600, 601, 1000])
def test_local_llm_total_deadline_prevents_read_or_resend(simulate, delay):
    state, invoke = simulate
    with pytest.raises(api.ProviderError, match='total elapsed-time budget'):
        invoke(delay)
    assert state.now == pytest.approx(600)
    assert (state.sent, state.responses, state.closed) == (1, 0, 1)


@pytest.mark.parametrize('cancel_at', [0.1, 31, 121, 240, 420])
def test_cancellation_is_polled_during_long_quiet_interval(simulate, cancel_at):
    state, invoke = simulate
    with pytest.raises(api.ProviderError, match='cancelled'):
        invoke(599, cancel_at=cancel_at)
    assert cancel_at <= state.now <= cancel_at + 0.201
    assert (state.sent, state.responses, state.closed) == (1, 0, 1)


def test_cancellation_after_readiness_prevents_response_read(simulate):
    state, invoke = simulate
    with pytest.raises(api.ProviderError, match='cancelled'):
        invoke(31, cancel_at=31)
    assert (state.sent, state.responses, state.closed) == (1, 0, 1)


def test_selector_error_closes_without_retry(simulate):
    state, invoke = simulate
    with pytest.raises(api.ProviderError):
        invoke(31, broken_select=True)
    assert (state.sent, state.responses, state.closed) == (1, 0, 1)


def test_late_http_error_is_not_a_completed_proposal(simulate):
    state, invoke = simulate
    with pytest.raises(api.ProviderError, match='HTTP 503'):
        invoke(31, status=503)
    assert (state.sent, state.responses, state.closed) == (1, 1, 1)


@pytest.mark.parametrize('options', [
    {'local': False},
    {'adapter': api.LOCAL_TRANSLATION_PROVIDER, 'method': 'GET'},
])
def test_other_routes_keep_original_short_io_timeout(simulate, options):
    state, invoke = simulate
    with pytest.raises(api.ProviderError):
        invoke(31, **options)
    assert state.now == pytest.approx(30)
    assert not state.polls
    assert (state.sent, state.responses, state.closed) == (1, 1, 1)


@pytest.mark.parametrize('delay', [31, 599, 600, 601])
def test_local_translation_post_has_its_own_bounded_quiet_budget(simulate, delay):
    state, invoke = simulate
    if delay < 600:
        assert invoke(delay, adapter=api.LOCAL_TRANSLATION_PROVIDER) == PAYLOAD
        assert state.responses == 1
    else:
        with pytest.raises(api.ProviderError, match='total elapsed-time budget'):
            invoke(delay, adapter=api.LOCAL_TRANSLATION_PROVIDER)
        assert state.responses == 0
    assert state.now == pytest.approx(min(delay, 600))
    assert state.sent == state.closed == 1
    assert state.polls and max(state.polls) <= 0.2
