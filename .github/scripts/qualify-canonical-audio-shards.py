"""Run a finite disjoint partition of the unchanged complete audio selection.

The original a593 driver executes its own pytest.main/CaseProgress entrypoint.
One standard pytest plugin records exact node IDs and partitions the current
complete collection. It never changes a test, marker, fixture or test result.
"""
from __future__ import annotations
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import stat
import subprocess
import sys
import types
import xml.etree.ElementTree as ET

PARTS = 8
DRIVER_BLOB = "a593876380427b181b3a7a23cb81afbbb9b817ec"
SELECTORS = (
    "tests/assistant", "tests/audio", "tests/reader/test_narration_text.py",
    "tests/ui/test_audio_studio.py", "tests/ui/test_audio_playback_controls.py",
    "tests/ui/test_api_connections.py", "tests/e2e/test_provider_gateway.py",
    "tests/e2e/test_provider_transport_boundaries.py", "tests/e2e/test_provider_transport_contract.py",
    "tests/e2e/test_provider_ledger_lifetime.py", "tests/e2e/test_audio_cli.py",
)
SCHEMA = "resonance.canonical-audio-partition/1"
PLUGIN = "_resonance_complete_audio_partition"
MAX_FILE = 64 * 1024**2
RECORD_NAMES = ("source-before.json", "source-after.json", "dependencies.json", "dependencies-after.json",
               "ffmpeg-pin.json", "ffmpeg-preparation.json", "ffmpeg-version.txt", "invocation.json",
               "node-authority.json", "selected-nodes.json", "phase-reports.jsonl", "session.json",
               "pytest-exit.json", "junit.xml", "pytest-stdout.txt", "installed-self-test.txt",
               "reporter-contracts.txt",
               "case-verdicts.json", "qualification.json",
               "complete-current-node-authority.json", "complete-case-verdicts.json")


def require(value, message):
    if not value:
        raise ValueError(message)

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def doc(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, indent=2, allow_nan=False) + "\n").encode()

def read(path, maximum=MAX_FILE):
    path = Path(path)
    before = path.lstat()
    stamp = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_nlink)
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and not getattr(before, "st_file_attributes", 0) & 0x400
            and 0 <= before.st_size <= maximum, "Expected a bounded ordinary file: " + str(path))
    for parent in path.parents:
        info = parent.lstat()
        require(stat.S_ISDIR(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
                "Expected ordinary observation parents.")
    with path.open("rb", buffering=0) as stream:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "File changed before observation.")
        raw = stream.read(maximum + 1)
        stream.seek(0)
        require(len(raw) == before.st_size and stream.read(maximum + 1) == raw
                and stamp(os.fstat(stream.fileno())) == stamp(before) == stamp(path.lstat()),
                "File changed during observation.")
    return raw

def write(path, value):
    raw = value if type(value) is bytes else doc(value)
    require(len(raw) <= MAX_FILE, "The bounded observation is too large.")
    with Path(path).open("xb", buffering=0) as stream:
        require(stream.write(raw) == len(raw), "Incomplete observation write.")
        stream.flush()
        os.fsync(stream.fileno())
    require(read(path) == raw, "Written observation changed.")
    return {"bytes": len(raw), "sha256": digest(raw)}

def decode(raw):
    def pairs(rows):
        result = {}
        for key, value in rows:
            require(key not in result, "Duplicate observation field.")
            result[key] = value
        return result
    return json.loads(raw, object_pairs_hook=pairs)

def load(path, maximum=MAX_FILE):
    return decode(read(path, maximum))

def git(root, *args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=root, timeout=30)

def tree(root):
    rows = {}
    for item in git(root, "ls-tree", "--full-tree", "-r", "-z", "HEAD").split(b"\0"):
        if item:
            header, name = item.split(b"\t", 1)
            mode, kind, oid = header.decode("ascii").split()
            name = name.decode("utf-8")
            require(mode == "100644" and kind == "blob" and name not in rows, "Invalid source tree.")
            rows[name] = oid
    return rows

def binding():
    return {"source_commit": os.environ["PRODUCT_SHA"], "source_tree": os.environ["PRODUCT_TREE"],
            "source_files": int(os.environ["PRODUCT_FILES"]), "workflow_commit": os.environ["GITHUB_SHA"],
            "run_id": os.environ["GITHUB_RUN_ID"], "run_attempt": os.environ["GITHUB_RUN_ATTEMPT"],
            "parts": PARTS, "selectors": list(SELECTORS), "driver_blob": DRIVER_BLOB}

