"""Finite real loopback regressions for the production provider transport.

Only a test-owned numeric-loopback server is used. No credentials, paid
provider, model, application installation or executable response is involved.
"""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Event, Thread
from time import monotonic, sleep
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from carr_library import providers as api


BODY = b'{"ok":true}'


@contextmanager
def finite_server(mode):
    state = SimpleNamespace(calls=[], cancelled=Event())

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            length = int(self.headers['Content-Length'])
            if self.path != '/v1/chat/completions' or not 0 < length <= 16:
                raise AssertionError('Only the exact finite local fixture request is admitted.')
            state.calls.append((self.path, self.rfile.read(length)))
            try:
                if mode == 'slow-headers':
                    self.connection.sendall(b'HTTP/1.1 200 OK\r\n')
                    sleep(1.5)
                    self.connection.sendall(b'Content-Length: 3\r\n')
                    sleep(1.5)
                    self.connection.sendall(b'Connection: close\r\n\r\nabc')
                elif mode in ('slow-body', 'cancel-body'):
                    self.connection.sendall(
                        b'HTTP/1.1 200 OK\r\nContent-Length: 3\r\nConnection: close\r\n\r\na')
                    sleep(1.5)
                    if mode == 'cancel-body':
                        state.cancelled.set()
                    self.connection.sendall(b'b')
                    sleep(1.5)
                    self.connection.sendall(b'c')
                elif mode in ('slow-chunks', 'cancel-chunks'):
                    self.connection.sendall(b'HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n'
                                            b'Connection: close\r\n\r\n1\r\na\r\n')
                    sleep(1.5)
                    if mode == 'cancel-chunks':
                        state.cancelled.set()
                    self.connection.sendall(b'1\r\nb\r\n')
                    sleep(1.5)
                    self.connection.sendall(b'1\r\nc\r\n0\r\n\r\n')
                elif mode == 'malformed-chunks':
                    self.connection.sendall(b'HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n'
                                            b'Connection: close\r\n\r\nsynthetic-secret\r\n')
                else:
                    headers = b'HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nConnection: close\r\n'
                    if mode == 'length':
                        headers += b'Content-Length: ' + str(len(BODY)).encode('ascii') + b'\r\n'
                        payload = BODY
                    elif mode == 'chunked':
                        headers += b'Transfer-Encoding: chunked\r\n'
                        payload = b''.join(
                            format(len(part), 'x').encode('ascii') + b'\r\n' + part + b'\r\n'
                            for part in (BODY[:4], BODY[4:])) + b'0\r\n\r\n'
                    elif mode == 'close':
                        payload = BODY
                    else:
                        raise AssertionError('An undeclared fixture mode was selected.')
                    self.connection.sendall(headers + b'\r\n' + payload)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
            self.close_connection = True

    server = HTTPServer(('127.0.0.1', 0), Handler)
    thread = Thread(target=server.serve_forever, kwargs={'poll_interval': .01}, daemon=True)
    started = False
    try:
        thread.start()
        started = True
        profile = api.ProviderProfile('finite-deadline', 'Finite local fixture', 'openai-compatible',
            'http://127.0.0.1:' + str(server.server_address[1]) + '/v1',
            'finite-fixture', ('llm',), local=True)
        yield profile, state
    finally:
        if started:
            server.shutdown()
            thread.join(5)
        server.server_close()
        if started and thread.is_alive():
            raise AssertionError('The finite owned loopback server did not settle.')


@contextmanager
def observed_connections():
    original = api.http.client.HTTPConnection
    sockets = []

    class ObservedConnection(original):
        def connect(self):
            super().connect()
            sockets.append(self.sock)

    with patch.object(api.http.client, 'HTTPConnection', ObservedConnection):
        yield sockets


class AbsoluteProviderDeadlineTests(unittest.TestCase):
    def test_real_length_chunked_and_close_delimited_bodies_keep_the_socket_until_complete(self):
        for mode in ('length', 'chunked', 'close'):
            with self.subTest(mode=mode), finite_server(mode) as (profile, state), observed_connections() as sockets:
                self.assertEqual(api.DirectTransport().post(profile, '/chat/completions', b'{}', {}), BODY)
                self.assertEqual(state.calls, [('/v1/chat/completions', b'{}')])
                self.assertEqual(len(sockets), 1)
                self.assertEqual(sockets[0].fileno(), -1)

    def test_slow_headers_body_and_chunks_cannot_reset_the_absolute_request_deadline(self):
        for mode in ('slow-headers', 'slow-body', 'slow-chunks'):
            with self.subTest(mode=mode), finite_server(mode) as (profile, state), observed_connections() as sockets, \
                    patch.object(api, 'LOCAL_LLM_TOTAL_SECONDS', 2):
                began = monotonic()
                with self.assertRaisesRegex(api.ProviderError, 'elapsed-time'):
                    api.DirectTransport().post(profile, '/chat/completions', b'{}', {})
                elapsed = monotonic() - began
                self.assertGreaterEqual(elapsed, 1.5)
                self.assertLess(elapsed, 2.8)
                self.assertEqual(state.calls, [('/v1/chat/completions', b'{}')])
                self.assertEqual(len(sockets), 1)
                self.assertEqual(sockets[0].fileno(), -1)

    def test_cancellation_is_checked_between_underlying_body_receives(self):
        for mode in ('cancel-body', 'cancel-chunks'):
            with self.subTest(mode=mode), finite_server(mode) as (profile, state), observed_connections() as sockets:
                began = monotonic()
                with self.assertRaisesRegex(api.ProviderError, 'cancelled'):
                    api.DirectTransport().post(profile, '/chat/completions', b'{}', {},
                                               cancelled=state.cancelled.is_set)
                self.assertLess(monotonic() - began, 2.8)
                self.assertEqual(len(state.calls), 1)
                self.assertEqual(len(sockets), 1)
                self.assertEqual(sockets[0].fileno(), -1)

    def test_malformed_chunk_framing_keeps_its_sanitized_transport_failure(self):
        with finite_server('malformed-chunks') as (profile, state), observed_connections() as sockets:
            with self.assertRaisesRegex(api.ProviderError, 'request failed') as caught:
                api.DirectTransport().post(profile, '/chat/completions', b'{}', {})
            self.assertNotIn('synthetic-secret', str(caught.exception))
            self.assertNotIn('elapsed-time', str(caught.exception))
            self.assertEqual(state.calls, [('/v1/chat/completions', b'{}')])
            self.assertEqual(len(sockets), 1)
            self.assertEqual(sockets[0].fileno(), -1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
