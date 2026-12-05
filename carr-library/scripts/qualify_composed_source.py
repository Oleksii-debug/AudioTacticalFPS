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
import shutil
import stat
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
EXPECTED_GROUP_COUNTS = dict(common=330, linux=4, windows=2, windows_media=35, loopback=8, mixed=4)
MUSIC_ADAPTER_SUITE = "tests/audio/test_music_adapters.py"

# Strict modules continue to use the product PYTEST_CHILD unchanged. This
# separate observer admits only the exact complete native-platform obligations.
MIXED_PYTEST_CHILD = r'''
execution_mode, source_checkout = sys.argv.pop(1), sys.argv.pop(1)
if execution_mode != "source":
    raise SystemExit("Mixed platform obligations require the exact source checkout.")
import json
from pathlib import Path
from collections import Counter
contract = json.loads(sys.argv.pop(1))
expected_nodes = contract["node_ids"]
expected_skips = contract["expected_skips"]
if (type(expected_nodes) is not list or not expected_nodes
        or len(set(expected_nodes)) != len(expected_nodes)
        or any(type(node) is not str or not node for node in expected_nodes)
        or type(expected_skips) is not dict
        or not set(expected_skips).issubset(expected_nodes)
        or any(reason is not None and (type(reason) is not str or not reason)
               for reason in expected_skips.values())
        or Path.cwd().resolve(strict=True) != Path(source_checkout).resolve(strict=True)):
    raise SystemExit("Invalid exact mixed lifecycle contract.")
try:
    import onnxruntime
except ImportError:
    pass
else:
    onnxruntime.disable_telemetry_events()
import pytest

class ExactPlatformObligations:
    def __init__(self):
        self.invalid = False
        self.selected = Counter()
        self.outcomes = {node: [] for node in expected_nodes}

    def pytest_collection_finish(self, session):
        self.selected = Counter(item.nodeid for item in session.items)
        if self.selected != Counter(expected_nodes):
            self.invalid = True

    def pytest_collectreport(self, report):
        if report.failed or report.skipped:
            self.invalid = True

    def pytest_deselected(self, items):
        if items:
            self.invalid = True

    def pytest_runtest_logreport(self, report):
        if hasattr(report, "wasxfail") or report.failed:
            self.invalid = True
        # Passing subtests are not separate setup/call/teardown phases.
        if type(report) is not pytest.TestReport:
            if report.skipped:
                self.invalid = True
            return
        if report.nodeid not in self.outcomes or report.when not in ("setup", "call", "teardown"):
            self.invalid = True
            return
        self.outcomes[report.nodeid].append((report.when, report.outcome))
        if report.skipped:
            if report.nodeid not in expected_skips or report.when == "teardown":
                self.invalid = True
                return
            detail = report.longrepr
            if not isinstance(detail, tuple) or len(detail) != 3 or type(detail[2]) is not str:
                self.invalid = True
                return
            reason = detail[2].removeprefix("Skipped: ")
            required = expected_skips[report.nodeid]
            if required is not None and reason != required:
                self.invalid = True

    def complete(self):
        if self.invalid or self.selected != Counter(expected_nodes):
            return False
        for node, rows in self.outcomes.items():
            observed = Counter(rows)
            if len(rows) != len(observed) or any(count != 1 for count in observed.values()):
                return False
            if node in expected_skips:
                allowed = (
                    Counter((("setup", "skipped"), ("teardown", "passed"))),
                    Counter((("setup", "passed"), ("call", "skipped"), ("teardown", "passed"))),
                )
                if observed not in allowed:
                    return False
            elif observed != Counter((("setup", "passed"), ("call", "passed"), ("teardown", "passed"))):
                return False
        return True

policy = ExactPlatformObligations()
status = pytest.main(sys.argv[1:], plugins=[policy])
if status == pytest.ExitCode.OK and not policy.complete():
    print("FAIL: incomplete or unexpected mixed native lifecycle/selection/outcome", flush=True)
    status = pytest.ExitCode.TESTS_FAILED
raise SystemExit(status)
'''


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
    if (len(offline) != 371 or len(set(offline)) != 371
            or set(offline).intersection(groups["loopback"])):
        raise ValueError("The finite suite union contains a duplicate or wrong count.")
    if manifest["counts"] != dict(unique_offline=375, strict_unique_offline=371,
                                  common=330, linux_offline=338,
                                  windows_offline=371, loopback=8, mixed=4):
        raise ValueError("The reviewed platform inventory counts changed.")
    if manifest["strict_counts"] != dict(unique_offline=371, common=330, linux_offline=334,
                                         windows_offline=367, loopback=8):
        raise ValueError("The strict zero-skip inventory counts changed.")
    if set(groups["mixed"]).intersection(offline + groups["loopback"]):
        raise ValueError("A mixed module duplicates a strict module.")
    mixed = manifest["mixed_platform"]
    nodes = mixed["node_ids"]
    if (type(nodes) is not list or len(nodes) != 56 or len(set(nodes)) != 56
            or any(type(node) is not str or node.split("::", 1)[0] not in groups["mixed"]
                   or re.fullmatch(r"(?:tests|scripts/qualification)/[a-zA-Z0-9_/]+\.py::"
                                   r"test_[a-zA-Z0-9_]+(?:\[[\x20-\x7e]{1,512}\])?",
                                   node) is None for node in nodes)):
        raise ValueError("The complete mixed node inventory changed.")
    for name, passed, skipped in (("linux", 52, 4), ("windows", 41, 15)):
        row = mixed[name]
        if (row["expected_passed"] != passed or row["expected_skipped"] != skipped
                or type(row["expected_skip_ids"]) is not list
                or len(row["expected_skip_ids"]) != skipped
                or len(set(row["expected_skip_ids"])) != skipped
                or not set(row["expected_skip_ids"]).issubset(nodes)):
            raise ValueError("The exact native-platform skip obligations changed.")
        reasons = row.get("expected_skip_reasons")
        native_skips = {node for node in row["expected_skip_ids"]
                        if node.startswith(MUSIC_ADAPTER_SUITE + "::")}
        if (type(reasons) is not dict or set(reasons) != native_skips
                or any(type(reason) is not str or not reason for reason in reasons.values())):
            raise ValueError("The exact Linux-only music skip reasons changed.")
    return manifest


