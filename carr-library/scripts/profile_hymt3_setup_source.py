"""Bounded source-only cProfile observation of the unchanged whole Hy3 setup module.

No product callable is replaced. These diagnostic timings include profiler
overhead and do not admit product performance, source332, installation or native
translation. The existing source owner, offline policy and 600/120 limits stay
unchanged.
"""
import argparse
from contextlib import contextmanager
import cProfile
from hashlib import sha1, sha256
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import sys
import sysconfig
import subprocess
import xml.etree.ElementTree as ET
import time
import types
from uuid import uuid4

import pytest

PRODUCT = "5d0377af260636a2e6ab9580d6d26c1a7a4d056c"
TREE = "e49317e09374846497ce76060e9863627b54753d"
SOURCE = "ff704b4d98a73a0921bae0ec7708821c21641ca1"
CI_BLOB = "67fe07711fbac9685945ef806ec3abab2b3bad39"
SETUP_BLOB = "2cddfca4982d3781a48c0926375db2afe8098f45"
TEST_BLOB = "1c67a652b59dc92ca55f3d32b7788ffa22c39202"
MODULE = "tests/assistant/test_translation_hymt3_setup.py"
EXPECTED = 61
MAX_ENTRIES = 8192
MAX_ROWS = 64
MAX_FRAME = 48 * 1024
MAX_OUTPUT = 2 * 1024**2
MAX_NODE = 512
PREFIX = "HYMT3_SETUP_PROFILE "
# A replaced foreign hook is never cleared by deleting our still-enabled
# profiler object. Keep at most one such object alive until this child exits.
_QUARANTINED = []


def require(value, message):
    if not value:
        raise ValueError(message)


def retain(first, later, label):
    if first is None:
        return later
    if later is not first:
        try:
            first.add_note(label + ": " + type(later).__name__)
        except BaseException:
            pass
    return first


