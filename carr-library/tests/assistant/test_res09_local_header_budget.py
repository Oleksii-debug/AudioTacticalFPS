"""Deterministic elapsed-time transport checks; no real inference or network."""
import socket
from types import SimpleNamespace

import pytest

from carr_library import providers as p


class SimulatedHTTP:
    def __init__(self, monkeypatch, ready, *, status=200):
        self.now, self.ready, self.status = 0.0, ready, status
        self.requests, self.polls, self.closed, self.headers = [], 0, 0, 0
        self.read_timeouts = []
        self.raw = b'{"translatedText":"fixture"}'
        monkeypatch.setattr(p, 'monotonic', lambda: self.now)
        monkeypatch.setattr(p, 'select', self.select)
        monkeypatch.setattr(p.socket, 'getaddrinfo', lambda host, port, **kw:
                            [(socket.AF_INET, socket.SOCK_STREAM, 0, '', (host, port))])
        monkeypatch.setattr(p.http.client, 'HTTPConnection', self.connect)

    def select(self, readers, writers, errors, timeout):
        self.polls += 1
        self.now = min(self.now + timeout, self.ready)
        return (readers if self.now >= self.ready else [], [], [])

    def connect(self, address, port, timeout):
        owner = self
        class Connection:
            def __init__(self):
                # A real but unconnected socket satisfies the transport type check.
                # Windows implements socketpair with TCP bind/connect, which the
                # strict offline source runner correctly forbids.
                self.sock = socket.socket()
                self.sock.settimeout(timeout)
            def connect(self):
                pass
            def request(self, method, route, body, headers):
                owner.requests.append((method, route, body, headers))
            def getresponse(self):
                owner.headers += 1
                wait = max(0, owner.ready - owner.now)
                if wait > self.sock.gettimeout():
                    owner.now += self.sock.gettimeout()
                    raise socket.timeout('simulated quiet inference')
                owner.now += wait
                connection = self
                class Response:
                    status = owner.status
                    def getheader(self, name, default=None):
                        return {'Content-Type': 'application/json',
                                'Content-Length': str(len(owner.raw))}.get(name, default)
                    def read(self, size):
                        owner.read_timeouts.append(connection.sock.gettimeout())
                        if len(owner.read_timeouts) == 1:
                            return owner.raw
                        return b''
                    def close(self):
                        pass
                return Response()
            def close(self):
                owner.closed += 1
                self.sock.close()
        return Connection()


LOCAL = SimpleNamespace(provider='libretranslate-local', local=True,
                        capabilities=('translation',), endpoint='http://127.0.0.1:5000')
REMOTE = SimpleNamespace(provider='google-translation-v2', local=False,
                         capabilities=('translation',), endpoint='http://8.8.8.8')  # simulated only
LLM = SimpleNamespace(provider='openai-compatible', local=True,
                      capabilities=('llm',), endpoint='http://127.0.0.1:5000')


@pytest.mark.parametrize('ready', [0, 1, 29, 31, 45, 121, 299, 599])
def test_local_translation_quiet_inference(monkeypatch, ready):
    sim = SimulatedHTTP(monkeypatch, ready)
    result = p.DirectTransport().post(LOCAL, '/translate', b'{}', {})
    assert result == sim.raw
    assert len(sim.requests) == sim.headers == sim.closed == 1
    assert sim.requests[0][:3] == ('POST', '/translate', b'{}')
    assert sim.polls >= 1
    assert all(0 < timeout <= 30 for timeout in sim.read_timeouts)


@pytest.mark.parametrize('ready', [600, 601, 900])
def test_local_translation_total_deadline(monkeypatch, ready):
    sim = SimulatedHTTP(monkeypatch, ready)
    with pytest.raises(p.ProviderError, match='total elapsed-time budget'):
        p.DirectTransport().post(LOCAL, '/translate', b'{}', {})
    assert len(sim.requests) == sim.closed == 1
    assert sim.headers == 0
    assert sim.now == pytest.approx(600)


@pytest.mark.parametrize('cancel_at', [0, 1, 31, 120, 599])
def test_cancel_without_resending(monkeypatch, cancel_at):
    sim = SimulatedHTTP(monkeypatch, 700)
    with pytest.raises(p.ProviderError, match='cancelled'):
        p.DirectTransport().post(LOCAL, '/translate', b'{}', {},
                                 cancelled=lambda: sim.now >= cancel_at)
    assert len(sim.requests) == sim.closed == (0 if cancel_at == 0 else 1)
    assert sim.headers == 0
    assert sim.now <= cancel_at + 0.201


@pytest.mark.parametrize('profile,method,route', [
    (LOCAL, 'GET', '/languages'),
    (REMOTE, 'POST', ''),
])
def test_other_translation_routes_keep_short_io_cap(monkeypatch, profile, method, route):
    sim = SimulatedHTTP(monkeypatch, 31)
    transport = p.DirectTransport()
    with pytest.raises(p.ProviderError, match='request failed'):
        if method == 'GET':
            transport.get(profile, route, {})
        else:
            transport.post(profile, route, b'{}', {})
    assert len(sim.requests) == sim.headers == sim.closed == 1
    assert sim.polls == 0
    assert sim.now == pytest.approx(30)


@pytest.mark.parametrize('ready,success', [(31, True), (599, True), (601, False)])
def test_existing_local_llm_deadline_unchanged(monkeypatch, ready, success):
    sim = SimulatedHTTP(monkeypatch, ready)
    if success:
        assert p.DirectTransport().post(LLM, '/chat/completions', b'{}', {}) == sim.raw
    else:
        with pytest.raises(p.ProviderError, match='total elapsed-time budget'):
            p.DirectTransport().post(LLM, '/chat/completions', b'{}', {})
    assert len(sim.requests) == sim.closed == 1


@pytest.mark.parametrize('headers,route', [({'Authorization': 'fixture'}, '/translate'),
                                          ({}, '/other')])
def test_local_scope_and_credentials_rejected_before_send(monkeypatch, headers, route):
    sim = SimulatedHTTP(monkeypatch, 31)
    with pytest.raises(p.ProviderError, match='Invalid local translation'):
        p.DirectTransport().post(LOCAL, route, b'{}', headers)
    assert not sim.requests
    assert sim.polls == sim.closed == 0


def test_http_error_is_not_retried(monkeypatch):
    sim = SimulatedHTTP(monkeypatch, 31, status=503)
    with pytest.raises(p.ProviderError, match='HTTP 503; no automatic retry'):
        p.DirectTransport().post(LOCAL, '/translate', b'{}', {})
    assert len(sim.requests) == sim.headers == sim.closed == 1
