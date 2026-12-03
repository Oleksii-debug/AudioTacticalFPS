"""Synthetic source probes exercise application retention, never model quality."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
PRODUCT = ROOT.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import qualify_res09_qwen3_source as controller
import res09_qwen3_runtime_probe as subject
import res09_qwen3_assets as models
from carr_library import providers
from carr_library.assistant import translation_qwen3 as wire


def discovery():
    return {'models': [{'name': wire.MODEL, 'model': wire.MODEL, 'type': 'model',
        'capabilities': ['completion'], 'details': {'format': 'gguf'}}],
        'object': 'list', 'data': [{'id': wire.MODEL, 'object': 'model',
            'owned_by': 'llamacpp', 'meta': {'vocab_type': 2, 'n_ctx_train': 32768}}]}


class SyntheticNative:
    """Explicit echo fixture. Returning source unchanged proves no language quality."""
    def __init__(self):
        self.posts, self.tamper = [], lambda result: result
    def get(self, *args, **options):
        return json.dumps(discovery()).encode('utf-8')
    def post(self, profile, route, payload, headers, **options):
        body = json.loads(payload)
        source = json.loads(body['prompt'].split('<|im_start|>user\n', 1)[1]
                            .split('<|im_end|>\n', 1)[0])['source_text']
        self.posts.append(body)
        settings = dict(wire.SAMPLING, max_tokens=body['n_predict'],
                        ignore_eos=False, stream=False, stop=[])
        result = {'index': 0, 'content': json.dumps({'translation': source}, ensure_ascii=False),
            'model': wire.MODEL, 'prompt': body['prompt'], 'stop': True, 'stop_type': 'eos',
            'stopping_word': '', 'truncated': False, 'tokens_evaluated': 100,
            'tokens_predicted': 80, 'generation_settings': settings}
        return json.dumps(self.tamper(result), ensure_ascii=False).encode('utf-8')


class Qwen3ProbeContracts(unittest.TestCase):
    def test_complete_real_service_probe_preserves_all_eighty_public_inputs_and_receipts(self):
        fixture = SyntheticNative()
        commit = controller.git(PRODUCT, 'rev-parse', 'HEAD')
        with TemporaryDirectory() as temporary:
            work = Path(temporary).resolve()
            args = SimpleNamespace(product=PRODUCT, source_commit=commit,
                origin=models.ORIGIN, output=work / 'probe', allow_loopback=True)
            emitted = io.StringIO()
            with patch.object(providers, 'DirectTransport', return_value=fixture), redirect_stdout(emitted):
                actual = subject.run(args)
            self.assertEqual(actual['status'], 'APPLICATION_PATH_PASS')
            self.assertEqual(actual['quality_acceptance'], 'NOT_ACCEPTED')
            self.assertEqual(actual['linguistic_quality'], 'NOT_REVIEWED')
            self.assertEqual(len(actual['frozen_cases']), 64)
            self.assertEqual(len(actual['holdout_cases']), 16)
            self.assertIn('no longer a fresh', actual['holdout_scope'])
            for row in actual['frozen_cases'] + actual['holdout_cases']:
                self.assertEqual(row['source'], row['derivative'])
                self.assertEqual(row['source_sha256'], row['derivative_sha256'])
            self.assertTrue(fixture.posts)
            for body in fixture.posts:
                user = json.loads(body['prompt'].split('<|im_start|>user\n', 1)[1]
                                  .split('<|im_end|>\n', 1)[0])
                self.assertEqual(set(user), {'source_text'})
                self.assertTrue(body['prompt'].endswith(wire.ASSISTANT_PREFIX))
                self.assertEqual(body['presence_penalty'], 1.5)
            # Reuse the actual final original-frame admission, including real
            # export/receipt bytes produced through the shipped service.
            raw = emitted.getvalue().encode('utf-8')
            (work / 'probe.stdout.log').write_bytes(raw)
            with redirect_stdout(io.StringIO()) as repeated:
                count = controller.emit_original_pairs(work, {'application_path': 'PASS'})
            self.assertEqual(count, {'frozen': 64, 'holdout': 16})
            self.assertEqual(repeated.getvalue().encode('utf-8'), raw)
            inventory = controller.collect_evidence(work)
            self.assertTrue(any(name.endswith('/export/structured-translation.json') for name in inventory))
            self.assertFalse(any(name.endswith('.sqlite') for name in inventory))
            lines = raw.splitlines(keepends=True)
            first = next(i for i, line in enumerate(lines) if line.startswith(b'PUBLIC_QUALITY_PAIR '))
            for changed in (b''.join(lines[:first] + lines[first + 1:]),
                            b''.join(lines + [lines[first]])):
                with self.subTest(bytes=len(changed)):
                    (work / 'probe.stdout.log').write_bytes(changed)
                    with redirect_stdout(io.StringIO()), self.assertRaisesRegex(ValueError, 'frames differ'):
                        controller.emit_original_pairs(work, {'application_path': 'PASS'})

    def test_holdout_bytes_and_native_response_refusal_remain_exact(self):
        path = ROOT / 'scripts/res09_hplt_holdout.json'
        rows = subject.holdout(path)
        self.assertEqual([row['id'] for row in rows], ['H' + str(n).zfill(3) for n in range(1, 9)])
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            changed = root / 'holdout.json'
            changed.write_bytes(path.read_bytes() + b' ')
            with self.assertRaisesRegex(ValueError, 'holdout changed'):
                subject.holdout(changed)
            profile = providers.ProviderProfile('probe-fixture', 'Synthetic wire fixture',
                wire.ADAPTER, models.ORIGIN, wire.MODEL, ('translation',), local=True)
            fixture = SyntheticNative()
            fixture.tamper = lambda result: dict(result, prompt=result['prompt'] + 'changed')
            observed = subject.ObservedTransport(fixture, profile, root)
            observed.direction = 'en', 'uk'
            request = json.dumps(wire.wire('Keep QX-17.', 'en', 'uk'), ensure_ascii=False).encode('utf-8')
            with self.assertRaisesRegex(ValueError, 'receipt'):
                observed.post(profile, '/completion', request, {})
            self.assertEqual(len(observed.posts), 1)
            self.assertEqual(observed.translation_responses, [])
            self.assertEqual(observed.observations[0]['status'], 'RECEIVED')
            self.assertIn('ValueError', observed.observations[0]['error'])
            self.assertTrue((root / 'http-1.request.json').is_file())
            raw = (root / 'http-1.response.json').read_bytes()
            self.assertEqual(models.digest(raw), observed.observations[0]['response_sha256'])

    def test_readiness_checks_actual_fixed_model_shape_without_redirect_or_weight_claim(self):
        class Response(io.BytesIO):
            status = 200
        class Opener:
            def __init__(self, model):
                self.model, self.urls = model, []
            def open(self, url, timeout):
                self.urls.append((url, timeout))
                value = {'status': 'ok'} if url.endswith('/health') else self.model
                return Response(json.dumps(value).encode('utf-8'))
        accepted = Opener(discovery())
        with patch.object(controller.urllib.request, 'build_opener', return_value=accepted):
            ready = controller.ready_response()
        self.assertEqual([url for url, _ in accepted.urls],
                         [models.ORIGIN + '/health', models.ORIGIN + '/v1/models'])
        self.assertEqual(ready['models'], discovery())
        for field in ('id', 'owned_by'):
            model = deepcopy(discovery())
            model['data'][0][field] = 'other'
            with self.subTest(field=field):
                with patch.object(controller.urllib.request, 'build_opener', return_value=Opener(model)):
                    with self.assertRaises(ValueError):
                        controller.ready_response()
        with self.assertRaisesRegex(ValueError, 'redirected'):
            controller.NoRedirect().redirect_request(None, None, None, None, None, None)


if __name__ == '__main__':
    unittest.main()
