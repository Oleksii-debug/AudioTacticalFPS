"""Real archive and filesystem roundtrip for locally acquired dependencies.

Tiny inert wheel/native fixtures exercise publication and the unchanged complete
bundle verifier. Actual Windows install and publisher wheel acquisition are a
separate native gate; these portable cases do not claim model or GUI acceptance.
"""
from __future__ import annotations

import hashlib
from contextlib import redirect_stderr, redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace
import zipfile

import pytest

from tests.packaging.test_local_install_setup import base as owner_base, reseal

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("tested_deferred_delivery", ROOT / "packaging/create_deferred_delivery.py")
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)
setup = builder.setup
ACTUAL_DEPENDENCIES = setup.DEPENDENCIES


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


@pytest.fixture
def complete(owner_base, monkeypatch):
    root = owner_base
    contents = {}
    records = []
    for number, actual in enumerate(ACTUAL_DEPENDENCIES):
        raw = ("Nonexecutable public dependency fixture " + str(number)).encode()
        contents[actual["name"]] = raw
        (root / "wheelhouse" / actual["name"]).write_bytes(raw)
        records.append(dict(actual, bytes=len(raw), sha256=sha(raw)))
    for name, raw in {
        "ocr/tesseract.exe": b"inert OCR executable",
        "ocr/ocr-manifest.json": b'{"fixture":true}',
        "ocr/tessdata/eng.traineddata": b"inert model",
        "ocr-corresponding-source.tar": b"inert corresponding source fixture",
    }.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    lock = root / "install.lock"
    with lock.open("ab") as stream:
        for record in records:
            project, version, _tag = record["name"].split("-", 2)
            stream.write((project + "==" + version + " --hash=sha256:" + record["sha256"] + "\n").encode())
    manifest = reseal(root, bundled_ocr=True)
    monkeypatch.setattr(setup, "DEPENDENCIES", tuple(records))
    monkeypatch.setattr(setup, "EXCLUDED", {"wheelhouse/" + row["name"]: row["sha256"] for row in records})
    # Native bytes are intentionally synthetic. The separate exact-profile
    # test below verifies the real source pins with no patched policy.
    monkeypatch.setattr(builder, "require_profile", lambda: None)
    return root, manifest, contents


def extract_bootstrap(complete, tmp_path):
    root, manifest, _contents = complete
    report = builder.create(root, manifest["source_commit"], tmp_path / "delivery")
    archive_path = Path(report["output"]) / report["archive"]["path"]
    extracted = tmp_path / "Встановлення з пробілами"
    with zipfile.ZipFile(archive_path) as archive:
        archive.extractall(extracted)
    return report, extracted / report["archive_root"], archive_path


def test_actual_profile_uses_exact_existing_lock_and_publisher_hashes():
    builder.require_profile()
    assert tuple(record["sha256"] for record in ACTUAL_DEPENDENCIES) == (
        "a414504bef8945eae5f2d7cb7be2d4af77c5d1cb5e20b296c2c25b61dff2900c",
        "47dcca2a8d507b5fd24f94c3c9d48fb379430f097bc20f01beff6c963ffbcedb",
    )
    assert sum(record["bytes"] for record in ACTUAL_DEPENDENCIES) == 16963995
    assert all(setup._remote_url(row["url"]) == row["url"] for row in ACTUAL_DEPENDENCIES)


