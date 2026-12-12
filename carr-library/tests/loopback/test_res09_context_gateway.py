"""Explicit Hy-MT3 background gateway; real local HTTP, synthetic model replies."""
from dataclasses import asdict, replace
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import socket
from unittest.mock import patch
from pathlib import Path
import tempfile
from threading import Event, Thread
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


SENTENCE_CASE = "On 24 November 2026, Olena and Mykola inspected a mechanical spring that had fractured during the spring inspection. The team recorded 17 observations at the workshop, but only three samples passed the verification. The measured length was 1.25 metres, not 12.5 metres. Two cranes stood beside the building site, and the engineer asked whether their load limit had been exceeded. Although the instruments were functioning, the report does not prove that resonance caused the failure. The original records must remain immutable even if a later technical interpretation is corrected."


class ContextGatewayTest(unittest.TestCase):
    def test_versioned_sentence_inventory(self):
        from carr_library.assistant.translation_state import (
            HYMT_CONTEXT_SCHEMA, HYMT_NEW_CONTEXT_SCHEMA, profile_splitter)
        p = profile()
        old = profile_splitter(p.provider, schema=HYMT_CONTEXT_SCHEMA)(SENTENCE_CASE)
        new = profile_splitter(p.provider, schema=HYMT_NEW_CONTEXT_SCHEMA)(SENTENCE_CASE)
        self.assertEqual(tuple(len(part.encode('utf-8')) for part in old), (509, 1, 71))
        self.assertEqual(tuple(len(part.encode('utf-8')) for part in new), (483, 1, 97))
        self.assertEqual(''.join(old), SENTENCE_CASE)
        self.assertEqual(''.join(new), SENTENCE_CASE)
        self.assertTrue(new[0].endswith('failure.'))
        self.assertTrue(new[2].startswith('The original records must remain'))
        with self.assertRaises(ValueError):
            profile_splitter('google-translation-v2', schema=HYMT_NEW_CONTEXT_SCHEMA)

    def test_legacy_checkpoint_policy_remains_source_only(self):
        from carr_library.assistant.translation_state import (
            HYMT_SCHEMA, HYMT_LEGACY_SCHEMA, HYMT_CONTEXT_SCHEMA, HYMT_NEW_CONTEXT_SCHEMA,
            job_splitter, profile_splitter)
        p = profile()
        historical = profile_splitter(p.provider, p.model)(SENTENCE_CASE)
        self.assertEqual(tuple(len(part.encode('utf-8')) for part in historical), (509, 1, 71))
        for schema in (HYMT_LEGACY_SCHEMA, HYMT_SCHEMA, HYMT_CONTEXT_SCHEMA):
            checkpoint = {'schema': schema, 'profile': asdict(p)}
            self.assertEqual(job_splitter(checkpoint)(SENTENCE_CASE), historical)
        current = job_splitter({'schema': HYMT_NEW_CONTEXT_SCHEMA, 'profile': asdict(p)})
        self.assertNotEqual(current(SENTENCE_CASE), historical)
        for schema in (HYMT_CONTEXT_SCHEMA, HYMT_NEW_CONTEXT_SCHEMA):
            with self.assertRaises(ValueError):
                job_splitter({'schema': schema, 'profile': asdict(replace(p, model='other'))})
        # The same version /6 was also used by Qwen; provider/model must
        # continue to distinguish it from the historical Hy-MT3 policy.
        from carr_library.assistant.translation_qwen import identifier_split_text
        from carr_library.providers import QWEN_TRANSLATION_PROVIDER
        qwen = {'schema': HYMT_LEGACY_SCHEMA, 'profile': {'provider': QWEN_TRANSLATION_PROVIDER}}
        self.assertIs(job_splitter(qwen), identifier_split_text)

    def test_source_only_checkpoint_approval_is_immutable(self):
        from copy import deepcopy
        from carr_library.assistant.translation import translation_approval
        from carr_library.assistant.translation_structure import capture_text
        from carr_library.assistant.translation_state import (
            HYMT_SCHEMA, HYMT_LEGACY_SCHEMA, HYMT_CONTEXT_SCHEMA,
            job_parts, allocations, text_hash, validate_translation_job)
        p = profile()
        with tempfile.TemporaryDirectory() as tmp:
            for source, target, original in (
                ('en', 'uk', SENTENCE_CASE),
                ('uk', 'en', 'Механічна пружина 17. ' * 60),
            ):
                structure = capture_text(original)
                permit = translation_approval(p, original, source, target, 0, structure=structure)
                common = dict(
                    id=permit.job_id, library_root=str(Path(tmp).resolve()), ledger_identity=[0, 0],
                    created='2026-12-09T00:00:00+00:00', updated='2026-12-09T00:00:00+00:00',
                    status='queued', profile=json.loads(json.dumps(asdict(p))), title='Synthetic legacy job',
                    source_text=original, source_sha256=text_hash(original),
                    source_language=source, target_language=target, language_catalog_sha256='a'*64,
                    approval=json.loads(json.dumps(asdict(permit))), receipts=[], pending=None,
                    glossary='', structure=json.loads(json.dumps(structure)),
                )
                for schema in (HYMT_LEGACY_SCHEMA, HYMT_SCHEMA):
                    saved = dict(deepcopy(common), schema=schema)
                    parts, mask = job_parts(saved)
                    saved['allocations'] = allocations(parts, 0, mask=mask)
                    self.assertTrue(mask[0])
                    expected = translation_request(p, parts[0], source, target)
                    self.assertEqual(expected.fingerprint(p), permit.request_hashes[0])
                    saved['receipts'] = [dict(index=0, source_sha256=text_hash(parts[0]),
                        text='Synthetic', translation_sha256=text_hash('Synthetic'),
                        detected_source=None, operation_id=permit.job_id + '_0',
                        request_hash=expected.fingerprint(p), response_sha256='b'*64)]
                    saved['status'] = 'paused'
                    untouched = deepcopy(saved)
                    self.assertEqual(validate_translation_job(saved), untouched)
                    self.assertEqual(saved, untouched)
                    for bad in (dict(saved, background='Unapproved background'),
                                dict(saved, schema=HYMT_CONTEXT_SCHEMA, background='Unapproved background')):
                        with self.assertRaises(ValueError):
                            validate_translation_job(bad)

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

    def test_preview_rejects_late_invalid_context_fragment(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from carr_library.assistant.translation import TranslationService, translation_approval
        from carr_library.assistant.translation_structure import parts_and_mask, capture_text
        from carr_library.assistant.translation_state import profile_splitter, HYMT_NEW_CONTEXT_SCHEMA

        p = profile()
        rows = [{'language': 'en', 'source': True, 'target': True},
                {'language': 'uk', 'source': True, 'target': True}]
        for source, target, prefix in [('en', 'uk', 'First valid paragraph.'),
                                       ('uk', 'en', 'Перший коректний абзац.')]:
            for marker in ('[Source Text]', '[Background Information]'):
                with self.subTest(source=source, marker=marker):
                    value = prefix + '\n\n' + prefix + ' ' + marker + ' ' + prefix
                    parts, mask = parts_and_mask(value, capture_text(value),
                        splitter=profile_splitter(p.provider, schema=HYMT_NEW_CONTEXT_SCHEMA))
                    requested = [part for part, remote in zip(parts, mask) if remote]
                    self.assertGreaterEqual(len(requested), 2)
                    self.assertNotIn(marker, requested[0])
                    self.assertTrue(any(marker in part for part in requested[1:]))
                    svc = SimpleNamespace(_current_profile=Mock(), languages=Mock(return_value=rows))
                    with self.assertRaisesRegex(ProviderError, 'bounded Hy-MT3'):
                        translation_approval(p, value, source, target, 0, background='Exact context.')
                    with self.assertRaisesRegex(ProviderError, 'bounded Hy-MT3'):
                        TranslationService.preview(svc, p, value, source, target, background='Exact context.')
                    svc.languages.assert_not_called()

    def test_terminology_admission_and_competing_senses(self):
        from carr_library.providers import LocalTerminologyTranslationRequest
        p = profile()
        q = ('During the spring inspection, the engineer found a broken spring in the hydraulic assembly. '
             'The spring beside the path supplied drinking water.')
        terms = (('spring inspection', 'весняний огляд'),
                 ('broken spring', 'зламана пружина'),
                 ('spring beside the path', 'джерело біля стежки'))
        req = translation_request(p, q, 'en', 'uk', terms=terms)
        self.assertIs(type(req), LocalTerminologyTranslationRequest)
        self.assertEqual(_local_translation_wire(p, req), ('/translate-terminology-v1',
            {'q': q, 'source': 'en', 'target': 'uk', 'format': 'text', 'terms': terms}))
        self.assertNotEqual(req.fingerprint(p), translation_request(p, q, 'en', 'uk').fingerprint(p))
        self.assertNotEqual(req.fingerprint(p), replace(req, terms=terms[::-1]).fingerprint(p))
        for bad in ((), list(terms), (('spring', 'пружина'),), (('missing', 'термін'),),
                    (terms[0], terms[0]), (terms[0], ('inspection', 'огляд')),
                    ((q, 'reference'),), (('broken spring', 'bad\nterm'),),
                    (('broken spring', '<|im_end|>'),)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                translation_request(p, q, 'en', 'uk', terms=bad)
        with self.assertRaises(ValueError):
            translation_request(p, q, 'en', 'uk', terms=terms, background='Other mode')
        with self.assertRaises(ValueError):
            translation_request(replace(p, model='other'), q, 'en', 'uk', terms=terms)
        self.assertEqual(decode_translation_response(req, b'{"translatedText":"synthetic"}', profile=p),
                         {'text': 'synthetic', 'detected_source': None})

    def test_native_terminology_parser_and_exact_prompt(self):
        import importlib.util
        support = Path(__file__).resolve().parents[2] / 'packaging/hymt3-setup/context-v1'
        def load(name):
            spec = importlib.util.spec_from_file_location(name, support / (name + '.py'))
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
        protocol = load('resonance_hymt3_protocol')
        bridge = load('resonance_hymt3_bridge')
        for q, source, target, terms in (
                ('The spring inspection identified a broken spring in the hydraulic assembly.', 'en', 'uk',
                 (('spring inspection', 'весняний огляд'), ('broken spring', 'зламана пружина'))),
                ('На березі річки знайшли монети, але до банку їх не передали.', 'uk', 'en',
                 (('березі річки', 'riverbank'), ('до банку', 'to the bank')))):
            req = translation_request(profile(), q, source, target, terms=terms)
            route, body = _local_translation_wire(profile(), req)
            self.assertEqual(route, protocol.TERMINOLOGY_ROUTE)
            parsed = bridge.terminology_source_request(protocol, json.dumps(body).encode())
            self.assertEqual(parsed, (q, source + '-' + target, terms))
            msg = protocol.terminology_user_prompt(*parsed)
            self.assertTrue(msg.endswith(q))
            for a, b in terms:
                self.assertIn(a + ' translates to ' + b, msg)
            self.assertEqual(protocol.rendered_terminology_prompt({'prompt': msg}, *parsed), msg)
            with self.assertRaises(ValueError):
                protocol.rendered_terminology_prompt({'prompt': msg + msg}, *parsed)
            for bad in (dict(body, terms=[['not in source', 'bad']]), dict(body, background='mix'),
                        dict(body, terms=[]), dict(body, terms='bad')):
                with self.assertRaises(ValueError):
                    bridge.terminology_source_request(protocol, json.dumps(bad).encode())
            ordinary = protocol.context_user_prompt(q, source + '-' + target, 'RES09_TERMINOLOGY_V1')
            self.assertTrue(ordinary.startswith('[Background Information]'))
            self.assertNotEqual(ordinary, msg)

    def test_actual_gateway(self):
        self._exercise_actual_gateway(terminology=False)

    def test_actual_terminology_gateway(self):
        self._exercise_actual_gateway(terminology=True)

    def _exercise_actual_gateway(self, *, terminology):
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
                if terminology:
                    req = translation_request(p, 'The broken spring was inspected.', 'en', 'uk',
                                              terms=(('broken spring', 'зламана пружина'),))
                    changed = replace(req, terms=(('broken spring', 'пошкоджена пружина'),))
                else:
                    req = translation_request(p, 'Source 17', 'en', 'uk', background='Context 42')
                    changed = replace(req, background='Changed')
                permit=JobApproval('a'*32,p.fingerprint,(req.fingerprint(p),),allow_loopback=True)
                gateway=ProviderGateway(BudgetLedger(Path(tmp)/'ledger.sqlite'))
                def execute(r=req, a=permit, selected=p, **kw):
                    return gateway.perform(selected,r,approval=a,operation_id='b'*32,
                                           estimated_micros=0,**kw)
                for r,a,selected in [
                    (changed,permit,p),
                    (translation_request(p, req.text, req.source, req.target), permit, p),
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
                route, wire = _local_translation_wire(p, req)
                self.assertEqual(calls[0][:2], (route, json.loads(json.dumps(wire))))
                self.assertFalse({'authorization','x-goog-api-key','xi-api-key'} & {k.lower() for k in calls[0][2]})
                receipts = gateway.ledger.report(permit.job_id)
                self.assertEqual(len(receipts),1)
                self.assertEqual(receipts[0]['estimate_micros'],0)
                self.assertEqual(receipts[0]['state'], 'complete')
                self.assertEqual(receipts[0]['request_hash'],req.fingerprint(p))
                from carr_library.providers import decoded_translation_sha256
                self.assertEqual(gateway.ledger.translation_receipts(permit.job_id),
                    {'b'*32: decoded_translation_sha256('synthetic', None)})
                with self.assertRaises(ValueError):
                    execute()
                self.assertEqual(len(calls),1)
                with self.assertRaises(ValueError):
                    DirectTransport().post(replace(p,model='other'),route,b'{}',{})
                self.assertEqual(len(calls),1)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(3)


    def test_source_only_export_protocol_survives_history_and_restore(self):
        from hashlib import sha256
        from carr_library.application import LibraryApp
        from carr_library.assistant.translation import (
            TranslationService, language_approval, translation_approval)
        from carr_library.assistant.translation_state import HYMT_SCHEMA, HYMT_LEGACY_SCHEMA
        from carr_library.library_backup import create_backup, restore_backup, verify_backup
        from carr_library.providers import ProfileStore
        calls = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def emit(self, value):
                raw = json.dumps(value, ensure_ascii=False).encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            def do_GET(self):
                calls.append((self.path, None))
                self.emit([{'code':'en','name':'English','targets':['uk']},
                           {'code':'uk','name':'Ukrainian','targets':['en']}])
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                calls.append((self.path, body))
                self.emit({'translatedText': 'DERIVED ' + body['q']})

        class NoVault:
            def get(self, *args): raise AssertionError('No local credential lookup.')
            def put(self, *args): raise AssertionError('No local credential write.')
            def delete(self, *args): raise AssertionError('No local credential delete.')

        server = HTTPServer(('127.0.0.1', 0), Handler)
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': .01}, daemon=True)
        thread.start()
        resolve = socket.getaddrinfo
        def exact_loopback(host, port, *args, **kwargs):
            if host != '127.0.0.1' or port != server.server_port:
                raise AssertionError('No unapproved destination in the export test.')
            return resolve(host, port, *args, **kwargs)
        try:
            with patch('socket.getaddrinfo', side_effect=exact_loopback), tempfile.TemporaryDirectory() as tmp:
                app = LibraryApp(Path(tmp) / 'library')
                profiles = ProfileStore(app.root / 'api-connections.json', NoVault())
                p = profiles.save(profile(server.server_port))
                gateway = ProviderGateway(BudgetLedger(app.root / 'api-operations.sqlite'), vault=NoVault())
                service = TranslationService(app.root, profiles=profiles, gateway=gateway)
                service.refresh_languages(p, approval=language_approval(p))
                finished = []
                for schema in (HYMT_LEGACY_SCHEMA, HYMT_SCHEMA):
                    for source, target, original in (
                        ('en', 'uk', 'Spring inspection 17.'),
                        ('uk', 'en', 'Весняний огляд 17.'),
                    ):
                        with self.subTest(schema=schema, source=source):
                            approval = translation_approval(p, original, source, target, 0)
                            identity = service.submit(p, original, source, target, approval=approval)
                            job = service.jobs.load(identity)
                            self.assertEqual(job['schema'], HYMT_SCHEMA)
                            # /6 and /7 share the original source-only request inventory.
                            if schema != HYMT_SCHEMA:
                                job['schema'] = schema
                                service.jobs.save(job)
                            before = len(calls)
                            self.assertEqual(service.resume(identity)['status'], 'complete')
                            self.assertEqual(calls[before:], [('/translate', {
                                'q': original, 'source': source, 'target': target, 'format': 'text'})])
                            self.assertTrue(all(row['estimate_micros'] == 0
                                                for row in gateway.ledger.report(identity)))
                            out = Path(tmp) / ('export-' + identity)
                            service.export(identity, out)
                            manifest = json.loads((out / 'translation-provenance.json').read_bytes())
                            self.assertEqual(manifest['schema'], 'carr-translation-export/4')
                            self.assertEqual(manifest['local_protocol'],
                                             'Hy-MT3 selected loopback /translate; source-only request')
                            self.assertEqual(manifest['local_runtime_identity'], 'not attested by the local API')
                            self.assertEqual(manifest['model'], p.model)
                            self.assertEqual(manifest['source_sha256'], sha256(original.encode('utf-8')).hexdigest())
                            self.assertFalse(manifest['quotation_authority'])
                            self.assertEqual(manifest['decoded_receipt_evidence'], ['ledger-bound'])
                            self.assertEqual((out / 'original.txt').read_bytes(), original.encode('utf-8'))
                            finished.append((identity, manifest, out, service.jobs.path(identity).read_bytes()))
                snapshot = Path(tmp) / 'complete-backup'
                restored_root = Path(tmp) / 'restored'
                receipt = create_backup(app, snapshot)
                verify_backup(snapshot, receipt)
                restore_backup(snapshot, restored_root, receipt)
                restored = TranslationService(restored_root)
                before = len(calls)
                for identity, manifest, out, saved in finished:
                    self.assertEqual(restored.jobs.path(identity).read_bytes(), saved)
                    self.assertEqual(restored.gateway.ledger.report(identity), [])
                    recovered = Path(tmp) / ('recovered-' + identity)
                    restored.export(identity, recovered)
                    report = json.loads((recovered / 'translation-provenance.json').read_bytes())
                    self.assertEqual(report['decoded_receipt_evidence'], ['checkpoint-only'])
                    self.assertEqual(report['local_protocol'], manifest['local_protocol'])
                    self.assertEqual(report['local_runtime_identity'], manifest['local_runtime_identity'])
                    self.assertEqual(report['files'], manifest['files'])
                    for name, digest in manifest['files'].items():
                        payload = (recovered / name).read_bytes()
                        self.assertEqual(payload, (out / name).read_bytes())
                        self.assertEqual(sha256(payload).hexdigest(), digest)
                self.assertEqual(len(finished), 4)
                self.assertEqual(len(calls), before)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(3)

    def test_context_job_pause_resume_and_export(self):
        self._exercise_context_job(backup=False)

    def test_context_job_backup_retains_history_not_authority(self):
        self._exercise_context_job(backup=True)

    def test_historical_context_job_backup_retains_history_not_authority(self):
        from carr_library.assistant.translation_state import HYMT_CONTEXT_SCHEMA
        self._exercise_context_job(backup=True, schema=HYMT_CONTEXT_SCHEMA)

    def test_terminology_job_pause_resume_and_backup(self):
        self._exercise_context_job(backup=True, terminology=True)

    def test_terminology_cli_exact_review_and_resume(self):
        self._exercise_context_job(backup=False, terminology=True, cli=True)

    def test_terminology_job_protected_snapshot_retains_history_not_authority(self):
        self._exercise_context_job(backup=True, terminology=True, restore_route='protected')

    def test_terminology_job_backup_merge_retains_history_not_authority(self):
        self._exercise_context_job(backup=True, terminology=True, restore_route='merge')

    def _exercise_context_job(self, *, backup, schema=None, terminology=False, cli=False,
                              restore_route='direct'):
        from copy import deepcopy
        from hashlib import sha256
        from carr_library.library_backup import create_backup, restore_backup, verify_backup
        from carr_library.application import LibraryApp
        from carr_library.assistant.translation import TranslationService, language_approval, translation_approval, terminology_fragments
        from carr_library.assistant.translation_state import (
            HYMT_CONTEXT_SCHEMA, HYMT_NEW_CONTEXT_SCHEMA, HYMT_TERMINOLOGY_SCHEMA, job_parts, validate_translation_job, text_hash)
        from carr_library.assistant.models import canonical
        schema = schema or (HYMT_TERMINOLOGY_SCHEMA if terminology else HYMT_NEW_CONTEXT_SCHEMA)
        from carr_library.providers import ProfileStore
        calls = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def emit(self, value):
                raw = json.dumps(value, ensure_ascii=False).encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type','application/json')
                self.send_header('Content-Length',str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            def do_GET(self):
                calls.append((self.path, None))
                self.emit([{'code':'en','name':'English','targets':['uk']},
                           {'code':'uk','name':'Ukrainian','targets':['en']}])
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                calls.append((self.path,body))
                self.emit({'translatedText':'DERIVED '+body['q']})
        server=HTTPServer(('127.0.0.1',0),Handler)
        thread=Thread(target=server.serve_forever, kwargs={'poll_interval':.01}, daemon=True)
        thread.start()
        resolve=socket.getaddrinfo
        def exact_loopback(host,port,*args,**kwargs):
            if host!='127.0.0.1' or port!=server.server_port:
                raise AssertionError('No unapproved destination in the job test.')
            return resolve(host,port,*args,**kwargs)
        class NoVault:
            def get(self,*args): raise AssertionError('No local credential lookup.')
            def put(self,*args): raise AssertionError('No local credential write.')
            def delete(self,*args): raise AssertionError('No local credential delete.')
        try:
            with patch('socket.getaddrinfo',side_effect=exact_loopback), tempfile.TemporaryDirectory() as tmp:
                app=LibraryApp(Path(tmp)/'library')
                profiles=ProfileStore(app.root/'api-connections.json',NoVault())
                p=profiles.save(profile(server.server_port))
                gateway=ProviderGateway(BudgetLedger(app.root/'api-operations.sqlite'),vault=NoVault())
                service=TranslationService(app.root,profiles=profiles,gateway=gateway)
                service.refresh_languages(p,approval=language_approval(p))

                def restore_snapshot(snapshot, root, receipt):
                    # Retain exact source receipts for all three existing backup routes.
                    if restore_route == 'protected':
                        from carr_library.sync.service import SyncService
                        sync = SyncService(app)
                        portable = snapshot.with_name(snapshot.name + '-portable')
                        password = 'Synthetic schema12 recovery passphrase 2026 Ω'
                        result = sync.publish(portable, 'Schema12 exact terms', None, password)
                        self.assertTrue(result['encrypted'])
                        self.assertTrue(sync.inspect(portable, result['token'], password)['verified'])
                        self.assertTrue(sync.restore(portable, result['token'], root, password)['verified'])
                        self.assertFalse(list(sync.cache_root.glob('read-*')))
                    elif restore_route == 'merge':
                        from carr_library import backup_merge as merge
                        review = merge.preview_merge(snapshot, receipt, snapshot, receipt, root)
                        self.assertEqual(review['conflicts'], [])
                        self.assertEqual(review['blockers'], [])
                        result = merge.merge_backups(snapshot, receipt, snapshot, receipt, root,
                            review_sha256=review['review_sha256'], decisions={})
                        self.assertTrue(result['verified'])
                    else:
                        self.assertEqual(restore_route, 'direct')
                        restore_backup(snapshot, root, receipt)
                    verify_backup(snapshot, receipt)

                for source,target in [('en','uk'),('uk','en')]:
                    text=(SENTENCE_CASE+'\n\n'+'Mechanical spring. '*80 if source=='en' else
                          'Пружина 17.\n\n'+'Механічна пружина. '*80)
                    background='Exact background 42'
                    if terminology:
                        if source=='uk':
                            text = 'Пружина 17 у технічній системі.\n\n' + 'Механічна пружина. '*80
                        fragments = terminology_fragments(p, text)
                        left, right = ('mechanical spring', 'механічна пружина') if source=='en' else ('Пружина', 'Spring')
                        hints = [None] * len(fragments)
                        index = next(f['index'] for f in fragments if f['translatable'] and left in f['text'])
                        hints[index] = [[left, right]]
                        options = {'terminology': hints}
                        changed = deepcopy(hints)
                        changed[index][0][1] = 'Changed'
                        changed_options = {'terminology': changed}
                    else:
                        options = {'background': background}
                        changed_options = {'background': 'Changed'}
                    # Create a historical checkpoint with its original policy, then
                    # reopen it under the current unpatched production defaults.
                    with patch('carr_library.assistant.translation.HYMT_NEW_CONTEXT_SCHEMA', schema):
                        preview=service.preview(p,text,source,target,**options)
                        self.assertEqual(preview['terminology' if terminology else 'background'], hints if terminology else background)
                        permit=translation_approval(p,text,source,target,0,**options)
                        with self.assertRaises(ValueError):
                            service.submit(p,text,source,target,approval=permit,**changed_options)
                        if not cli:
                            jobid=service.submit(p,text,source,target,approval=permit,**options)
                        else:
                            from contextlib import redirect_stdout
                            from io import StringIO
                            from carr_library import translation_cli
                            def invoke(*args):
                                stream = StringIO()
                                with redirect_stdout(stream):
                                    code = translation_cli.main(['--data-dir', str(app.root), *args],
                                        service_factory=lambda root: service)
                                return code, json.loads(stream.getvalue())
                            source_path = Path(tmp) / (source + '.txt')
                            source_path.write_bytes(text.encode('utf-8'))
                            args = ['--profile', p.id, '--input', str(source_path), '--source', source,
                                    '--target', target, '--budget-micros', '0']
                            no_calls = len(calls)
                            code, listing = invoke('preview', *args, '--list-fragments')
                            self.assertEqual(code, 0, listing)
                            self.assertEqual(listing['fragments'], fragments)
                            self.assertFalse(listing['network_performed'])
                            self.assertEqual(len(calls), no_calls)
                            terms_path = Path(tmp) / (source + '-terms.json')
                            def write_terms(values, digest=listing['fragments_sha256']):
                                terms_path.write_text(json.dumps({'fragments_sha256': digest,
                                    'terminology': values}, ensure_ascii=False), encoding='utf-8')
                            args += ['--terminology-file', str(terms_path)]
                            write_terms(hints, '0' * 64)
                            self.assertEqual(invoke('preview', *args)[0], 1)
                            write_terms(hints)
                            code, reviewed = invoke('preview', *args)
                            self.assertEqual(code, 0, reviewed)
                            self.assertEqual(reviewed['terminology'], hints)
                            self.assertEqual(reviewed['job_schema'], HYMT_TERMINOLOGY_SCHEMA)
                            consent = ['--approve-profile', p.fingerprint, '--approve-preview',
                                       reviewed['review_sha256'], '--approve-transfer']
                            write_terms(changed)
                            self.assertEqual(invoke('queue', *args, *consent)[0], 1)
                            write_terms(hints)
                            code, queued = invoke('queue', *args, *consent)
                            self.assertEqual(code, 0, queued)
                            jobid = queued['id']
                            code, inspected = invoke('inspect', '--job', jobid)
                            self.assertEqual(code, 0, inspected)
                            self.assertEqual(inspected['terminology_sha256'], reviewed['terminology_sha256'])
                            code, retained = invoke('read', '--job', jobid, '--part', 'terminology')
                            self.assertEqual(code, 0, retained)
                            self.assertEqual(retained['value'], hints)
                            self.assertEqual(len(calls), no_calls)
                    initial=service.jobs.load(jobid)
                    self.assertEqual(initial['schema'],schema)
                    alternate=deepcopy(initial)
                    alternate['schema']=(HYMT_CONTEXT_SCHEMA if schema==HYMT_NEW_CONTEXT_SCHEMA else HYMT_NEW_CONTEXT_SCHEMA)
                    if job_parts(alternate)!=job_parts(initial):
                        with self.assertRaises(ValueError):
                            validate_translation_job(alternate)
                    self.assertEqual(initial['source_text'],text)
                    invalid = [('terminology',None),('terminology',changed)] if terminology else [('background',None),('background','Changed')]
                    for key,value in invalid + [('schema','carr-translation-job/4')]:
                        bad=deepcopy(initial);bad[key]=value
                        with self.assertRaises(ValueError):
                            validate_translation_job(bad)
                    before=len(calls)
                    stop = Event()
                    def accepted(*args):
                        if len(calls)>before:
                            stop.set()
                    self.assertEqual(service.resume(jobid,cancelled=stop.is_set,progress=accepted)['status'],'paused')
                    self.assertEqual(len(calls),before+1)
                    paused=service.jobs.load(jobid)
                    self.assertEqual(paused['terminology' if terminology else 'background'],hints if terminology else background)
                    self.assertGreater(len(paused['receipts']),0)
                    if backup:
                        snapshot = Path(tmp) / ('paused-backup-' + source)
                        root = Path(tmp) / ('paused-restored-' + source)
                        raw = service.jobs.path(jobid).read_bytes()
                        receipt = create_backup(app, snapshot)
                        verify_backup(snapshot, receipt)
                        restore_snapshot(snapshot, root, receipt)
                        self.assertFalse((root / 'api-connections.json').exists())
                        self.assertFalse((root / 'api-operations.sqlite').exists())
                        restored = TranslationService(root)
                        self.assertEqual(restored.jobs.path(jobid).read_bytes(), raw)
                        self.assertEqual(restored.jobs.load(jobid), paused)
                        self.assertEqual(restored.gateway.ledger.report(jobid), [])
                        with self.assertRaisesRegex(PermissionError, 'moved/restored'):
                            restored.resume(jobid)
                        self.assertEqual(restored.jobs.path(jobid).read_bytes(), raw)
                        self.assertEqual(len(calls), before+1)
                    reopened=TranslationService(app.root,profiles=profiles,gateway=gateway)
                    self.assertEqual(reopened.resume(jobid)['status'],'complete')
                    self.assertEqual(len(calls)-before,permit.max_calls)
                    finished=reopened.jobs.load(jobid)
                    self.assertEqual(finished['receipts'][:len(paused['receipts'])],paused['receipts'])
                    for call_index,(route,body) in enumerate(calls[before:]):
                        if terminology:
                            remote_indexes = [i for i, remote in enumerate(job_parts(finished)[1]) if remote]
                            item = hints[remote_indexes[call_index]]
                            self.assertEqual(route,'/translate-terminology-v1' if item else '/translate')
                            self.assertEqual(body.get('terms'),item)
                        else:
                            self.assertEqual(route,'/translate-context')
                            self.assertEqual(body['background'],background)
                        self.assertEqual((body['source'],body['target']),(source,target))
                        self.assertLessEqual(len(body['q'].encode('utf-8')),512)
                    out=Path(tmp)/('export-'+source)
                    reopened.export(jobid,out)
                    self.assertEqual((out/'original.txt').read_bytes(),text.encode('utf-8'))
                    manifest=json.loads((out/'translation-provenance.json').read_text(encoding='utf-8'))
                    self.assertEqual(manifest['schema'],'carr-translation-export/6' if terminology else 'carr-translation-export/5')
                    key = 'terminology' if terminology else 'background'
                    expected_digest = text_hash(canonical(hints) if terminology else background)
                    self.assertEqual(manifest[key+'_sha256'],expected_digest)
                    self.assertNotIn(key,manifest)
                    self.assertEqual(reopened.resume(jobid)['status'],'complete')
                    self.assertEqual(len(calls)-before,permit.max_calls)
                    self.assertTrue(all(row['estimate_micros']==0 for row in gateway.ledger.report(jobid)))
                    if backup:
                        snapshot = Path(tmp) / ('complete-backup-' + source)
                        root = Path(tmp) / ('complete-restored-' + source)
                        raw = reopened.jobs.path(jobid).read_bytes()
                        receipt = create_backup(app, snapshot)
                        verify_backup(snapshot, receipt)
                        restore_snapshot(snapshot, root, receipt)
                        self.assertFalse((root / 'api-connections.json').exists())
                        self.assertFalse((root / 'api-operations.sqlite').exists())
                        restored = TranslationService(root)
                        self.assertEqual(restored.jobs.path(jobid).read_bytes(), raw)
                        self.assertEqual(restored.jobs.load(jobid), finished)
                        self.assertEqual(restored.gateway.ledger.report(jobid), [])
                        recovered_out = Path(tmp) / ('recovered-export-' + source)
                        restored.export(jobid, recovered_out)
                        recovered_manifest = json.loads((recovered_out /
                            'translation-provenance.json').read_text(encoding='utf-8'))
                        self.assertEqual(recovered_manifest[key+'_sha256'], expected_digest)
                        self.assertNotIn(key, recovered_manifest)
                        self.assertFalse(recovered_manifest['quotation_authority'])
                        self.assertEqual(recovered_manifest['files'], manifest['files'])
                        for name, digest in manifest['files'].items():
                            payload = (recovered_out / name).read_bytes()
                            self.assertEqual(payload, (out / name).read_bytes())
                            self.assertEqual(sha256(payload).hexdigest(), digest)
                        self.assertEqual(restored.resume(jobid)['status'], 'complete')
                        second = Path(tmp) / ('restored-rebackup-' + source)
                        verify_backup(second, create_backup(LibraryApp(root), second))
                        self.assertEqual(len(calls)-before, permit.max_calls)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(3)

if __name__ == '__main__':
    unittest.main()
