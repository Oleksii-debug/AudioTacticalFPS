"""Finite source contracts for the owned, bounded setup profiler; no model work."""
from contextlib import contextmanager
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import sys
import types
from uuid import uuid4

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/profile_hymt3_setup_source.py"


@pytest.fixture
def diagnostic():
    name = "_setup_profile_contract_" + uuid4().hex
    value = types.ModuleType(name)
    value.__file__, value.__package__ = str(SCRIPT), ""
    assert name not in sys.modules
    sys.modules[name] = value
    try:
        exec(compile(SCRIPT.read_bytes(), str(SCRIPT), "exec"), value.__dict__)
        yield value
    finally:
        assert sys.modules.get(name) is value
        del sys.modules[name]


def product():
    root = Path(os.environ["HYMT3_SETUP_DIAGNOSTIC_PRODUCT"]).resolve(strict=True)
    assert (root / "scripts/ci_check.py").is_file()
    return root


def frames(raw, diagnostic):
    result = []
    for text in raw.decode("utf-8", errors="strict").splitlines():
        if text.startswith(diagnostic.PREFIX):
            result.append(json.loads(text[len(diagnostic.PREFIX):]))
    return result


def finite(diagnostic, folder, body, expected):
    folder.mkdir()
    (folder / "test_sample.py").write_text(body, encoding="utf-8")
    (folder / "pytest.ini").write_text("[pytest]\n", encoding="ascii")
    output = folder / "output"
    output.mkdir()
    with diagnostic.module(product() / "scripts/ci_check.py", diagnostic.CI_BLOB) as ci:
        code = diagnostic.child_program(ci, SCRIPT, folder,
                                        module_name="test_sample.py", expected=expected)
        # Keep the actual pinned policy and fatal-handler restoration; a
        # final public sys.getprofile observation is only a fixture report.
        outer = ("import sys\ntry:\n    exec(compile(" + repr(code)
                 + ", '<finite-required-child>', 'exec'))\nfinally:\n"
                 "    print('FINITE_PROFILE_HOOK_CLOSED=' + str(sys.getprofile() is None), flush=True)\n")
        command = [sys.executable, "-B", "-X", "utf8", "-c", outer,
                   "offline", "source", str(product()), "-c", str(folder / "pytest.ini"),
                   "--confcutdir", str(folder), "-o", "addopts=", "-o", "xfail_strict=true",
                   "-o", "faulthandler_timeout=120", "-vv",
                   "--basetemp", str(folder / "temporary"), "--", str(folder / "test_sample.py")]
        with diagnostic.relay_files(output):
            code = ci._run_test_process(command, env=diagnostic.environment(product()),
                                        cwd=folder, timeout=30)
    stdout, stderr = (output / "stdout.log").read_bytes(), (output / "stderr.log").read_bytes()
    assert len(stdout) <= diagnostic.MAX_LOG and len(stderr) <= diagnostic.MAX_LOG
    assert b"FINITE_PROFILE_HOOK_CLOSED=True" in stdout
    return code, stdout, stderr, frames(stdout, diagnostic)


def test_real_profile_owner_collects_calls_and_closes_once(diagnostic, tmp_path):
    assert sys.getprofile() is None
    owner = diagnostic.ProfileOwner()

    def observed():
        return sum(range(20))

    owner.start()
    try:
        assert sys.getprofile() is owner.profile
        assert observed() == observed() == 190
    finally:
        assert owner.close() is None
    assert owner.close() is None and sys.getprofile() is None
    entries = owner.profile.getstats()
    calls = [row for row in entries if isinstance(row.code, types.CodeType)
             and row.code.co_name == "observed"]
    assert len(calls) == 1 and calls[0].callcount == 2
    assert all(row.calls is None for row in entries)
    with pytest.raises(ValueError):
        owner.start()


def test_preexisting_and_replaced_foreign_hooks_are_not_cleared(diagnostic):
    assert sys.getprofile() is None

    def foreign(frame, event, arg):
        return None

    sys.setprofile(foreign)
    try:
        owner = diagnostic.ProfileOwner()
        with pytest.raises(ValueError):
            owner.start()
        assert owner.profile is None and sys.getprofile() is foreign
    finally:
        sys.setprofile(None)

    owner = diagnostic.ProfileOwner()
    owner.start()
    original = ValueError("original test boundary")
    try:
        sys.setprofile(foreign)
        assert owner.close(original) is original
        assert sys.getprofile() is foreign
        assert diagnostic._QUARANTINED == [owner.profile]
        assert owner.close(original) is original and sys.getprofile() is foreign
        with pytest.raises(ValueError):
            diagnostic.ProfileOwner().start()
    finally:
        # The contract owns this foreign hook too. Remove it explicitly before
        # disabling/deallocating the retained still-enabled real cProfile.
        sys.setprofile(None)
        owner.profile.disable()
        diagnostic._QUARANTINED.clear()
    assert any("Profiler ownership" in note for note in original.__notes__)