def clean_source(project):
    subprocess.run(["git", "--no-replace-objects", "diff", "--exit-code", "HEAD",
                    "--", *CHECKED], cwd=project, timeout=30, check=True)
    changed = git(project, "status", "--porcelain=v1", "--untracked-files=all",
                  "--ignored=matching", "--", *CHECKED)
    if changed:
        raise AssertionError("Executable source inventory contains changed or extra files: " + changed)


FIXTURE_PATHS = (
    "carr-library/tests/audio/test_job_integrity.py",
    "carr-library/tests/audio/test_res03_render_stop.py",
    "carr-library/tests/security/test_managed_installation.py",
    "carr-library/tests/ui/test_academic_export_handler.py",
)


def checkout_identity(project):
    return dict(
        commit=git(project, "rev-parse", "HEAD"),
        tree=git(project, "rev-parse", "HEAD^{tree}"),
        source_tree=git(project, "rev-parse", "HEAD:carr-library/src"),
        bootstrap_tree=git(project, "rev-parse", "HEAD:carr-library/bootstrap"),
        ci_check_blob=git(project, "hash-object", "scripts/ci_check.py"))


def tracked_inventory(project):
    raw = git(project, "ls-tree", "-r", "--long", "-z", "--full-tree", "HEAD")
    if not raw.endswith("\0"):
        raise AssertionError("The complete tracked inventory is not NUL terminated.")
    rows = {}
    for record in raw[:-1].split("\0"):
        header, name = record.split("\t", 1)
        mode, kind, object_id, size = header.split()
        if (mode != "100644" or kind != "blob" or not re.fullmatch("[0-9a-f]{40}", object_id)
                or not size.isascii() or not size.isdecimal() or name in rows
                or not name or name.startswith("/") or "\\" in name
                or any(part in ("", ".", "..") for part in name.split("/"))):
            raise AssertionError("A tracked source row is not its exact ordinary Git blob.")
        rows[name] = dict(mode=mode, bytes=int(size), git_blob=object_id)
    return rows


