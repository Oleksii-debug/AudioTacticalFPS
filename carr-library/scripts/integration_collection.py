"""Collect exact merged-source pytest populations without executing test bodies.

This is inventory evidence only. Required runtime gates remain separate.
Use only on the reviewed synthetic repository checkout.
"""
from __future__ import annotations
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
MAX_PLAN_BYTES = 2 * 1024 * 1024
MAX_REPORT_BYTES = 8 * 1024 * 1024
MAX_TOTAL_BYTES = 32 * 1024 * 1024
SCHEMA = "carr.integration-collection/1"

def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate inventory field: " + key)
        result[key] = value
    return result

def read_json(path, limit):
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Inventory file exceeds its explicit byte allowance.")
    return json.loads(raw, object_pairs_hook=unique_object,
                      parse_constant=lambda value: (_ for _ in ()).throw(
                          ValueError("Nonfinite inventory value: " + value)))

def checked_test_inventory(expected):
    if type(expected) is not dict or not expected or len(expected) > 3000:
        raise ValueError("The plan requires a finite exact test-file inventory.")
    actual = {}
    candidates = [*(ROOT / "tests").rglob("*.py"),
                  ROOT / "bootstrap/semantic_compat/test_probe.py"]
    for path in sorted(candidates):
        if not (path.name.startswith("test_") or path.name.endswith("_test.py")):
            continue
        name = path.relative_to(ROOT).as_posix()
        if path.is_symlink() or not path.resolve(strict=True).is_relative_to(ROOT):
            raise ValueError("Test inventory contains an aliased path.")
        raw = path.read_bytes()
        if len(raw) > MAX_REPORT_BYTES:
            raise ValueError("A test file exceeds the source allowance.")
        actual[name] = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
    if actual != expected:
        raise ValueError("The collected test files differ from the reviewed source plan.")
    return actual

