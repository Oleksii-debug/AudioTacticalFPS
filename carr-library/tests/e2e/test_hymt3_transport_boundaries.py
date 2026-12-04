"""Finite owned loopback contracts for the real Hy3 DirectTransport branch.

The application profile, routes, 180-second production allowance and body cap
are unchanged. Only the test connection's destination port is redirected from
the fixed advertised origin to this fixture's already-owned ephemeral socket.
The real HTTPConnection, HTTPResponse, guarded SocketIO and read1 path remain.
No model, credentials, remote listener or application/native child is used.
"""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Event, Thread
from types import SimpleNamespace

import pytest

from carr_library import providers as api
from carr_library.assistant import translation_hymt3 as hy
from carr_library.assistant import translation_hymt3_protocol as wire


BODY = b'{"fixture":"body\\r\\nbytes"}'
PREFIX = b'{"fixture":'
TAIL = b'"remaining"}'
PAYLOAD = b'{}'


def profile():
    return api.ProviderProfile('a' * 32, 'Finite local Hy3 exchange',
        api.HYMT3_TRANSLATION_PROVIDER, hy.ORIGIN, hy.MODEL,
        ('translation',), local=True)


def note(first, later):
    add = getattr(first, 'add_note', None)
    if callable(add):
        add('Finite loopback fixture cleanup also failed: ' + repr(later))


@contextmanager
def exchange(monkeypatch, *, mode='length', body=BODY, route='/tokenize',
             after_headers=None, after_read=None, before_read=None,
             response_error=None, connection_error=None,
             after_response_close=None, after_connection_close=None):
    """Own exactly one finite HTTP request and positively join its server."""
    state = SimpleNamespace(calls=[], errors=[], release=Event(), reads=[],
        read_limits=[], responses=[], connections=[], sockets=[],
        response_closes=0, connection_closes=0, observed=[])
    if mode == 'staged':
        body = PREFIX + TAIL

    class Server(HTTPServer):
        def handle_error(self, request, client_address):
            import sys
            state.errors.append(sys.exc_info()[1])

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def setup(self):
            self.request.settimeout(3)
            super().setup()

        def do_POST(self):
            if (self.path != route or self.headers.get('Host') != '127.0.0.1:18095'
                    or self.headers.get('Content-Type') != 'application/json'
                    or self.headers.get('Content-Length') != str(len(PAYLOAD))):
                raise AssertionError('Only the exact finite Hy3 request is admitted.')
            received = self.rfile.read(len(PAYLOAD))
            if received != PAYLOAD:
                raise AssertionError('The original finite request body changed.')
            state.calls.append((self.path, received))
            headers = (b'HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n'
                       b'Connection: close\r\n')
            if mode in ('length', 'staged', 'truncated'):
                length = len(body) + (9 if mode == 'truncated' else 0)
                headers += b'Content-Length: ' + str(length).encode('ascii') + b'\r\n'
                payload = body
            elif mode in ('chunked', 'malformed-chunk', 'truncated-chunk'):
                headers += b'Transfer-Encoding: chunked\r\n'
                if mode == 'chunked':
                    payload = b''.join(format(len(part), 'x').encode('ascii')
                        + b'\r\n' + part + b'\r\n'
                        for part in (body[:5], body[5:])) + b'0\r\n\r\n'
                elif mode == 'malformed-chunk':
                    payload = (format(len(body), 'x').encode('ascii') + b'\r\n'
                        + body + b'\r\nnot-a-size\r\n')
                else:
                    payload = format(len(body) + 9, 'x').encode('ascii') + b'\r\n' + body
            elif mode == 'close':
                payload = body
            else:
                raise AssertionError('An undeclared finite response mode was selected.')
            try:
                if mode == 'staged':
                    self.connection.sendall(headers + b'\r\n' + PREFIX)
                    if not state.release.wait(3):
                        raise AssertionError('The finite partial-body reader did not release its server.')
                    self.connection.sendall(TAIL)
                else:
                    self.connection.sendall(headers + b'\r\n' + payload)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                # A deliberately cancelled/failed client may close its own peer.
                pass
            self.close_connection = True

    server = Server(('127.0.0.1', 0), Handler)
    server.timeout = 3
    actual_port = server.server_address[1]
    original_connection = api.http.client.HTTPConnection

    class OwnedConnection(original_connection):
        def __init__(self, host, port=None, **options):
            if host != '127.0.0.1' or port != 18095:
                raise AssertionError('The application attempted a different origin.')
            self.fixture_armed = False
            self.fixture_closed = False
            super().__init__('127.0.0.1', actual_port, **options)
            state.connections.append(self)

        def connect(self):
            super().connect()
            state.sockets.append(self.sock)

        def getresponse(self):
            response = super().getresponse()
            state.responses.append(response)
            real_read = response.read1
            real_close = response.close
            local = {'reads': 0, 'closed': False}

            def read1(amount=-1):
                local['reads'] += 1
                state.read_limits.append(amount)
                if before_read is not None:
                    before_read(state, local['reads'])
                block = real_read(amount)
                state.reads.append(block)
                if after_read is not None:
                    after_read(state, block)
                return block

            def close():
                real_close()
                if not local['closed']:
                    local['closed'] = True
                    state.response_closes += 1
                    if after_response_close is not None:
                        after_response_close(state)
                    if response_error is not None:
                        raise response_error

            response.read1 = read1
            response.close = close
            self.fixture_armed = True
            if after_headers is not None:
                after_headers(state)
            return response

        def close(self):
            super().close()
            if self.fixture_armed and not self.fixture_closed:
                self.fixture_closed = True
                state.connection_closes += 1
                if after_connection_close is not None:
                    after_connection_close(state)
                if connection_error is not None:
                    raise connection_error

    thread = Thread(target=server.handle_request, name='finite-hy3-http', daemon=False)
    primary, started = None, False
    try:
        with monkeypatch.context() as patch:
            patch.setattr(api.http.client, 'HTTPConnection', OwnedConnection)
            thread.start()
            started = True
            yield state
    except BaseException as error:
        primary = error
        raise
    finally:
        state.release.set()
        cleanup = []
        if started:
            try:
                thread.join(5)
                if thread.is_alive():
                    raise AssertionError('The finite owned HTTP thread did not settle.')
            except BaseException as error:
                cleanup.append(error)
        try:
            server.server_close()
        except BaseException as error:
            cleanup.append(error)
        cleanup.extend(state.errors)
        if primary is not None:
            for error in cleanup:
                note(primary, error)
        elif cleanup:
            for error in cleanup[1:]:
                note(cleanup[0], error)
            raise cleanup[0]