def fixture_map_equivalence(release, qualification, changes, total):
    if (type(total) is not int or total <= 0 or len(release) != total
            or len(qualification) != total or set(release) != set(qualification)):
        raise AssertionError("The complete release and qualification tracked inventories differ.")
    if (type(changes) is not list or len(changes) != len(FIXTURE_PATHS)
            or any(type(row) is not dict or set(row) != {"path", "before", "after"} for row in changes)
            or tuple(row["path"] for row in changes) != FIXTURE_PATHS):
        raise AssertionError("Only the four complete reviewed test fixtures may differ.")
    changed = sorted(name for name in release if release[name] != qualification[name])
    if tuple(changed) != FIXTURE_PATHS:
        raise AssertionError("A nonfixture tracked file changed, or a declared fixture change is missing.")
    for row in changes:
        for side, inventory in (("before", release), ("after", qualification)):
            expected = row[side]
            if (type(expected) is not dict or set(expected) != {"mode", "bytes", "git_blob", "sha256"}
                    or expected["mode"] != "100644" or type(expected["bytes"]) is not int
                    or expected["bytes"] <= 0 or expected["bytes"] > 1024**2
                    or not isinstance(expected["git_blob"], str)
                    or not re.fullmatch("[0-9a-f]{40}", expected["git_blob"])
                    or not isinstance(expected["sha256"], str)
                    or not re.fullmatch("[0-9a-f]{64}", expected["sha256"])
                    or inventory[row["path"]] != {key: expected[key] for key in ("mode", "bytes", "git_blob")}):
                raise AssertionError("The complete fixture's mode, bytes or immutable Git identity changed.")
    return changes


def fixture_original(project, relative, expected):
    root = Path(git(project, "rev-parse", "--show-toplevel")).resolve(strict=True)
    path = root / relative
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or path.is_symlink() or before.st_size != expected["bytes"]:
        raise AssertionError("A declared whole test fixture is not its exact ordinary file.")
    def snapshot(value):
        return value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns, value.st_ctime_ns
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        if snapshot(opened) != snapshot(before):
            raise AssertionError("The complete fixture changed before its descriptor opened.")
        data = stream.read(expected["bytes"] + 1)
        if snapshot(os.fstat(stream.fileno())) != snapshot(before):
            raise AssertionError("The complete fixture changed during its bounded read.")
    if snapshot(path.lstat()) != snapshot(before):
        raise AssertionError("The complete fixture changed before closed readmission.")
    actual = dict(mode="100644", bytes=len(data),
        git_blob=hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest(),
        sha256=hashlib.sha256(data).hexdigest())
    if actual != expected:
        raise AssertionError("The complete fixture bytes differ from the reviewed original.")
    return actual