def test_archive_omits_local_only_wheels_and_rehydrates_exact_original(complete, tmp_path, monkeypatch):
    root, manifest, contents = complete
    before = {path.relative_to(root).as_posix(): path.read_bytes() for path in root.rglob("*") if path.is_file()}
    report, extracted, archive_path = extract_bootstrap(complete, tmp_path)
    with zipfile.ZipFile(archive_path) as archive:
        names = archive.namelist()
        assert all(not name.endswith(record["name"]) for name in names for record in setup.DEPENDENCIES)
        assert archive.read("Universal-Research-Library/payload/bundle-manifest.json") == before["bundle-manifest.json"]
        cmd = archive.read("Universal-Research-Library/SetupOnThisPC.cmd")
        assert b"--interactive --with-audio" in cmd and b"payload\\runtime\\python.exe" in cmd
        assert b"\r\nchcp 65001 >nul <nul\r\n" in cmd
        assert b"\n" not in cmd.replace(b"\r\n", b"")
    plan = setup.admit(extracted)
    calls = []

    def acquire(record, directory):
        calls.append(record["name"])
        target = directory / record["name"]
        target.write_bytes(contents[record["name"]])
        return target

    monkeypatch.setattr(setup, "_download", acquire)
    prepared = setup.prepare(plan, tmp_path / "локально підготовлено")
    assert calls == [row["name"] for row in setup.DEPENDENCIES]
    assert {path.relative_to(prepared).as_posix(): path.read_bytes()
            for path in prepared.rglob("*") if path.is_file()} == before
    plan["installer"].verify(prepared)
    plan["installer"]._offline_install_plan(prepared, manifest["files"], verify_wheels=True)
    assert {path.relative_to(root).as_posix(): path.read_bytes() for path in root.rglob("*") if path.is_file()} == before
    assert report["excluded_wheels_transferred"] is False
    assert report["native_execution"] == "NOT_RUN"
    with pytest.raises(ValueError, match="NumPy/PDFium"):
        builder.delivery.create_delivery(prepared, manifest["source_commit"], tmp_path / "forbidden-full-transfer")


def test_read_only_plan_and_declined_consent_create_no_destination(complete, tmp_path, monkeypatch, capsys):
    _report, extracted, _archive = extract_bootstrap(complete, tmp_path)
    monkeypatch.setattr(setup, "HERE", extracted)
    monkeypatch.setattr(setup, "_download", lambda *a: pytest.fail("No network without consent"))
    monkeypatch.setattr(setup, "prepare", lambda *a, **k: pytest.fail("No writes without consent"))
    output = tmp_path / "not-created"
    assert setup.main(["--output", str(output)]) == 0
    monkeypatch.setattr("builtins.input", lambda _prompt: "NO")
    assert setup.main(["--interactive", "--output", str(output)]) == 0
    assert not output.exists()
    assert "Перевіряю початковий комплект" in capsys.readouterr().out


def test_audio_recovery_diagnostics_reach_owner_without_accepting_failed_setup(
        complete, tmp_path, monkeypatch, capsys):
    _report, extracted, _archive = extract_bootstrap(complete, tmp_path)
    plan = setup.admit(extracted)
    helper = plan["helper"]
    output = tmp_path / "audio-failed"
    launcher = str(output / "installed/bundle/ResearchLibrary.exe")
    audio_setup = str(output / "installed/bundle/SetupLocalAudio.cmd")

    def failed_audio(*args, **kwargs):
        raise helper._OptionalAudioSetupError(
            OSError("Pinned FFmpeg acquisition failed"), launcher=launcher,
            audio_setup=audio_setup, receipt=str(output / "installed/local-install-receipt.json"))

    monkeypatch.setattr(helper, "_admit", lambda root: {"root": plan["payload"]})
    monkeypatch.setattr(helper, "_show_plan", lambda *a, **k: None)
    monkeypatch.setattr(helper, "_install", failed_audio)

    class Child:
        def __init__(self, arguments, *, stdout, **kwargs):
            captured = io.StringIO()
            with redirect_stdout(captured), redirect_stderr(captured):
                self.code = helper.main(["--download", "--with-audio", "--output", str(output / "installed")])
            stdout.write(b"OLD_LOG_PREFIX\n" + b"x" * 9000 + b"\n" + captured.getvalue().encode("utf-8"))

        def wait(self, *, timeout):
            return self.code

        def close(self):
            pass

    def prepared(_plan, target, *, owner):
        target.mkdir()
        owner["identity"] = setup._stamp(setup._plain(target, directory=True))[:2]
        owner["factory"] = Child
        bundle = target / "prepared-bundle"
        bundle.mkdir()
        return bundle

    monkeypatch.setattr(setup, "admit", lambda root: plan)
    monkeypatch.setattr(setup, "prepare", prepared)
    monkeypatch.setattr(setup, "sys", SimpleNamespace(
        platform="win32", version_info=(3, 11), executable=str(plan["payload"] / "runtime/python.exe"),
        stderr=sys.stderr))
    assert setup.main(["--download", "--with-audio", "--output", str(output)]) == 1
    error_output = capsys.readouterr().err
    assert "Retry only audio setup: " + audio_setup in error_output
    assert "Open: " + launcher in error_output
    assert "OLD_LOG_PREFIX" not in error_output
    receipt = json.loads((output / "owner-bootstrap-receipt.json").read_text(encoding="utf-8"))
    assert receipt["status"] == "FAIL" and "launcher" not in receipt
    assert receipt["steps"][-1]["status"] == "FAIL"
    assert receipt["steps"][-1]["exit_code"] == 1