def post(state, *, route='/tokenize', cancelled=lambda: False, observer=None):
    def observe(raw, complete):
        assert type(raw) is bytes and type(complete) is bool
        state.observed.append((raw, complete))
        if observer is not None:
            observer(raw, complete)

    return api.DirectTransport().post(profile(), route, PAYLOAD, {},
        cancelled=cancelled, observe_body=observe)


def settled(state, route='/tokenize'):
    assert state.calls == [(route, PAYLOAD)]
    assert len(state.connections) == len(state.responses) == len(state.sockets) == 1
    assert state.response_closes == state.connection_closes == 1
    assert state.responses[0].isclosed()
    assert state.connections[0].sock is None
    assert state.sockets[0].fileno() == -1
    assert len(state.observed) == 1
    assert all(type(limit) is int and 0 < limit <= 65536 for limit in state.read_limits)


@pytest.mark.parametrize('mode', ['length', 'chunked', 'close'])
@pytest.mark.parametrize('route', ['/tokenize', '/completion'])
def test_real_entity_and_eof_keep_exact_bytes_then_close_both_owners(monkeypatch, mode, route):
    with exchange(monkeypatch, mode=mode, route=route) as state:
        assert post(state, route=route) == BODY
        assert state.observed == [(BODY, True)]
        assert b''.join(state.reads) == BODY and state.reads[-1] == b''
        settled(state, route)


def test_invalid_utf8_is_retained_as_original_entity_without_replacement(monkeypatch):
    raw = b'\x00\xff\xfe{"tokens":[\x80]}\r\n'
    with exchange(monkeypatch, body=raw) as state:
        assert post(state) == raw
        assert state.observed == [(raw, True)]
        with pytest.raises(ValueError):
            wire.decode(raw)
        settled(state)


@pytest.mark.parametrize('mode', ['truncated', 'malformed-chunk', 'truncated-chunk'])
def test_real_incomplete_framing_retains_only_returned_partial_bytes(monkeypatch, mode):
    raw = b'{"tokens":[\xff'
    with exchange(monkeypatch, mode=mode, body=raw) as state:
        with pytest.raises(api.ProviderError) as caught:
            post(state)
        assert state.observed == [(raw, False)]
        assert b''.join(state.reads) == raw
        assert 'not-a-size' not in str(caught.value)
        settled(state)


def test_existing_one_byte_over_limit_probe_survives_only_as_rejected_body(monkeypatch):
    assert api.MAX_TRANSLATION_RESPONSE == wire.MAX_RESPONSE == 1024 * 1024
    raw = b'x' * (wire.MAX_RESPONSE + 1)
    with exchange(monkeypatch, mode='close', body=raw) as state:
        with pytest.raises(api.ProviderError, match='resource budget'):
            post(state)
        assert state.observed == [(raw, False)]
        assert len(b''.join(state.reads)) == wire.MAX_RESPONSE + 1
        settled(state)


