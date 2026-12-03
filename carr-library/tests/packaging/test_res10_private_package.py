"""Exact staging and transfer refusal with synthetic, nonexecuted payloads.

A Windows installation receipt does not authorize distribution of the native
supplement. These tests exercise the real transfer gate and publish no archive.
"""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("res10_private_package_test", ROOT / "packaging/res10_private_package.py")
package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)


@pytest.mark.parametrize('passed', [True, False])
def test_desktop_report_survives_ansi_stdout_with_exact_unicode(tmp_path, monkeypatch, passed):
    """Reporting only: no native desktop or Windows execution is claimed."""
    spec = importlib.util.spec_from_file_location(
        'installed_desktop_reporting_test', ROOT / 'scripts/windows_installed_desktop_smoke.py')
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    bundle = tmp_path / 'Резонанс local Ω'
    bundle.mkdir()
    report_path = tmp_path / 'report.json'
    message = 'Папка Резонанс local Ω'
    monkeypatch.setattr(probe, 'sys', SimpleNamespace(platform='win32', executable=sys.executable))
    monkeypatch.setattr(probe, 'admit', lambda args: (bundle, 'a' * 64))

    def child(args, report):
        if not passed:
            raise RuntimeError(message)
        report.update(status='PASS', observed_path=message)

    monkeypatch.setattr(probe, 'child', child)
    raw = io.BytesIO()
    output = io.TextIOWrapper(raw, encoding='cp1252', errors='strict')
    with monkeypatch.context() as console:
        console.setattr(sys, 'stdout', output)
        code = probe.main(['--bundle', str(bundle), '--source-commit', 'a' * 40,
                           '--report', str(report_path), '--probe-root', str(tmp_path)])
    output.flush()
    result = json.loads(raw.getvalue().decode('cp1252'))
    assert result == json.loads(report_path.read_bytes())
    assert result['observed_path' if passed else 'error'] == message
    assert code == (0 if passed else 1)


def encoded(value):
    return (json.dumps(value, indent=2) + "\n").encode()


@pytest.fixture
def prepared(tmp_path):
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    bundle, evidence, output = (tmp_path / name for name in ("bundle", "evidence", "delivery"))
    bundle.mkdir()
    evidence.mkdir()
    files = {name: b"Synthetic non-executable fixture bytes.\n" for name in (
        "install_windows.py", "Install.cmd", "ResearchLibrary.cmd", "CheckInstallation.cmd", "README.txt",
        "runtime/python.exe", "ocr/tesseract.exe", "ocr/tessdata/eng.traineddata",
        "native-runtime/bin/msvcp140.dll", "native-runtime/bin/msvcp140_1.dll",
        "wheelhouse/universal_research_library-1.0-py3-none-any.whl", "ocr-corresponding-source.tar")}
    files["install.lock"] = b"fixture==1.0 --hash=sha256:" + b"0" * 64 + b"\n"
    files.update({name: encoded({"synthetic": True}) for name in package.METADATA})
    for name, data in files.items():
        path = bundle / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    manifest = dict(schema=1, source_commit=commit, target="Windows x64 / CPython 3.11",
                    bundled_python=True, bundled_ocr=True, bundled_native_runtime=True,
                    bundled_model=False, bundled_audio_runtime=False, bundled_launcher=False,
                    files={name: hashlib.sha256(data).hexdigest() for name, data in files.items()})
    (bundle / "bundle-manifest.json").write_bytes(encoded(manifest))
    observed = json.loads(json.dumps(manifest))
    for relative in package.METADATA:
        # Reproduce the existing builders' Windows newline translation only.
        data = files[relative].replace(b"\n", b"\r\n")
        path = evidence / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        observed["files"][relative] = hashlib.sha256(data).hexdigest()
    (evidence / "bundle-manifest.json").write_bytes(encoded(observed))
    receipt = dict(schema=1, status="PASS", platform="win32", source_commit=commit,
                   manifest_sha256=package.digest(evidence / "bundle-manifest.json"), full_dependency_count=55,
                   offline_install="PASS", production_native_checks="PASS", installed_contracts="PASS",
                   shipped_launchers="PASS", installed_desktop="PASS",
                   native_ocr_controls="PASS", installed_payload_integrity="PASS")
    (evidence / "qualification.json").write_bytes(encoded(receipt))
    return bundle, evidence, commit, output