def locations(label):
    require(label in ("collect", "union", *(f"part-{i}" for i in range(PARTS))), "Unknown fixed partition.")
    base = Path(os.environ["GITHUB_WORKSPACE"]).resolve(strict=True)
    product, control = base / "product", base / "control"
    output = base / "audio-shards" / label
    require(Path.cwd().resolve(strict=True) == product / "carr-library", "Use the fixed original product directory.")
    return base, product, control, output

def source_snapshot(label):
    base, product, control, _ = locations(label)
    expected = binding()
    require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 9),
            "Use the original Windows source-test interpreter.")
    for root, commit, tree_sha in ((product, expected["source_commit"], expected["source_tree"]),
                                   (control, expected["workflow_commit"], None)):
        require(git(root, "rev-parse", "HEAD").decode().strip() == commit, "A source checkout changed.")
        if tree_sha is not None:
            require(git(root, "rev-parse", "HEAD^{tree}").decode().strip() == tree_sha, "A product tree changed.")
        require(not git(root, "status", "--porcelain", "--untracked-files=no").strip(), "Tracked source changed.")
    original, tooling = tree(product), tree(control)
    require(len(original) == expected["source_files"], "The final complete source count differs.")
    additions = {".github/scripts/qualify-canonical-audio-shards.py",
                 ".github/scripts/test_canonical_audio_shards.py",
                 ".github/workflows/resonance-canonical-audio-shards.yml"}
    require(git(control, "rev-parse", "HEAD^").decode().strip() == expected["source_commit"]
            and set(tooling) == set(original) | additions
            and len(tooling) == len(original) + 3
            and all(tooling[p] == oid for p, oid in original.items()), "Tooling changed a product file.")
    chosen = {p: oid for p, oid in original.items()
              if p.startswith(("carr-library/src/carr_library/", "carr-library/bootstrap/",
                               "carr-library/tests/"))
              or p in {"carr-library/pyproject.toml", "carr-library/packaging/windows-cp311.lock",
                       "carr-library/packaging/prepare_ffmpeg_runtime.py", "carr-library/scripts/ci_check.py",
                       "carr-library/scripts/ci_audio_check.py", "carr-library/scripts/final_core_selectors.py",
                       "carr-library/scripts/final_core_windows_selectors.json"}}
    production = [p for p in chosen if p.startswith(("carr-library/src/carr_library/", "carr-library/bootstrap/"))]
    require(len(production) == 556 and sum(p.endswith(".py") for p in production) == 482,
            "The current production population changed.")
    require(original["carr-library/scripts/ci_audio_check.py"] == DRIVER_BLOB, "The original pytest driver changed.")
    observed, total = {}, 0
    for path, oid in sorted(chosen.items()):
        raw = read(product / path, 32 * 1024**2)
        total += len(raw)
        require(total <= 256 * 1024**2, "Source observations exceed their fixed allowance.")
        require(hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() == oid,
                "A selected source file changed: " + path)
        observed[path] = {"blob": oid, "bytes": len(raw), "sha256": digest(raw)}
    for path in sorted(additions):
        raw = read(control / path, 2 * 1024**2)
        require(hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() == tooling[path],
                "A diagnostic source changed.")
    return {**expected, "schema": SCHEMA, "files": observed, "bytes": total,
            "production_files": 556, "production_python_files": 482}

def prerequisites(output):
    dependencies = read(output / "dependencies.json", 512 * 1024)
    pin = load(output / "ffmpeg-pin.json", 65536)
    require(pin == {"url": "https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-full_build.zip",
                    "sha256": "f9a83be8f97b8989a223a15e4af234accd0842bacf7c126af5a3aae759785e48",
                    "size": 264268459}, "The original public audio prerequisite changed.")
    return {"dependencies_sha256": digest(dependencies), "ffmpeg_pin": pin}