@pytest.mark.parametrize("kind", ["extra", "changed", "missing", "included-deferred"])
def test_partial_or_changed_transfer_refused_before_loading_helpers(complete, tmp_path, monkeypatch, kind):
    _report, extracted, _archive = extract_bootstrap(complete, tmp_path)
    if kind == "extra":
        (extracted / "foreign.txt").write_bytes(b"not admitted")
    elif kind == "changed":
        (extracted / "payload/install_windows.py").write_bytes(b"raise AssertionError('must never execute')")
    elif kind == "missing":
        (extracted / "payload/install_windows.py").unlink()
    else:
        (extracted / "payload/wheelhouse" / setup.DEPENDENCIES[0]["name"]).write_bytes(b"must be locally acquired")
    monkeypatch.setattr(setup, "_load", lambda *a: pytest.fail("Unverified payload must not execute"))
    with pytest.raises(ValueError):
        setup.admit(extracted)


def test_corrupt_local_download_fails_original_complete_verifier(complete, tmp_path, monkeypatch):
    _report, extracted, _archive = extract_bootstrap(complete, tmp_path)
    plan = setup.admit(extracted)
    monkeypatch.setattr(setup, "_download", lambda record, directory:
                        (directory / record["name"]).write_bytes(b"wrong local dependency"))
    with pytest.raises(ValueError, match="checksum"):
        setup.prepare(plan, tmp_path / "failed-local-prepare")


def test_changed_application_during_consent_cannot_reach_process_factory(complete, tmp_path, monkeypatch):
    _report, extracted, _archive = extract_bootstrap(complete, tmp_path)
    plan = setup.admit(extracted)
    wheel = next((extracted / "payload/wheelhouse").glob("universal_research_library-*.whl"))
    wheel.write_bytes(b"changed after the initial review")
    monkeypatch.setattr(plan["helper"], "_job_factory", lambda *a: pytest.fail("Changed application must not import"))
    monkeypatch.setattr(setup, "_download", lambda *a: pytest.fail("Changed application must not acquire dependencies"))
    with pytest.raises(ValueError, match="identity differs"):
        setup.prepare(plan, tmp_path / "refused-after-consent", owner={})


def test_extra_native_payload_is_not_admitted_as_deferred(complete, tmp_path):
    root, manifest, _contents = complete
    added = root / "native-runtime/runtime.dll"
    added.parent.mkdir()
    added.write_bytes(b"inert unreviewed runtime")
    reseal(root)
    with pytest.raises(ValueError, match="Supplemental native runtime"):
        builder.create(root, manifest["source_commit"], tmp_path / "never-created")
    assert not (tmp_path / "never-created").exists()


def test_existing_installation_and_input_tree_are_preserved(complete, tmp_path):
    _report, extracted, _archive = extract_bootstrap(complete, tmp_path)
    plan = setup.admit(extracted)
    output = tmp_path / "existing"
    output.mkdir()
    marker = output / "personal.txt"
    marker.write_bytes(b"retained")
    with pytest.raises(FileExistsError):
        setup.prepare(plan, output)
    assert marker.read_bytes() == b"retained"
    with pytest.raises(ValueError, match="outside"):
        setup.prepare(plan, extracted / "new")


