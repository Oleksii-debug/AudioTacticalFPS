import json
from pathlib import Path
import unittest
suite = unittest.TestSuite()
loader = unittest.TestLoader()
modules = ("test_nvda_acceptance_evidence.py", "test_nvda_source_origin.py",
           "test_nvda_owned_research.py", "test_nvda_wasapi_binding.py",
           "test_windows_wasapi_capture.py", "test_windows_render_endpoints.py")
for pattern in modules:
    suite.addTests(loader.discover("tests/ui", pattern=pattern))
result = unittest.TextTestRunner(verbosity=2).run(suite)
verdict = dict(modules=list(modules), tests=result.testsRun,
               failures=len(result.failures), errors=len(result.errors),
               skipped=len(result.skipped), expected_failures=len(result.expectedFailures),
               unexpected_successes=len(result.unexpectedSuccesses),
               native_nvda_acceptance="NOT_RUN")
Path("nvda-source-results/source-contracts.json").write_text(
    json.dumps(verdict, indent=2) + "\n", encoding="utf-8")
print(json.dumps(verdict), flush=True)
assert result.testsRun == 106 and result.wasSuccessful()
assert not result.skipped and not result.expectedFailures and not result.unexpectedSuccesses
