"""Run the finite current-product source inventory; never build or install the app."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata as metadata
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import traceback
import xml.etree.ElementTree as ET

CONTROL = Path(__file__).resolve().parents[1]
MANIFEST = CONTROL / "tests/composed_source_cases.json"
CHECKED = ("src", "bootstrap", "scripts", "tests", "packaging", "pyproject.toml",
           "docs/reference/kx47/studio-fixture")
VERDICT = re.compile(
    r"^(PASS|FAIL): ((?:tests|scripts/qualification|docs/reference)/[^\s:]+\.py): "
    r"junit_passed=(\d+), failed=(\d+), skipped=(\d+), pytest_exit=(-?\d+), "
    r"elapsed_seconds=([0-9.]+)\r?$", re.MULTILINE)
EXPECTED_GROUP_COUNTS = dict(common=219, linux=2, windows=2, windows_media=22, loopback=4, mixed=3)


def stamp():
    return datetime.now(timezone.utc).isoformat()


def save(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(project, *args):
    return subprocess.check_output(
        ["git", "--no-replace-objects", *args], cwd=project, timeout=30,
        text=True, encoding="utf-8").strip()


def inventory():
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if manifest.get("schema") != 1 or manifest.get("kind") != "resonance-composed-source-qualification":
        raise ValueError("Unexpected composed qualification manifest.")
    groups = manifest["groups"]
    if set(groups) != set(EXPECTED_GROUP_COUNTS):
        raise ValueError("Unexpected suite group.")
    for key, count in EXPECTED_GROUP_COUNTS.items():
        values = groups[key]
        if (not isinstance(values, list) or len(values) != count or len(set(values)) != count
                or any(not isinstance(item, str) or re.fullmatch(
                    r"(?:tests|scripts/qualification|docs/reference)/[a-zA-Z0-9_/-]+\.py", item) is None
                       for item in values)):
            raise ValueError("The explicit full-module inventory is malformed: " + key)
    offline = [item for key in ("common", "linux", "windows", "windows_media")
               for item in groups[key]]
    if (len(offline) != 245 or len(set(offline)) != 245
            or set(offline).intersection(groups["loopback"])):
        raise ValueError("The finite suite union contains a duplicate or wrong count.")
    if manifest["counts"] != dict(unique_offline=248, strict_unique_offline=245,
                                  common=219, linux_offline=224,
                                  windows_offline=246, loopback=4, mixed=3):
        raise ValueError("The reviewed platform inventory counts changed.")
    if manifest["strict_counts"] != dict(unique_offline=245, common=219, linux_offline=221,
                                         windows_offline=243, loopback=4):
        raise ValueError("The strict zero-skip inventory counts changed.")
    if set(groups["mixed"]).intersection(offline + groups["loopback"]):
        raise ValueError("A mixed module duplicates a strict module.")
    mixed = manifest["mixed_platform"]
    nodes = mixed["node_ids"]
    if (type(nodes) is not list or len(nodes) != 30 or len(set(nodes)) != 30
            or any(type(node) is not str or node.split("::", 1)[0] not in groups["mixed"]
                   or re.fullmatch(r"[a-zA-Z0-9_/\[\].:-]+", node) is None for node in nodes)):
        raise ValueError("The complete mixed node inventory changed.")
    for name, passed, skipped in (("linux", 26, 4), ("windows", 18, 12)):
        row = mixed[name]
        if (row["expected_passed"] != passed or row["expected_skipped"] != skipped
                or type(row["expected_skip_ids"]) is not list
                or len(row["expected_skip_ids"]) != skipped
                or len(set(row["expected_skip_ids"])) != skipped
                or not set(row["expected_skip_ids"]).issubset(nodes)):
            raise ValueError("The exact native-platform skip obligations changed.")
    return manifest


def clean_source(project):
    subprocess.run(["git", "--no-replace-objects", "diff", "--exit-code", "HEAD",
                    "--", *CHECKED], cwd=project, timeout=30, check=True)
    changed = git(project, "status", "--porcelain=v1", "--untracked-files=all",
                  "--ignored=matching", "--", *CHECKED)
    if changed:
        raise AssertionError("Executable source inventory contains changed or extra files: " + changed)


def identity(project, manifest, control_commit):
    observed = dict(
        commit=git(project, "rev-parse", "HEAD"),
        tree=git(project, "rev-parse", "HEAD^{tree}"),
        source_tree=git(project, "rev-parse", "HEAD:carr-library/src"),
        bootstrap_tree=git(project, "rev-parse", "HEAD:carr-library/bootstrap"),
        ci_check_blob=git(project, "hash-object", "scripts/ci_check.py"))
    if observed != manifest["product"]:
        raise AssertionError("Product source differs from the immutable reviewed identity.")
    if git(CONTROL, "rev-parse", "HEAD") != control_commit:
        raise AssertionError("Qualification control differs from the requested exact checkout.")
    clean_source(project)
    clean_source(CONTROL)
    for values in manifest["groups"].values():
        for name in values:
            path = (project / name).resolve(strict=True)
            if not path.is_relative_to(project) or not path.is_file():
                raise AssertionError("A declared complete module is not a source file: " + name)
    return dict(product=observed, control_commit=control_commit,
                control_tree=git(CONTROL, "rev-parse", "HEAD^{tree}"),
                manifest_sha256=digest(MANIFEST), driver_sha256=digest(Path(__file__)))


def runtime(project):
    if platform.python_implementation() != "CPython" or sys.version_info[:3] != (3, 11, 18):
        raise AssertionError("Use the product-pinned CPython 3.11.18.")
    if (not sys.flags.isolated or not sys.dont_write_bytecode or not sys.flags.utf8_mode
            or sys.prefix == sys.base_prefix):
        raise AssertionError("Use a fresh venv with isolated, no-bytecode, explicit UTF-8 invocation.")
    for name in ("universal-research-library", "carr-library"):
        try:
            metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue
        raise AssertionError("The application distribution must remain absent: " + name)
    for name, expected in (("pillow", "13.0.0"), ("numpy", "2.3.5"),
                           ("py3langid", "0.4.0"), ("reportlab", "4.4.9"),
                           ("charset-normalizer", "3.5.3"), ("scipy", "1.16.3"),
                           ("pyannote-core", "6.1.0"), ("pandas", "2.3.3"),
                           ("sortedcontainers", "2.4.0"), ("python-dateutil", "2.9.0.post0"),
                           ("pytz", "2025.2"), ("tzdata", "2025.2"), ("six", "1.17.0")):
        if metadata.version(name) != expected:
            raise AssertionError("An admitted source-test dependency pin changed: " + name)
    if any(name == "carr_library" or name.startswith("carr_library.") for name in sys.modules):
        raise AssertionError("Source origin proof needs a fresh process.")
    sys.path[:0] = [str(project / "src"), str(project)]
    import bootstrap
    import carr_library
    from carr_library.storage import revisions
    origins = {}
    for module, relative in ((bootstrap, "bootstrap/__init__.py"),
                             (carr_library, "src/carr_library/__init__.py"),
                             (revisions, "src/carr_library/storage/revisions.py")):
        file = Path(module.__file__).resolve(strict=True)
        if file != (project / relative).resolve(strict=True):
            raise AssertionError("A source import resolved outside the product checkout.")
        origins[module.__name__] = dict(path=str(file), sha256=digest(file))
    if revisions.CURRENT_SCHEMA_VERSION != 6:
        raise AssertionError("The current source qualification must preserve schema 6.")
    # Imports are mandatory: optional importorskip branches in the selected
    # complete numerical modules may not silently omit their real roundtrips.
    import numpy
    import scipy
    from scipy.optimize import linear_sum_assignment
    import pandas
    from pyannote.core import Annotation, Segment
    import sortedcontainers
    import dateutil
    import pytz
    import tzdata
    import six
    numerical = dict(numpy=numpy.__version__, scipy=scipy.__version__,
                     pandas=pandas.__version__, pyannote_core=metadata.version("pyannote-core"),
                     sortedcontainers=sortedcontainers.__version__,
                     dateutil=dateutil.__version__, pytz=pytz.__version__,
                     tzdata=tzdata.__version__, six=six.__version__)
    native = None
    if os.name == "nt":
        import wx
        import comtypes
        native = dict(wx=wx.version(), comtypes=comtypes.__version__)
    return dict(python=sys.version, executable=str(Path(sys.executable).resolve()),
                operating_system=platform.platform(), isolated=sys.flags.isolated,
                dont_write_bytecode=sys.dont_write_bytecode, utf8_mode=sys.flags.utf8_mode,
                application_distribution="ABSENT", source_origins=origins,
                schema=revisions.CURRENT_SCHEMA_VERSION, native_dependencies=native,
                numerical_dependencies=numerical,
                dependencies=sorted((dict(name=item.metadata["Name"], version=item.version)
                                     for item in metadata.distributions()),
                                    key=lambda item: item["name"].lower()))


def group_modules(manifest, phase):
    groups = manifest["groups"]
    if phase == "platform":
        return groups["windows" if os.name == "nt" else "linux"]
    if phase == "media":
        return groups["windows_media"] if os.name == "nt" else []
    return groups[phase]


def run_group(project, evidence, phase, manifest, report):
    modules = group_modules(manifest, phase)
    report["required_suites"] = modules
    if not modules:
        if phase != "media" or os.name == "nt":
            raise AssertionError("An unexpected group has no complete modules.")
        report.update(status="NOT_SCHEDULED",
                      reason=manifest["scheduling"]["windows_media"]["reason"],
                      modules=0, passed=0, failed=0, skipped=0)
        return
    command = [sys.executable, "-I", "-B", "-X", "utf8",
               str(project / "scripts/ci_check.py"), "--jobs", "2"]
    if phase == "loopback":
        command.append("--allow-loopback")
    command.extend(modules)
    report["command"] = command
    report["network_scope"] = "NUMERIC_LOOPBACK_FIXTURES_ONLY" if phase == "loopback" else "OFFLINE"
    save(evidence / (phase + "-invocation.json"), dict(command=command, cwd=str(project),
         source=report["identity_before"], required_suites=modules, started_at=report["started_at"]))
    log_path = evidence / (phase + ".log")
    environment = dict(os.environ)
    if phase == "media":
        sys.path[:0] = [str(project / "src"), str(project)]
        from carr_library.audio import runtime as media_runtime
        if Path(media_runtime.__file__).resolve() != project / "src/carr_library/audio/runtime.py":
            raise AssertionError("Media runtime admission resolved outside the selected source.")
        media_root = Path(environment["COMPOSED_FFMPEG_DIR"]).resolve(strict=True)
        media = media_runtime.verify_runtime(media_root)
        if media.get("native_validation", {}).get("status") != "PASS":
            raise AssertionError("The pinned media runtime has no completed native preparation.")
        report["media_runtime_before"] = media
        environment["CARR_FFMPEG"] = str(media_root / "ffmpeg.exe")
        environment["PATH"] = str(media_root) + os.pathsep + environment["PATH"]
    with log_path.open("xb") as stream:
        result = subprocess.run(command, cwd=project, env=environment,
                                stdout=stream, stderr=subprocess.STDOUT, check=False)
    if log_path.stat().st_size > 64 * 1024**2:
        raise AssertionError("The original group log exceeds the bounded evidence read limit.")
    raw = log_path.read_bytes()
    report["exit_code"] = result.returncode
    report["log"] = dict(path=log_path.name, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
    rows = [dict(status=row[0], suite=row[1], passed=int(row[2]), failed=int(row[3]),
                 skipped=int(row[4]), pytest_exit=int(row[5]), elapsed_seconds=float(row[6]))
            for row in VERDICT.findall(raw.decode("utf-8", errors="replace"))]
    report["module_results"] = rows
    report.update(modules=len(rows), passed=sum(x["passed"] for x in rows),
                  failed=sum(x["failed"] for x in rows), skipped=sum(x["skipped"] for x in rows))
    # Preserve the original stream in the artifact and job log, without treating
    # displayed text as the oracle. The unchanged ci_check return and exact JUnit
    # verdict inventory are both mandatory.
    print(raw.decode("utf-8", errors="replace"), end="", flush=True)
    suite_failure = None
    if (result.returncode != 0 or len(rows) != len(modules)
            or sorted(x["suite"] for x in rows) != sorted(modules)
            or any(x["status"] != "PASS" or x["passed"] <= 0 or x["failed"] != 0
                   or x["skipped"] != 0 or x["pytest_exit"] != 0 for x in rows)):
        suite_failure = AssertionError(
            "Every declared full module must finish with positive cases and zero failures/skips.")
    if phase == "media":
        try:
            after = media_runtime.verify_runtime(media_root)
            report["media_runtime_after"] = after
            if after != report["media_runtime_before"]:
                raise AssertionError("The admitted media runtime receipt changed during qualification.")
        except BaseException as exc:
            report["media_verification_error"] = type(exc).__name__ + ": " + str(exc)
            if suite_failure is None:
                raise
            suite_failure.add_note("Post-suite media verification also failed: "
                                   + report["media_verification_error"])
    if suite_failure is not None:
        raise suite_failure
    report["status"] = "PASS"



def validate_mixed_junit(raw, suite, platform_name, manifest, returncode):
    """Admit only the complete, reviewed native-platform obligations."""
    if type(returncode) is not int or returncode != 0:
        raise AssertionError("The complete mixed module did not exit successfully.")
    if type(raw) is not bytes or not raw or len(raw) > 256 * 1024:
        raise AssertionError("The original mixed JUnit is absent or exceeds its bound.")
    contract = manifest["mixed_platform"]
    if platform_name not in ("linux", "windows") or suite not in manifest["groups"]["mixed"]:
        raise AssertionError("Unexpected platform-obligation scope.")
    expected = {node for node in contract["node_ids"] if node.startswith(suite + "::")}
    skipped = set(contract[platform_name]["expected_skip_ids"]) & expected
    root = ET.fromstring(raw)
    if root.tag not in ("testsuites", "testsuite"):
        raise AssertionError("Unexpected JUnit document.")
    if any(True for _ in root.iter("failure")) or any(True for _ in root.iter("error")):
        raise AssertionError("A mixed-platform case failed or errored.")
    rows = []
    classname = suite[:-3].replace("/", ".")
    for case in root.iter("testcase"):
        if case.get("classname") != classname or not case.get("name"):
            raise AssertionError("A mixed case has the wrong source identity.")
        node = suite + "::" + case.attrib["name"]
        skips = case.findall("skipped")
        if len(skips) > 1 or any(item.get("type") != "pytest.skip" for item in skips):
            raise AssertionError("XFAIL or malformed skip evidence is not a platform obligation.")
        rows.append(dict(nodeid=node, status="SKIPPED" if skips else "PASSED",
                         skip_reason=skips[0].get("message", "") if skips else None))
    if (len(rows) != len(expected) or len({row["nodeid"] for row in rows}) != len(rows)
            or {row["nodeid"] for row in rows} != expected):
        raise AssertionError("The complete mixed module omitted, duplicated or added a node.")
    if {row["nodeid"] for row in rows if row["status"] == "SKIPPED"} != skipped:
        raise AssertionError("The actual native-platform skip set differs from the reviewed set.")
    return dict(status="PASS", suite=suite, passed=len(rows) - len(skipped),
                failed=0, skipped=len(skipped), pytest_exit=returncode, node_results=rows)


def run_mixed_worker(project, evidence, manifest, report, index):
    """Use the shipped runner's offline child and native-family owner unchanged."""
    suite = manifest["groups"]["mixed"][index]
    report["required_suites"] = [suite]
    report["network_scope"] = "OFFLINE"
    path = project / "scripts/ci_check.py"
    spec = importlib.util.spec_from_file_location("_composed_required_runner", path)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    if runner.ROOT.resolve(strict=True) != project:
        raise AssertionError("Required-process runner has the wrong source root.")
    environment = dict(os.environ)
    for name in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH", "CARR_CI_ALLOW_LOOPBACK"):
        environment.pop(name, None)
    environment.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
                       PYTHONPATH=os.pathsep.join((str(project / "src"), str(project))),
                       PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1",
                       ORT_DISABLE_TELEMETRY="1", HF_HUB_DISABLE_TELEMETRY="1",
                       HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", DO_NOT_TRACK="1")
    junit = evidence / ("mixed-" + str(index) + "-junit.xml")
    temporary = evidence / ("mixed-" + str(index) + "-pytest")
    if junit.exists() or temporary.exists():
        raise AssertionError("Each complete mixed module requires fresh evidence paths.")
    command = [sys.executable, "-B", "-X", "utf8", "-c",
               "REQUIRE_ALL_COLLECTED = True\n" + runner.PYTEST_CHILD,
               "offline", "source", str(project), "-o", "addopts=",
               "-o", "xfail_strict=true", "-o", "faulthandler_timeout=120",
               "-o", "junit_family=xunit2", "-vv", "--durations=5",
               "--junitxml", str(junit), "--basetemp", str(temporary),
               "--", str(project / suite)]
    report["command"] = command
    # The original helper retains its private output spools and native family
    # until settlement, including an exited leader and surviving descendants.
    returncode = runner._run_test_process(command, env=environment, cwd=project)
    report["pytest_exit"] = returncode
    if junit.stat().st_size > 256 * 1024:
        raise AssertionError("Original mixed JUnit exceeds its read bound.")
    raw = junit.read_bytes()
    report["junit"] = dict(path=junit.name, bytes=len(raw),
                           sha256=hashlib.sha256(raw).hexdigest())
    platform_name = "windows" if os.name == "nt" else "linux"
    row = validate_mixed_junit(raw, suite, platform_name, manifest, returncode)
    report["module_results"] = [row]
    report.update(status="PASS", modules=1, passed=row["passed"], failed=0,
                  skipped=row["skipped"])


