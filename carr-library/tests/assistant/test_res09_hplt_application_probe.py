"""Actual application ledger/export path with an explicit identity wire fixture.

These tests do not instantiate a model, open a network connection or claim
linguistic quality. They prove source-only request coverage and evidence flow.
"""
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import res09_hplt_runtime_probe as subject
import res09_hplt_worker as worker
import res09_hplt_models as models
import res09_quality_cases as quality


class Wire:
    def __init__(self):
        self.posts = []
    def get(self, profile, route, headers, **options):
        if route != '/languages' or headers:
            raise AssertionError('Unexpected fixture discovery.')
        return json.dumps(worker.CATALOG).encode('utf-8')
    def post(self, profile, route, payload, headers, **options):
        if route != '/translate' or headers:
            raise AssertionError('Unexpected fixture request.')
        body = models.decode(payload)
        self.posts.append(body)
        # Transparent fixture: returning the source cannot qualify translation.
        return json.dumps({'translatedText': body['q']}, ensure_ascii=False).encode('utf-8')


class HpltApplicationProbeContracts(unittest.TestCase):
    def test_complete_real_application_path_keeps_corpus_and_holdout_references_out_of_requests(self):
        from carr_library import providers
        repository = ROOT.parent
        commit = subprocess.check_output(
            ['git', '-C', str(repository), 'rev-parse', 'HEAD'], text=True).strip()
        wire = Wire()
        with TemporaryDirectory() as temporary:
            args = SimpleNamespace(product=repository, source_commit=commit,
                origin='http://127.0.0.1:18091', output=Path(temporary) / 'evidence')
            with patch.object(providers, 'DirectTransport', return_value=wire), patch.object(sys, 'stdout', io.StringIO()):
                report = subject.run(args)
            self.assertEqual(report['status'], 'APPLICATION_PATH_PASS')
            self.assertEqual(report['linguistic_quality'], 'NOT_REVIEWED')
            self.assertEqual(len(report['frozen_cases']), 64)
            self.assertEqual(len(report['holdout_cases']), 16)
            self.assertTrue(all(row['unchanged_source'] for row in report['frozen_cases']))
            fresh = subject.holdout(ROOT / 'scripts/res09_hplt_holdout.json')
            for source, target in (('en', 'uk'), ('uk', 'en')):
                originals = [quality.render_cases(source)] + [row[source] for row in fresh]
                sent = [row for row in wire.posts if row['source'] == source]
                self.assertTrue(sent)
                for request in sent:
                    self.assertEqual(set(request), {'q', 'source', 'target', 'format'})
                    self.assertEqual(request['target'], target)
                    self.assertEqual(request['format'], 'text')
                    # Every transmitted character must be in a selected original
                    # source slice, never in added references, hints or IDs.
                    self.assertTrue(any(request['q'] in original for original in originals))
            saved = models.decode((args.output / 'runtime-evidence.json').read_bytes())
            self.assertEqual(saved['frozen_cases'], report['frozen_cases'])
            self.assertEqual(saved['holdout_cases'], report['holdout_cases'])

    def test_holdout_change_is_refused_before_any_transmission(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / 'changed.json'
            path.write_text('{"cases":[]}', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'holdout changed'):
                subject.holdout(path)

    def test_secondary_timing_error_does_not_replace_the_original_wire_failure(self):
        from carr_library.providers import ProviderProfile
        primary = OSError('original fixture wire failure')
        profile = ProviderProfile('fixture-hplt', 'Fixture', 'libretranslate-local',
            'http://127.0.0.1:18091', models.FAMILY, ('translation',), local=True)
        class BrokenWire:
            def post(self, *args, **kwargs):
                raise primary
        payload = json.dumps({'q': 'Public source.', 'source': 'en', 'target': 'uk', 'format': 'text'}).encode()
        with TemporaryDirectory() as temporary:
            observed = subject.ObservedTransport(BrokenWire(), profile, Path(temporary))
            with patch.object(subject, 'monotonic', side_effect=[1.0, RuntimeError('secondary clock failure')]):
                try:
                    observed.post(profile, '/translate', payload, {})
                except OSError as actual:
                    self.assertIs(actual, primary)
                else:
                    self.fail('Primary transport error disappeared.')
            self.assertTrue(any('secondary clock failure' in note for note in primary.__notes__))


if __name__ == '__main__':
    unittest.main()
