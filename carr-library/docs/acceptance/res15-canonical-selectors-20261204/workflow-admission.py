"""Read-only, bounded workflow selector receipt; this is not a shell interpreter."""
from __future__ import annotations

import collections
import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import re
import subprocess
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[4]
BASE = "87c8fe83350176873314cf56e4623154aa9ae60d"
WORKFLOW = ".github/workflows/carr-windows.yml"
OUT = Path(__file__).with_suffix(".json")
SELECTOR = re.compile(r"(?<![A-Za-z0-9_])((?:tests|scripts/qualification)/[A-Za-z0-9_./-]+(?:\.py)?(?:::[A-Za-z_][A-Za-z0-9_]*)?)")


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True)


def commands(path: str, text: str) -> list[dict]:
    lines = text.splitlines()
    records = []
    for index, line in enumerate(lines):
        # Only literal Python/PowerShell invocations. Embedded Python, pin maps,
        # trigger globs and arbitrary dynamic commands are outside this scan.
        if "scripts/ci_check.py" not in line or not re.match(r"(?:python[0-9.]*\b|&\s+\$)", line.lstrip()):
            continue
        command = line
        end = index
        while lines[end].rstrip().endswith(("\\", "`")):
            end += 1
            command += " " + lines[end]
        if "@suites" in command:
            starts = [i for i in range(index) if "$suites = @(" in lines[i]]
            assert starts, (path, index + 1, "unresolved @suites")
            body = starts[-1]
            while body < index:
                command += " " + lines[body]
                if lines[body].strip() == ")" or (body == starts[-1] and lines[body].rstrip().endswith(")")):
                    break
                body += 1
        selected = SELECTOR.findall(command)
        assert selected, (path, index + 1, "no literal selectors")
        records.append({"path": path, "line": index + 1, "selectors": selected})
    return records


def overlaps(selectors: list[str]) -> list[list[str]]:
    selected = []
    found = []
    for value in selectors:
        relative, separator, function = value.partition("::")
        current = (ROOT / "carr-library" / relative).resolve()
        function = function if separator else None
        for previous, previous_function, label in selected:
            if (current in previous.parents or previous in current.parents
                    or (current == previous and (function is None or previous_function is None
                                                 or function == previous_function))):
                found.append([label, value])
        selected.append((current, function, value))
    return found


before = git("show", f"{BASE}:{WORKFLOW}")
after = (ROOT / WORKFLOW).read_text()
old_records = commands(WORKFLOW, before)
new_records = commands(WORKFLOW, after)
old = next(record for record in old_records if record["line"] == 1497)
new = next(record for record in new_records if record["line"] == 1497)
removed = ["tests/audio/test_res12_chunk_rollback_owner.py",
           "tests/audio/test_res12_chunk_rollback_primary.py"]
assert len(old["selectors"]) == 229
assert len(set(old["selectors"])) == 227
assert len(new["selectors"]) == len(set(new["selectors"])) == 227
assert new["selectors"] == list(dict.fromkeys(old["selectors"]))
assert collections.Counter(old["selectors"]) - collections.Counter(new["selectors"]) == collections.Counter(removed)
expected_lines = before.splitlines(keepends=True)
assert after == "".join(expected_lines[:1704] + expected_lines[1706:])
assert [record["selectors"] for record in old_records if record is not old] == [
    record["selectors"] for record in new_records if record is not new]

spec = importlib.util.spec_from_file_location("workflow_admission_ci", ROOT / "carr-library/scripts/ci_check.py")
controller = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(controller)


def preflight(selectors: list[str]) -> dict:
    admitted = []
    output = io.StringIO()
    with patch.object(sys, "argv", ["ci_check.py", "--jobs", "3", *selectors]), \
            patch.object(controller, "run_suite", side_effect=lambda suite, **kwargs: admitted.append(suite) or True), \
            contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
        try:
            exit_code = controller.main()
        except SystemExit as exc:
            exit_code = exc.code
    return {"exit": exit_code, "admitted_count": len(admitted),
            "admitted_unique_count": len(set(admitted)), "output": output.getvalue()}


old_preflight = preflight(old["selectors"])
new_preflight = preflight(new["selectors"])
assert old_preflight["exit"] == 2 and old_preflight["admitted_count"] == 0
assert new_preflight["exit"] == 0 and new_preflight["admitted_count"] == 227
assert new_preflight["admitted_unique_count"] == 227

inventory = []
for path in git("ls-tree", "-r", "--name-only", BASE, ".github/workflows").splitlines():
    text = after if path == WORKFLOW else git("show", f"{BASE}:{path}")
    for record in commands(path, text):
        conflicts = overlaps(record["selectors"])
        assert not conflicts, (record["path"], record["line"], conflicts)
        inventory.append({"path": record["path"], "line": record["line"],
                          "selector_count": len(record["selectors"]),
                          "selector_sha256": hashlib.sha256("\n".join(record["selectors"]).encode()).hexdigest()})

bulk_path = "carr-library/scripts/installed_bulk_qualification.py"
bulk_sha = git("rev-parse", f"{BASE}:{bulk_path}").strip()
assert git("hash-object", bulk_path).strip() == bulk_sha
receipt = {
    "status": "DONE_WORKFLOW_PREFLIGHT_ACCEPTANCE",
    "base": BASE,
    "scope": "Only original physical lines1705 and1706 removed; all other workflow bytes unchanged",
    "workflow": WORKFLOW,
    "before_sha256": hashlib.sha256(before.encode()).hexdigest(),
    "after_sha256": hashlib.sha256(after.encode()).hexdigest(),
    "portable": {"original_occurrences": 229, "original_unique": 227,
                 "fixed_occurrences": 227, "fixed_unique": 227,
                 "original_unique_order_preserved": True,
                 "removed_second_occurrences": removed,
                 "actual_controller_original_preflight": old_preflight,
                 "actual_controller_fixed_preflight": new_preflight,
                 "selectors": new["selectors"]},
    "literal_workflow_scan": {"commands": len(inventory), "overlaps": 0,
                              "method": "Literal Python/PowerShell command, continuation and nearest @suites array scan",
                              "limits": "Not a shell interpreter; no execution or runtime variable expansion is claimed",
                              "inventory": inventory},
    "installed_bulk": {"path": bulk_path, "unchanged_blob": bulk_sha,
                       "intentional_separate_selection_inventory_preserved": True},
    "runtime_tests": "NOT_RUN by this admission proof; run_suite replaced with recording stub; existing64 full controller tests unchanged",
}
OUT.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
print(json.dumps({"status": receipt["status"], "portable": "229 occurrences /227 unique ->227 /227",
                  "original_preflight_exit": old_preflight["exit"], "fixed_preflight_exit": new_preflight["exit"],
                  "scanned_literal_commands": len(inventory), "overlaps": 0,
                  "installed_bulk_unchanged_blob": bulk_sha}, indent=2))