def test_disappeared_hook_and_disable_failure_preserve_first_error(diagnostic):
    owner = diagnostic.ProfileOwner()
    owner.start()
    sys.setprofile(None)
    error = owner.close()
    assert isinstance(error, RuntimeError) and sys.getprofile() is None
    assert owner.close() is error

    class Profile:
        def __init__(self, **keywords):
            self.keywords, self.closes = keywords, 0

        def __call__(self, frame, event, arg):
            return None

        def enable(self, **keywords):
            assert keywords == {"subcalls": False, "builtins": True}
            sys.setprofile(self)

        def disable(self):
            self.closes += 1
            sys.setprofile(None)
            raise OSError("finite close error")

    original = KeyboardInterrupt("original interrupt")
    owner = diagnostic.ProfileOwner(factory=Profile)
    owner.start()
    try:
        assert owner.close(original) is original
        assert owner.close(original) is original and owner.profile.closes == 1
        assert sys.getprofile() is None and owner.profile.keywords == {"subcalls": False, "builtins": True}
        assert any("Profiler disable" in note for note in original.__notes__)
    finally:
        sys.setprofile(None)


def test_summary_is_bounded_name_only_and_rejects_invalid_entries(diagnostic, tmp_path):
    def entry(code, count=1, recursive=0, own=0.1, total=0.2):
        return types.SimpleNamespace(code=code, callcount=count, reccallcount=recursive,
                                     inlinetime=own, totaltime=total)

    code = compile("def private_function():\n    return 'never retained'\n",
                   "/not-admitted/private-path.py", "exec").co_consts[0]
    rows = [entry("<built-in function nt.stat>"), entry(code)]
    rows += [entry("<built-in function finite_" + str(i) + ">", own=i + 1, total=i + 2)
             for i in range(100)]
    profile = types.SimpleNamespace(getstats=lambda: rows)
    result = diagnostic.profile_summary(profile, tmp_path)
    assert result["observed_function_entries"] == 102
    assert 0 < result["retained_function_rows"] <= 64
    assert not result["caller_maps_retained"] and not result["locals_retained"]
    assert any(row["function"] == "<built-in function nt.stat>" for row in result["rows"])
    serialized = json.dumps(result)
    assert "/not-admitted" not in serialized and "never retained" not in serialized
    for bad in (entry("finite", count=True), entry("finite", recursive=2),
                entry("finite", own=float("nan")), entry(object())):
        with pytest.raises(ValueError):
            diagnostic.profile_summary(types.SimpleNamespace(getstats=lambda: [bad]), tmp_path)
    with pytest.raises(ValueError):
        diagnostic.profile_summary(types.SimpleNamespace(getstats=lambda: [rows[0]] * 8193), tmp_path)


def test_output_caps_and_write_flush_faults_refuse_replay(diagnostic):
    output = io.StringIO()
    emitter = diagnostic.Emitter(output)
    emitter.emit({"kind": "finite"})
    assert output.getvalue().startswith("\n" + diagnostic.PREFIX)
    assert emitter.bytes == len(output.getvalue().encode("ascii"))
    for kind in ("frame", "total", "short", "flush"):
        class Stream(io.StringIO):
            writes = 0

            def write(self, text):
                self.writes += 1
                return len(text) - 1 if kind == "short" else super().write(text)

            def flush(self):
                if kind == "flush":
                    raise OSError("finite flush")

        stream = Stream()
        observed = diagnostic.Emitter(stream)
        if kind == "total":
            observed.bytes = diagnostic.MAX_OUTPUT
        value = {"body": "x" * diagnostic.MAX_FRAME} if kind == "frame" else {"kind": kind}
        with pytest.raises((ValueError, OSError)) as first:
            observed.emit(value)
        count = stream.writes
        with pytest.raises(type(first.value)) as second:
            observed.emit({"again": True})
        assert second.value is first.value and stream.writes == count


def test_exact_pytest_splice_preserves_policy_owner_and_captured_source(diagnostic, tmp_path):
    with diagnostic.module(product() / "scripts/ci_check.py", diagnostic.CI_BLOB) as ci:
        before = ci.PYTEST_CHILD
        code = diagnostic.child_program(ci, SCRIPT, tmp_path,
                                        module_name="test_sample.py", expected=1)
        assert ci.PYTEST_CHILD == before
        needle = "    status = pytest.main(sys.argv[1:], plugins=[policy])"
        start, end = before.split(needle)
        assert code.startswith("REQUIRE_ALL_COLLECTED = True\n" + start)
        assert code.endswith(end)
        assert code.count("plugins=[policy, _diag_plugin]") == 1
        assert ci.NETWORK_POLICY in code and ci.TRACEBACK_OBSERVER in code
        assert ci.SUITE_TIMEOUT_SECONDS == 600 and ci.PROCESS_LOG_LIMIT_BYTES == 16 * 1024**2
        assert "faulthandler_timeout" in code and "native_timed_watchdog='REPLACED'" in code
        for changed in (before.replace(needle, ""), before + "\n" + needle):
            with pytest.raises(ValueError):
                diagnostic.child_program(types.SimpleNamespace(PYTEST_CHILD=changed), SCRIPT, tmp_path)


