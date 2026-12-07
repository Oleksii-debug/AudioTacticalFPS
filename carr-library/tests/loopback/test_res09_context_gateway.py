"""Explicit Hy-MT3 background gateway; real local HTTP, synthetic model replies."""
from dataclasses import asdict, replace
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import socket
from unittest.mock import patch
from pathlib import Path
import tempfile
from threading import Thread
import unittest

from carr_library.providers import (
    BudgetLedger, DirectTransport, JobApproval, LocalContextTranslationRequest,
    LocalTranslationRequest, ProviderError, ProviderGateway, ProviderProfile,
    HYMT_CONTEXT_MODEL, _digest, _local_translation_wire,
    decode_translation_response, translation_request,
)


def profile(port=55123, **kwargs):
    values = dict(id='local-translator', name='Local Hy-MT3',
                  provider='libretranslate-local', endpoint=f'http://127.0.0.1:{port}',
                  model=HYMT_CONTEXT_MODEL, capabilities=('translation',), local=True)
    values.update(kwargs)
    return ProviderProfile(**values)


class ContextGatewayTest(unittest.TestCase):
    def test_legacy_identity(self):
        p = profile()
        old = translation_request(p, 'Spring.', 'en', 'uk')
        self.assertIs(type(old), LocalTranslationRequest)
        self.assertEqual(old.fingerprint(p), _digest({'profile': p.fingerprint, 'request': asdict(old)}))
        self.assertEqual(_local_translation_wire(p, old), ('/translate', {
            'q': 'Spring.', 'source': 'en', 'target': 'uk', 'format': 'text'}))
        self.assertEqual(set(asdict(old)), {'text', 'source', 'target', 'operation'})

    def test_exact_context_and_hash(self):
        p = profile()
        for source, target in [('en', 'uk'), ('uk', 'en')]:
            with self.subTest(source=source):
                a = translation_request(p, 'Spring.', source, target, background='  Mechanical spring.\n')
                self.assertIs(type(a), LocalContextTranslationRequest)
                route, body = _local_translation_wire(p, a)
                self.assertEqual(route, '/translate-context')
                self.assertEqual(body, {'q': 'Spring.', 'source': source, 'target': target,
                    'format': 'text', 'background': '  Mechanical spring.\n'})
                self.assertNotEqual(a.fingerprint(p), replace(a, background='Season.').fingerprint(p))
                self.assertNotEqual(a.fingerprint(p), translation_request(p, 'Spring.', source, target).fingerprint(p))
                self.assertEqual(decode_translation_response(a, b'{"translatedText":"exact"}', profile=p),
                                 {'text': 'exact', 'detected_source': None})

    def test_reject_context_before_wire(self):
        p = profile()
        for bad in ['', ' ', None, 123, 'я' * 1025, '\ud800', '\x00', '[Source Text]',
                    '[Background Information]', '<|im_end|>']:
            with self.subTest(background=repr(bad)):
                with self.assertRaises(ValueError):
                    LocalContextTranslationRequest('Text', 'en', 'uk', 'text', bad)
        for source, target in [('auto','uk'), ('en','fr'), ('uk','uk')]:
            with self.subTest(pair=(source,target)), self.assertRaises(ValueError):
                translation_request(p, 'Text', source, target, background='Context')
        with self.assertRaises(ValueError):
            translation_request(p, '[Source Text]', 'en','uk', background='Context')
        with self.assertRaises(ValueError):
            translation_request(p, 'Text', 'en','uk', glossary='x', background='Context')
        with self.assertRaises(ValueError):
            translation_request(profile(model='other'), 'Text', 'en','uk', background='Context')
        with self.assertRaises(ValueError):
            translation_request(p, operation='languages', background='Context')
        self.assertEqual(len(translation_request(p,'Text','en','uk', background='я'*1024).background.encode('utf-8')),2048)

    def test_actual_gateway(self):
        calls = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                calls.append((self.path, body, dict(self.headers)))
                raw = b'{"translatedText":"synthetic"}'
                self.send_response(200)
                self.send_header('Content-Type','application/json')
                self.send_header('Content-Length',str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
        server = HTTPServer(('127.0.0.1',0), Handler)
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval':.01}, daemon=True)
        thread.start()
        resolve = socket.getaddrinfo
        def exact_loopback(host, port, *args, **kwargs):
            if host != '127.0.0.1' or port != server.server_port:
                raise AssertionError('No unapproved destination in the context test.')
            return resolve(host, port, *args, **kwargs)
        try:
            with patch('socket.getaddrinfo', side_effect=exact_loopback), tempfile.TemporaryDirectory() as tmp:
                p=profile(server.server_port)
                req=translation_request(p,'Source 17','en','uk',background='Context 42')
                permit=JobApproval('a'*32,p.fingerprint,(req.fingerprint(p),),allow_loopback=True)
                gateway=ProviderGateway(BudgetLedger(Path(tmp)/'ledger.sqlite'))
                def execute(r=req, a=permit, selected=p, **kw):
                    return gateway.perform(selected,r,approval=a,operation_id='b'*32,
                                           estimated_micros=0,**kw)
                for r,a,selected in [
                    (replace(req,background='Changed'),permit,p),
                    (req,replace(permit,allow_loopback=False),p),
                    (req,replace(permit,budget_micros=1),p),
                    (req,replace(permit,mode='APPROVED_REMOTE'),p),
                    (req,permit,replace(p,model='other'))]:
                    with self.subTest(r=r,a=a,model=selected.model),self.assertRaises(ValueError):
                        execute(r,a,selected)
                with self.assertRaises(ValueError):
                    execute(cancelled=lambda:True)
                self.assertEqual(calls,[])
                self.assertEqual(execute(), b'{"translatedText":"synthetic"}')
                self.assertEqual(len(calls),1)
                self.assertEqual(calls[0][:2], _local_translation_wire(p,req))
                self.assertFalse({'authorization','x-goog-api-key','xi-api-key'} & {k.lower() for k in calls[0][2]})
                receipts = gateway.ledger.report(permit.job_id)
                self.assertEqual(len(receipts),1)
                self.assertEqual(receipts[0]['estimate_micros'],0)
                self.assertEqual(receipts[0]['request_hash'],req.fingerprint(p))
                with self.assertRaises(ValueError):
                    execute()
                self.assertEqual(len(calls),1)
                with self.assertRaises(ValueError):
                    DirectTransport().post(replace(p,model='other'),'/translate-context',b'{}',{})
                self.assertEqual(len(calls),1)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(3)

if __name__ == '__main__':
    unittest.main()
