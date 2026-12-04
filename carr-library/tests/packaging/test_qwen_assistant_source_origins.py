"""Real Windows Git/file admission for loaded Qwen qualifier source modules.

These contracts run in the Windows qualification source phase. They import only
the stdlib controller, create temporary local Git data and execute no model.
"""
from hashlib import sha256
import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest


SCRIPT = (Path(__file__).resolve().parents[2] / "scripts" / "qualification" /
          "res09" / "qualify_qwen_assistant.py")
SPEC = importlib.util.spec_from_file_location("qwen_assistant_origin_contract", SCRIPT)
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)

EMPTY_BLOB = "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391"
MAX_BYTES = 4 * 1024**2
UI_INIT = "carr-library/src/carr_library/ui/__init__.py"
GRID_INIT = "carr-library/src/carr_library/ui/_vendor/wx_grid/__init__.py"
EMPTY_MODULE = "carr-library/src/carr_library/empty.py"
EMPTY_TOOL = "carr-library/scripts/empty-tool.py"
ORDINARY = "carr-library/src/carr_library/ordinary.py"
NONEMPTY_INIT = "carr-library/src/carr_library/nonempty/__init__.py"


@pytest.fixture
def checkout(tmp_path):
    assert sys.platform == "win32", "These contracts exercise the Windows-only qualifier."
    root = tmp_path / "application"
    root.mkdir()
    root = root.resolve(strict=True)
    program = shutil.which("git")
    assert program and Path(program).is_absolute()

    def git(*arguments):
        return subprocess.check_output(
            [program, "--no-replace-objects", "-C", str(root), *arguments],
            stderr=subprocess.STDOUT, timeout=20)

    def write(relative, raw):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        return path

    git("-c", "init.defaultBranch=main", "init", "-q")
    git("config", "core.autocrlf", "false")
    for relative in (UI_INIT, GRID_INIT, EMPTY_MODULE, EMPTY_TOOL):
        write(relative, b"")
    for relative in (ORDINARY, NONEMPTY_INIT):
        write(relative, b"VALUE = 1\n")

    def commit():
        git("add", ".")
        git("-c", "user.name=Qualifier origin fixture",
            "-c", "user.email=origin@example.invalid",
            "-c", "commit.gpgsign=false", "commit", "-q", "-m",
            "Exact synthetic source bytes")
        return git("rev-parse", "HEAD").decode("ascii").strip()

    head = commit()
    return SimpleNamespace(root=root, head=head, git=git, write=write, commit=commit)


def one_origin(checkout, monkeypatch, name, relative, *, package):
    path = (checkout.root / relative).resolve(strict=True)
    fields = {"__file__": str(path)}
    if package:
        fields["__path__"] = [str(path.parent)]
    monkeypatch.setattr(probe, "APP", checkout.head)
    monkeypatch.setattr(probe, "sys", SimpleNamespace(modules={
        name: SimpleNamespace(**fields)}))
    return probe.module_origins(SimpleNamespace(application=checkout.root))


@pytest.mark.parametrize("name,relative", [
    ("carr_library.ui", UI_INIT),
    ("carr_library.ui._vendor.wx_grid", GRID_INIT),
])
def test_actual_origin_audit_accepts_committed_empty_package_initializers(
        checkout, monkeypatch, name, relative):
    assert checkout.git("rev-parse", checkout.head + ":" + relative).decode().strip() == EMPTY_BLOB
    result = one_origin(checkout, monkeypatch, name, relative, package=True)
    assert result == {name: {"blob": EMPTY_BLOB, "bytes": 0,
                            "sha256": sha256(b"").hexdigest()}}


@pytest.mark.parametrize("relative", [UI_INIT, GRID_INIT, EMPTY_MODULE, EMPTY_TOOL])
def test_default_bound_keeps_every_empty_source_refused(checkout, relative):
    with pytest.raises(AssertionError, match="Source member exceeds its bound"):
        probe.bound(checkout.root, checkout.head, relative)


@pytest.mark.parametrize("relative", [EMPTY_MODULE, EMPTY_TOOL])
def test_initializer_allowance_never_admits_an_empty_ordinary_member(checkout, relative):
    with pytest.raises(AssertionError, match="Source member exceeds its bound"):
        probe.bound(checkout.root, checkout.head, relative,
                    allow_empty_package_initializer=True)


