"""Verify exact original ZIPs and report their historical outcomes without relabeling."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import zipfile

ROOT = Path(__file__).resolve().parent
SOURCE = "300fcf8ff90d6ef0e843300762fb7354079d6996"
TREE = "c0132973c7fb9d89a654025bf8a21cf8f85e0830"
EXPECTED = {
    "ubuntu-core": (1126, 34, 145644899994, 15929112486),
    "ubuntu-extension": (828, 22, 145644899958, 15929365547),
    "windows-core": (1126, 34, 145644899997, 15929471198),
    "windows-extension": (816, 32, 145644899757, 15928972557),
}
FAILED_ID = "tests/security/test_controller.py::test_desktop_installs_help_hook"
CASE = re.compile(r"^(tests/.*) (PASSED|FAILED|SKIPPED|ERROR|XFAIL|XPASS)(?: |$)", re.M)
SUITE = re.compile(r"^(PASS|FAIL): (.+?): junit_passed=(\d+), failed=(\d+), skipped=(\d+), pytest_exit=(-?\d+), elapsed_seconds=([\d.]+)$", re.M)
api = json.loads((ROOT / "api-receipt.json").read_text(encoding="utf-8"))
assert api["run"]["head_sha"] == SOURCE
assert api["run"]["run_attempt"] == 1
assert api["run"]["status"] == "completed" and api["run"]["conclusion"] == "failure"
jobs = {j["id"]: j for j in api["jobs"]}
artifacts = {a["id"]: a for a in api["artifacts"]}
report = {"run_id": 47510652421, "run_attempt": 1, "historical_workflow_conclusion": "FAILURE", "source_commit": SOURCE, "source_tree": TREE, "scope": "Original bounded source and independently built installed-wheel regressions. Not final current-product, NVDA, model-quality or physical-device acceptance.", "artifacts": []}
all_cases = {}
for name, (case_count, selector_count, job_id, artifact_id) in EXPECTED.items():
    path = ROOT / (name + "-original.zip")
    archive = path.read_bytes()
    digest = hashlib.sha256(archive).hexdigest()
    meta = artifacts[artifact_id]
    assert len(archive) == meta["size_in_bytes"]
    assert "sha256:" + digest == meta["digest"]
    assert meta["workflow_run"]["head_sha"] == SOURCE
    expected_job = "failure" if name == "windows-core" else "success"
    assert jobs[job_id]["status"] == "completed" and jobs[job_id]["conclusion"] == expected_job
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None and len(z.namelist()) == len(set(z.namelist()))
        assert z.read("tested-commit.txt").decode().strip() == SOURCE
        assert z.read("tested-tree.txt").decode().strip() == TREE
        assert z.read("source-selection.json") == z.read("installed-selection.json")
        assert z.read("source-selectors.txt") == z.read("installed-selectors.txt")
        selection = json.loads(z.read("source-selection.json"))
        selectors = z.read("source-selectors.txt").decode().splitlines()
        assert len(selectors) == selector_count and len(set(selectors)) == selector_count
        row = {"name": name, "job_id": job_id, "job_conclusion": expected_job.upper(), "artifact_id": artifact_id, "archive_name": path.name, "archive_bytes": len(archive), "archive_sha256": digest, "source_installed_selection_equal": True, "runtime": json.loads(z.read("runtime.json")), "wheel": json.loads(z.read("installed-wheel.json")), "selection_receipt": selection, "selectors": selectors, "stages": {}}
        phases = {}
        for mode in ("source", "installed"):
            raw = z.read(mode + "-contracts.txt")
            text = raw.decode().replace("\r\n", "\n")
            cases = CASE.findall(text)
            assert len(cases) == case_count and len({node for node, _ in cases}) == case_count
            adverse = [(node, verdict) for node, verdict in cases if verdict != "PASSED"]
            expected_adverse = [(FAILED_ID, "FAILED")] if (name, mode) == ("windows-core", "installed") else []
            assert adverse == expected_adverse
            suites = SUITE.findall(text)
            assert len(suites) == selector_count and {r[1] for r in suites} == set(selectors)
            failures = [r for r in suites if r[0] != "PASS"]
            if expected_adverse:
                assert len(failures) == 1 and failures[0][1:6] == ("tests/security/test_controller.py", "9", "1", "0", "1")
                assert "encodings\\cp1252.py" in text and "UnicodeDecodeError" in text
                row["failure_diagnosis"] = {"test_id": FAILED_ID, "cause": "The UTF-8 desktop source fixture is read without an explicit encoding. The isolated Windows child uses the CP1252 decoder and fails before ast.parse or its assertions.", "production_decoder_failure_observed": False}
            else:
                assert not failures
            assert all(r[4] == "0" for r in suites)
            assert all(r[3:6] == ("0", "0", "0") for r in suites if r[0] == "PASS")
            assert sum(int(r[2]) + int(r[3]) for r in suites) == case_count
            failed = len(expected_adverse)
            assert f"Required suites complete: {selector_count}; passed={selector_count-failed}; failed={failed}" in text
            origins = text.count("PASS: isolated installed package bytes match this exact source checkout; 489 declared Python files")
            assert origins == (selector_count if mode == "installed" else 0)
            phases[mode] = sorted(cases)
            row["stages"][mode] = {"passed": case_count-failed, "failed": failed, "skipped": 0, "strict_selectors": selector_count, "installed_origin_checks": origins, "declared_python_files_per_origin_check": 489 if origins else None, "log_sha256": hashlib.sha256(raw).hexdigest(), "adverse_cases": adverse, "suites": [{"selector": r[1], "verdict": r[0], "passed": int(r[2]), "failed": int(r[3]), "skipped": int(r[4]), "pytest_exit": int(r[5]), "elapsed_seconds": float(r[6])} for r in suites]}
        assert [x[0] for x in phases["source"]] == [x[0] for x in phases["installed"]]
        row["exact_source_installed_node_parity"] = True
        row["exact_source_installed_outcome_parity"] = phases["source"] == phases["installed"]
        all_cases[name] = phases
        if name == "windows-core":
            origin = json.loads(z.read("native-publication-origin.json"))
            assert origin["source_commit"] == SOURCE and origin["status"] == "PASS_INSTALLED_ORIGIN"
            native_lines = z.read("native-audiobook-metadata.txt").decode().splitlines()
            native = json.loads(native_lines[-1])
            assert native["status"] == "PASS" and len(native["checks"]) == 11
            assert sum(line.startswith("PASS: ") for line in native_lines) == 11
            assert native["manual_nvda"] == native["full_file_picker_flow"] == native["third_party_reader_interoperability"] == "NOT_RUN"
            row["native_origin_receipt"] = origin
            row["actual_native_publication_receipt"] = native
        report["artifacts"].append(row)

for platform in ("ubuntu", "windows"):
    report[platform] = {}
    for mode in ("source", "installed"):
        cases = all_cases[platform + "-core"][mode] + all_cases[platform + "-extension"][mode]
        assert len(cases) == len({node for node, _ in cases})
        report[platform][mode] = {"distinct_case_ids": len(cases), "passed": sum(v == "PASSED" for _, v in cases), "failed": sum(v == "FAILED" for _, v in cases), "skipped": 0}
linux = {n for c in ("core", "extension") for n, _ in all_cases["ubuntu-"+c]["source"]}
windows = {n for c in ("core", "extension") for n, _ in all_cases["windows-"+c]["source"]}
assert windows <= linux and len(linux-windows) == 12
excluded = sorted(linux-windows)
assert sum("::test_substituted_special_file_cannot_block[" in n for n in excluded) == 6
assert sum("::test_library_read_rejects_replaced_admitted_input[" in n for n in excluded) == 6
report["windows_platform_excluded_ids"] = excluded
report["platform_exclusions_are_not_passes_or_runtime_skips"] = True
report["different_jobs_built_separate_original_wheels"] = True
(ROOT / "original-outcomes.json").write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
print(json.dumps({"historical_conclusion": report["historical_workflow_conclusion"], "ubuntu": report["ubuntu"], "windows": report["windows"], "native_publication_checks": 11, "declared_windows_platform_exclusions": len(excluded)}))