def test_real_pytest_hooks_measure_all_phases_and_close_profile(diagnostic, tmp_path):
    body = """import pytest
@pytest.fixture
def value():
    yield 7
def test_a(value):
    assert value == 7
def test_b():
    assert sum(range(4)) == 6
"""
    code, stdout, stderr, rows = finite(diagnostic, tmp_path / "success", body, 2)
    assert code == 0
    assert len([row for row in rows if row["kind"] == "selection"]) == 1
    phases = [row for row in rows if row["kind"] == "phase"]
    profiles = [row for row in rows if row["kind"] == "profile"]
    assert len(phases) == 6 and len(profiles) == 2
    assert {(row["nodeid"], row["when"]) for row in phases} == {
        ("test_sample.py::test_" + name, when) for name in ("a", "b")
        for when in ("setup", "call", "teardown")}
    assert all(row["outcome"] == "passed" and row["wall_seconds"] >= 0 for row in phases)
    final = [row for row in rows if row["kind"] == "diagnostic-result"][0]
    assert final["complete"] and final["all_selected_phases_passed"]
    assert final["source332_acceptance"] == final["performance_acceptance"] == "NOT_GRANTED"
    assert b"REQUIRED_TRACEBACK_DIAGNOSTIC" in stdout and b"INTERNALERROR" not in stdout + stderr


def test_real_two_item_failure_with_late_observer_error_keeps_original_category(diagnostic, tmp_path):
    body = """from pathlib import Path
class FailedProfileOutput:
    def __init__(self, original):
        self.original = original
    def write(self, text):
        if '"kind":"profile"' in text:
            raise OSError("finite profile output failure")
        return self.original.write(text)
    def flush(self):
        self.original.flush()
def test_a(request):
    for plugin in request.config.pluginmanager.get_plugins():
        if type(plugin).__name__ == "SetupProfiler":
            plugin.emitter.output = FailedProfileOutput(plugin.emitter.output)
            break
    else:
        raise AssertionError("missing real diagnostic plugin")
    raise AssertionError("ORIGINAL_TEST_FAILURE")
def test_b():
    Path(__file__).with_name("second-reached").write_text("yes", encoding="ascii")
"""
    folder = tmp_path / "primary"
    code, stdout, stderr, rows = finite(diagnostic, folder, body, 2)
    assert code == 1 and (folder / "second-reached").read_text() == "yes"
    assert b"ORIGINAL_TEST_FAILURE" in stdout + stderr
    assert b"INTERNALERROR" not in stdout + stderr
    assert any(row["kind"] == "phase" and row["outcome"] == "failed" for row in rows)
    assert not any(row["kind"] == "diagnostic-result" and row["complete"] for row in rows)


def test_real_skip_and_keyboard_interrupt_never_complete_diagnostic(diagnostic, tmp_path):
    for name, body, expected_code in (
        ("skip", "import pytest\ndef test_a():\n    pytest.skip('finite skip')\n", 1),
        ("interrupt", "def test_a():\n    raise KeyboardInterrupt('finite ordinary interrupt')\n", 2),
    ):
        code, stdout, stderr, rows = finite(diagnostic, tmp_path / name, body, 1)
        assert code == expected_code
        final = [row for row in rows if row["kind"] == "diagnostic-result"]
        assert len(final) == 1 and not final[0]["all_selected_phases_passed"]
        assert not final[0]["complete"] or name == "skip"


def test_real_setup_teardown_errors_and_complete_selection_refusal(diagnostic, tmp_path):
    for name, body, expected, wanted in (
        ("setup", """import pytest
@pytest.fixture
def value():
    raise RuntimeError("ORIGINAL_SETUP_FAILURE")
def test_a(value):
    pass
""", 1, b"ORIGINAL_SETUP_FAILURE"),
        ("teardown", """import pytest
@pytest.fixture
def value():
    yield 1
    raise RuntimeError("ORIGINAL_TEARDOWN_FAILURE")
def test_a(value):
    assert value == 1
""", 1, b"ORIGINAL_TEARDOWN_FAILURE"),
        ("selection", """from pathlib import Path
def test_a():
    Path(__file__).with_name("body-entered").write_text("no")
""", 2, b"The exact complete selected setup module is required"),
    ):
        folder = tmp_path / name
        code, stdout, stderr, rows = finite(diagnostic, folder, body, expected)
        assert code != 0 and wanted in stdout + stderr
        assert not any(row["kind"] == "diagnostic-result"
                       and row["all_selected_phases_passed"] for row in rows)
        if name == "selection":
            assert not (folder / "body-entered").exists()