def test_module_origin_does_not_opt_an_ordinary_module_into_empty_admission(
        checkout, monkeypatch):
    with pytest.raises(AssertionError, match="Source member exceeds its bound"):
        one_origin(checkout, monkeypatch, "carr_library.empty", EMPTY_MODULE, package=False)


def test_initializer_filename_without_package_metadata_remains_refused(
        checkout, monkeypatch):
    with pytest.raises(AssertionError, match="Source member exceeds its bound"):
        one_origin(checkout, monkeypatch, "carr_library.ui.__init__", UI_INIT, package=False)


def test_nonempty_default_bound_keeps_exact_git_blob_and_digest(checkout):
    expected = checkout.git("rev-parse", checkout.head + ":" + ORDINARY).decode().strip()
    result = probe.bound(checkout.root, checkout.head, ORDINARY, expected)
    assert result == {"blob": expected, "bytes": len(b"VALUE = 1\n"),
                      "sha256": sha256(b"VALUE = 1\n").hexdigest()}


@pytest.mark.parametrize("relative,replacement", [
    (UI_INIT, b"# changed after the source commit\n"),
    (NONEMPTY_INIT, b""),
    (ORDINARY, b"VALUE = 2\n"),
])
def test_initializer_allowance_cannot_admit_changed_committed_bytes(
        checkout, relative, replacement):
    checkout.write(relative, replacement)
    with pytest.raises(AssertionError, match="Committed source member differs"):
        probe.bound(checkout.root, checkout.head, relative,
                    allow_empty_package_initializer=True)


def test_empty_initializer_must_exist_in_the_actual_commit(checkout):
    relative = "carr-library/src/carr_library/untracked/__init__.py"
    checkout.write(relative, b"")
    with pytest.raises(subprocess.CalledProcessError):
        probe.bound(checkout.root, checkout.head, relative,
                    allow_empty_package_initializer=True)


def test_empty_initializer_still_rejects_a_mismatched_expected_blob(checkout):
    with pytest.raises(AssertionError, match="Committed source member differs"):
        probe.bound(checkout.root, checkout.head, UI_INIT, "0" * 40,
                    allow_empty_package_initializer=True)


@pytest.mark.parametrize("allowance", [False, True])
def test_existing_four_mib_limit_rejects_even_one_extra_byte(checkout, allowance):
    checkout.write(UI_INIT, b"x" * (MAX_BYTES + 1))
    with pytest.raises(AssertionError, match="Source member exceeds its bound"):
        probe.bound(checkout.root, checkout.head, UI_INIT,
                    allow_empty_package_initializer=allowance)


@pytest.mark.parametrize("allowance", [False, True])
def test_exact_four_mib_committed_source_boundary_is_preserved(checkout, allowance):
    raw = b"#" + b"x" * (MAX_BYTES - 1)
    checkout.write(UI_INIT, raw)
    head = checkout.commit()
    expected = checkout.git("rev-parse", head + ":" + UI_INIT).decode().strip()
    result = probe.bound(checkout.root, head, UI_INIT, expected,
                         allow_empty_package_initializer=allowance)
    assert result == {"blob": expected, "bytes": MAX_BYTES,
                      "sha256": sha256(raw).hexdigest()}


def test_package_origin_still_requires_the_exact_canonical_application_path(
        checkout, monkeypatch):
    outside = checkout.root / "other-package" / "__init__.py"
    outside.parent.mkdir()
    outside.write_bytes(b"")
    monkeypatch.setattr(probe, "APP", checkout.head)
    monkeypatch.setattr(probe, "sys", SimpleNamespace(modules={
        "carr_library.ui": SimpleNamespace(
            __file__=str(outside.resolve(strict=True)), __path__=[str(outside.parent)])}))
    with pytest.raises(AssertionError, match="another environment"):
        probe.module_origins(SimpleNamespace(application=checkout.root))


@pytest.mark.parametrize("allowance", [False, None, 1, "true"])
def test_empty_initializer_allowance_requires_literal_true(checkout, allowance):
    with pytest.raises(AssertionError, match="Source member exceeds its bound"):
        probe.bound(checkout.root, checkout.head, UI_INIT,
                    allow_empty_package_initializer=allowance)