def run_mixed(project, evidence, manifest, control_commit, report):
    """Execute all three complete modules independently and retain each original verdict."""
    modules = manifest["groups"]["mixed"]
    report.update(required_suites=modules, network_scope="OFFLINE", module_results=[],
                  workers=[])
    first_failure = None
    for index, suite in enumerate(modules):
        worker = dict(suite=suite, index=index, status="FAIL")
        report["workers"].append(worker)
        command = [sys.executable, "-I", "-B", "-X", "utf8", str(Path(__file__).resolve()),
                   "--phase", "mixed-worker", "--mixed-suite", str(index),
                   "--project", str(project), "--evidence", str(evidence),
                   "--control-commit", control_commit]
        worker["command"] = command
        log = evidence / ("mixed-" + str(index) + ".log")
        try:
            # The child uses ci_check's settled owned-process helper. Do not
            # kill that owner from an outer subprocess deadline.
            with log.open("xb") as output:
                result = subprocess.run(command, cwd=project, stdout=output,
                                        stderr=subprocess.STDOUT, check=False)
            worker["exit_code"] = result.returncode
            if log.stat().st_size > 64 * 1024**2:
                raise AssertionError("Original mixed worker log exceeds its read bound.")
            raw = log.read_bytes()
            worker["log"] = dict(path=log.name, bytes=len(raw),
                                  sha256=hashlib.sha256(raw).hexdigest())
            print(raw.decode("utf-8", errors="replace"), end="", flush=True)
            receipt_path = evidence / ("mixed-" + str(index) + "-worker.json")
            if receipt_path.stat().st_size > 256 * 1024:
                raise AssertionError("Mixed worker evidence exceeds its read bound.")
            child = json.loads(receipt_path.read_text(encoding="utf-8"))
            worker["receipt"] = dict(path=receipt_path.name, sha256=digest(receipt_path))
            if (result.returncode != 0 or child.get("status") != "PASS"
                    or child.get("phase") != "mixed-worker"
                    or child.get("required_suites") != [suite]
                    or child.get("identity_before") != report["identity_before"]
                    or child.get("identity_after") != report["identity_before"]):
                raise AssertionError("A complete mixed worker or its source identity failed.")
            junit_path = evidence / ("mixed-" + str(index) + "-junit.xml")
            if junit_path.stat().st_size > 256 * 1024:
                raise AssertionError("Mixed JUnit evidence exceeds its read bound.")
            junit = junit_path.read_bytes()
            if child.get("junit") != dict(path=junit_path.name, bytes=len(junit),
                                          sha256=hashlib.sha256(junit).hexdigest()):
                raise AssertionError("Mixed JUnit changed after the worker observed it.")
            row = validate_mixed_junit(junit, suite,
                    "windows" if os.name == "nt" else "linux", manifest, child.get("pytest_exit"))
            if child.get("module_results") != [row]:
                raise AssertionError("Mixed worker verdict differs from its complete JUnit.")
            report["module_results"].append(row)
            worker["status"] = "PASS"
        except BaseException as exc:
            worker["error"] = type(exc).__name__ + ": " + str(exc)
            if first_failure is None:
                first_failure = exc
            else:
                first_failure.add_note("Another complete mixed module failed: " + worker["error"])
    rows = report["module_results"]
    report.update(modules=len(rows), passed=sum(row["passed"] for row in rows),
                  failed=sum(row["failed"] for row in rows),
                  skipped=sum(row["skipped"] for row in rows))
    expected = manifest["mixed_platform"]["windows" if os.name == "nt" else "linux"]
    if first_failure is not None:
        raise first_failure
    if (len(rows) != 3 or report["passed"] != expected["expected_passed"]
            or report["skipped"] != expected["expected_skipped"]):
        raise AssertionError("Complete platform obligations do not match the reviewed totals.")
    report["expected_skip_ids"] = expected["expected_skip_ids"]
    report["status"] = "PASS"


