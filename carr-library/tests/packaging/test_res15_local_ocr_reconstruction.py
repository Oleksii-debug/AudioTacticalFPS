"""Local reconstruction is exact verification, never native-runtime transfer."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from test_res10_private_package import encoded, package, prepared


def snapshot(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def assert_no_publication(output):
    assert not output.exists()
    assert not list(output.parent.glob("res10-qualified-*"))
    assert not list(output.parent.rglob("*.zip"))


def rebind_observed_manifest(evidence, manifest):
    path = evidence / "bundle-manifest.json"
    path.write_bytes(encoded(manifest))
    receipt_path = evidence / "qualification.json"
    receipt = json.loads(receipt_path.read_bytes())
    receipt["manifest_sha256"] = package.digest(path)
    receipt_path.write_bytes(encoded(receipt))


def test_verify_local_checks_exact_staged_bytes_and_never_calls_publisher(prepared, monkeypatch):
    bundle, evidence, commit, output = prepared
    before, observed = snapshot(bundle), snapshot(evidence)
    load = package.module
    verifier, delivery = load("install_windows"), load("create_delivery")
    verify = verifier.verify
    stages = []

    def inspect(root, **kwargs):
        result = verify(root, **kwargs)
        if root != bundle:
            stages.append(root)
            manifest = json.loads(observed[Path("bundle-manifest.json")])
            assert (root / "bundle-manifest.json").read_bytes() == observed[Path("bundle-manifest.json")]
            for name, digest in manifest["files"].items():
                assert package.digest(root / name) == digest
        return result

    def forbidden(*args, **kwargs):
        pytest.fail("local verification called the transfer publisher")

    monkeypatch.setattr(verifier, "verify", inspect)
    monkeypatch.setattr(delivery, "create_delivery", forbidden)
    monkeypatch.setattr(package, "module",
                        lambda name: {"install_windows": verifier, "create_delivery": delivery}[name])
    result = package.verify_local(bundle, evidence, commit)
    assert result == {
        "status": "VERIFIED_LOCAL_RECONSTRUCTION",
        "source_commit": commit,
        "windows_manifest_sha256": package.digest(evidence / "bundle-manifest.json"),
        "local_manifest_sha256": package.digest(bundle / "bundle-manifest.json"),
        "windows_receipt_sha256": package.digest(evidence / "qualification.json"),
        "verified_payload_files": len(before) - 1,
        "adapted_metadata": sorted(package.METADATA),
        "transfer_clearance": "NOT_ESTABLISHED",
        "installed_execution": "NOT_RUN",
    }
    assert len(stages) == 1 and not stages[0].exists()
    assert snapshot(bundle) == before and snapshot(evidence) == observed
    assert_no_publication(output)


@pytest.mark.parametrize("gate", ["offline_install", "production_native_checks", "shipped_launchers",
                                  "installed_desktop", "installed_contracts", "native_ocr_controls",
                                  "installed_payload_integrity"])
@pytest.mark.parametrize("value", ["FAIL", None])
def test_local_verification_requires_every_windows_gate(prepared, gate, value):
    bundle, evidence, commit, output = prepared
    path = evidence / "qualification.json"
    receipt = json.loads(path.read_bytes())
    if value is None:
        del receipt[gate]
    else:
        receipt[gate] = value
    path.write_bytes(encoded(receipt))
    with pytest.raises(ValueError, match="successful Windows receipt"):
        package.verify_local(bundle, evidence, commit)
    assert_no_publication(output)


def test_local_verification_rejects_rebound_executable(prepared):
    bundle, evidence, commit, output = prepared
    manifest = json.loads((evidence / "bundle-manifest.json").read_bytes())
    manifest["files"]["runtime/python.exe"] = hashlib.sha256(b"different executable").hexdigest()
    rebind_observed_manifest(evidence, manifest)
    with pytest.raises(ValueError, match="payload differs from Windows"):
        package.verify_local(bundle, evidence, commit)
    assert_no_publication(output)


def test_local_verification_rejects_changed_metadata_meaning(prepared):
    bundle, evidence, commit, output = prepared
    relative = package.METADATA[0]
    (evidence / relative).write_bytes(encoded({"synthetic": False}))
    manifest = json.loads((evidence / "bundle-manifest.json").read_bytes())
    manifest["files"][relative] = package.digest(evidence / relative)
    rebind_observed_manifest(evidence, manifest)
    with pytest.raises(ValueError, match="Generated metadata differs"):
        package.verify_local(bundle, evidence, commit)
    assert_no_publication(output)


def test_local_verification_requires_manifest_bound_receipt(prepared):
    bundle, evidence, commit, output = prepared
    path = evidence / "qualification.json"
    receipt = json.loads(path.read_bytes())
    receipt["manifest_sha256"] = "0" * 64
    path.write_bytes(encoded(receipt))
    with pytest.raises(ValueError, match="successful Windows receipt"):
        package.verify_local(bundle, evidence, commit)
    assert_no_publication(output)


def test_local_verification_does_not_authorize_delivery(prepared):
    bundle, evidence, commit, output = prepared
    assert package.verify_local(bundle, evidence, commit)["transfer_clearance"] == "NOT_ESTABLISHED"
    with pytest.raises(ValueError, match="Supplemental native runtime distribution clearance is not established"):
        package.deliver(*prepared)
    with pytest.raises(ValueError, match="output directory is required"):
        package.deliver(bundle, evidence, commit, None)
    assert_no_publication(output)


def test_verify_local_cli_returns_only_verification_receipt(prepared):
    bundle, evidence, commit, output = prepared
    command = [sys.executable, "-B", str(package.HERE / "res10_private_package.py"),
               "verify-local", "--bundle", str(bundle), "--evidence", str(evidence), "--source-commit", commit]
    run = subprocess.run(command, cwd=package.ROOT, capture_output=True, text=True, timeout=30)
    assert run.returncode == 0, run.stderr
    result = json.loads(run.stdout)
    assert result["status"] == "VERIFIED_LOCAL_RECONSTRUCTION"
    assert result["installed_execution"] == "NOT_RUN"
    assert result["transfer_clearance"] == "NOT_ESTABLISHED"
    assert_no_publication(output)

@pytest.mark.parametrize("operation", ["verify-local", "deliver"])
@pytest.mark.parametrize("changed", [
    b'{ "synthetic": 1 }\n',
    b'{ "synthetic": true }\n',
    b'{\n  "synthetic": true\n}\n\n',
    b'{\n  "synthetic": true,\n  "synthetic": true\n}\n',
])
def test_reconstruction_admits_only_actual_newline_translation(prepared, operation, changed):
    bundle, evidence, commit, output = prepared
    relative = package.METADATA[0]
    (evidence / relative).write_bytes(changed)
    manifest = json.loads((evidence / "bundle-manifest.json").read_bytes())
    manifest["files"][relative] = package.digest(evidence / relative)
    rebind_observed_manifest(evidence, manifest)
    with pytest.raises(ValueError, match="Generated metadata differs|duplicate installation manifest key"):
        if operation == "verify-local":
            package.verify_local(bundle, evidence, commit)
        else:
            package.deliver(*prepared)
    assert_no_publication(output)


@pytest.mark.parametrize("operation", ["verify-local", "deliver"])
def test_receipt_parent_cannot_be_replaced_before_shared_reconstruction(prepared, monkeypatch, operation):
    bundle, evidence, commit, output = prepared
    publish = package.publish_qualified
    observed = snapshot(evidence)

    def replace_parent(*args, **kwargs):
        retained = evidence.with_name("retained-evidence")
        evidence.rename(retained)
        shutil.copytree(retained, evidence)
        assert snapshot(evidence) == observed
        return publish(*args, **kwargs)

    monkeypatch.setattr(package, "publish_qualified", replace_parent)
    with pytest.raises(ValueError, match="build directory changed"):
        if operation == "verify-local":
            package.verify_local(bundle, evidence, commit)
        else:
            package.deliver(*prepared)
    assert_no_publication(output)
