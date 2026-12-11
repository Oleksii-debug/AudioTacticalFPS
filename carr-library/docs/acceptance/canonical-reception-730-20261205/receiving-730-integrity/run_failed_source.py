"""Retake only the six complete modules skipped before pinned NumPy was available."""
import json
from pathlib import Path
import run_exact
record = json.loads((Path(__file__).parent / "numpy-dependency-repair.json").read_text())
run_exact.SUITES = record["retake_scope"]
assert len(run_exact.SUITES) == len(set(run_exact.SUITES)) == 6
raise SystemExit(run_exact.main())
