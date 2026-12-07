"""Replay the retained controller's source and TCP tests on the new case plan."""
import importlib.util
from hashlib import sha256
from pathlib import Path
import os
import unittest
import paired_probe as plan

probe = plan.load_donor()
path = Path(os.environ['RES09_CONTEXT_PROBE']).with_name('test_context_loopback.py')
plan.require(plan.blob(path) == plan.LOOPBACK_BLOB, 'Loopback test identity changed.')
spec = importlib.util.spec_from_file_location('retained_loopback', path)
loopback = importlib.util.module_from_spec(spec)
spec.loader.exec_module(loopback)
ContextTests = probe.ContextTests
LoopbackTests = loopback.LoopbackTests


class PlanTests(unittest.TestCase):
    def test_inventory(self):
        plan.validate()
        self.assertEqual(len(plan.CASES), 8)
    def test_same_context_per_direction(self):
        self.assertEqual(len({c[3] for c in plan.CASES[:4]}), 1)
        self.assertEqual(len({c[3] for c in plan.CASES[4:]}), 1)
    def test_historical_source_hashes(self):
        expected = ('0a4e934ae8a9f37010b5cfe31577e59fa9fecaf936bf5945fa687bb43c68f43a',
                    '54b685223e84a16ab45ea23e19339e9952ee75173180f2d3d8f31e6ef233da80',
                    '9c355a382f0b093358e3402e8df9e6bbb1be4f2927ba13ef6e612b4e0f4418e2',
                    '3fc38f7d85235604d2f630aa05de4b58e114276fe73d9edbcb139200c954f34a',
                    '37d5f9e509c7860f546f44ca7a80d9aa18ab2c5393433b51a73fa535d95c88ef')
        self.assertEqual(tuple(sha256(plan.CASES[i][2].encode()).hexdigest() for i in (0,1,4,5,7)), expected)


if __name__ == '__main__':
    unittest.main()