def authority(path, expected_sha):
    raw = read(path, 32 * 1024**2)
    require(re.fullmatch("[0-9a-f]{64}", expected_sha or "") and digest(raw) == expected_sha,
            "The complete collection authority changed.")
    value = decode(raw)
    require(value["schema"] == SCHEMA and value["kind"] == "COMPLETE_CURRENT_COLLECTION"
            and all(value[k] == v for k, v in binding().items()), "Another collection/run cannot select this partition.")
    nodes = value["nodes"]
    require(type(nodes) is list and 25143 <= len(nodes) <= 100000
            and all(type(node) is str and node.startswith("tests/") for node in nodes)
            and len(nodes) == len(set(nodes)), "The complete current node population is invalid.")
    return value

class Partition:
    def __init__(self, mode, index, original, output, source):
        self.mode, self.index, self.original, self.output, self.source = mode, index, original, output, source
        self.writer = None
        self.nodes = None

    def pytest_collection_modifyitems(self, session, config, items):
        nodes = [item.nodeid for item in items]
        require(25143 <= len(nodes) <= 100000 and len(nodes) == len(set(nodes)),
                "The original full selection did not collect its complete unique population.")
        self.nodes = nodes
        if self.mode == "collect":
            write(self.output / "node-authority.json", {**binding(), "schema": SCHEMA,
                "kind": "COMPLETE_CURRENT_COLLECTION", "nodes": nodes, "count": len(nodes),
                "source_snapshot_sha256": digest(doc(self.source)),
                "prerequisites": prerequisites(self.output)})
        else:
            require(nodes == self.original["nodes"]
                    and self.original["source_snapshot_sha256"] == digest(doc(self.source))
                    and self.original["prerequisites"] == prerequisites(self.output),
                    "This partition's complete collection/source/dependencies differ from the admitted authority.")
            selected, deselected = [], []
            for ordinal, item in enumerate(items):
                (selected if ordinal % PARTS == self.index else deselected).append(item)
            require(selected, "An empty partition is not admitted.")
            write(self.output / "selected-nodes.json", {"index": self.index, "parts": PARTS,
                "nodes": [item.nodeid for item in selected], "complete_count": len(nodes),
                "selection": "Original ordered collection index modulo eight; no item mutation."})
            config.hook.pytest_deselected(items=deselected)
            items[:] = selected
            self.writer = (self.output / "phase-reports.jsonl").open("x", encoding="utf-8", newline="\n")

    def pytest_collection_finish(self, session):
        require(self.nodes is not None, "The complete collection hook did not run.")
        expected = self.nodes if self.mode == "collect" else self.nodes[self.index::PARTS]
        require([item.nodeid for item in session.items] == expected,
                "A later collection modifier changed the final admitted node selection.")

    def pytest_runtest_logreport(self, report):
        require(self.mode == "run" and self.writer is not None, "A collection-only job executed a test.")
        # Pytest 9.0.2 emits genuine SubtestReport instances before the parent
        # call report. Preserve them explicitly; never accept a duplicate parent.
        from _pytest.reports import TestReport
        from _pytest.subtests import SubtestReport
        from _pytest._io.saferepr import saferepr
        require(isinstance(report, TestReport), "Unknown original pytest report type.")
        subtest = isinstance(report, SubtestReport)
        require(not subtest or report.when == "call", "A subtest is not a test phase.")
        context = ({"message": saferepr(report.context.msg),
                    "parameters": saferepr(dict(report.context.kwargs))} if subtest else None)
        row = {"nodeid": report.nodeid, "when": report.when, "outcome": report.outcome,
               "wasxfail": getattr(report, "wasxfail", None), "duration": report.duration,
               "report_kind": "subtest" if subtest else "case", "subtest": context}
        if report.failed or report.skipped:
            value = str(report.longrepr)
            row["longrepr"] = value[:65536]
            row["longrepr_complete"] = len(value) <= 65536
        self.writer.write(json.dumps(row, sort_keys=True, ensure_ascii=True, allow_nan=False) + "\n")
        self.writer.flush()

    def pytest_sessionfinish(self, session, exitstatus):
        if self.writer is not None:
            self.writer.close()
        write(self.output / "session.json", {"pytest_exit": int(exitstatus),
            "collected": session.testscollected, "failed": session.testsfailed,
            "mode": self.mode, "index": self.index})

