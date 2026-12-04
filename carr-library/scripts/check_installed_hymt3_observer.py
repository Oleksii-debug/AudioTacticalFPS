"""Finite call-through and real-file contracts; no application/model import."""
import base64
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import threading
import time
import types
import unittest

path = Path(__file__).with_name('res09_installed_hymt3_observer.py')
spec = importlib.util.spec_from_file_location('checked_hymt3_observer', path)
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)


class Native:
    reply = {'value': 'unchanged'}
    failure_to_raise = None
    calls = []

    def __init__(self, *args, **kwargs):
        self.state_lock = threading.Lock()
        self.failure, self.closed = None, False
        self.process = types.SimpleNamespace(pid=123, stdout=io.BytesIO(b'actual stdout\n'),
                                             stderr=io.BytesIO(b'actual stderr\n'),
                                             poll=lambda: None, _carr_family_quiescent=False)
        self.capacity, self.limits = {'available': 42}, {'cpu_affinity': 3}
        self._drain(self.process.stdout)
        self._drain(self.process.stderr)

    def _drain(self, stream):
        while stream.read1(8192):
            pass

    def request(self, route, body, deadline):
        self.calls.append((route, body, deadline))
        if self.failure_to_raise is not None:
            raise self.failure_to_raise
        return self.reply

    def close(self):
        self.closed = True
        self.process._carr_family_quiescent = True
        self.process.poll = lambda: 0


class Transport:
    reply = b'{"translatedText":"actual response"}'
    failure_to_raise = None
    calls = []

    def post(self, profile, route, payload, headers, **options):
        self.calls.append((profile, route, payload, headers, options))
        if self.failure_to_raise is not None:
            raise self.failure_to_raise
        return self.reply


class ObserverContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name) / 'evidence'
        self.observer = M.Observation(self.root)
        self.factory = lambda name, raw: types.SimpleNamespace(NativeSession=Native, name=name)
        self.helper = types.SimpleNamespace(_module=self.factory)
        self.probe = types.SimpleNamespace(CountedTransport=Transport)
        Native.calls, Transport.calls = [], []
        Native.failure_to_raise = Transport.failure_to_raise = None
        self.observer.install_helper(self.helper)
        self.observer.install_probe(self.probe)

    def tearDown(self):
        if not self.observer.event_stream.closed:
            self.observer.event_stream.close()
        self.temporary.cleanup()

    def finish(self, primary=None):
        self.observer.finish(self.helper, ready=[{'native_pid': 123}],
                             partial_result={}, bridge_errors=[], primary=primary)
        return json.loads((self.root / 'index.json').read_bytes())

    def session(self):
        return self.helper._module('resonance_hymt3_bridge', b'unchanged').NativeSession()

    def test_native_arguments_return_identity_and_deadline_are_unchanged(self):
        session = self.session()
        body, deadline = {'prompt': 'Незмінний текст'}, time.monotonic() + 600
        result = session.request('/completion', body, deadline)
        self.assertIs(result, Native.reply)
        self.assertIs(Native.calls[0][1], body)
        self.assertEqual(Native.calls, [('/completion', body, deadline)])
        session.close()
        index = self.finish()
        self.assertEqual(index['native_requests'], 1)
        self.assertEqual(json.loads((self.root / 'native-001.request.json').read_bytes())['body'], body)

    def test_native_timeout_is_same_exception_and_retains_stage_trace(self):
        session = self.session()
        failure = TimeoutError('timed out')
        Native.failure_to_raise = failure
        with self.assertRaises(TimeoutError) as raised:
            session.request('/completion', {'prompt': [1, 2]}, time.monotonic() + 600)
        self.assertIs(raised.exception, failure)
        session.close()
        self.finish(failure)
        events = [json.loads(line) for line in (self.root / 'events.log').read_text().splitlines()]
        row = next(row for row in events if row['event'] == 'native_request_failed')
        self.assertEqual((row['ordinal'], row['route'], row['error']['class']), (1, '/completion', 'TimeoutError'))
        self.assertIn('TimeoutError: timed out', (self.root / 'native-001.error.txt').read_text())

    def test_application_payload_headers_options_and_response_are_unchanged(self):
        transport = self.probe.CountedTransport()
        profile, headers, cancelled = object(), {}, lambda: False
        payload = b'{"q":"original","source":"en","target":"uk","format":"text"}'
        result = transport.post(profile, '/translate', payload, headers, cancelled=cancelled)
        self.assertIs(result, Transport.reply)
        call = Transport.calls[0]
        self.assertIs(call[0], profile)
        self.assertIs(call[2], payload)
        self.assertIs(call[3], headers)
        self.assertIs(call[4]['cancelled'], cancelled)
        self.finish()
        self.assertEqual((self.root / 'application-001.request.json').read_bytes(), payload)

    def test_application_failure_is_preserved_without_added_request_or_response(self):
        failure = OSError('actual transport failure')
        Transport.failure_to_raise = failure
        with self.assertRaises(OSError) as raised:
            self.probe.CountedTransport().post(object(), '/translate', b'{}', {})
        self.assertIs(raised.exception, failure)
        self.assertEqual(len(Transport.calls), 1)
        index = self.finish(failure)
        self.assertEqual(index['application_posts'], 1)
        self.assertFalse((self.root / 'application-001.response.json').exists())
        self.assertIn('actual transport failure', (self.root / 'application-001.error.txt').read_text())

    def test_pipe_copy_returns_exact_bytes_and_retains_bounded_prefix_tail(self):
        raw = b'A' * (M.MAX_PIPE + 19) + b'B' * (M.MAX_PIPE + 23)
        stream = M.PipeCopy(io.BytesIO(raw), self.observer, 'stderr')
        chunks = []
        while True:
            chunk = stream.read1(8192)
            if not chunk:
                break
            chunks.append(chunk)
        self.assertEqual(b''.join(chunks), raw)
        self.finish()
        saved = json.loads((self.root / 'native-stderr.json').read_bytes())
        self.assertTrue(saved['truncated'])
        self.assertEqual(saved['observed_bytes'], len(raw))
        self.assertEqual(base64.b64decode(saved['prefix_base64']), raw[:M.MAX_PIPE])
        self.assertEqual(base64.b64decode(saved['tail_base64']), raw[-M.MAX_PIPE:])
        self.assertEqual(saved['tail_sha256'], hashlib.sha256(raw[-M.MAX_PIPE:]).hexdigest())

    def test_finish_restores_exact_factories_and_records_real_settlement(self):
        session = self.session()
        session.close()
        self.finish()
        self.assertIs(self.helper._module, self.factory)
        self.assertIs(self.probe.CountedTransport, Transport)
        partial = json.loads((self.root / 'partial-application.json').read_bytes())
        self.assertTrue(partial['native_owners'][0]['family_quiescent'])
        self.assertEqual(partial['native_owners'][0]['poll'], 0)

    def test_retention_failure_never_changes_request_but_cannot_claim_observed(self):
        self.observer.save('existing.txt', b'first')
        self.observer.save('existing.txt', b'second')
        result = self.probe.CountedTransport().post(object(), '/translate', b'{}', {})
        self.assertIs(result, Transport.reply)
        with self.assertRaisesRegex(RuntimeError, 'did not retain complete diagnostics'):
            self.finish()
        self.assertEqual((self.root / 'existing.txt').read_bytes(), b'first')
        self.assertIs(self.helper._module, self.factory)
        index = json.loads((self.root / 'index.json').read_bytes())
        self.assertEqual(index['status'], 'OBSERVATION_FAILED')


if __name__ == '__main__':
    unittest.main(verbosity=2)
