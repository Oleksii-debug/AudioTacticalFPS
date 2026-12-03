"""Portable verdict/observation contracts; these do not claim native settlement."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
import xml.etree.ElementTree as ET


SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/qualify_capture_startup.py'
spec = importlib.util.spec_from_file_location('capture_startup_receiver_control', SCRIPT)
receiver = importlib.util.module_from_spec(spec)
spec.loader.exec_module(receiver)


class CaptureReceiverContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='capture-receiver-contract-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source = self.root / 'test_capture_startup_ownership.py'
        self.source.write_text('# synthetic observer input\n', encoding='utf-8')
        self.report = self.root / 'baseline.xml'
        self.cleanup = self.root / 'cleanup.json'

    def proof(self):
        return dict(schema=1, kind='capture-startup-test-owned-cleanup',
                    source_test=str(self.source.resolve()),
                    source_test_sha256=sha256(self.source.read_bytes()).hexdigest(),
                    profile_intact=True, observer_failed=False,
                    pytest_policy_seen=False, errors=[],
                    rows=[dict(test_name=receiver.BASELINE_FUNCTION, owned_tree=owned,
                               children=[dict(pid=index + 1, returncode=-15,
                                              family_quiescent=True if owned else None)],
                               pipes_closed=[True, True, True])
                          for index, owned in enumerate((False, True))])

    def write(self, *, names=None, message=None, tag='failure', proof=None):
        root = ET.Element('testsuites')
        suite = ET.SubElement(root, 'testsuite')
        for name in sorted(receiver.BASELINE_NAMES if names is None else names):
            case = ET.SubElement(suite, 'testcase', name=name)
            failure = ET.SubElement(case, tag)
            failure.text = (message if message is not None else
                            'AssertionError: The runner released an actual live child.\n'
                            'assert None is not None')
        ET.ElementTree(root).write(self.report, encoding='utf-8')
        self.cleanup.write_text(json.dumps(self.proof() if proof is None else proof),
                                encoding='utf-8')

    def validate(self, code=1):
        return receiver.validate_baseline(code, self.report, self.cleanup, self.source)

    def test_only_exact_failures_and_settled_real_fields_are_admitted(self):
        self.write()
        result = self.validate()
        self.assertEqual((result['status'], result['failed'], result['skipped']),
                         ('REPRODUCED', 2, 0))
        self.assertEqual(result['actual_cleanup_observations'], 2)
        self.assertEqual(result['report_sha256'], sha256(self.report.read_bytes()).hexdigest())
        self.assertEqual(result['cleanup_sha256'], sha256(self.cleanup.read_bytes()).hexdigest())

    def test_other_pytest_failures_and_incomplete_selection_are_refused(self):
        scenarios = [
            dict(code=0), dict(code=2), dict(tag='error'), dict(tag='skipped'),
            dict(message='AssertionError: a different setup problem'),
            dict(message='AssertionError: The runner released an actual live child.\nassert 1 == 2'),
            dict(names=[sorted(receiver.BASELINE_NAMES)[0]]),
            dict(names=[sorted(receiver.BASELINE_NAMES)[0]] * 2),
        ]
        for scenario in scenarios:
            with self.subTest(scenario=scenario):
                options = dict(scenario)
                code = options.pop('code', 1)
                self.write(**options)
                with self.assertRaises(ValueError):
                    self.validate(code)

    def test_cleanup_observer_errors_or_partial_native_witnesses_are_refused(self):
        cases = []
        for field, value in (
                ('profile_intact', False), ('observer_failed', True),
                ('pytest_policy_seen', True), ('errors', [dict(type='OSError', message='failed')]),
                ('source_test_sha256', '0' * 64), ('rows', [])):
            proof = self.proof()
            proof[field] = value
            cases.append((field, proof))
        for field, value in (('returncode', None), ('pid', True), ('family_quiescent', False)):
            proof = self.proof()
            proof['rows'][1]['children'][0][field] = value
            cases.append((field, proof))
        proof = self.proof()
        proof['rows'][0]['pipes_closed'][2] = False
        cases.append(('open-pipe', proof))
        proof = self.proof()
        proof['rows'][1]['owned_tree'] = False
        cases.append(('duplicated-mode', proof))
        for label, proof in cases:
            with self.subTest(label=label):
                self.write(proof=proof)
                with self.assertRaises(ValueError):
                    self.validate()

    def test_profile_callback_never_replaces_helper_result_or_primary_error(self):
        body = ('def _last_cleanup(tracked, *, owned):\n'
                '    if tracked.failure is not None:\n'
                '        raise tracked.failure\n'
                '    return tracked.result\n')
        self.source.write_text(body, encoding='utf-8')
        namespace = {}
        exec(compile(body, str(self.source), 'exec'), namespace)
        helper = namespace['_last_cleanup']

        class BadDiagnostic(RuntimeError):
            def __str__(self):
                raise ValueError('formatting also failed')

        def unobservable_poll():
            raise BadDiagnostic()

        token = object()
        original_profile = sys.getprofile()
        for fail in (False, True):
            with self.subTest(original_helper_raises=fail):
                first = RuntimeError('original fixture failure') if fail else None
                tracked = SimpleNamespace(
                    children=[SimpleNamespace(pid=7, poll=unobservable_poll)],
                    pipes=[SimpleNamespace(closed=True)] * 3,
                    result=token, failure=first)
                observer = receiver.CleanupObserver(self.source)
                observer.start()
                try:
                    if fail:
                        with self.assertRaises(RuntimeError) as caught:
                            helper(tracked, owned=False)
                        self.assertIs(caught.exception, first)
                    else:
                        self.assertIs(helper(tracked, owned=False), token)
                finally:
                    observer.finish(self.cleanup, pytest_policy_seen=False)
                self.assertIs(sys.getprofile(), original_profile)
                proof = json.loads(self.cleanup.read_text(encoding='utf-8'))
                self.assertTrue(proof['profile_intact'])
                self.assertTrue(proof['observer_failed'])
                self.assertEqual(proof['rows'], [])


if __name__ == '__main__':
    unittest.main()