def pytest_run(args):
    _, product, _, output = locations(args.label)
    before = load(output / "source-before.json", 8 * 1024**2)
    require(source_snapshot(args.label) == before, "Source changed before complete collection.")
    expected = None if args.mode == "collect" else authority(args.authority, args.authority_sha256)
    index = None if args.mode == "collect" else int(args.label.removeprefix("part-"))
    require(args.label == "collect" if args.mode == "collect" else 0 <= index < PARTS,
            "The selected phase and partition disagree.")
    plugin = Partition(args.mode, index, expected, output, before)
    import pytest
    # Run the selection after the ordinary collection modifiers. No tests or
    # markers are edited, and the final selected population is checked again.
    pytest.hookimpl(trylast=True)(Partition.pytest_collection_modifyitems)
    module = types.ModuleType(PLUGIN)
    for name in ("pytest_collection_modifyitems", "pytest_collection_finish", "pytest_runtest_logreport", "pytest_sessionfinish"):
        setattr(module, name, getattr(plugin, name))
    # Standard explicit plugin loading lets the original a593 __main__ execute unchanged.
    require(PLUGIN not in sys.modules and not os.environ.get("PYTEST_PLUGINS")
            and not os.environ.get("PYTEST_ADDOPTS"), "An unreviewed external pytest plugin or option is present.")
    sys.modules[PLUGIN] = module
    driver = product / "carr-library/scripts/ci_audio_check.py"
    argv = ["-vv", "-rs", "--durations=20", "--tb=short", "-o", "faulthandler_timeout=90",
            "--junitxml=" + str(output / "junit.xml"), "-p", PLUGIN, *SELECTORS, "--import-mode=importlib"]
    if args.mode == "collect":
        argv.append("--collect-only")
    write(output / "invocation.json", {"driver_blob": DRIVER_BLOB, "arguments": argv,
        "mode": args.mode, "scope": "Original driver and original eleven selectors; explicit finite collection partition."})
    original_argv = sys.argv
    code, primary, cleanup_errors = 1, None, []
    try:
        sys.argv = [str(driver), *argv]
        runpy.run_path(str(driver), run_name="__main__")
        code = 0
    except SystemExit as error:
        require(isinstance(error.code, int) and not isinstance(error.code, bool),
                "The original driver returned a noninteger exit.")
        code = int(error.code)
    except BaseException as error:
        primary = error
    finally:
        sys.argv = original_argv
        sys.modules.pop(PLUGIN, None)
        try:
            if plugin.writer is not None and not plugin.writer.closed:
                plugin.writer.close()
        except BaseException as error:
            cleanup_errors.append({"boundary": "phase-writer-close", "type": type(error).__name__,
                                   "message": str(error)[:2048]})
            if primary is not None:
                primary.add_note("Phase report writer also failed: " + str(error)[:2048])
            elif code == 0:
                primary = error
        try:
            write(output / "pytest-exit.json", {"exit": code,
                "error": None if primary is None else type(primary).__name__ + ": " + str(primary),
                "cleanup_errors": cleanup_errors})
        except BaseException as error:
            if primary is not None:
                primary.add_note("Exit receipt also failed: " + str(error)[:2048])
            elif code == 0:
                primary = error
            else:
                try:
                    print("Original pytest exit " + str(code) + "; exit receipt also failed: "
                          + type(error).__name__ + ": " + str(error)[:2048], file=sys.stderr, flush=True)
                except BaseException:
                    pass  # The original nonzero pytest result remains authoritative.
    if primary is not None:
        raise primary
    return code

