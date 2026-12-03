import json,unittest
suite=unittest.TestSuite();loader=unittest.TestLoader()
modules=('test_nvda_acceptance_evidence.py','test_nvda_source_origin.py','test_nvda_owned_research.py')
for pattern in modules:suite.addTests(loader.discover('tests/ui',pattern=pattern))
result=unittest.TextTestRunner(verbosity=2).run(suite)
verdict=dict(modules=list(modules),tests=result.testsRun,failures=len(result.failures),errors=len(result.errors),skipped=len(result.skipped),expected_failures=len(result.expectedFailures),unexpected_successes=len(result.unexpectedSuccesses),native_nvda='NOT_RUN')
print(json.dumps(verdict),flush=True)
assert result.testsRun==48 and result.wasSuccessful()
assert not result.skipped and not result.expectedFailures and not result.unexpectedSuccesses
