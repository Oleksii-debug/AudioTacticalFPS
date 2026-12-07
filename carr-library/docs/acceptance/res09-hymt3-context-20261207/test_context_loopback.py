"""Synthetic TCP bridge for the explicit-context diagnostic, not model inference."""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import context_probe as probe


class Protocol(probe.FakeProtocol):
    MAX_JSON = 1024 * 1024
    @staticmethod
    def json_bytes(value):
        return json.dumps(value, ensure_ascii=False).encode('utf-8')
    @staticmethod
    def strict_json(raw):
        probe.require(0 < len(raw) <= Protocol.MAX_JSON, 'Byte bound.')
        return json.loads(raw.decode('utf-8'))


class Helper:
    def __init__(self, fail_at=None, fail_kind=None):
        self.fail_at, self.fail_kind = fail_at, fail_kind
        self.requests, self.prompts, self.loads = [], [], []
        self.stopped = False
    def _protocol(self, support):
        result = Protocol()
        self.loads.append(result)
        return result
    def run(self, manifest, *, cancelled, on_ready):
        # Reproduce the two calls in the exact canonical helper: first inventory,
        # then the bridge. No native engine and no actual translated response.
        original = self._protocol(None)
        assert type(original) is Protocol
        native = self._protocol(None)
        outer = self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_): pass
            def do_POST(self):
                assert self.path == '/translate'
                wire = self.rfile.read(int(self.headers['Content-Length']))
                request = native.strict_json(wire)
                outer.requests.append(request)
                source, direction = request['q'], request['source'] + '-' + request['target']
                template = native.template_request(source, direction)
                prompt = template['messages'][0]['content']
                outer.prompts.append(prompt)
                fail = len(outer.requests) == outer.fail_at
                if fail and outer.fail_kind == 'template': prompt += prompt
                try:
                    native.rendered_prompt({'prompt': prompt}, source, direction)
                except ValueError:
                    self.send_error(422); return
                payload = native.json_bytes({'translatedText': 'CONTROLLED:' + source})
                if fail and outer.fail_kind == 'response': payload = b'{"translatedText": ""}'
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(payload)))
                self.end_headers(); self.wfile.write(payload)
        with HTTPServer(('127.0.0.1', 0), Handler) as server:
            server.timeout = .05
            on_ready(dict(endpoint='http://127.0.0.1:' + str(server.server_port), family=probe.FAMILY,
                          model_sha256=probe.WEIGHTS, source_lock_sha256=probe.LOCK,
                          api_weight_attestation=False, bridge_pid=os.getpid(), native_pid=42))
            while not cancelled(): server.handle_request()
        self.stopped = True
        return {'status': 'STOPPED', 'owned_family_stopped': True, 'registered': False}


class LoopbackTests(TestCase):
    def test_complete_wire(self):
        helper = Helper()
        with TemporaryDirectory() as tmp:
            path = Path(tmp); probe.run(helper, None, path)
            rows = [json.loads(line) for line in (path / 'wire.jsonl').read_text(encoding='utf-8').splitlines()]
            self.assertEqual(len(rows), 16)
            self.assertEqual(json.loads((path / 'summary.json').read_text(encoding='utf-8'))['quality'], 'NOT_RUN')
            for i, case in enumerate(probe.CASES):
                a, b = rows[2*i:2*i+2]
                self.assertEqual((a['arm'], b['arm']), ('baseline', 'context'))
                self.assertEqual(a['request_sha256'], b['request_sha256'])
                self.assertEqual(a['source_sha256'], b['source_sha256'])
                self.assertNotEqual(a['prompt_sha256'], b['prompt_sha256'])
                self.assertEqual(a['translation'], b['translation'])
                self.assertEqual(a['translation'], 'CONTROLLED:' + case[2])
                for row in (a, b):
                    self.assertEqual(probe.digest(bytes.fromhex(row['response_hex'])), row['response_sha256'])
            self.assertEqual(helper.requests[::2], helper.requests[1::2])
            self.assertEqual(len(helper.loads), 2)
            self.assertTrue(helper.stopped)
    def test_failures_never_retry_or_mark_complete(self):
        for kind in ('template', 'response'):
            with self.subTest(kind=kind), TemporaryDirectory() as tmp:
                helper = Helper(fail_at=2, fail_kind=kind)
                path = Path(tmp)
                with self.assertRaises(ValueError): probe.run(helper, None, path)
                self.assertEqual(len(helper.requests), 2)
                self.assertEqual(len((path / 'wire.jsonl').read_text(encoding='utf-8').splitlines()), 1)
                self.assertFalse((path / 'summary.json').exists())
                self.assertTrue(helper.stopped)