CHILD = r'''
import json
import re
from collections import Counter
from pathlib import Path
import sys
import pytest

report_path = Path(sys.argv.pop(1))
root = Path(sys.argv.pop(1)).resolve(strict=True)
selector = sys.argv.pop(1)
failures = []
class CollectionOnly:
    def __init__(self):
        self.counter = {}
        self.qualified = {}
        self.items = 0
    def pytest_collectreport(self, report):
        if report.failed or report.skipped:
            failures.append({"node": str(report.nodeid)[:1000],
                             "outcome": report.outcome,
                             "detail": str(report.longrepr)[:2000]})
            if len(failures) > 1000:
                raise RuntimeError("Collection failures exceeded the explicit report bound.")
    def pytest_collection_finish(self, session):
        if len(session.items) > 100000:
            raise RuntimeError("Collected population exceeds the explicit item bound.")
        counts = {}
        qualified = {}
        for item in session.items:
            path = Path(str(item.path)).resolve(strict=True)
            relative = path.relative_to(root).as_posix()
            if not (relative == selector or relative.startswith(selector.rstrip("/") + "/")):
                raise RuntimeError("Pytest collected outside the explicit selector.")
            function = getattr(item, "originalname", None)
            if function is None:
                function = str(item.nodeid).partition("[")[0].split("::")[-1]
            if (type(function) is not str
                    or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,999}", function)):
                raise RuntimeError("Invalid collected function identity.")
            module = relative[:-3].replace("/", ".")
            counts.setdefault(module, Counter())[function] += 1
            classes = [node.name for node in item.listchain() if isinstance(node, pytest.Class)]
            classname = '.'.join([module, *classes])
            qualified.setdefault(classname, Counter())[function] += 1
        self.counter = {module: dict(sorted(functions.items()))
                        for module, functions in sorted(counts.items())}
        self.qualified = {module: dict(sorted(functions.items()))
                          for module, functions in sorted(qualified.items())}
        self.items = len(session.items)
    def pytest_runtest_protocol(self, item, nextitem):
        raise RuntimeError("Inventory collection must never execute a test body.")

plugin = CollectionOnly()
status = int(pytest.main(["--collect-only", "-qq", "-o", "addopts=",
                          "-o", "xfail_strict=true", "--", str(root / selector)],
                         plugins=[plugin]))
report = {"schema": "carr.integration-collection-child/1", "selector": selector,
          "collection_exit": status, "case_count": plugin.items,
          "functions": plugin.counter, "qualified_functions": plugin.qualified,
          "collection_failures": failures,
          "test_bodies_executed": False}
raw = (json.dumps(report, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
if len(raw) > 8 * 1024 * 1024:
    raise RuntimeError("Collection receipt exceeds its explicit byte bound.")
with report_path.open("xb") as stream:
    stream.write(raw)
raise SystemExit(0 if status == 0 and plugin.items > 0 and not failures else 1)
'''

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--jobs", type=int, choices=range(1, 5), default=3)
    args = parser.parse_args()
    plan_path = args.plan.resolve(strict=True)
    if not plan_path.is_relative_to(ROOT):
        parser.error("The inventory plan must be in the reviewed project.")
    plan = read_json(plan_path, MAX_PLAN_BYTES)
    if plan.get("schema") != "carr.integration-collection-plan/1":
        parser.error("Unrecognized inventory plan schema.")
    entries = plan.get("selectors")
    if type(entries) is not list or not entries or len(entries) > 3000:
        parser.error("The inventory plan requires explicit finite selectors.")
    selectors = []
    for entry in entries:
        if type(entry) is not dict or set(entry) != {"selector", "required"}:
            parser.error("Each selector requires an exact collection policy.")
        value = entry["selector"]
        if (type(value) is not str or type(entry["required"]) is not bool
                or not re.fullmatch(r"(?:tests/[A-Za-z0-9_./-]+|bootstrap/semantic_compat/test_probe\.py)", value)
                or any(part in (".", "..", "") for part in value.split("/"))
                or not (ROOT / value).resolve(strict=True).is_relative_to(ROOT)):
            parser.error("Invalid explicit inventory selector.")
        if any(value == old or value.startswith(old + "/") or old.startswith(value + "/")
               for old in selectors):
            parser.error("Inventory selectors must not overlap.")
        selectors.append(value)
    before = checked_test_inventory(plan["test_blobs"])
    spec = importlib.util.spec_from_file_location("_carr_collection_runner", ROOT / "scripts" / "ci_check.py")
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    env = dict(os.environ)
    for key in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH", "CARR_CI_ALLOW_LOOPBACK"):
        env.pop(key, None)
    env.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONPATH=str(ROOT / "src"),
               ORT_DISABLE_TELEMETRY="1", HF_HUB_DISABLE_TELEMETRY="1",
               HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", DO_NOT_TRACK="1")
    def collect(entry):
        selector = entry["selector"]
        try:
            with runner._report_directory(selector) as temporary:
                receipt_path = Path(temporary) / "collection.json"
                code = runner._run_test_process(
                    [sys.executable, "-B", "-c", runner.NETWORK_POLICY + CHILD,
                     "offline", str(receipt_path), str(ROOT), selector],
                    env=env, timeout=180)
                receipt = read_json(receipt_path, MAX_REPORT_BYTES)
                if (receipt.get("schema") != "carr.integration-collection-child/1"
                        or receipt.get("selector") != selector
                        or receipt.get("test_bodies_executed") is not False
                        or type(receipt.get("functions")) is not dict
                        or type(receipt.get("case_count")) is not int
                        or type(receipt.get("qualified_functions")) is not dict):
                    raise ValueError("Invalid collection receipt identity.")
                total = 0
                for module, functions in receipt["functions"].items():
                    if (type(module) is not str
                            or not (module.startswith("tests.") or module == "bootstrap.semantic_compat.test_probe")
                            or type(functions) is not dict or not functions):
                        raise ValueError("Invalid collected module identity.")
                    for function, count in functions.items():
                        if (type(function) is not str or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,999}", function)
                                or type(count) is not int or count <= 0):
                            raise ValueError("Invalid collected function counter.")
                        total += count
                qualified_aggregate = {}
                for classname, functions in receipt["qualified_functions"].items():
                    owners = [module for module in receipt["functions"]
                              if classname == module or classname.startswith(module + ".")]
                    if len(owners) != 1 or type(functions) is not dict or not functions:
                        raise ValueError("Invalid class-qualified inventory identity.")
                    owner = owners[0]
                    for function, count in functions.items():
                        if (type(function) is not str or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,999}", function)
                                or type(count) is not int or count <= 0):
                            raise ValueError("Invalid class-qualified function counter.")
                        target = qualified_aggregate.setdefault(owner, Counter())
                        target[function] += count
                if qualified_aggregate != receipt["functions"]:
                    raise ValueError("Class-qualified inventory differs from module totals.")
                if total != receipt["case_count"]:
                    raise ValueError("Collection counter differs from the actual item population.")
                ok = (code == 0 and receipt["collection_exit"] == 0
                      and total > 0 and not receipt["collection_failures"])
            # The process family and private report are settled before this record.
            return dict(receipt, schema=SCHEMA, required=entry["required"],
                        status="COLLECTED_NOT_EXECUTED" if ok else "COLLECTION_FAILED",
                        process_exit=code)
        except Exception as error:
            return {"schema": SCHEMA, "selector": selector, "required": entry["required"],
                    "status": "COLLECTION_FAILED", "test_bodies_executed": False,
                    "error": type(error).__name__ + ": " + str(error)[:2000]}
    with ThreadPoolExecutor(max_workers=args.jobs, thread_name_prefix="carr-collect") as pool:
        reports = list(pool.map(collect, entries))
    if checked_test_inventory(plan["test_blobs"]) != before:
        raise RuntimeError("Collection changed its source test inventory.")
    required = [item for item in reports if item["required"]]
    failed = [item["selector"] for item in required if item["status"] != "COLLECTED_NOT_EXECUTED"]
    summary = {"schema": "carr.integration-collection-summary/1",
               "status": "COLLECTED_NOT_EXECUTED" if not failed else "COLLECTION_FAILED",
               "source_commit": os.environ["CARR_EXPECTED_SOURCE_COMMIT"],
               "run_id": int(os.environ["GITHUB_RUN_ID"]),
               "run_attempt": int(os.environ["GITHUB_RUN_ATTEMPT"]),
               "plan_sha256": hashlib.sha256(plan_path.read_bytes()).hexdigest(),
               "required_selectors": len(required), "all_selectors": len(reports),
               "test_files": len(before), "required_failed": failed,
               "required_collected_cases": sum(item.get("case_count", 0) for item in required),
               "test_bodies_executed": False, "runtime_acceptance": "NOT_RUN"}
    payload = "".join(json.dumps(item, sort_keys=True, separators=(",", ":")) + "\n"
                      for item in [*reports, summary]).encode("utf-8")
    if len(payload) > MAX_TOTAL_BYTES:
        raise RuntimeError("Complete inventory exceeds its explicit output allowance.")
    output = args.output.absolute()
    if output.parent.resolve(strict=True) != (ROOT / "ci-results").resolve(strict=True):
        parser.error("Collection evidence must use the existing result directory.")
    with output.open("xb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    # Child output is already settled; these complete JSON records cannot interleave with it.
    for line in payload.decode("utf-8").splitlines():
        print(line, flush=True)
    print(json.dumps({"schema": "carr.integration-collection-payload/1",
                      "bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest(),
                      "runtime_acceptance": "NOT_RUN"}, sort_keys=True), flush=True)
    return 1 if failed else 0

if __name__ == "__main__":
    raise SystemExit(main())