def blob(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def line(value):
    return "\n" + PREFIX + json.dumps(value, ensure_ascii=True, sort_keys=True,
                               separators=(",", ":"), allow_nan=False) + "\n"


class Emitter:
    def __init__(self, output=None):
        self.output = sys.stdout if output is None else output
        self.bytes = 0
        self.failed = None

    def emit(self, value):
        if self.failed is not None:
            raise self.failed
        try:
            text = line(value)
            size = len(text.encode("ascii"))
            require(size <= MAX_FRAME and self.bytes + size <= MAX_OUTPUT,
                    "The fixed diagnostic output allowance is exhausted.")
            self.bytes += size  # A partial write never authorizes replay.
            require(self.output.write(text) == len(text), "Incomplete diagnostic output.")
            self.output.flush()
        except BaseException as error:
            self.failed = error
            raise


class ProfileOwner:
    def __init__(self, factory=cProfile.Profile):
        self.factory, self.profile = factory, None
        self.started = False
        self.closed = False
        self.final = None

    def start(self):
        require(not self.closed and self.profile is None and sys.getprofile() is None and not _QUARANTINED,
                "The diagnostic must not replace another profile hook.")
        self.profile = self.factory(subcalls=False, builtins=True)
        self.profile.enable(subcalls=False, builtins=True)
        self.started = True
        require(sys.getprofile() is self.profile, "The diagnostic profile did not become the owned hook.")

    def close(self, first=None):
        if self.closed:
            return retain(first, self.final, "Profiler prior close") if self.final is not None else first
        current = sys.getprofile()
        if self.profile is None:
            self.closed, self.final = True, first
            return first
        if current is not self.profile and current is not None:
            # _lsprof deallocation clears the current thread hook when its
            # enabled flag remains set. Do not destroy that object here.
            if not _QUARANTINED:
                _QUARANTINED.append(self.profile)
            first = retain(first, RuntimeError("A foreign hook replaced the owned profiler."),
                           "Profiler ownership")
        else:
            if self.started and current is None:
                first = retain(first, RuntimeError("The owned profiler hook disappeared."),
                               "Profiler ownership")
            try:
                self.profile.disable()
            except BaseException as error:
                first = retain(first, error, "Profiler disable")
            if sys.getprofile() is not None:
                if not _QUARANTINED:
                    _QUARANTINED.append(self.profile)
                first = retain(first, RuntimeError("The diagnostic profile hook is still active."),
                               "Profiler final hook")
        self.started = False
        self.closed, self.final = True, first
        return first


def _site(code, source_root, libraries):
    if isinstance(code, str):
        require(len(code) <= 512 and code.isascii(), "A builtin profile label exceeds its bound.")
        return "builtin", 0, re.sub(r" at 0x[0-9a-fA-F]+", "", code)
    require(isinstance(code, types.CodeType), "An unexpected profile code entry was returned.")
    require(type(code.co_name) is str and len(code.co_name) <= 128,
            "A profile function name exceeds its bound.")
    path = Path(code.co_filename)
    if path.is_absolute():
        for label, root in (("source", source_root), *libraries):
            try:
                relative = path.relative_to(root).as_posix()
            except ValueError:
                continue
            require(len(relative) <= 384 and ".." not in Path(relative).parts,
                    "A relative profiler module exceeds its bound.")
            return label + ":" + relative, code.co_firstlineno, code.co_name
        # No arbitrary absolute file path is retained.
        return "unmapped", code.co_firstlineno, code.co_name
    frozen = code.co_filename
    if not re.fullmatch(r"<(?:frozen [A-Za-z0-9_.]+|string)>", frozen):
        frozen = "generated-or-relative"
    return frozen, code.co_firstlineno, code.co_name


def profile_summary(profile, source_root, libraries=()):
    entries = profile.getstats()
    require(type(entries) is list and len(entries) <= MAX_ENTRIES,
            "The profiler function inventory exceeded its fixed bound.")
    rows = []
    for index, entry in enumerate(entries):
        count, recursive = entry.callcount, entry.reccallcount
        own, total = entry.inlinetime, entry.totaltime
        require(type(count) is int and type(recursive) is int and 0 <= recursive <= count
                and all(type(number) in (int, float) and math.isfinite(number) and number >= 0
                        for number in (own, total)),
                "The profiler returned invalid bounded call/time fields.")
        module, first_line, function = _site(entry.code, source_root, libraries)
        rows.append(dict(slot=index, module=module, line=first_line, function=function,
            primitive_calls=count - recursive, total_calls=count,
            self_seconds=own, inclusive_seconds=total))
    ordering = lambda row: (row["module"], row["function"], row["line"], row["slot"])
    own = sorted(rows, key=lambda row: (-row["self_seconds"], ordering(row)))[:20]
    total = sorted(rows, key=lambda row: (-row["inclusive_seconds"], ordering(row)))[:20]
    wanted_files = ("translation_hymt3_setup.py", "translation_hymt3_assets.py",
                    "operations/broker.py", "operations/_state.py", "audio/jobs.py")
    wanted_names = {"__call__", "checked_directory", "_windows_drive_type", "regular_file",
                    "read_json", "limits", "_prepare_files", "_register_pair", "_write_stream",
                    "checkpoint", "release", "snapshot", "hash_reader"}
    interesting = [row for row in rows if (
        row["module"].endswith(wanted_files) and row["function"] in wanted_names
        or row["module"] == "builtin" and any(
            value in row["function"] for value in ("nt.stat", "nt.lstat", "fsync", "_getfinalpathname")))]
    selected = {row["slot"]: row for row in own + total + sorted(
        interesting, key=lambda row: (-row["inclusive_seconds"], ordering(row)))[:24]}
    require(len(selected) <= MAX_ROWS, "The selected profile rows exceed their fixed bound.")
    return dict(observed_function_entries=len(rows), retained_function_rows=len(selected),
        total_recorded_self_seconds=sum(row["self_seconds"] for row in rows),
        rows=sorted(selected.values(), key=ordering),
        selection="UNION_TOP20_SELF_TOP20_INCLUSIVE_TOP24_FIXED_INTEREST",
        caller_maps_retained=False, locals_retained=False,
        timing_scope="MAIN_THREAD_INCLUSIVE_DIAGNOSTIC_WITH_PROFILER_OVERHEAD")


class SetupProfiler:
    def __init__(self, source_root, *, module=MODULE, expected=EXPECTED, emitter=None,
                 owner_factory=ProfileOwner):
        self.root = Path(source_root).absolute()
        self.module, self.expected = module, expected
        self.emitter = Emitter() if emitter is None else emitter
        self.owner_factory = owner_factory
        self.selected, self.phases, self.profiles = (), {}, {}
        self.errors = []
        self.owner = None
        roots = [("stdlib", Path(sysconfig.get_path("stdlib")).absolute()),
                 ("site", Path(sysconfig.get_path("purelib")).absolute())]
        # Prefer the more-specific path so site packages are not called stdlib.
        self.libraries = tuple(sorted(roots, key=lambda row: -len(row[1].parts)))

    def _error(self, error):
        if len(self.errors) < 16:
            self.errors.append(type(error).__name__)

    def _emit(self, value):
        try:
            self.emitter.emit(value)
        except BaseException as error:
            self._error(error)
            return error
        return None

    def pytest_collection_finish(self, session):
        selected = tuple(item.nodeid for item in session.items)
        require(len(selected) == self.expected and len(set(selected)) == self.expected
                and all(type(node) is str and len(node) <= MAX_NODE
                        and node.startswith(self.module + "::") for node in selected),
                "The exact complete selected setup module is required.")
        self.selected = selected
        failure = self._emit(dict(kind="selection", nodes=list(selected),
            complete_module=True, expected_cases=self.expected,
            source_acceptance="NOT_GRANTED", native="NOT_RUN"))
        if failure is not None:
            raise failure

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_protocol(self, item):
        require(item.nodeid in self.selected and self.owner is None,
                "The profiler requires one exact sequential selected test.")
        owner = self.owner_factory()
        self.owner = owner
        first, result, escaped = None, None, None
        began = time.perf_counter()
        try:
            owner.start()
            result = yield
        except BaseException as error:
            first = escaped = error
        finally:
            try:
                first = owner.close(first)
            except BaseException as error:
                first = retain(first, error, "Profiler close")
            self.owner = None
            if first is None:
                try:
                    summary = profile_summary(owner.profile, self.root, self.libraries)
                    self.profiles[item.nodeid] = summary
                    failure = self._emit(dict(kind="profile", nodeid=item.nodeid,
                        observed_wall_seconds=time.perf_counter() - began, **summary))
                    if failure is not None:
                        first = failure
                except BaseException as error:
                    first = retain(first, error, "Profiler summary")
            if first is not None:
                self._error(first)
        if escaped is not None:
            raise first.with_traceback(first.__traceback__)
        # Pytest has already retained the original test phase outcomes. A
        # later profiler/output error is secondary and fails sessionfinish;
        # it does not replace those outcomes with a pytest internal error.
        return result

    def pytest_runtest_logreport(self, report):
        if type(report) is not pytest.TestReport:
            return
        require(report.nodeid in self.selected and report.when in ("setup", "call", "teardown")
                and report.outcome in ("passed", "failed", "skipped")
                and type(report.duration) in (int, float) and math.isfinite(report.duration)
                and report.duration >= 0,
                "The diagnostic received an unexpected original pytest report.")
        key = (report.nodeid, report.when)
        require(key not in self.phases, "A diagnostic phase was reported twice.")
        self.phases[key] = report.outcome
        # Pinned pytest9.0.2 dispatches logreport after its capture wrapper
        # suspends capture. Public hook output is retained immediately.
        self._emit(dict(kind="phase", nodeid=report.nodeid, when=report.when,
                        outcome=report.outcome, wall_seconds=report.duration))

    def pytest_sessionfinish(self, session, exitstatus):
        expected = {(node, phase) for node in self.selected
                    for phase in ("setup", "call", "teardown")}
        complete = (len(self.selected) == self.expected and set(self.phases) == expected
                    and set(self.profiles) == set(self.selected) and not self.errors
                    and self.owner is None and not _QUARANTINED)
        all_passed = complete and all(value == "passed" for value in self.phases.values())
        failure = self._emit(dict(kind="diagnostic-result", complete=complete,
            actual_exitstatus=int(exitstatus), all_selected_phases_passed=all_passed,
            completed_profile_count=len(self.profiles), phase_count=len(self.phases),
            diagnostic_errors=list(self.errors), source332_acceptance="NOT_GRANTED",
            performance_acceptance="NOT_GRANTED", model_or_application_build="NOT_RUN"))
        if (not complete or not all_passed or failure is not None) and session.exitstatus == pytest.ExitCode.OK:
            session.exitstatus = pytest.ExitCode.TESTS_FAILED


SCRIPT_RELATIVE = "scripts/profile_hymt3_setup_source.py"
CONTRACT_RELATIVE = "tests/packaging/test_hymt3_setup_source_diagnostic.py"
CONTRACTS = 12
MAX_FILE = 2 * 1024**2
MAX_LOG = 16 * 1024**2


def read(path, maximum=MAX_FILE):
    stream, first, raw = None, None, None
    try:
        stream = Path(path).open("rb")
        raw = stream.read(maximum + 1)
        require(len(raw) <= maximum, "The fixed original file bound was exceeded.")
    except BaseException as error:
        first = error
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as error:
                first = retain(first, error, "Original reader close")
    if first is not None:
        raise first
    return raw


def identity(raw):
    return dict(bytes=len(raw), sha256=sha256(raw).hexdigest(), git_blob=blob(raw))


@contextmanager
def module(path, expected):
    path = Path(path).resolve(strict=True)
    raw = read(path)
    require(blob(raw) == expected, "The exact diagnostic source module is required.")
    name = "_hymt3_setup_diagnostic_" + uuid4().hex
    require(name not in sys.modules, "The private diagnostic module name is occupied.")
    value = types.ModuleType(name)
    value.__file__, value.__package__ = str(path), ""
    first = None
    sys.modules[name] = value
    try:
        exec(compile(raw, str(path), "exec"), value.__dict__)
        yield value
    except BaseException as error:
        first = error
    finally:
        try:
            require(sys.modules.get(name) is value, "The private diagnostic module was replaced.")
            del sys.modules[name]
            require(read(path) == raw, "The diagnostic source changed during use.")
        except BaseException as error:
            first = retain(first, error, "Diagnostic module close")
    if first is not None:
        raise first


def child_program(ci, observer_path, root, *, module_name=MODULE, expected=EXPECTED):
    """One checked insertion; all original policy/owner/watchdog code is exact."""
    original = ci.PYTEST_CHILD
    needle = "    status = pytest.main(sys.argv[1:], plugins=[policy])"
    require(original.count(needle) == 1, "The exact reviewed pytest call is required.")
    path = Path(observer_path).resolve(strict=True)
    raw = read(path)
    bootstrap = (
        "    import types as _diag_types, hashlib as _diag_hash, pathlib as _diag_path\n"
        "    _diag_path_value = _diag_path.Path(" + repr(str(path)) + ")\n"
        "    _diag_stream, _diag_first, _diag_raw = None, None, None\n"
        "    try:\n"
        "        _diag_stream = _diag_path_value.open('rb')\n"
        "        _diag_raw = _diag_stream.read(2097153)\n"
        "    except BaseException as _diag_error:\n"
        "        _diag_first = _diag_error\n"
        "    finally:\n"
        "        if _diag_stream is not None:\n"
        "            try:\n"
        "                _diag_stream.close()\n"
        "            except BaseException as _diag_error:\n"
        "                if _diag_first is None:\n"
        "                    _diag_first = _diag_error\n"
        "                else:\n"
        "                    _diag_first.add_note('Diagnostic bootstrap close: ' + type(_diag_error).__name__)\n"
        "    if _diag_first is not None:\n"
        "        raise _diag_first\n"
        "    if len(_diag_raw) > 2097152 or _diag_hash.sha256(_diag_raw).hexdigest() != "
        + repr(sha256(raw).hexdigest()) + ":\n"
        "        raise RuntimeError('Diagnostic child source identity differs')\n"
        "    _diag_space = {'__file__': str(_diag_path_value), '__name__': '_diagnostic_bootstrap'}\n"
        "    exec(compile(_diag_raw, str(_diag_path_value), 'exec'), _diag_space)\n"
        "    with _diag_space['module'](_diag_path_value, " + repr(blob(raw)) + ") as _diag:\n"
        "        _diag_plugin = _diag.SetupProfiler(" + repr(str(Path(root).resolve(strict=True)))
        + ", module=" + repr(module_name) + ", expected=" + repr(expected) + ")\n"
        "        status = pytest.main(sys.argv[1:], plugins=[policy, _diag_plugin])"
    )
    return "REQUIRE_ALL_COLLECTED = True\n" + original.replace(needle, bootstrap)


def environment(project):
    env = dict(os.environ)
    for key in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH", "CARR_CI_ALLOW_LOOPBACK"):
        env.pop(key, None)
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["HYMT3_SETUP_DIAGNOSTIC_PRODUCT"] = str(project)
    env["PYTHONUTF8"] = "1"
    env["PYTHONPATH"] = os.pathsep.join((str(project / "src"), str(project)))
    env.update(ORT_DISABLE_TELEMETRY="1", HF_HUB_DISABLE_TELEMETRY="1",
               HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", DO_NOT_TRACK="1")
    return env


def git(project, *arguments):
    result = subprocess.run(["git", "--no-replace-objects", "-C", str(project), *arguments],
                            capture_output=True, timeout=15, check=False)
    require(result.returncode == 0 and len(result.stdout) <= 65536 and len(result.stderr) <= 65536,
            "The bounded read-only source identity command failed.")
    return result.stdout.decode("utf-8", errors="strict").strip()


CHECKED = ("src", "bootstrap", "scripts", "tests", "packaging", "pyproject.toml",
           "docs/reference/kx47/studio-fixture")


def clean_source(project):
    git(project, "diff", "--exit-code", "HEAD", "--", *CHECKED)
    require(not git(project, "status", "--porcelain=v1", "--untracked-files=all",
                    "--ignored=matching", "--", *CHECKED),
            "Executable source contains changed, untracked or ignored files.")


def source_identity(project, control):
    require(sys.version_info[:3] == (3, 11, 18) and pytest.__version__ == "9.0.2",
            "The diagnostic requires the original CPython 3.11.18 / pytest 9.0.2 environment.")
    require(git(project, "rev-parse", "HEAD") == PRODUCT
            and git(project, "rev-parse", "HEAD^{tree}") == TREE
            and git(project, "rev-parse", "HEAD:carr-library/src") == SOURCE,
            "The exact clean corrected product checkout is required.")
    clean_source(project)
    clean_source(control)
    pins = (("scripts/ci_check.py", CI_BLOB),
            ("src/carr_library/assistant/translation_hymt3_setup.py", SETUP_BLOB),
            (MODULE, TEST_BLOB))
    original = {}
    for relative, expected in pins:
        raw = read(project / relative)
        require(blob(raw) == expected, "An unchanged diagnostic product input differs: " + relative)
        original["product/" + relative] = identity(raw)
    for relative in (SCRIPT_RELATIVE, CONTRACT_RELATIVE):
        raw = read(control / relative)
        stored = git(control, "rev-parse", "HEAD:carr-library/" + relative)
        require(blob(raw) == stored, "The diagnostic control input differs from its Git commit.")
        original["control/" + relative] = identity(raw)
    return dict(product=PRODUCT, tree=TREE, source=SOURCE,
                control_head=git(control, "rev-parse", "HEAD"),
                control_tree=git(control, "rev-parse", "HEAD^{tree}"),
                python=list(sys.version_info[:3]), pytest=pytest.__version__, inputs=original)


def save(path, value):
    raw = (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("ascii")
    require(len(raw) <= MAX_FILE, "The diagnostic JSON original exceeds its bound.")
    stream, first = None, None
    try:
        stream = Path(path).open("xb")
        require(stream.write(raw) == len(raw), "The diagnostic original was not completely written.")
        stream.flush()
        os.fsync(stream.fileno())
    except BaseException as error:
        first = error
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as error:
                first = retain(first, error, "Diagnostic writer close")
    if first is not None:
        raise first
    require(read(path) == raw, "The diagnostic original readback differs.")


@contextmanager
def relay_files(directory):
    """Retain the exact existing owner's post-settlement relay, without wrapping its APIs."""
    streams, saved, first = [], [], None
    try:
        sys.stdout.flush()
        sys.stderr.flush()
        for descriptor, name in ((1, "stdout.log"), (2, "stderr.log")):
            stream = (directory / name).open("xb")
            streams.append(stream)
            saved.append((descriptor, os.dup(descriptor)))
            os.dup2(stream.fileno(), descriptor)
        yield
    except BaseException as error:
        first = error
    finally:
        for target, previous in reversed(saved):
            try:
                os.dup2(previous, target)
            except BaseException as error:
                first = retain(first, error, "Original relay descriptor restoration")
            try:
                os.close(previous)
            except BaseException as error:
                first = retain(first, error, "Original relay descriptor close")
        for stream in reversed(streams):
            try:
                stream.flush()
                os.fsync(stream.fileno())
            except BaseException as error:
                first = retain(first, error, "Original relay flush")
            try:
                stream.close()
            except BaseException as error:
                first = retain(first, error, "Original relay file close")
    if first is not None:
        raise first


def junit_original(path, expected):
    if not path.exists():
        return dict(status="ABSENT", complete=False)
    raw = read(path)
    text = raw.decode("utf-8", errors="strict")
    root = ET.fromstring(raw)
    suites = [root] if root.tag == "testsuite" else list(root) if root.tag == "testsuites" else []
    require(suites and all(s.tag == "testsuite" for s in suites), "Unexpected diagnostic JUnit structure.")
    cases = [case for suite in suites for case in suite.findall("testcase")]
    clean = all(int(s.attrib[key]) == 0 for s in suites for key in ("errors", "failures", "skipped"))
    clean = clean and not any(row.tag in ("error", "failure", "skipped") for row in root.iter())
    return dict(status="PRESENT", complete=len(cases) == expected and clean,
                cases=len(cases), original=dict(encoding="utf8", body=text, **identity(raw)))


def run(project, evidence, phase):
    project, control = Path(project).resolve(strict=True), Path(__file__).resolve(strict=True).parents[1]
    output = Path(evidence).absolute() / phase
    require(phase in ("contracts", "diagnostic"), "Unknown diagnostic phase.")
    require(not output.exists() and not output.is_relative_to(project)
            and not output.is_relative_to(control), "Diagnostic outputs must be fresh and outside both checkouts.")
    output.mkdir(parents=True)
    before, after, first, returncode = None, None, None, None
    process = dict(schema="hymt3-setup-diagnostic-process/1", phase=phase,
        owner_blob=CI_BLOB, suite_seconds=600, traceback_requested_seconds=120,
        network="offline", process_start_attempted=False, owner_returned=False,
        source332_acceptance="NOT_GRANTED", model_or_application_build="NOT_RUN")
    started = time.monotonic()
    junit = dict(status="ABSENT", complete=False)
    originals = {}
    try:
        before = source_identity(project, control)
        save(output / "source-before.json", before)
        with module(project / "scripts/ci_check.py", CI_BLOB) as ci:
            require(ci.SUITE_TIMEOUT_SECONDS == 600 and ci.PROCESS_LOG_LIMIT_BYTES == MAX_LOG,
                    "The original owner budgets changed.")
            selected = project / MODULE if phase == "diagnostic" else control / CONTRACT_RELATIVE
            code = child_program(ci, Path(__file__), project) if phase == "diagnostic" else (
                "REQUIRE_ALL_COLLECTED = True\n" + ci.PYTEST_CHILD)
            command = [sys.executable, "-B", "-X", "utf8", "-c", code, "offline", "source", str(project),
                "-c", str(project / "pyproject.toml"), "--confcutdir", str(project),
                "-o", "addopts=", "-o", "xfail_strict=true", "-o", "faulthandler_timeout=120",
                "-vv", "--durations=61", "--junitxml", str(output / "junit.xml"),
                "--basetemp", str(output / "pytest"), "--", str(selected)]
            process["command_sha256"] = sha256(json.dumps(command, ensure_ascii=True).encode("ascii")).hexdigest()
            process["selected_module"] = str(selected.relative_to(project if phase == "diagnostic" else control))
            with relay_files(output):
                process["process_start_attempted"] = True
                returncode = ci._run_test_process(command, env=environment(project), cwd=project, timeout=600)
                process["owner_returned"] = True
                process["owned_family_settled"] = True
                require(returncode == 0, "The unchanged required test owner returned a failing status.")
    except BaseException as error:
        first = error
    finally:
        process["returncode"], process["elapsed_seconds"] = returncode, time.monotonic() - started
        process["error"] = None if first is None else dict(type=type(first).__name__, message=str(first)[:4096])
        try:
            after = source_identity(project, control)
            save(output / "source-after.json", after)
            require(before is not None and before == after, "The diagnostic before/after source identity differs.")
        except BaseException as error:
            first = retain(first, error, "Diagnostic source re-admission")
        try:
            junit = junit_original(output / "junit.xml", EXPECTED if phase == "diagnostic" else CONTRACTS)
            require(junit["complete"], "The complete diagnostic JUnit result is absent or failed.")
        except BaseException as error:
            first = retain(first, error, "Diagnostic JUnit")
        for name in ("stdout.log", "stderr.log"):
            path = output / name
            try:
                if not path.exists():
                    path.touch(exist_ok=False)
                raw = read(path, MAX_LOG)
                raw.decode("utf-8", errors="strict")
                originals[name] = identity(raw)
                target = 1 if name == "stdout.log" else 2
                view = memoryview(raw)
                while view:
                    count = os.write(target, view)
                    require(count > 0, "The retained diagnostic log relay made no progress.")
                    view = view[count:]
            except BaseException as error:
                first = retain(first, error, "Retained diagnostic log")
        result = dict(schema="hymt3-setup-diagnostic-result/1", phase=phase,
            status="OBSERVATION_COMPLETED" if first is None else "FAIL",
            error=None if first is None else dict(type=type(first).__name__, message=str(first)[:4096],
                                                 notes=list(getattr(first, "__notes__", ()))),
            junit=junit, originals=originals, before=before, after=after,
            timing_scope="INSTRUMENTED_MAIN_THREAD_ONLY_NOT_A_PERFORMANCE_OR_SOURCE_ACCEPTANCE",
            source332_acceptance="NOT_GRANTED", model_or_application_build="NOT_RUN")
        for name, value in (("process.json", process), ("result.json", result)):
            try:
                save(output / name, value)
            except BaseException as error:
                first = retain(first, error, "Diagnostic final original")
    if first is not None:
        raise first
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--evidence", required=True)
    parser.add_argument("--phase", choices=("contracts", "diagnostic"), required=True)
    args = parser.parse_args()
    run(args.project, args.evidence, args.phase)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
