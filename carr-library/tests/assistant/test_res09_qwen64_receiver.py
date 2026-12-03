"""Receiver contracts use explicit synthetic responses, never model-quality claims."""
from __future__ import annotations

from copy import deepcopy
import importlib
import importlib.util
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

CONTROL = Path(__file__).resolve().parents[3]
PRODUCT = CONTROL
spec = importlib.util.spec_from_file_location('qwen64_receiver_contract',
    CONTROL / 'carr-library/scripts/qualify_res09_qwen64.py')
receiver = importlib.util.module_from_spec(spec)
spec.loader.exec_module(receiver)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(value, ensure_ascii=False, sort_keys=True) + '\n').encode('utf-8')
    path.write_bytes(raw)
    return receiver.digest(raw)


class ReceiverContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        project = PRODUCT / 'carr-library'
        sys.path[:0] = [str(project / 'src'), str(project), str(project / 'scripts')]
        cls.quality = importlib.import_module('res09_quality_cases')
        cls.capture = staticmethod(importlib.import_module(
            'carr_library.assistant.translation_structure').capture_text)
        cls.qwen = importlib.import_module('carr_library.assistant.translation_qwen')

    def setUp(self):
        self.temporary = TemporaryDirectory(prefix='res09-qwen64-contract-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.report = dict(schema='res09-qwen-runtime-probe/1', status='APPLICATION_PATH_PASS',
            source_commit=receiver.PRODUCT_COMMIT, endpoint='http://127.0.0.1:18089',
            protocol=self.qwen.PROTOCOL, model_alias=self.qwen.MODEL,
            model_identity='NOT_ATTESTED_BY_API', linguistic_quality='NOT_REVIEWED', directions=[])
        for language, direction in (('en', 'en-uk'), ('uk', 'uk-en')):
            folder = self.root / direction
            (folder / 'export').mkdir(parents=True)
            original = self.quality.render_cases(language)
            document = deepcopy(self.capture(original, markdown=True)['documents'][0])
            for section in document['sections']:
                section['translated'] = (section['text'] if section['kind'] == 'literal'
                    else 'Synthetic response only: ' + section['text'])
            (folder / 'export/original.txt').write_bytes(original.encode('utf-8'))
            (folder / 'export/translated.txt').write_bytes(
                ''.join(row['translated'] for row in document['sections']).encode('utf-8'))
            write(folder / 'export/structured-translation.json', dict(documents=[document]))
            review_hash = write(folder / 'quality-review.json',
                                self.quality.collect_review(document['sections'], language))
            discovery_hash = write(folder / 'response-1.json', dict(synthetic_fixture=True))
            response_hash = write(folder / 'response-2.json', dict(
                synthetic_fixture=True, tokens_evaluated=18, tokens_predicted=9))
            self.report['directions'].append(dict(direction=direction, status='APPLICATION_PATH_PASS',
                cases=32, seconds=1.5, accepted_before_reopen=1, translation_posts=1,
                source_sha256=receiver.digest(original.encode('utf-8')), review_sha256=review_hash,
                calls=[dict(method='GET', route='/v1/models', response_sha256=discovery_hash),
                       dict(method='POST', route='/completion', response_sha256=response_hash,
                            request_sha256='a' * 64, source_sha256='b' * 64)]))
        self.publish()

    def publish(self):
        write(self.root / 'runtime-evidence.json', self.report)

    def verify(self):
        return receiver.verify_corpus(self.root, self.quality, endpoint='http://127.0.0.1:18089',
            protocol=self.qwen.PROTOCOL, model=self.qwen.MODEL)

    def test_complete_source_bound_inventory_does_not_claim_linguistic_quality(self):
        result = self.verify()
        self.assertEqual(result['cases'], 64)
        self.assertEqual(result['linguistic_quality'], 'NOT_REVIEWED')
        self.assertEqual(result['semantic_review'], 'NOT_RUN')
        self.assertEqual(result['fluency_review'], 'NOT_RUN')

    def test_four_case_or_partial_run_cannot_be_relabelled_full64(self):
        for count in (2, 31, True):
            with self.subTest(count=count):
                self.report['directions'][0]['cases'] = count
                self.publish()
                with self.assertRaisesRegex(ValueError, 'four-case or partial'):
                    self.verify()

    def test_missing_repeated_or_reordered_direction_fails(self):
        both = deepcopy(self.report['directions'])
        for rows in (both[:1], list(reversed(both)), [both[0], both[0]]):
            with self.subTest(directions=[row['direction'] for row in rows]):
                self.report['directions'] = rows
                self.publish()
                with self.assertRaisesRegex(ValueError, 'Both complete directions'):
                    self.verify()

    def test_original_corpus_mutation_is_refused(self):
        (self.root / 'en-uk/export/original.txt').write_text('A replacement fixture', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'frozen original'):
            self.verify()

    def test_rehashed_fabricated_review_does_not_replace_actual_export(self):
        path = self.root / 'en-uk/quality-review.json'
        data = json.loads(path.read_bytes())
        data['cases'][0]['derivative'] = 'A fabricated replacement result'
        self.report['directions'][0]['review_sha256'] = write(path, data)
        self.publish()
        with self.assertRaisesRegex(ValueError, 'complete source-bound actual output'):
            self.verify()

    def test_raw_response_bytes_are_bound_to_the_observed_calls(self):
        write(self.root / 'en-uk/response-2.json', dict(changed=True))
        with self.assertRaisesRegex(ValueError, 'raw model response changed'):
            self.verify()

    def test_raw_native_token_counts_are_retained_without_inventing_timing_fields(self):
        path = self.root / 'en-uk/response-2.json'
        data = dict(tokens_evaluated=18, synthetic_fixture=True)
        self.report['directions'][0]['calls'][1]['response_sha256'] = write(path, data)
        self.publish()
        with self.assertRaisesRegex(ValueError, 'native token counts'):
            self.verify()

    def test_extra_raw_response_is_not_silently_excluded(self):
        write(self.root / 'en-uk/response-3.json', dict(extra=True))
        with self.assertRaisesRegex(ValueError, 'Raw response inventory'):
            self.verify()

    def test_source_and_claim_identity_are_not_inferred_from_success_label(self):
        original = deepcopy(self.report)
        for name, changed in (('source_commit', '0' * 40), ('linguistic_quality', 'PASS'),
                              ('model_identity', 'ATTESTED'), ('endpoint', 'https://example.invalid')):
            with self.subTest(field=name):
                self.report = deepcopy(original)
                self.report[name] = changed
                self.publish()
                with self.assertRaisesRegex(ValueError, 'execution contract'):
                    self.verify()

    def test_complete_source_gate_rejects_skips_duplicate_and_missing_modules(self):
        lines = [f'PASS: {path}: junit_passed=1, failed=0, skipped=0, pytest_exit=0, elapsed_seconds=1.0'
                 for path in receiver.SOURCE_MODULES]
        self.assertEqual(receiver.source_verdict('\n'.join(lines))['modules'], 5)
        for bad in (lines[:-1], lines + lines[:1],
                    [line.replace('skipped=0', 'skipped=1') for line in lines],
                    [line.replace('pytest_exit=0', 'pytest_exit=1') for line in lines]):
            with self.subTest(output=bad):
                with self.assertRaises(ValueError):
                    receiver.source_verdict('\n'.join(bad))

    def owner(self, *, twice=False, bad_identity=False, stopped=True):
        events = []
        setup = SimpleNamespace(ENDPOINT='http://127.0.0.1:18089', MODEL=self.qwen.MODEL,
                                LOCK_SHA256='c' * 64, MANIFEST='qwen-runtime.json')
        def run(manifest, *, cancelled, on_ready, diagnostics):
            self.assertFalse(cancelled())
            info = dict(pid=123, endpoint=setup.ENDPOINT, model_alias=setup.MODEL,
                        source_lock_sha256=('d' if bad_identity else 'c') * 64)
            try:
                events.append('entered')
                on_ready(info)
                if twice:
                    on_ready(info)
                self.assertTrue(cancelled())
                return dict(status='STOPPED', endpoint=setup.ENDPOINT, owned_family_stopped=stopped)
            finally:
                events.append('settled')
                diagnostics(b'Synthetic launcher lifecycle contract; no native process.\n')
        setup.run = run
        return setup, events

    def test_success_dispatches_once_and_requires_owned_family_settlement(self):
        setup, events = self.owner()
        report = dict(output=str(self.root))
        receiver.run_owned_corpus(setup, lambda: events.append('full64'), report, self.root / 'runtime')
        self.assertEqual(events, ['entered', 'full64', 'settled'])
        self.assertTrue(report['shutdown']['owned_family_stopped'])
        self.assertTrue((self.root / 'owned-server.log').is_file())

    def test_probe_failure_propagates_through_existing_owner_cleanup(self):
        setup, events = self.owner()
        failure = RuntimeError('real probe failed')
        def fail():
            raise failure
        with self.assertRaises(RuntimeError) as caught:
            receiver.run_owned_corpus(setup, fail, dict(output=str(self.root)), self.root / 'runtime')
        self.assertIs(caught.exception, failure)
        self.assertEqual(events, ['entered', 'settled'])

    def test_pending_corpus_owner_settles_before_server_scope_unwinds(self):
        from carr_library.audio.capture_types import AudioCleanupPending
        from carr_library.audio.cleanup import CleanupOwner
        setup, events = self.owner()
        def settle():
            events.append('corpus_settled')
            return True
        owner = CleanupOwner(settle)
        failure = AudioCleanupPending('Synthetic pending corpus child', cleanup_owner=owner)
        def pending():
            raise failure
        with self.assertRaises(AudioCleanupPending) as caught:
            receiver.run_owned_corpus(setup, pending, dict(output=str(self.root)), self.root / 'runtime')
        self.assertIs(caught.exception, failure)
        self.assertTrue(owner.quiescent_event.is_set())
        self.assertEqual(events, ['entered', 'corpus_settled', 'settled'])

    def test_callback_error_remains_primary_when_server_diagnostics_also_fail(self):
        setup, events = self.owner()
        failure = RuntimeError('first corpus failure')
        def fail():
            raise failure
        with patch.object(Path, 'write_bytes', side_effect=OSError('diagnostic disk failure')):
            with self.assertRaises(RuntimeError) as caught:
                receiver.run_owned_corpus(setup, fail, dict(output=str(self.root)), self.root / 'runtime')
        self.assertIs(caught.exception, failure)
        self.assertEqual(events, ['entered', 'settled'])
        self.assertIn('diagnostic disk failure', failure.__notes__[0])

    def test_wrong_owner_or_duplicate_callback_never_starts_a_second_probe(self):
        for options, expected_calls in ((dict(bad_identity=True), 0), (dict(twice=True), 1)):
            with self.subTest(options=options):
                setup, events = self.owner(**options)
                calls = []
                with self.assertRaises(ValueError):
                    receiver.run_owned_corpus(setup, lambda: calls.append(1),
                        dict(output=str(self.root)), self.root / 'runtime')
                self.assertEqual(len(calls), expected_calls)
                self.assertEqual(events[-1], 'settled')

    def test_unsettled_native_family_cannot_pass(self):
        setup, _ = self.owner(stopped=False)
        with self.assertRaisesRegex(ValueError, 'complete and settle'):
            receiver.run_owned_corpus(setup, lambda: None, dict(output=str(self.root)), self.root / 'runtime')

    def test_execution_failure_remains_primary_if_both_evidence_steps_fail(self):
        failure = RuntimeError('first inference failure')
        with patch.object(receiver, 'evidence_inventory', side_effect=OSError('inventory failed')), \
             patch.object(receiver, 'save', side_effect=OSError('record failed')):
            with self.assertRaises(RuntimeError) as caught:
                receiver.finish_report(self.root, dict(status='FAIL'), failure)
        self.assertIs(caught.exception, failure)
        self.assertEqual(len(failure.__notes__), 2)


if __name__ == '__main__':
    if '--product' in sys.argv:
        index = sys.argv.index('--product')
        PRODUCT = Path(sys.argv[index + 1]).resolve(strict=True)
        del sys.argv[index:index + 2]
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ReceiverContracts)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() and not result.skipped and result.testsRun == 17 else 1)
