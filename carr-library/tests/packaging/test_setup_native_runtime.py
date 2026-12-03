"""Portable setup admission tests; downloaded DLL execution belongs to Windows CI."""
import hashlib
from io import BytesIO
import importlib.util
import json
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from types import SimpleNamespace
from zipfile import ZipFile, ZipInfo

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("native_setup_tests", ROOT / "packaging/setup_native_runtime.py")
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


@pytest.fixture
def core(tmp_path, monkeypatch):
    root = tmp_path / "source package"
    root.mkdir()
    helpers = root / "tools/native-setup"
    helpers.mkdir(parents=True)
    for name in ("setup_native_runtime.py", "prepare_native_runtime.py", "add_native_runtime.py", "install_windows.py",
                 "native-runtime/source-lock.json", "native-runtime/pe-compatibility.json", "native-runtime/README.txt"):
        target = helpers / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / "packaging" / name, target)
    shutil.copyfile(ROOT / "packaging/install_windows.py", root / "install_windows.py")
    for name in ("Install.cmd", "ResearchLibrary.cmd", "CheckInstallation.cmd", "README.txt",
                 "runtime/python.exe", "wheelhouse/universal_research_library-1.0-py3-none-any.whl"):
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"SYNTHETIC NONEXECUTABLE TEST INPUT")
    (root / "install.lock").write_bytes(b"fixture==1.0 --hash=sha256:" + b"0" * 64 + b"\n")
    manifest = dict(schema=1, target="Windows x64 / CPython 3.11", source_commit="1" * 40,
                    bundled_python=True, bundled_native_runtime=False, bundled_ocr=False,
                    bundled_audio_runtime=False, bundled_launcher=False, bundled_model=False,
                    files={path.relative_to(root).as_posix(): digest(path.read_bytes())
                           for path in root.rglob("*") if path.is_file()})
    (root / "bundle-manifest.json").write_bytes(json.dumps(manifest).encode())
    monkeypatch.setattr(setup, "HERE", helpers)
    return root


def test_native_lock_matches_existing_production_verifier():
    from carr_library import native_runtime
    assert setup.SOURCE_LOCK_SHA256 == native_runtime.SOURCE_LOCK_SHA256
    assert digest((ROOT / "packaging/native-runtime/source-lock.json").read_bytes()) == setup.SOURCE_LOCK_SHA256


def test_complete_core_admission_keeps_native_payload_outside_transfer(core):
    verifier, manifest, raw, application, package = setup.inputs(core)
    assert manifest["bundled_native_runtime"] is False
    assert not (core / "native-runtime").exists()
    assert application.parent == core / "wheelhouse"
    assert package["size"] == 836810
    assert package["sha256"] == "fc56758530ae98573f0caf9a1270a4e2c77f3c53a2662bac5a6ccd0998f5c94b"
    assert raw == (core / "bundle-manifest.json").read_bytes()


@pytest.mark.parametrize("name", ["setup_native_runtime.py", "prepare_native_runtime.py",
                                  "add_native_runtime.py", "native-runtime/source-lock.json"])
def test_changed_helper_refuses_before_download(core, monkeypatch, name):
    (core / "tools/native-setup" / name).write_bytes(b"changed")
    monkeypatch.setattr(setup, "_opener", lambda: pytest.fail("No download before admission"))
    with pytest.raises(ValueError, match="checksum"):
        setup.inputs(core)


def test_plan_creates_no_folder_or_network_request(core, tmp_path, monkeypatch):
    target = tmp_path / "new application"
    monkeypatch.setattr(setup, "prepare", lambda *a, **k: pytest.fail("Plan must not prepare"))
    monkeypatch.setattr(setup, "_opener", lambda: pytest.fail("Plan must not download"))
    assert setup.main(["--output", str(target), "--install"]) == 0
    assert not target.exists()


@pytest.mark.parametrize("answer", ["NO", "", "N", "cancel"])
def test_cancel_before_network_and_filesystem_mutation(core, tmp_path, monkeypatch, answer):
    target = tmp_path / "new application"
    monkeypatch.setattr("builtins.input", lambda prompt: answer)
    monkeypatch.setattr(setup, "prepare", lambda *a, **k: pytest.fail("Cancelled setup must not prepare"))
    monkeypatch.setattr(setup, "_opener", lambda: pytest.fail("Cancelled setup must not download"))
    assert setup.main(["--interactive", "--install", "--output", str(target)]) == 0
    assert not target.exists()