def identity(project, manifest, control_commit):
    # Both clean checkout identities are observed. Only four reviewed whole
    # test fixtures differ; executable release source remains byte-identical.
    release = (CONTROL.parents[1] / "release" / "carr-library").resolve(strict=True)
    observed_release = checkout_identity(release)
    observed_qualification = checkout_identity(project)
    if observed_release != manifest["product"]:
        raise AssertionError("Release product source differs from the immutable reviewed identity.")
    if observed_qualification != manifest["qualification_checkout"]:
        raise AssertionError("The actual qualification checkout differs from its reviewed identity.")
    for name in ("source_tree", "bootstrap_tree", "ci_check_blob"):
        if observed_release[name] != observed_qualification[name]:
            raise AssertionError("The fixture revision changed executable release source.")
    header = git(project, "cat-file", "-p", "HEAD").split("\n\n", 1)[0]
    parents = [line[7:] for line in header.splitlines()
               if line.startswith("parent ")]
    if parents != [observed_release["commit"]]:
        raise AssertionError("The fixture revision must have only the exact release as its parent.")
    if git(CONTROL, "rev-parse", "HEAD") != control_commit:
        raise AssertionError("Qualification control differs from the requested exact checkout.")
    for root in (project, release, CONTROL):
        clean_source(root)
    for root in (project, release):
        repository = git(root, "rev-parse", "--show-toplevel")
        git(Path(repository), "diff", "--exit-code", "HEAD", "--", ".")
    changes = fixture_map_equivalence(tracked_inventory(release), tracked_inventory(project),
        manifest["fixture_changes"], manifest["tracked_leaves"])
    originals = []
    for row in changes:
        originals.append(dict(path=row["path"],
            before=fixture_original(release, row["path"], row["before"]),
            after=fixture_original(project, row["path"], row["after"])))
    for values in manifest["groups"].values():
        for name in values:
            path = (project / name).resolve(strict=True)
            if not path.is_relative_to(project) or not path.is_file():
                raise AssertionError("A declared complete module is not a source file: " + name)
    return dict(product=observed_release, qualification_checkout=observed_qualification,
                fixture_changes=originals, tracked_leaves=manifest["tracked_leaves"],
                control_commit=control_commit, control_tree=git(CONTROL, "rev-parse", "HEAD^{tree}"),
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
    linux_fixtures = linux_native_inputs() if sys.platform == "linux" else None
    if os.name == "nt":
        import wx
        import comtypes
        native = dict(wx=wx.version(), comtypes=comtypes.__version__)
    return dict(python=sys.version, executable=str(Path(sys.executable).resolve()),
                operating_system=platform.platform(), isolated=sys.flags.isolated,
                dont_write_bytecode=sys.dont_write_bytecode, utf8_mode=sys.flags.utf8_mode,
                application_distribution="ABSENT", source_origins=origins,
                schema=revisions.CURRENT_SCHEMA_VERSION, native_dependencies=native,
                numerical_dependencies=numerical, linux_native_fixtures=linux_fixtures,
                dependencies=sorted((dict(name=item.metadata["Name"], version=item.version)
                                     for item in metadata.distributions()),
                                    key=lambda item: item["name"].lower()))


def linux_native_inputs():
    """Observe the existing RES-05/RES-10 distribution fixture; no runtime admission."""
    if sys.platform != "linux":
        raise AssertionError("The native distribution fixture is Linux-only.")
    fixed = (
        "/usr/bin/ffmpeg", "/usr/bin/ffprobe", "/usr/bin/fluidsynth", "/usr/bin/tesseract",
        "/usr/lib/x86_64-linux-gnu/libfluidsynth.so.3",
        "/usr/share/sounds/sf2/TimGM6mb.sf2",
        "/usr/share/doc/timgm6mb-soundfont/copyright",
        "/usr/share/doc/libfluidsynth3/copyright",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/tesseract-ocr/5/tessdata/osd.traineddata",
        "/usr/share/tesseract-ocr/5/tessdata/eng.traineddata",
        "/usr/share/tesseract-ocr/5/tessdata/ukr.traineddata",
        "/usr/share/tesseract-ocr/5/tessdata/slk.traineddata",
    )
    files = []
    for name in fixed:
        path = Path(name).resolve(strict=True)
        before = path.stat()
        if not path.is_file() or not 0 < before.st_size <= 128 * 1024**2:
            raise AssertionError("A native fixture input is absent or exceeds its byte bound: " + name)
        hashed = digest(path)
        after = path.stat()
        if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
                after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns):
            raise AssertionError("A native fixture input changed during observation: " + name)
        files.append(dict(requested=name, path=str(path), bytes=after.st_size, sha256=hashed))
    soundfont = next(row for row in files if row["requested"].endswith("/TimGM6mb.sf2"))
    if soundfont["sha256"] != "c5378b62028c920cb11e4803327983fee2f2cdff5dc89c708e39da417e51c854":
        raise AssertionError("The reviewed TimGM6mb SoundFont changed.")
    versions = {}
    for name in ("ffmpeg", "fluidsynth", "tesseract"):
        actual = Path(shutil.which(name) or "/missing").resolve(strict=True)
        if actual != Path("/usr/bin/" + name).resolve(strict=True):
            raise AssertionError("The native fixture command resolves outside its observed input: " + name)
        arguments = ["-version"] if name == "ffmpeg" else ["--version"]
        result = subprocess.run([str(actual), *arguments], capture_output=True, timeout=15, check=True)
        raw = result.stdout + result.stderr
        if not raw or len(raw) > 64 * 1024:
            raise AssertionError("Native version evidence is absent or exceeds its bound: " + name)
        versions[name] = raw.decode("utf-8")
    return dict(kind="OBSERVED_LINUX_DISTRIBUTION_FIXTURE", files=files,
                version_output=versions, package_policy="existing RES-05/RES-10 native fixture only",
                executable_runtime_admission="NOT_GRANTED")