def test_native_transfer_refusal_preserves_exact_staging_and_inputs(prepared, monkeypatch):
    bundle, evidence, commit, output = prepared
    before = {path.relative_to(bundle): path.read_bytes() for path in bundle.rglob("*") if path.is_file()}
    observed = {path.relative_to(evidence): path.read_bytes() for path in evidence.rglob("*") if path.is_file()}
    load = package.module
    delivery = load("create_delivery")
    create = delivery.create_delivery
    stages = []

    def inspect_then_apply_transfer_gate(staged, selected_commit, destination):
        stages.append(staged)
        assert selected_commit == commit and not destination.exists()
        for relative in package.METADATA:
            assert (staged / relative).read_bytes() == (evidence / relative).read_bytes()
        assert (staged / "bundle-manifest.json").read_bytes() == (evidence / "bundle-manifest.json").read_bytes()
        # Observe the assembled stage, then call the unchanged production
        # publisher. Its native-runtime transfer refusal must remain decisive.
        return create(staged, selected_commit, destination)

    monkeypatch.setattr(delivery, "create_delivery", inspect_then_apply_transfer_gate)
    monkeypatch.setattr(package, "module", lambda name: delivery if name == "create_delivery" else load(name))
    with pytest.raises(ValueError, match="Supplemental native runtime distribution clearance is not established"):
        package.deliver(*prepared)
    assert {path.relative_to(bundle): path.read_bytes() for path in bundle.rglob("*") if path.is_file()} == before
    assert {path.relative_to(evidence): path.read_bytes() for path in evidence.rglob("*") if path.is_file()} == observed
    assert len(stages) == 1 and not stages[0].exists()
    assert not output.exists()
    assert not list(output.parent.rglob("*.zip"))
    assert not list(output.parent.glob("res10-qualified-*"))


@pytest.mark.parametrize("gate", ["offline_install", "production_native_checks", "installed_contracts",
                                  "shipped_launchers", "installed_desktop", "native_ocr_controls",
                                  "installed_payload_integrity"])
@pytest.mark.parametrize("value", ["FAIL", None])
def test_missing_or_failed_windows_gate_refuses_delivery(prepared, gate, value):
    bundle, evidence, commit, output = prepared
    receipt = json.loads((evidence / "qualification.json").read_bytes())
    if value is None:
        del receipt[gate]
    else:
        receipt[gate] = value
    (evidence / "qualification.json").write_bytes(encoded(receipt))
    with pytest.raises(ValueError, match="successful Windows receipt"):
        package.deliver(*prepared)
    assert not output.exists()


@pytest.mark.parametrize("name", ["../outside", "ocr/../../outside", "C:/outside", "./outside"])
def test_manifest_paths_rejected_before_payload_access(prepared, name):
    bundle, evidence, commit, output = prepared
    manifest = json.loads((evidence / "bundle-manifest.json").read_bytes())
    manifest["files"][name] = "0" * 64
    (evidence / "bundle-manifest.json").write_bytes(encoded(manifest))
    with pytest.raises(ValueError, match="manifest path"):
        package.deliver(*prepared)
    assert not output.exists()


def test_symlinked_metadata_parent_refuses_without_writing_outside(prepared):
    bundle, evidence, commit, output = prepared
    outside = bundle.parent / "outside-ocr"
    (bundle / "ocr").rename(outside)
    (bundle / "ocr").symlink_to(outside, target_is_directory=True)
    original = (outside / "ocr-manifest.json").read_bytes()
    with pytest.raises(ValueError, match="linked bundle paths"):
        package.deliver(*prepared)
    assert (outside / "ocr-manifest.json").read_bytes() == original
    assert not output.exists()