@pytest.mark.parametrize("answer", ["YES", "ТАК", " так "])
def test_explicit_confirmation_retains_selected_local_inputs(core, tmp_path, monkeypatch, answer):
    target, package, wheel = (tmp_path / name for name in ("new", "archive", "wheel"))
    calls = []
    def prepare(root, output, **kwargs):
        calls.append((root, output, kwargs))
        return {"status": "INSTALLED", "output": str(output)}
    monkeypatch.setattr("builtins.input", lambda prompt: answer)
    monkeypatch.setattr(setup, "prepare", prepare)
    assert setup.main(["--interactive", "--install", "--output", str(target),
                       "--package", str(package), "--bootstrap-wheel", str(wheel)]) == 0
    assert calls == [(core, target, dict(package=package, bootstrap_wheel=wheel, install=True))]


@pytest.mark.parametrize("url", [
    "http://conda.anaconda.org/package",
    "https://example.com/package",
    "https://conda.anaconda.org@example.com/package",
    "https://user:password@conda.anaconda.org/package",
    "https://files.pythonhosted.org:444/package",
    "https://files.pythonhosted.org/package#fragment",
    "file:///tmp/package",
])
def test_download_url_rejects_unreviewed_destination(url):
    with pytest.raises(ValueError):
        setup._remote_url(url)


def test_admitted_local_archive_copied_exactly_without_network(tmp_path, monkeypatch):
    source, target = tmp_path / "input", tmp_path / "output"
    raw = b"reviewed archive bytes"
    source.write_bytes(raw)
    record = dict(name="fixture", size=len(raw), sha256=digest(raw))
    monkeypatch.setattr(setup, "_opener", lambda: pytest.fail("Local input must not use network"))
    assert setup._archive(record, target, source) == target
    assert source.read_bytes() == target.read_bytes() == raw


@pytest.mark.parametrize("replacement", [b"", b"bad", b"reviewed archive bytes plus unannounced data"])
def test_unreviewed_local_archive_never_creates_output(tmp_path, replacement):
    source, target = tmp_path / "input", tmp_path / "output"
    raw = b"reviewed archive bytes"
    source.write_bytes(replacement)
    record = dict(name="fixture", size=len(raw), sha256=digest(raw))
    with pytest.raises(ValueError):
        setup._archive(record, target, source)
    assert not target.exists()


@pytest.mark.parametrize("body", [b"bad", b"reviewed archive bytes plus unannounced data"])
def test_download_size_and_hash_checked_before_publication(tmp_path, monkeypatch, body):
    raw = b"reviewed archive bytes"
    record = dict(name="fixture", size=len(raw), sha256=digest(raw), url="https://files.pythonhosted.org/fixture")
    class Response(BytesIO):
        status = 200
        def geturl(self):
            return record["url"]
    monkeypatch.setattr(setup, "_opener",
                        lambda: SimpleNamespace(open=lambda *a, **k: Response(body)))
    target = tmp_path / "archive"
    with pytest.raises(ValueError):
        setup._archive(record, target)
    assert not target.exists()


def wheel(entries):
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        for name, body in entries:
            archive.writestr(name, body)
    return data.getvalue()


def test_bootstrap_retains_license_and_exact_bytes(core, tmp_path):
    verifier = setup.inputs(core)[0]
    entries = [("zstandard/__init__.py", b"fixture"), ("zstandard-0.25.0.dist-info/licenses/LICENSE", b"license")]
    output = tmp_path / "bootstrap"
    setup._extract_bootstrap(wheel(entries), output, verifier)
    assert {path.relative_to(output).as_posix(): path.read_bytes()
            for path in output.rglob("*") if path.is_file()} == dict(entries)


@pytest.mark.parametrize("names", [
    ["../outside"], ["C:/outside"], ["zstandard/a", "zstandard/A"],
    ["zstandard", "zstandard/__init__.py"], ["zstandard/a", "ZSTANDARD/b"],
    ["zstandard/../outside"], ["zstandard/con.txt"],
])
def test_bootstrap_rejects_traversal_alias_and_prefix_collisions(core, tmp_path, names):
    verifier = setup.inputs(core)[0]
    with pytest.raises(ValueError):
        setup._extract_bootstrap(wheel([(name, b"fixture") for name in names]), tmp_path / "bootstrap", verifier)
    assert not (tmp_path / "outside").exists()


def test_bootstrap_rejects_symlink(core, tmp_path):
    verifier = setup.inputs(core)[0]
    info = ZipInfo("zstandard/link")
    info.create_system = 3
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    with pytest.raises(ValueError, match="non-file"):
        setup._extract_bootstrap(wheel([(info, b"../outside")]), tmp_path / "bootstrap", verifier)


def test_new_destination_required_before_download(core, tmp_path, monkeypatch):
    monkeypatch.setattr(setup, "_require_windows", lambda: None)
    monkeypatch.setattr(setup, "_archive", lambda *a, **k: pytest.fail("No download for occupied destination"))
    target = tmp_path / "existing"
    target.mkdir()
    marker = target / "personal.txt"
    marker.write_bytes(b"keep")
    with pytest.raises(ValueError, match="new application folder"):
        setup.prepare(core, target)
    assert marker.read_bytes() == b"keep"