def mixed_native_environment(project, environment):
    """Use actual media for the complete mixed music module on either host."""
    if os.name != "nt":
        observed = linux_native_inputs()
        environment["CARR_FFMPEG"] = "/usr/bin/ffmpeg"
        environment["RES05_NATIVE_FIXTURES"] = "1"
        return observed
    sys.path[:0] = [str(project / "src"), str(project)]
    from carr_library.audio import runtime as media_runtime
    if Path(media_runtime.__file__).resolve() != project / "src/carr_library/audio/runtime.py":
        raise AssertionError("Mixed media admission resolved outside the selected source.")
    root = Path(environment["COMPOSED_FFMPEG_DIR"]).resolve(strict=True)
    observed = media_runtime.verify_runtime(root)
    if observed.get("native_validation", {}).get("status") != "PASS":
        raise AssertionError("The mixed module requires completed pinned media preparation.")
    environment["CARR_FFMPEG"] = str(root / "ffmpeg.exe")
    environment["PATH"] = str(root) + os.pathsep + environment["PATH"]
    return dict(kind="EXISTING_PINNED_WINDOWS_FFMPEG", receipt=observed)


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
    if phase == "platform" and sys.platform == "linux":
        report["native_fixture_before"] = linux_native_inputs()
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
    if phase == "platform" and sys.platform == "linux":
        try:
            report["native_fixture_after"] = linux_native_inputs()
            if report["native_fixture_after"] != report["native_fixture_before"]:
                raise AssertionError("The native OCR/distribution fixture changed during its complete module.")
        except BaseException as exc:
            report["native_fixture_error"] = type(exc).__name__ + ": " + str(exc)
            if suite_failure is None:
                raise
            suite_failure.add_note("Post-suite native fixture verification also failed: "
                                   + report["native_fixture_error"])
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
        if list(case.iter("skipped")) != skips:
            raise AssertionError("A nested skip is not an exact native-platform outcome.")
        if len(skips) > 1 or any(item.get("type") != "pytest.skip" for item in skips):
            raise AssertionError("XFAIL or malformed skip evidence is not a platform obligation.")
        rows.append(dict(nodeid=node, status="SKIPPED" if skips else "PASSED",
                         skip_reason=skips[0].get("message", "") if skips else None))
    if (len(rows) != len(expected) or len({row["nodeid"] for row in rows}) != len(rows)
            or {row["nodeid"] for row in rows} != expected):
        raise AssertionError("The complete mixed module omitted, duplicated or added a node.")
    if {row["nodeid"] for row in rows if row["status"] == "SKIPPED"} != skipped:
        raise AssertionError("The actual native-platform skip set differs from the reviewed set.")
    reasons = contract[platform_name]["expected_skip_reasons"]
    if any(row["nodeid"] in reasons and row["skip_reason"] != reasons[row["nodeid"]]
           for row in rows):
        raise AssertionError("A Linux-only native fixture has the wrong exact skip reason.")
    return dict(status="PASS", suite=suite, passed=len(rows) - len(skipped),
                failed=0, skipped=len(skipped), pytest_exit=returncode, node_results=rows)