def test_replaced_output_is_detected_before_next_write(complete, tmp_path, monkeypatch):
    _report, extracted, _archive = extract_bootstrap(complete, tmp_path)
    plan = setup.admit(extracted)
    output = tmp_path / "owned"
    original = setup._owned_tree
    checks = 0

    def replace_parent_after_first_copy(path, owned, bundle=None, bundle_owned=None):
        nonlocal checks
        checks += 1
        if checks == 2:
            # The post-copy ownership check runs after the destination stream
            # closes. Windows can now rename the real parent, as Unix can.
            output.rename(tmp_path / "retained-original")
            output.mkdir()
            (output / "foreign.txt").write_bytes(b"keep")
        return original(path, owned, bundle, bundle_owned)

    monkeypatch.setattr(setup, "_owned_tree", replace_parent_after_first_copy)
    with pytest.raises(ValueError, match="owned installation folder"):
        setup.prepare(plan, output)
    assert checks == 2
    assert {path.name for path in output.iterdir()} == {"foreign.txt"}
    assert (output / "foreign.txt").read_bytes() == b"keep"


@pytest.mark.parametrize("url", ["http://files.pythonhosted.org/packages/file.whl",
                                "https://example.invalid/packages/file.whl",
                                "https://user:secret@files.pythonhosted.org/packages/file.whl",
                                "https://files.pythonhosted.org/packages/file.whl?redirect=1"])
def test_dependency_redirect_keeps_publisher_boundary(url):
    with pytest.raises(ValueError, match="publisher host"):
        setup._remote_url(url)


@pytest.mark.parametrize("kind", ["exact", "short", "corrupt", "oversized"])
def test_download_publishes_only_exact_complete_publisher_bytes(complete, tmp_path, monkeypatch, kind):
    _root, _manifest, contents = complete
    record = setup.DEPENDENCIES[0]
    original = contents[record["name"]]
    raw = {"exact": original, "short": original[:-1],
           "corrupt": b"X" * len(original), "oversized": original + b"X"}[kind]

    class Response(io.BytesIO):
        status = 200

        def geturl(self):
            return record["url"]

    monkeypatch.setattr(setup.urllib.request, "build_opener",
                        lambda *a: SimpleNamespace(open=lambda *a, **k: Response(raw)))
    directory = tmp_path / "publisher bytes"
    directory.mkdir()
    if kind == "exact":
        path = setup._download(record, directory)
        assert path.read_bytes() == original
        assert {item.name for item in directory.iterdir()} == {record["name"]}
    else:
        with pytest.raises(ValueError, match="checksum|byte count"):
            setup._download(record, directory)
        assert not list(directory.iterdir())


@pytest.mark.parametrize("mutation", ["archive", "extra-file"])
def test_late_delivery_changes_are_rejected_before_publication(complete, tmp_path, monkeypatch, mutation):
    root, manifest, _contents = complete
    original = builder.delivery._write_verified_bytes
    changed = False

    def mutate_stage(path, data, cancelled):
        nonlocal changed
        result = original(path, data, cancelled)
        if not changed:
            if mutation == "archive":
                archive = next(path.parent.glob("*.zip"))
                with archive.open("ab") as stream:
                    stream.write(b"unverified trailing bytes")
            else:
                (path.parent / "foreign.bin").write_bytes(b"not in transfer")
            changed = True
        return result

    monkeypatch.setattr(builder.delivery, "_write_verified_bytes", mutate_stage)
    with pytest.raises(ValueError, match="publication|staging"):
        builder.create(root, manifest["source_commit"], tmp_path / "failed-publication")
    assert not (tmp_path / "failed-publication").exists()


def test_deferred_cli_does_not_change_default_or_local_only_guards(tmp_path, monkeypatch):
    assembly = builder.load("assemble_owner_delivery")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    with pytest.raises(RuntimeError, match="owner's PC, not CI"):
        assembly.assemble(tmp_path / "local", "1" * 40, local_only=True)
    with pytest.raises(ValueError, match="either"):
        assembly.assemble(tmp_path / "mixed", "1" * 40, local_only=True, defer_dependencies=True)
    with pytest.raises(ValueError, match="boolean"):
        assembly.assemble(tmp_path / "wrong", "1" * 40, defer_dependencies="true")