def outcomes(output, expected, raw=None):
    if raw is None:
        raw = read(output / "phase-reports.jsonl", 32 * 1024**2)
    grouped = {}
    for line in raw.splitlines():
        row = json.loads(line)
        require(row["when"] in ("setup", "call", "teardown")
                and row["outcome"] in ("passed", "failed", "skipped")
                and row["report_kind"] in ("case", "subtest"), "Unknown original pytest report.")
        if row["report_kind"] == "subtest":
            require(row["when"] == "call" and type(row["subtest"]) is dict
                    and set(row["subtest"]) == {"message", "parameters"}
                    and all(type(value) is str for value in row["subtest"].values()),
                    "A subtest report lost its original identity.")
        else:
            require(row["subtest"] is None, "A parent report carries a subtest identity.")
        grouped.setdefault(row["nodeid"], []).append(row)
    require(set(grouped) == set(expected) and len(grouped) == len(expected), "Missing or foreign executed test.")
    rows = []
    for node in expected:
        phases = grouped[node]
        main = [row for row in phases if row["report_kind"] == "case"]
        subtests = [row for row in phases if row["report_kind"] == "subtest"]
        kinds = [row["when"] for row in main]
        require(kinds in (["setup", "call", "teardown"], ["setup", "teardown"]),
                "Duplicate, incomplete or reordered original test phases.")
        if subtests:
            require(kinds == ["setup", "call", "teardown"] and main[0]["outcome"] == "passed"
                    and phases == [main[0], *subtests, main[1], main[2]],
                    "A subtest occurred outside its original parent call.")
        bad = [row for row in phases if row["outcome"] == "failed"]
        skipped = [row for row in phases if row["outcome"] == "skipped"]
        xfail = [row for row in phases if row["wasxfail"] is not None]
        verdict = ("ERROR" if any(row["when"] != "call" for row in bad) else "FAILED" if bad else
                   "XFAIL" if skipped and xfail else "SKIPPED" if skipped else "XPASS" if xfail else "PASSED")
        require(kinds == ["setup", "call", "teardown"] or main[0]["outcome"] != "passed",
                "A passing setup lost its test call.")
        rows.append({"nodeid": node, "outcome": verdict, "subtests": subtests,
                     "details": [row for row in phases if row["outcome"] != "passed" or row["wasxfail"] is not None]})
    return rows

def close(args):
    _, _, _, output = locations(args.label)
    result = {**binding(), "schema": SCHEMA, "label": args.label, "status": "FAIL",
              "model_acquisition": False, "whole_product_acceptance": "NOT_INFERRED",
              "errors": []}
    try:
        before = load(output / "source-before.json", 8 * 1024**2)
        after = source_snapshot(args.label)
        require(after == before, "Source changed during the complete partition.")
        write(output / "source-after.json", after)
        require(read(output / "dependencies.json") == read(output / "dependencies-after.json"),
                "The original dependency population changed during tests.")
        result["source_snapshot_sha256"] = digest(doc(before))
        result["prerequisites"] = prerequisites(output)
        original = load(output / "pytest-exit.json", 65536)
        require(original == {"exit": 0, "error": None, "cleanup_errors": []}, "The original pytest process failed.")
        session = load(output / "session.json", 65536)
        require(session["pytest_exit"] == 0 and session["failed"] == 0, "The actual pytest session failed.")
        require(os.environ.get("TEST_OUTCOME") == os.environ.get("SELFTEST_OUTCOME") == "success",
                "The original pytest run or installed self-test did not complete.")
        progress = load(Path.cwd() / "audio-ci-results/audio-collection.json", 65536)
        require(progress["oversized_count"] == 0 and progress["oversized_labels"] == []
                and progress["limit_utf16_units"] == 32767
                and progress["max_assignment_utf16_units_with_nul"] <= 32767,
                "An actual original parameter ID exceeds the Windows bound.")
        if args.label == "collect":
            raw = read(output / "node-authority.json", 32 * 1024**2)
            current = authority(output / "node-authority.json", digest(raw))
            require(progress["collected"] == current["count"] == len(current["nodes"]),
                    "The complete current collection count differs.")
            result.update(status="COMPLETE_CURRENT_COLLECTION", count=current["count"],
                          authority_sha256=digest(raw), actual_tests_executed=0)
            with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as stream:
                stream.write("authority_sha256=" + digest(raw) + "\n")
        else:
            current = authority(args.authority, args.authority_sha256)
            index = int(args.label.removeprefix("part-"))
            expected = current["nodes"][index::PARTS]
            selection = load(output / "selected-nodes.json", 16 * 1024**2)
            require(selection["index"] == index and selection["parts"] == PARTS
                    and selection["nodes"] == expected
                    and selection["complete_count"] == len(current["nodes"])
                    and progress["collected"] == len(expected), "A selected partition differs.")
            rows = outcomes(output, expected)
            write(output / "case-verdicts.json", rows)
            xml_raw = read(output / "junit.xml", 32 * 1024**2)
            xml = ET.fromstring(xml_raw)
            cases = list(xml.iter("testcase"))
            require(len(cases) == len(expected)
                    and not any(case.find("failure") is not None or case.find("error") is not None for case in cases)
                    and not any(suite.findall("error") for suite in xml.iter("testsuite")),
                    "Completed original JUnit contains missing cases, failures or errors.")
            counts = {name: sum(row["outcome"] == name for row in rows)
                      for name in ("PASSED", "FAILED", "ERROR", "SKIPPED", "XFAIL", "XPASS")}
            require(counts["FAILED"] == counts["ERROR"] == 0, "An actual original test failed.")
            require(sum(case.find("skipped") is not None for case in cases) == counts["SKIPPED"] + counts["XFAIL"],
                    "JUnit and original report skip counts disagree.")
            result.update(status="COMPLETE_PARTITION_WITH_ORIGINAL_PYTEST_POLICY",
                          index=index, count=len(expected), counts=counts,
                          authority_sha256=args.authority_sha256,
                          verdicts_sha256=digest(doc(rows)),
                          junit={"bytes": len(xml_raw), "sha256": digest(xml_raw)},
                          skips_and_expected_failures=[row for row in rows if row["outcome"] != "PASSED"])
    except BaseException as error:
        result["errors"].append({"type": type(error).__name__, "message": str(error)[:8192]})
    write(output / "qualification.json", result)
    print(json.dumps(result, sort_keys=True, ensure_ascii=True), flush=True)
    return 1 if result["errors"] else 0

