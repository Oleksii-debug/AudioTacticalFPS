"""Recheck only the two actually failed complete source suites after disk remediation."""
import run_exact

run_exact.SUITES = [
    'tests/reader/test_res02_capture_original.py',
    'tests/reader/test_reading_desk.py',
]

if __name__ == '__main__':
    raise SystemExit(run_exact.main())
