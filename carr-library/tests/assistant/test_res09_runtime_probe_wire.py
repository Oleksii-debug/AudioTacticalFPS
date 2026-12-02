"""Probe counter with actual TCP/Gateway/SQLite; only the HTTP server is synthetic."""
from contextlib import contextmanager
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
import importlib.util
import json
from pathlib import Path
from threading import Thread

import pytest
from carr_library.providers import (BudgetLedger, DirectTransport, JobApproval,
    LocalTranslationRequest, ProviderError, ProviderGateway, ProviderProfile)

SPEC = importlib.util.spec_from_file_location('res09_probe', Path(__file__).resolve().parents[2] / 'scripts/res09_local_runtime_probe.py')
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)


@contextmanager
def server(bom=b''):
    seen = []
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def reply(self):
            body = self.rfile.read(int(self.headers.get('Content-Length', 0)))
            seen.append((self.command, self.path, dict(self.headers), body))
            value = ([{'code': 'en', 'name': 'English', 'targets': ['uk']},
                      {'code': 'uk', 'name': 'Українська', 'targets': ['en']}]
                     if self.command == 'GET' else {'translatedText': 'Synthetic answer — 42'})
            raw = bom + json.dumps(value, ensure_ascii=False).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        do_GET = do_POST = reply
    with HTTPServer(('127.0.0.1', 0), Handler) as http:
        worker = Thread(target=http.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
        worker.start()
        try:
            yield f'http://127.0.0.1:{http.server_port}', seen
        finally:
            http.shutdown()
            worker.join(timeout=3)
            assert not worker.is_alive()


@pytest.mark.parametrize('bom', [b'', b'\xef\xbb\xbf'])
@pytest.mark.parametrize('source,target,text', [('en', 'uk', 'Olena, 42 — river bank'),
                                                ('uk', 'en', 'Олена, 42 — берег річки')])
def test_probe_observes_actual_local_gateway_and_refuses_replay(tmp_path, source, target, text, bom):
    with server(bom) as (origin, seen):
        profile = ProviderProfile('probe', 'Synthetic server', 'libretranslate-local', origin,
                                  'fixture-not-a-model', ('translation',), local=True)
        ledger = BudgetLedger(tmp_path/'operations.sqlite')
        counted = probe.CountedTransport(DirectTransport(), profile)
        gateway = ProviderGateway(ledger, vault=probe.NoCredentials(), transport=counted)
        discovery = LocalTranslationRequest(operation='languages')
        request = LocalTranslationRequest(text, source, target)
        approval = JobApproval('job', profile.fingerprint,
            (discovery.fingerprint(profile), request.fingerprint(profile)), max_calls=2, allow_loopback=True)
        discovery_raw = gateway.perform(profile, discovery, approval=approval, operation_id='languages', estimated_micros=0)
        raw = gateway.perform(profile, request, approval=approval, operation_id='text', estimated_micros=0)
        assert counted.calls == ['GET', 'POST']
        assert counted.discovery_responses == [(sha256(discovery_raw).hexdigest(), probe.catalog_digest([
            {'language': 'en', 'name': 'English', 'targets': ['uk']},
            {'language': 'uk', 'name': 'Українська', 'targets': ['en']}]))]
        assert counted.translation_responses == [(sha256(raw).hexdigest(), sha256('Synthetic answer — 42'.encode()).hexdigest())]
        assert counted.posts == [(sha256(text.encode()).hexdigest(), source, target)]
        assert [(method, route) for method, route, _, _ in seen] == [('GET', '/languages'), ('POST', '/translate')]
        assert json.loads(seen[1][3]) == dict(q=text, source=source, target=target, format='text')
        assert all(not {'authorization', 'cookie', 'x-goog-api-key', 'xi-api-key'} &
                   {key.lower() for key in headers} for _, _, headers, _ in seen)
        row = next(item for item in ledger.report('job') if item['id'] == 'text')
        assert row['state'] == 'complete' and row['estimate_micros'] == 0
        assert row['output_sha256'] == sha256(raw).hexdigest()
        with pytest.raises(ProviderError):
            gateway.perform(profile, request, approval=approval, operation_id='text', estimated_micros=0)
        assert len(seen) == 2 and counted.calls == ['GET', 'POST']
