"""Read the committed finite Windows selections; never launch tests or import the app."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
PLAN = Path(__file__).with_name("final_core_windows_selectors.json")
PLAN_BYTES = 30621
PLAN_SHA256 = "c1706dbc5f797ac6a5dfb76fe252ab41db32bae04b2e7f5b001367921eb39d0b"
COUNTS = {"source": 105, "installed": 81, "installed_media": 19}
SELECTOR = re.compile(r"(tests/[a-z0-9_/]+|scripts/qualification/res07/[a-z0-9_]+)\.py(?:::test_[A-Za-z_][A-Za-z0-9_]*)?")
ROW = re.compile(r"^(PASS|FAIL): (.+): junit_passed=([0-9]+), failed=([0-9]+), skipped=([0-9]+), pytest_exit=(-?[0-9]+), elapsed_seconds=[0-9]+\.[0-9]{2}$")
LOG_LIMIT = 64 * 1024 * 1024


def read_plan():
    with PLAN.open("rb") as stream:
        raw = stream.read(PLAN_BYTES + 1)
    if len(raw) != PLAN_BYTES or hashlib.sha256(raw).hexdigest() != PLAN_SHA256:
        raise ValueError("The exact committed selector bytes are required.")
    plan = json.loads(raw)
    if plan.get("schema") != "resonance.final-core-windows-selectors/1" or plan.get("platform") != "win32":
        raise ValueError("Invalid finite Windows selector schema.")
    required = set()
    for population, count in COUNTS.items():
        values = plan.get(population)
        if (not isinstance(values, list) or len(values) != count
                or any(not isinstance(value, str) or SELECTOR.fullmatch(value) is None for value in values)
                or len(set(values)) != count):
            raise ValueError("Invalid, duplicate or incomplete selector population: " + population)
        required.update(value.partition("::")[0] for value in values)
    if set(plan["source_only"]) & set(plan["installed"] + plan["installed_media"]):
        raise ValueError("Source-only diagnostics entered an installed population.")
    for values in plan["retained_elsewhere"].values():
        required.update(values)
    if set(plan["module_blobs"]) != required:
        raise ValueError("The exact selected and retained module inventory is required.")
    for relative, expected in plan["module_blobs"].items():
        path = (ROOT / relative).resolve(strict=True)
        if SELECTOR.fullmatch(relative) is None or "::" in relative or not path.is_relative_to(ROOT) or not path.is_file():
            raise ValueError("An ordinary in-tree Python module is required.")
        payload = path.read_bytes()
        actual = hashlib.sha1(b"blob " + str(len(payload)).encode("ascii") + b"\0" + payload).hexdigest()
        if actual != expected:
            raise ValueError("A selected or retained module differs from the committed plan: " + relative)
    nodes = plan["windows_counterparts"]
    if ([node["expected_cases"] for node in nodes] != [1, 7, 1, 6, 3, 1, 1, 1, 1, 1, 1, 1]
            or len({node["selector"] for node in nodes}) != 12
            or any(node["selector"] not in plan["source"] or node["selector"] not in plan["installed"] for node in nodes)):
        raise ValueError("The exact Windows counterpart selections are required.")
    return plan


def verify_log(plan, population, path):
    with Path(path).open("rb") as stream:
        raw = stream.read(LOG_LIMIT + 1)
    if len(raw) > LOG_LIMIT:
        raise ValueError("The required-suite log exceeds the bounded read limit.")
    lines = raw.decode("utf-8-sig").splitlines()
    rows = [match.groups() for line in lines if (match := ROW.fullmatch(line))]
    selected = plan[population]
    if len(rows) != len(selected) or len({row[1] for row in rows}) != len(selected) or {row[1] for row in rows} != set(selected):
        raise ValueError("Every selected suite must report exactly one final result.")
    expected = {node["selector"]: node["expected_cases"] for node in plan["windows_counterparts"]}
    for status, selector, passed, failed, skipped, code in rows:
        if status != "PASS" or int(passed) < 1 or (int(failed), int(skipped), int(code)) != (0, 0, 0):
            raise ValueError("A required suite has an adverse outcome.")
        if selector in expected and int(passed) != expected[selector]:
            raise ValueError("The exact Windows counterpart case count is required.")
    summary = f"Required suites complete: {len(selected)}; passed={len(selected)}; failed=0"
    summaries = [line for line in lines if line.startswith("Required suites complete:")]
    if summaries != [summary]:
        raise ValueError("The exact complete-suite summary is required.")
    return {"status": "PASS", "population": population, "required_suites": len(selected),
            "passed_cases": sum(int(row[2]) for row in rows), "selector_sha256": PLAN_SHA256}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("population", choices=tuple(COUNTS))
    parser.add_argument("--verify-log", type=Path)
    args = parser.parse_args()
    plan = read_plan()
    if args.verify_log is None:
        print("\n".join(plan[args.population]))
    else:
        print(json.dumps(verify_log(plan, args.population, args.verify_log), sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, TypeError) as error:
        print("FAIL: final selector admission: " + type(error).__name__ + ": " + str(error), file=sys.stderr)
        raise SystemExit(1)