def aggregate(args):
    base, _, _, output = locations("union")
    output.mkdir(parents=True, exist_ok=False)
    expected = authority(args.authority, args.authority_sha256)
    require(digest(doc(source_snapshot("union"))) == expected["source_snapshot_sha256"],
            "The union checker does not have the same complete source.")
    downloads = base / "audio-parts"
    prefix = "canonical-audio-part-"
    suffix = "-" + os.environ["GITHUB_SHA"] + "-" + os.environ["GITHUB_RUN_ATTEMPT"]
    names = {prefix + str(i) + suffix for i in range(PARTS)}
    require({path.name for path in downloads.iterdir()} == names, "A complete original partition artifact is missing or foreign.")
    all_rows, reports = {}, []
    for index in range(PARTS):
        root = downloads / (prefix + str(index) + suffix)
        retained_raw = read(root / "retention.json", 8 * 1024**2)
        retained = decode(retained_raw)
        require(retained["label"] == "part-" + str(index)
                and retained["binding"] == binding() and not retained["errors"], "A partition retention failed.")
        require(type(retained["files"]) is dict and set(retained["files"]) <= set(RECORD_NAMES)
                and {"qualification.json", "case-verdicts.json", "junit.xml", "phase-reports.jsonl",
                     "source-before.json", "source-after.json"} <= set(retained["files"])
                and {path.name for path in root.iterdir()} == set(retained["files"]) | {"retention.json"},
                "A retained partition has a foreign or missing fixed record.")
        admitted = {}
        for name, row in retained["files"].items():
            require(type(row) is dict and set(row) == {"bytes", "sha256"}
                    and type(row["bytes"]) is int and 0 <= row["bytes"] <= MAX_FILE
                    and type(row["sha256"]) is str and re.fullmatch("[0-9a-f]{64}", row["sha256"]),
                    "A retained original declaration is invalid.")
            data = read(root / name)
            require(len(data) == row["bytes"] and digest(data) == row["sha256"], "An original partition record changed.")
            admitted[name] = data
        record = decode(admitted["qualification.json"])
        require(all(record[k] == v for k, v in binding().items())
                and record["status"] == "COMPLETE_PARTITION_WITH_ORIGINAL_PYTEST_POLICY"
                and record["index"] == index and not record["errors"]
                and record["authority_sha256"] == args.authority_sha256
                and record["source_snapshot_sha256"] == expected["source_snapshot_sha256"]
                and record["prerequisites"] == expected["prerequisites"], "A partition belongs to another source or incomplete run.")
        rows = decode(admitted["case-verdicts.json"])
        require(rows == outcomes(root, expected["nodes"][index::PARTS], admitted["phase-reports.jsonl"]),
                "The original pytest phase reports disagree with the retained verdicts.")
        require(digest(doc(rows)) == record["verdicts_sha256"]
                and [row["nodeid"] for row in rows] == expected["nodes"][index::PARTS],
                "A partition omitted, duplicated or substituted a complete-collection case.")
        for row in rows:
            require(row["nodeid"] not in all_rows, "Two partitions executed the same test.")
            all_rows[row["nodeid"]] = row
        reports.append({"index": index, "count": record["count"], "counts": record["counts"],
                        "qualification_sha256": digest(admitted["qualification.json"]),
                        "retention_sha256": digest(retained_raw)})
    require(set(all_rows) == set(expected["nodes"]) and len(all_rows) == expected["count"],
            "The completed partition union differs from the current complete collection.")
    rows = [all_rows[node] for node in expected["nodes"]]
    counts = {name: sum(row["outcome"] == name for row in rows)
              for name in ("PASSED", "FAILED", "ERROR", "SKIPPED", "XFAIL", "XPASS")}
    require(counts["FAILED"] == counts["ERROR"] == 0, "The full original selection has actual failures.")
    write(output / "complete-current-node-authority.json", read(args.authority, 32 * 1024**2))
    verdicts = write(output / "complete-case-verdicts.json", rows)
    result = {**binding(), "schema": SCHEMA, "status": "COMPLETE_EXACT_UNION_WITH_ORIGINAL_PYTEST_POLICY",
        "authority_sha256": args.authority_sha256, "count": len(rows), "counts": counts,
        "partitions": reports, "complete_verdicts": verdicts,
        "source_snapshot_sha256": expected["source_snapshot_sha256"],
        "prerequisites": expected["prerequisites"],
        "skips_and_expected_failures": [row for row in rows if row["outcome"] != "PASSED"],
        "original_failed_run": 47274699150, "original_failure": "PRESERVED",
        "model_inference": "NOT_RUN", "installer_or_whole_product_acceptance": "NOT_INFERRED"}
    write(output / "qualification.json", result)
    print(json.dumps(result, sort_keys=True, ensure_ascii=True), flush=True)
    return 0