def test_stop_after_real_headers_closes_without_claiming_unread_body(monkeypatch):
    cancelled = Event()
    with exchange(monkeypatch, after_headers=lambda state: cancelled.set()) as state:
        with pytest.raises(api.ProviderError, match='cancelled'):
            post(state, cancelled=cancelled.is_set)
        assert state.reads == []
        assert state.observed == [(b'', False)]
        settled(state)


def test_stop_after_real_partial_read_preserves_that_prefix_and_closes(monkeypatch):
    cancelled = Event()

    def received(state, block):
        if block:
            assert block == PREFIX
            cancelled.set()
            state.release.set()

    with exchange(monkeypatch, mode='staged', after_read=received) as state:
        with pytest.raises(api.ProviderError, match='cancelled'):
            post(state, cancelled=cancelled.is_set)
        assert state.observed == [(PREFIX, False)]
        assert state.reads == [PREFIX]
        settled(state)


def test_stop_after_real_eof_retains_complete_bytes_without_completed_exchange(monkeypatch):
    cancelled = Event()

    def received(state, block):
        if not block:
            cancelled.set()

    with exchange(monkeypatch, after_read=received) as state:
        with pytest.raises(api.ProviderError, match='cancelled'):
            post(state, cancelled=cancelled.is_set)
        assert state.observed == [(BODY, False)]
        assert b''.join(state.reads) == BODY
        settled(state)


@pytest.mark.parametrize('phase', ['headers', 'partial', 'eof'])
def test_actual_stream_spends_the_one_unchanged_180_second_absolute_budget(monkeypatch, phase):
    clock = [1000.0]
    monkeypatch.setattr(api, 'monotonic', lambda: clock[0])

    def headers(state):
        if phase == 'headers':
            clock[0] += 180.0

    def received(state, block):
        if phase == 'partial' and block:
            assert block == PREFIX
            clock[0] += 180.0
            state.release.set()
        elif phase == 'eof' and not block:
            clock[0] += 180.0

    with exchange(monkeypatch, mode='staged' if phase == 'partial' else 'length',
                  after_headers=headers, after_read=received) as state:
        with pytest.raises(api.ProviderError, match='elapsed-time'):
            post(state)
        expected = b'' if phase == 'headers' else PREFIX if phase == 'partial' else BODY
        assert state.observed == [(expected, False)]
        assert clock == [1180.0]
        settled(state)


