"""Inert graph contracts; never load an OS module or the candidate."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

SCRIPTS = Path(__file__).resolve().parents[2] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import observe_res02_system_dependency as probe


class GraphTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.paths = {}
        self.rows = {}
        for name in ('kernel32.dll', 'kernelbase.dll', 'ucrtbase.dll'):
            path = self.root / name
            path.write_bytes(('inert ' + name).encode())
            self.paths[name] = path
            self.rows[name] = {'bytes': path.stat().st_size,
                'sha256': sha256(path.read_bytes()).hexdigest(), 'imports': [], 'delayed_imports': []}
        self.resolve = Mock(side_effect=lambda name: self.paths[name])
        self.inspect = Mock(side_effect=lambda path: deepcopy(self.rows[Path(path).name]))

    def graph(self, roots=('kernel32.dll',)):
        return probe.observe_graph(roots, resolve_system=self.resolve, inspector=self.inspect)

    def test_actual_declared_delay_parent_is_retained_without_target_load(self):
        self.rows['kernel32.dll']['imports'] = ['kernelbase.dll']
        self.rows['kernelbase.dll']['delayed_imports'] = [probe.TARGET, 'not-needed.dll']
        value = self.graph()
        self.assertEqual(len(value['matches']), 1)
        found = value['matches'][0]
        self.assertEqual(found['kind'], 'delay')
        self.assertEqual(found['parent_image'], self.rows['kernelbase.dll'])
        self.assertEqual(found['parent_sha256'], self.rows['kernelbase.dll']['sha256'])
        self.assertEqual(found['parent_bytes'], self.rows['kernelbase.dll']['bytes'])
        self.assertFalse(found['explicit_target_load_attempted'])
        self.assertFalse(value['candidate_load_attempted'])
        self.assertTrue(value['traversal_stopped_at_first_matching_parent'])
        self.assertFalse(value['complete_product_dependency_admission'])
        self.assertEqual([call.args[0] for call in self.resolve.call_args_list],
                         ['kernel32.dll', 'kernelbase.dll'])

    def test_eager_target_is_not_misreported_as_optional(self):
        self.rows['kernel32.dll']['imports'] = [probe.TARGET]
        value = self.graph()
        self.assertEqual(value['matches'][0]['kind'], 'eager')
        self.assertEqual(len(self.resolve.call_args_list), 1)
        self.assertFalse(value['explicit_target_load_attempted'])

    def test_other_unavailable_resolution_remains_explicit_and_not_admission(self):
        self.rows['kernel32.dll']['imports'] = ['missing.dll', 'kernelbase.dll']
        self.rows['kernelbase.dll']['delayed_imports'] = [probe.TARGET]
        def resolve(name):
            if name == 'missing.dll':
                raise FileNotFoundError(2, 'unavailable synthetic OS contract')
            return self.paths[name]
        self.resolve.side_effect = resolve
        value = self.graph()
        refused = [row for row in value['resolution_attempts']
                   if row['status'] == 'RESOLUTION_UNAVAILABLE']
        self.assertEqual(len(refused), 1)
        self.assertEqual(refused[0]['name'], 'missing.dll')
        self.assertEqual(refused[0]['kind'], 'eager')
        self.assertEqual(refused[0]['error']['type'], 'FileNotFoundError')
        self.assertFalse(value['complete_product_dependency_admission'])

    def test_missing_target_is_observed_without_invented_relationship(self):
        value = self.graph()
        self.assertEqual(value['matches'], [])
        self.assertFalse(value['traversal_stopped_at_first_matching_parent'])
        self.assertFalse(value['complete_product_dependency_admission'])

    def test_graph_bounds_and_cancellation_are_strict(self):
        self.rows['kernel32.dll']['imports'] = ['kernelbase.dll']
        with patch.object(probe, 'MAX_FILES', 1):
            with self.assertRaisesRegex(ValueError, 'file inventory'):
                self.graph()
        with patch.object(probe, 'MAX_EDGES', 0):
            with self.assertRaisesRegex(ValueError, 'edge inventory'):
                self.graph()
        for field in ('imports', 'delayed_imports'):
            self.rows['kernel32.dll']['imports'] = []
            self.rows['kernel32.dll']['delayed_imports'] = []
            self.rows['kernel32.dll'][field] = [probe.TARGET]
            with self.subTest(target_table=field), patch.object(probe, 'MAX_EDGES', 0):
                with self.assertRaisesRegex(ValueError, 'edge inventory'):
                    self.graph()
        first = KeyboardInterrupt('stop original observation')
        with self.assertRaises(KeyboardInterrupt) as raised:
            probe.observe_graph(['kernel32.dll'], resolve_system=self.resolve,
                inspector=self.inspect, check=Mock(side_effect=first))
        self.assertIs(raised.exception, first)

    def test_candidate_and_non_basename_are_never_resolved(self):
        for name in ('libomnivoice.dll', '../kernel32.dll', r'C:\Windows\System32\kernel32.dll'):
            self.resolve.reset_mock()
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.graph((name,))
            self.resolve.assert_not_called()

    def test_parent_change_after_observation_refuses_and_original_seed_is_exact(self):
        self.rows['kernel32.dll']['delayed_imports'] = [probe.TARGET]
        count = 0
        def inspect(path):
            nonlocal count
            count += 1
            value = deepcopy(self.rows[Path(path).name])
            if count > 1:
                value['sha256'] = '0' * 64
            return value
        self.inspect.side_effect = inspect
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.graph()
        raw = probe.ORIGINAL.read_bytes()
        self.assertEqual(probe.admit_seed(raw)['name'], 'libomnivoice.dll')
        with self.assertRaises(ValueError):
            probe.admit_seed(raw + b'\n')


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(GraphTests)
    if suite.countTestCases() != 7:
        raise SystemExit('Expected all seven complete inert contracts.')
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.testsRun == 7 and result.wasSuccessful()
                     and not result.skipped and not result.expectedFailures
                     and not result.unexpectedSuccesses else 1)