def retain(args):
    _, _, _, output = locations(args.label)
    output.mkdir(parents=True, exist_ok=True)
    files, errors, total = {}, [], 0
    for name in RECORD_NAMES:
        try:
            raw = read(output / name)
            total += len(raw)
            require(total <= 256 * 1024**2, "The bounded original diagnostic total exceeded.")
            files[name] = {"bytes": len(raw), "sha256": digest(raw)}
            if name in ("qualification.json", "pytest-exit.json", "session.json", "installed-self-test.txt"):
                shown = raw if len(raw) <= 131072 else raw[-65536:]
                print(json.dumps({"name": name, **files[name],
                    "representation": "EXACT_RAW_BASE64" if shown == raw else "EXPLICIT_RAW_TAIL_65536_BASE64",
                    "content": base64.b64encode(shown).decode("ascii")}, sort_keys=True), flush=True)
            elif name == "pytest-stdout.txt":
                print(json.dumps({"name": name, **files[name], "representation": "EXPLICIT_UTF8_TAIL_65536",
                    "content": raw[-65536:].decode("utf-8", errors="backslashreplace")}, sort_keys=True), flush=True)
        except FileNotFoundError:
            continue
        except Exception as error:
            errors.append({"name": name, "type": type(error).__name__, "message": str(error)[:8192]})
    require({p.name for p in output.iterdir()} == set(files), "A foreign/unretained diagnostic was produced.")
    receipt = {"schema": SCHEMA, "label": args.label, "binding": binding(), "files": files,
               "bytes": total, "errors": errors, "raw_originals": "COMPLETE_IN_ARTIFACT",
               "model_or_native_payloads": False}
    write(output / "retention.json", receipt)
    print(json.dumps(receipt, sort_keys=True), flush=True)
    return 1 if errors else 0

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("bind", "collect", "run", "close", "aggregate", "retain"))
    parser.add_argument("--label", required=True)
    parser.add_argument("--authority", type=Path)
    parser.add_argument("--authority-sha256")
    args = parser.parse_args()
    _, _, _, output = locations(args.label)
    if args.mode == "bind":
        output.mkdir(parents=True, exist_ok=False)
        write(output / "source-before.json", source_snapshot(args.label))
        return 0
    if args.mode in ("collect", "run"):
        return pytest_run(args)
    return {"close": close, "aggregate": aggregate, "retain": retain}[args.mode](args)

if __name__ == "__main__":
    raise SystemExit(main())
