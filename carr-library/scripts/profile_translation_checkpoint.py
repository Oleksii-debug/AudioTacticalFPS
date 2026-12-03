"""Bounded diagnostic for the existing synthetic Qwen checkpoint fixture.

The selected product remains byte-identical. This collects a profile, not a
whole-module, installed-product, model-quality, or final-product qualification.
"""
from __future__ import annotations
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import xml.etree.ElementTree as ET

PRODUCT = "8d4c3306f4c7ad88ae25a8a1287d65b260753cf5"
SUITE = "tests/loopback/test_translation_qwen_adapter.py"
FUNCTION = "test_real_gateway_checkpoint_reopen_and_structured_export_keep_all_source"

def main():
    project = Path(os.environ["COMPOSED_PROJECT"]).resolve(strict=True)
    evidence = Path(os.environ["COMPOSED_EVIDENCE"]).resolve(strict=True)
    if os.name != "nt" or platform.python_version() != "3.11.18" or sys.maxsize <= 2**32:
        raise RuntimeError("The original physical Windows CPython 3.11.18 is required.")
    observed = subprocess.check_output(["git", "--no-replace-objects", "rev-parse", "HEAD"],
        cwd=project, timeout=30, text=True).strip()
    if observed != PRODUCT or os.environ["PRODUCT_SHA"] != PRODUCT:
        raise RuntimeError("The exact failed source is required.")
    if subprocess.check_output(["git", "--no-replace-objects", "status", "--porcelain=v1",
            "--untracked-files=all", "--ignored=matching", "--", "src", "scripts", "tests",
            "bootstrap", "packaging", "pyproject.toml"], cwd=project, timeout=30, text=True).strip():
        raise RuntimeError("Diagnostic source must remain pristine.")
    script = project / "scripts/ci_check.py"
    raw = script.read_bytes()
    if hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest() != "889d7f304b532f5a2d97a91b92f55e72a642527a":
        raise RuntimeError("The existing process, network and pytest controller changed.")
    spec = importlib.util.spec_from_file_location("source_profile_ci", script)
    controller = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(controller)
    if SUITE not in controller.LOOPBACK_SUITES:
        raise RuntimeError("The fixture is not admitted for numeric loopback.")
    original = "status = pytest.main(sys.argv[1:], plugins=[policy])"
    instrumentation = """import cProfile, json
_profiler = cProfile.Profile(builtins=False)
try:
    status = _profiler.runcall(pytest.main, sys.argv[1:], plugins=[policy])
finally:
    _profiler.create_stats()
    _rows = []
    for _key, _value in sorted(_profiler.stats.items(), key=lambda row: row[1][3], reverse=True)[:120]:
        _rows.append(dict(file=_key[0], line=_key[1], function=_key[2],
            primitive_calls=_value[0], total_calls=_value[1], seconds=_value[2],
            cumulative_seconds=_value[3]))
    print('TRANSLATION_PROFILE_JSON=' + json.dumps(dict(schema='resonance.translation-checkpoint-profile/1',
        scope='ONE_EXISTING_SYNTHETIC_FIXTURE_INSTRUMENTED', rows=_rows), allow_nan=False), flush=True)
"""
    if controller.PYTEST_CHILD.count(original) != 1:
        raise RuntimeError("The exact pytest call site changed.")
    child = "REQUIRE_ALL_COLLECTED = True\n" + controller.PYTEST_CHILD.replace(original, instrumentation)
    report = evidence / "translation-profile-junit.xml"
    if report.exists():
        raise FileExistsError(report)
    env = dict(os.environ)
    for key in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH", "CARR_CI_ALLOW_LOOPBACK"):
        env.pop(key, None)
    env["PYTHONPATH"] = os.pathsep.join((str(project / "src"), str(project)))
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    # Profiling overhead is bounded by the original owned process supervisor.
    # The 120-second diagnostic stack-dump path that previously faulted is not
    # invoked during profiling; this does not alter any product request limit.
    command = [sys.executable, "-B", "-X", "utf8", "-c", child,
        "numeric-loopback", "source", str(project), "-o", "addopts=",
        "-o", "xfail_strict=true", "-o", "faulthandler_timeout=0", "-vv",
        "--durations=5", "--junitxml", str(report),
        "--basetemp", str(evidence / "translation-profile-temporary"),
        "--", str(project / SUITE) + "::" + FUNCTION]
    exit_code = controller._run_test_process(command, env=env, cwd=project, timeout=480)
    cases = ET.parse(report).getroot().findall(".//testcase")
    if (exit_code != 0 or len(cases) != 1 or cases[0].get("name") != FUNCTION
            or any(cases[0].find(name) is not None for name in ("failure", "error", "skipped"))):
        raise RuntimeError("The single unchanged diagnostic fixture did not complete.")
    result = dict(schema="resonance.translation-checkpoint-profile-result/1",
        status="DIAGNOSTIC_COMPLETED", product_commit=PRODUCT, fixture=SUITE+"::"+FUNCTION,
        python=sys.version, process_timeout_seconds=480, stack_dump_during_profile=False,
        actual_selected_cases=1, model_inference="NOT_RUN", application_install="NOT_RUN",
        full_module="NOT_RUN", product_qualification="NOT_CLAIMED",
        original_controller_blob="889d7f304b532f5a2d97a91b92f55e72a642527a")
    (evidence / "translation-profile-result.json").write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(result), flush=True)

if __name__ == "__main__":
    main()