def test_actual_source_identity_and_scoped_loader_refuse_changed_bytes(diagnostic, tmp_path):
    control = SCRIPT.parents[1]
    before = diagnostic.source_identity(product(), control)
    assert before["product"] == diagnostic.PRODUCT and before["source"] == diagnostic.SOURCE
    assert before["inputs"]["product/" + diagnostic.MODULE]["git_blob"] == diagnostic.TEST_BLOB
    assert before["python"] == [3, 11, 18] and before["pytest"] == "9.0.2"
    original = b"VALUE = 11\n"
    path = tmp_path / "owned.py"
    path.write_bytes(original)
    names = set(sys.modules)
    with diagnostic.module(path, diagnostic.blob(original)) as value:
        assert value.VALUE == 11 and value.__name__ in sys.modules
    assert set(sys.modules) == names
    path.write_bytes(b"raise AssertionError('must not execute')\n")
    with pytest.raises(ValueError, match="exact diagnostic source"):
        with diagnostic.module(path, diagnostic.blob(original)):
            raise AssertionError("unexpected module entry")
    assert set(sys.modules) == names

    repository = tmp_path / "source"
    repository.mkdir()
    import subprocess
    def command(*args):
        result = subprocess.run(["git", "--no-replace-objects", "-C", str(repository), *args],
                                capture_output=True, timeout=15, check=False)
        assert result.returncode == 0, result.stderr.decode("utf-8", errors="replace")
    command("init")
    (repository / "src").mkdir()
    tracked = repository / "src/owned.py"
    tracked.write_text("VALUE = 1\n", encoding="ascii")
    (repository / ".gitignore").write_text("*.pyc\n", encoding="ascii")
    command("add", "src/owned.py", ".gitignore")
    command("-c", "user.name=Finite source fixture", "-c", "user.email=fixture@example.invalid",
            "commit", "-m", "Finite source identity")
    diagnostic.clean_source(repository)
    for path, payload in ((tracked, b"VALUE = 2\n"),
                          (repository / "src/new.py", b"VALUE = 3\n"),
                          (repository / "src/hidden.pyc", b"INERT NOT PYTHON BYTECODE")):
        old = path.read_bytes() if path.exists() else None
        path.write_bytes(payload)
        try:
            with pytest.raises(ValueError):
                diagnostic.clean_source(repository)
        finally:
            if old is None:
                path.unlink()
            else:
                path.write_bytes(old)
        diagnostic.clean_source(repository)


def test_original_junit_bounds_create_only_writer_and_first_reader_error(diagnostic, tmp_path, monkeypatch):
    path = tmp_path / "junit.xml"
    assert diagnostic.junit_original(path, 1) == {"status": "ABSENT", "complete": False}
    raw = b'<testsuites><testsuite errors="0" failures="0" skipped="0"><testcase name="one"/></testsuite></testsuites>'
    path.write_bytes(raw)
    result = diagnostic.junit_original(path, 1)
    assert result["complete"] and result["original"]["body"].encode() == raw
    assert result["original"]["sha256"] == sha256(raw).hexdigest()
    assert not diagnostic.junit_original(path, 2)["complete"]
    saved = tmp_path / "original.json"
    diagnostic.save(saved, {"finite": True})
    original = saved.read_bytes()
    with pytest.raises(FileExistsError):
        diagnostic.save(saved, {"replacement": True})
    assert saved.read_bytes() == original
    oversized = tmp_path / "oversized"
    oversized.write_bytes(b"x" * 9)
    with pytest.raises(ValueError):
        diagnostic.read(oversized, 8)
    first = OSError("original read failure")

    class Stream:
        closes = 0
        def read(self, count):
            raise first
        def close(self):
            self.closes += 1
            raise OSError("secondary close failure")

    stream = Stream()
    # Only the diagnostic's reader seam changes. No product callable or file
    # durability primitive is patched by these source contracts.
    class FakePath:
        def __init__(self, path):
            pass
        def open(self, mode):
            assert mode == "rb"
            return stream

    with monkeypatch.context() as patch:
        patch.setattr(diagnostic, "Path", FakePath)
        with pytest.raises(OSError) as result:
            diagnostic.read("finite", 8)
    assert result.value is first and stream.closes == 1
    assert any("Original reader close" in note for note in first.__notes__)