def test_changed_executable_is_not_adapted_or_published(prepared):
    bundle, evidence, commit, output = prepared
    manifest = json.loads((evidence / "bundle-manifest.json").read_bytes())
    manifest["files"]["runtime/python.exe"] = hashlib.sha256(b"different bytes").hexdigest()
    (evidence / "bundle-manifest.json").write_bytes(encoded(manifest))
    receipt = json.loads((evidence / "qualification.json").read_bytes())
    receipt["manifest_sha256"] = package.digest(evidence / "bundle-manifest.json")
    (evidence / "qualification.json").write_bytes(encoded(receipt))
    with pytest.raises(ValueError, match="payload differs from Windows"):
        package.deliver(*prepared)
    assert not output.exists()
    assert not list(output.parent.glob("res10-qualified-*"))


def test_captured_windows_receipt_cannot_authorize_native_transfer(prepared, monkeypatch):
    bundle, evidence, commit, output = prepared
    before = {path.relative_to(bundle): path.read_bytes() for path in bundle.rglob("*") if path.is_file()}
    observed = {path.relative_to(evidence): path.read_bytes() for path in evidence.rglob("*") if path.is_file()}
    receipt = evidence / "qualification.json"
    original, changed = receipt.read_bytes(), b'{"status":"FAIL"}'
    load = package.module
    verifier = load("install_windows")
    read = verifier._read_metadata
    captured = []

    def mutate_after_capture(root, path, *args, **kwargs):
        raw = read(root, path, *args, **kwargs)
        if path == receipt:
            captured.append(raw)
            receipt.write_bytes(changed)
        return raw

    # Keep both the publisher and its distribution gate real. This isolates
    # receipt capture before the refused publication, not successful delivery.
    monkeypatch.setattr(verifier, "_read_metadata", mutate_after_capture)
    monkeypatch.setattr(package, "module", lambda name: verifier if name == "install_windows" else load(name))
    with pytest.raises(ValueError, match="Supplemental native runtime distribution clearance is not established"):
        package.deliver(*prepared)
    assert captured == [original]
    assert {path.relative_to(bundle): path.read_bytes() for path in bundle.rglob("*") if path.is_file()} == before
    observed[Path("qualification.json")] = changed
    assert {path.relative_to(evidence): path.read_bytes() for path in evidence.rglob("*") if path.is_file()} == observed
    assert not output.exists()
    assert not list(output.parent.rglob("*.zip"))
    assert not list(output.parent.glob("res10-qualified-*"))


def test_late_receipt_change_cannot_publish_qualified_native_profile(prepared, monkeypatch):
    bundle, evidence, commit, output = prepared
    original = (evidence / "qualification.json").read_bytes()
    before = {path.relative_to(bundle): path.read_bytes() for path in bundle.rglob("*") if path.is_file()}
    observed = {path.relative_to(evidence): path.read_bytes() for path in evidence.rglob("*") if path.is_file()}
    load = package.module
    delivery = load("create_delivery")
    create = delivery.create_delivery
    calls = []

    def mutate_after_validation(staged, *args, **kwargs):
        calls.append(staged)
        assert (evidence / "qualification.json").read_bytes() == original
        # Metadata newline adaptation retains the observed Windows bytes even
        # though the complete native profile cannot enter a transfer archive.
        for relative in (*package.METADATA, "bundle-manifest.json"):
            assert (staged / relative).read_bytes() == (evidence / relative).read_bytes()
        (evidence / "qualification.json").write_bytes(b'{"status":"FAIL"}')
        return create(staged, *args, **kwargs)

    monkeypatch.setattr(delivery, "create_delivery", mutate_after_validation)
    monkeypatch.setattr(package, "module", lambda name: delivery if name == "create_delivery" else load(name))
    with pytest.raises(ValueError, match="Supplemental native runtime distribution clearance"):
        package.deliver(*prepared)
    assert len(calls) == 1
    assert {path.relative_to(bundle): path.read_bytes() for path in bundle.rglob("*") if path.is_file()} == before
    observed[Path("qualification.json")] = b'{"status":"FAIL"}'
    assert {path.relative_to(evidence): path.read_bytes() for path in evidence.rglob("*") if path.is_file()} == observed
    assert not output.exists()
    assert not list(output.parent.glob("res10-qualified-*"))
    assert not list(output.parent.glob(".carr-delivery-*"))
    assert not list(output.parent.rglob("*.zip"))