def run_mixed_worker(project, evidence, manifest, report, index):
    """Use the shipped offline boundary/owner and exact mixed lifecycle observer."""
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
    platform_name = "windows" if os.name == "nt" else "linux"
    expected_nodes = [node for node in manifest["mixed_platform"]["node_ids"]
                      if node.startswith(suite + "::")]
    reasons = manifest["mixed_platform"][platform_name]["expected_skip_reasons"]
    expected_skips = {node: reasons.get(node)
                      for node in manifest["mixed_platform"][platform_name]["expected_skip_ids"]
                      if node.startswith(suite + "::")}
    lifecycle = dict(node_ids=expected_nodes, expected_skips=expected_skips)
    command = [sys.executable, "-B", "-X", "utf8", "-c",
               runner.NETWORK_POLICY + runner.INSTALLED_IDENTITY + MIXED_PYTEST_CHILD,
               "offline", "source", str(project), json.dumps(lifecycle), "-o", "addopts=",
               "-o", "xfail_strict=true", "-o", "faulthandler_timeout=120",
               "-o", "junit_family=xunit2", "-vv", "--durations=5",
               "--junitxml", str(junit), "--basetemp", str(temporary),
               "--", str(project / suite)]
    report["command"] = command
    native_fixture = suite == MUSIC_ADAPTER_SUITE
    if native_fixture:
        report["native_fixture_before"] = mixed_native_environment(project, environment)
    failure = None
    try:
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
    except BaseException as exc:
        failure = exc
    finally:
        if native_fixture:
            try:
                report["native_fixture_after"] = mixed_native_environment(project, dict(os.environ))
                if report["native_fixture_after"] != report["native_fixture_before"]:
                    raise AssertionError("The actual mixed media inputs changed during the complete module.")
            except BaseException as exc:
                report["native_fixture_error"] = type(exc).__name__ + ": " + str(exc)
                if failure is None:
                    failure = exc
                else:
                    failure.add_note("Post-suite native verification also failed: "
                                     + report["native_fixture_error"])
    if failure is not None:
        raise failure


def run_mixed(project, evidence, manifest, control_commit, report):
    """Execute all four complete modules independently and retain each original verdict."""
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
            if suite == MUSIC_ADAPTER_SUITE:
                before = child.get("native_fixture_before")
                if (type(before) is not dict or not before
                        or child.get("native_fixture_after") != before):
                    raise AssertionError("The complete mixed music module has no stable real native fixture.")
                worker["native_fixture_before"] = before
                worker["native_fixture_after"] = child["native_fixture_after"]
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
    if (len(rows) != 4 or report["passed"] != expected["expected_passed"]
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
                or row.get("identity_before", {}).get("qualification_checkout") != manifest["qualification_checkout"]
                or row.get("identity_before", {}).get("fixture_changes") != manifest["fixture_changes"]
                or row.get("identity_before", {}).get("tracked_leaves") != manifest["tracked_leaves"]
                or row.get("identity_after") != row.get("identity_before")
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
                  totals=dict(modules=len(tested), offline_modules=len(required) - 8,
                              loopback_modules=8, passed=sum(x["passed"] for x in tested),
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
    parser.add_argument("--mixed-suite", type=int, choices=(0, 1, 2, 3))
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
                  source_only=True, python=sys.version, actual_model_qualification="NOT_RUN",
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