def test_owned_installer_keeps_no_index_and_waits_for_complete_result(tmp_path, monkeypatch):
    from carr_library.audio import capture_process
    calls = []
    def run(arguments, **kwargs):
        calls.append((arguments, kwargs))
        return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
    monkeypatch.setattr(capture_process, "run_process", run)
    monkeypatch.setenv("PIP_EXTRA_INDEX_URL", "https://unreviewed.invalid")
    root = tmp_path / "new"
    (root / ".venv").mkdir(parents=True)
    (root / ".venv/.installation-complete").write_bytes(b"")
    setup._run_installer(root)
    arguments, kwargs = calls[0]
    assert arguments == [str(root / "runtime/python.exe"), "-I", "-B", "-X", "utf8", str(root / "install_windows.py")]
    assert kwargs["owned_tree"] is True
    assert kwargs["env"]["PIP_NO_INDEX"] == "1"
    assert "PIP_EXTRA_INDEX_URL" not in kwargs["env"]
    assert kwargs["budget"].timeout == 1800


def test_zero_exit_without_completion_marker_is_not_installation(tmp_path, monkeypatch):
    monkeypatch.setattr(setup, "_run_owned", lambda *a: SimpleNamespace(returncode=0))
    with pytest.raises(RuntimeError, match="completion marker"):
        setup._run_installer(tmp_path)


def test_launch_requires_completed_installation_mode():
    with pytest.raises(SystemExit) as result:
        setup.main(["--launch"])
    assert result.value.code == 2


def test_explicit_launch_occurs_after_installation_returns(core, tmp_path, monkeypatch, capsys):
    target = tmp_path / "new"
    events = []
    def prepare(root, output, **kwargs):
        assert kwargs["install"] is True
        events.append("installed and cleaned")
        return {"status": "INSTALLED", "output": str(output)}
    def startfile(path):
        assert events == ["installed and cleaned"]
        events.append(path)
    monkeypatch.setattr("builtins.input", lambda prompt: "ТАК")
    monkeypatch.setattr(setup, "prepare", prepare)
    monkeypatch.setattr(setup.os, "startfile", startfile, raising=False)
    assert setup.main(["--interactive", "--install", "--launch", "--output", str(target)]) == 0
    assert events == ["installed and cleaned", str(target / "ResearchLibrary.cmd")]
    text = capsys.readouterr().out
    assert "Microsoft C++ Runtime" in text
    assert setup.BOOTSTRAP["sha256"] not in text
    assert "https://" not in text
    assert '"status"' not in text


def test_sealed_wheel_precedes_legacy_unlisted_source_in_actual_child(tmp_path):
    application = tmp_path / "application.whl"
    with ZipFile(application, "w") as archive:
        archive.writestr("carr_library/__init__.py", 'VALUE = "SEALED"\n')
        archive.writestr("carr_library/probe.py", 'VALUE = "SEALED CHILD"\n')
    shadow = tmp_path / "tools/src"
    (shadow / "carr_library").mkdir(parents=True)
    marker = tmp_path / "foreign-module-executed"
    (shadow / "carr_library/__init__.py").write_text(
        "from pathlib import Path\nPath(" + repr(str(marker)) + ").write_text('BAD')\n",
        encoding="utf-8")
    (shadow / "carr_library/probe.py").write_text('VALUE = "FOREIGN"\n', encoding="utf-8")
    program = """
import importlib.util, pathlib, sys
helper_path, wheel, shadow = map(pathlib.Path, sys.argv[1:])
spec = importlib.util.spec_from_file_location('owner_setup_origin', helper_path)
helper = importlib.util.module_from_spec(spec); spec.loader.exec_module(helper)
with helper._bootstrap(wheel, wheel.parent):
    sys.path.insert(0, str(shadow))
    from carr_library import probe
    assert probe.VALUE == 'SEALED CHILD', probe.VALUE
    assert str(wheel) in probe.__file__, probe.__file__
print('PASS: source preparer cannot shadow admitted package')
"""
    result = subprocess.run([sys.executable, "-I", "-B", "-c", program,
                             str(ROOT / "packaging/setup_native_runtime.py"),
                             str(application), str(shadow)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PASS: source preparer" in result.stdout
    assert not marker.exists()


def test_bootstrap_refuses_preloaded_foreign_application(core, tmp_path):
    # This process has already imported the repository package through source
    # pytest. A caller cannot claim it came from an arbitrary wheel path.
    import carr_library
    with pytest.raises(ValueError, match="exact sealed application wheel"):
        with setup._bootstrap(tmp_path / "different.whl", tmp_path):
            pytest.fail("A foreign package must not enter the preparation scope")