def test_real_eof_before_the_180_second_boundary_is_still_accepted(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(api, 'monotonic', lambda: clock[0])

    def received(state, block):
        if not block:
            clock[0] += 179.0

    with exchange(monkeypatch, after_read=received) as state:
        assert post(state) == BODY
        assert clock == [1179.0]
        assert state.observed == [(BODY, True)]
        settled(state)


def test_read_error_remains_first_through_observer_and_both_actual_closes(monkeypatch):
    first = api.ProviderError('first finite read failure')
    observer_error = OSError('later finite observer failure')
    response_error = RuntimeError('later finite response close')
    connection_error = RuntimeError('later finite connection close')

    def received(state, block):
        if block:
            assert block == PREFIX
            state.release.set()

    def before(state, number):
        if number == 2:
            raise first

    def observer(raw, complete):
        raise observer_error

    with exchange(monkeypatch, mode='staged', after_read=received, before_read=before,
                  response_error=response_error, connection_error=connection_error) as state:
        with pytest.raises(api.ProviderError) as caught:
            post(state, observer=observer)
        assert caught.value is first
        assert state.observed == [(PREFIX, False)]
        notes = getattr(first, '__notes__', ())
        assert len(notes) == 3
        assert 'retain original' in notes[0]
        assert 'HTTP close' in notes[1] and 'HTTP close' in notes[2]
        settled(state)


def test_observer_error_remains_first_after_real_body_and_both_close_errors(monkeypatch):
    first = OSError('first finite original storage failure')

    def observer(raw, complete):
        raise first

    with exchange(monkeypatch, response_error=RuntimeError('later response close'),
                  connection_error=RuntimeError('later connection close')) as state:
        with pytest.raises(OSError) as caught:
            post(state, observer=observer)
        assert caught.value is first
        assert state.observed == [(BODY, True)]
        assert len(getattr(first, '__notes__', ())) == 2
        settled(state)


@pytest.mark.parametrize('owner', ['response', 'connection'])
def test_sole_close_error_refuses_success_after_retaining_the_original(monkeypatch, owner):
    first = OSError('first finite ' + owner + ' close failure')
    options = {owner + '_error': first}
    with exchange(monkeypatch, **options) as state:
        with pytest.raises(OSError) as caught:
            post(state)
        assert caught.value is first
        assert state.observed == [(BODY, True)]
        assert not getattr(first, '__notes__', ())
        settled(state)


@pytest.mark.parametrize('phase', ['observer', 'response', 'connection'])
@pytest.mark.parametrize('trigger', ['deadline', 'stop'])
def test_final_admission_spends_same_budget_and_observes_stop_after_original_and_closes(
        monkeypatch, phase, trigger):
    clock, cancelled, reached = [1000.0], Event(), []
    monkeypatch.setattr(api, 'monotonic', lambda: clock[0])

    def trip(state=None):
        reached.append(phase)
        if trigger == 'deadline':
            clock[0] = 1180.0
        else:
            cancelled.set()

    options = {}
    if phase != 'observer':
        options['after_' + phase + '_close'] = trip
    observer = (lambda raw, complete: trip()) if phase == 'observer' else None
    with exchange(monkeypatch, **options) as state:
        with pytest.raises(api.ProviderError,
                match='elapsed-time' if trigger == 'deadline' else 'cancelled'):
            post(state, cancelled=cancelled.is_set, observer=observer)
        assert reached == [phase]
        assert clock == ([1180.0] if trigger == 'deadline' else [1000.0])
        assert state.observed == [(BODY, True)]
        assert b''.join(state.reads) == BODY
        settled(state)


@pytest.mark.parametrize('phase', ['observer', 'response', 'connection'])
def test_final_admission_before_same_deadline_keeps_complete_original_and_accepts(
        monkeypatch, phase):
    clock, reached = [1000.0], []
    monkeypatch.setattr(api, 'monotonic', lambda: clock[0])

    def spend(state=None):
        reached.append(phase)
        clock[0] = 1179.0

    options = {}
    if phase != 'observer':
        options['after_' + phase + '_close'] = spend
    observer = (lambda raw, complete: spend()) if phase == 'observer' else None
    with exchange(monkeypatch, **options) as state:
        assert post(state, observer=observer) == BODY
        assert reached == [phase] and clock == [1179.0]
        assert state.observed == [(BODY, True)]
        settled(state)


@pytest.mark.parametrize('first_phase', ['observer', 'response', 'connection'])
@pytest.mark.parametrize('trigger', ['deadline', 'stop'])
def test_late_admission_preserves_first_original_storage_or_close_error(
        monkeypatch, first_phase, trigger):
    clock, cancelled = [1000.0], Event()
    monkeypatch.setattr(api, 'monotonic', lambda: clock[0])
    first = OSError('first finite ' + first_phase + ' failure')

    def trip(state):
        if trigger == 'deadline':
            clock[0] = 1180.0
        else:
            cancelled.set()

    def observe(raw, complete):
        if first_phase == 'observer':
            raise first

    options = {'after_connection_close': trip}
    if first_phase != 'observer':
        options[first_phase + '_error'] = first
    with exchange(monkeypatch, **options) as state:
        with pytest.raises(OSError) as caught:
            post(state, cancelled=cancelled.is_set, observer=observe)
        assert caught.value is first
        assert state.observed == [(BODY, True)]
        notes = getattr(first, '__notes__', ())
        assert len(notes) == 1
        assert 'Final Hy3 exchange admission failed' in notes[0]
        assert 'ProviderError' in notes[0]  # Secondary receipts retain type, not raw error text.
        assert clock == ([1180.0] if trigger == 'deadline' else [1000.0])
        assert cancelled.is_set() is (trigger == 'stop')
        settled(state)


@pytest.mark.parametrize('trigger', ['deadline', 'stop'])
def test_late_final_admission_keeps_first_read_failure_and_exact_partial_bytes(
        monkeypatch, trigger):
    clock, cancelled = [1000.0], Event()
    monkeypatch.setattr(api, 'monotonic', lambda: clock[0])
    first = api.ProviderError('first finite partial read failure')

    def received(state, block):
        if block:
            assert block == PREFIX
            state.release.set()

    def before(state, number):
        if number == 2:
            raise first

    def trip(state):
        if trigger == 'deadline':
            clock[0] = 1180.0
        else:
            cancelled.set()

    with exchange(monkeypatch, mode='staged', after_read=received,
                  before_read=before, after_connection_close=trip) as state:
        with pytest.raises(api.ProviderError) as caught:
            post(state, cancelled=cancelled.is_set)
        assert caught.value is first
        assert state.observed == [(PREFIX, False)]
        assert b''.join(state.reads) == PREFIX
        notes = getattr(first, '__notes__', ())
        assert len(notes) == 1
        assert 'Final Hy3 exchange admission failed' in notes[0]
        assert 'ProviderError' in notes[0]  # Secondary receipts retain type, not raw error text.
        assert clock == ([1180.0] if trigger == 'deadline' else [1000.0])
        assert cancelled.is_set() is (trigger == 'stop')
        settled(state)