def finalize(evidence, manifest, control_commit, report):
    phases = ("identity", "common", "platform", "media", "loopback", "mixed")
    records = {}
    for phase in phases:
        row = json.loads((evidence / (phase + ".json")).read_text(encoding="utf-8"))
        expected_status = "NOT_SCHEDULED" if phase == "media" and os.name != "nt" else "PASS"
        if (row.get("phase") != phase or row.get("status") != expected_status
                or row.get("identity_before", {}).get("product") != manifest["product"]
                or row.get("identity_before", {}).get("control_commit") != control_commit):
            raise AssertionError("A required exact-source group is missing or unsuccessful: " + phase)
        records[phase] = row
    tested = [x for phase in ("common", "platform", "media", "loopback", "mixed")
              for x in records[phase].get("module_results", [])]
    required = [x for phase in ("common", "platform", "media", "loopback", "mixed")
                for x in group_modules(manifest, phase)]
    if sorted(x["suite"] for x in tested) != sorted(required):
        raise AssertionError("Final group inventory is incomplete or duplicated.")
    strict = [x for phase in ("common", "platform", "media", "loopback")
              for x in records[phase].get("module_results", [])]
    if any(x["failed"] != 0 or x["skipped"] != 0 or x["pytest_exit"] != 0 for x in strict):
        raise AssertionError("A strict complete module contains an unaccepted failure or skip.")
    obligation = manifest["mixed_platform"]["windows" if os.name == "nt" else "linux"]
    if (records["mixed"].get("expected_skip_ids") != obligation["expected_skip_ids"]
            or records["mixed"].get("passed") != obligation["expected_passed"]
            or records["mixed"].get("skipped") != obligation["expected_skipped"]):
        raise AssertionError("Final platform obligations differ from their exact node contract.")
    report["platform_skip_obligations"] = obligation
    report["strict_groups_skipped"] = 0
    report.update(status="PASS", groups={key: row["status"] for key, row in records.items()},
                  totals=dict(modules=len(tested), offline_modules=len(required) - 4,
                              loopback_modules=4, passed=sum(x["passed"] for x in tested),
                              failed=sum(x["failed"] for x in tested),
                              skipped=sum(x["skipped"] for x in tested)),
                  not_scheduled=(
                      {"linux_only": manifest["scheduling"]["linux_only"]} if os.name == "nt"
                      else {key: manifest["scheduling"][key]
                            for key in ("windows_only", "windows_media")}))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", required=True,
                        choices=("identity", "common", "platform", "media", "loopback", "mixed",
                                 "mixed-worker", "final"))
    parser.add_argument("--mixed-suite", type=int, choices=(0, 1, 2))
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--control-commit", required=True)
    args = parser.parse_args(argv)
    if (args.phase == "mixed-worker") != (args.mixed_suite is not None):
        parser.error("--mixed-suite is required only for an individual mixed worker.")
    report_name = ("mixed-" + str(args.mixed_suite) + "-worker"
                   if args.phase == "mixed-worker" else args.phase)
    evidence = args.evidence.resolve(strict=True)
    project = args.project.resolve(strict=True)
    report = dict(schema=1, phase=args.phase, status="FAIL", started_at=stamp(),
                  source_only=True, python=sys.version, actual_models="NOT_RUN",
                  application_build="NOT_RUN", application_install="NOT_RUN",
                  native_uia_msaa_acceptance="NOT_RUN", nvda_acceptance="NOT_RUN",
                  managed_windows_update="NOT_RUN")
    failure = None
    try:
        manifest = inventory()
        report["identity_before"] = identity(project, manifest, args.control_commit)
        if args.phase == "identity":
            report["runtime"] = runtime(project)
            report["status"] = "PASS"
        elif args.phase == "mixed":
            run_mixed(project, evidence, manifest, args.control_commit, report)
        elif args.phase == "mixed-worker":
            run_mixed_worker(project, evidence, manifest, report, args.mixed_suite)
        elif args.phase == "final":
            finalize(evidence, manifest, args.control_commit, report)
        else:
            run_group(project, evidence, args.phase, manifest, report)
    except BaseException as exc:
        failure = exc
        report["status"] = "FAIL"
        report["error"] = type(exc).__name__ + ": " + str(exc)
        report["error_notes"] = list(getattr(exc, "__notes__", ()))
        (evidence / (report_name + "-failure.txt")).write_text(traceback.format_exc(), encoding="utf-8")
    finally:
        try:
            report["identity_after"] = identity(project, inventory(), args.control_commit)
        except BaseException as exc:
            report["status"] = "FAIL"
            report["identity_after_error"] = type(exc).__name__ + ": " + str(exc)
            if failure is None:
                failure = exc
        report["finished_at"] = stamp()
        save(evidence / (report_name + ".json"), report)
        print(json.dumps(dict(phase=args.phase, status=report["status"],
                              modules=report.get("modules"), passed=report.get("passed"),
                              failed=report.get("failed"), skipped=report.get("skipped"),
                              totals=report.get("totals"), error=report.get("error")),
                         ensure_ascii=True), flush=True)
    return 0 if failure is None and report["status"] in ("PASS", "NOT_SCHEDULED") else 1


if __name__ == "__main__":
    raise SystemExit(main())
