"""Execute the exact frozen receiving plan through the unchanged strict driver."""
import json
from pathlib import Path
import run_exact
plan = json.loads((Path(__file__).parent / "qualification-plan.json").read_text())
assert plan["source_commit"] == "730934e44f4761453443677a36336aaf78c03c84"
run_exact.SUITES = plan["complete_modules"]
assert len(run_exact.SUITES) == len(set(run_exact.SUITES)) == 65
raise SystemExit(run_exact.main())
