"""Exact staging and transfer refusal with synthetic, nonexecuted payloads.

A Windows installation receipt does not authorize distribution of the native
supplement. These tests exercise the real transfer gate and publish no archive.
"""
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("res10_private_package_test", ROOT / "packaging/res10_private_package.py")
package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)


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


def test_native_transfer_refuses_before_reading_or_copying_local_payload(prepared, monkeypatch):
    bundle, evidence, commit, output = prepared
    before = {path.relative_to(bundle): path.read_bytes() for path in bundle.rglob("*") if path.is_file()}
    observed = {path.relative_to(evidence): path.read_bytes() for path in evidence.rglob("*") if path.is_file()}
    load = package.module
    delivery, verifier = load("create_delivery"), load("install_windows")
    read = verifier._read_metadata
    metadata_reads = []

    def evidence_only(root, path, *args, **kwargs):
        metadata_reads.append(path)
        assert root == evidence, "A non-transferable profile must not read its local payload."
        return read(root, path, *args, **kwargs)

    def forbidden(*args, **kwargs):
        pytest.fail("A non-transferable profile must not verify, stage, or publish its payload.")

    monkeypatch.setattr(verifier, "_read_metadata", evidence_only)
    monkeypatch.setattr(verifier, "verify", forbidden)
    monkeypatch.setattr(package.tempfile, "TemporaryDirectory", forbidden)
    monkeypatch.setattr(delivery, "create_delivery", forbidden)
    monkeypatch.setattr(package, "module", lambda name: {
        "create_delivery": delivery, "install_windows": verifier,
    }[name])
    with pytest.raises(ValueError, match="Supplemental native runtime distribution clearance"):
        package.deliver(*prepared)
    assert metadata_reads == [evidence / "qualification.json", evidence / "bundle-manifest.json"]
    assert {path.relative_to(bundle): path.read_bytes() for path in bundle.rglob("*") if path.is_file()} == before
    assert {path.relative_to(evidence): path.read_bytes() for path in evidence.rglob("*") if path.is_file()} == observed
    assert not output.exists()
    assert not list(output.parent.glob("res10-qualified-*"))
    assert not list(output.parent.rglob("*.zip"))


@pytest.fixture
def downstream_integrity_only(monkeypatch):
    """Reach old reconstruction checks with synthetic first-admission approval.

    This fixture isolates downstream integrity; it grants no production rights.
    The unchanged publisher's second transfer gate must still refuse the stage.
    """
    load = package.module
    delivery = load("create_delivery")
    transfer_gate = delivery._require_transferable_runtime_inventory
    admissions = []

    def admit_first_synthetic_call(manifest):
        admissions.append(manifest)
        if len(admissions) > 1:
            transfer_gate(manifest)

    monkeypatch.setattr(delivery, "_require_transferable_runtime_inventory", admit_first_synthetic_call)
    monkeypatch.setattr(package, "module", lambda name: delivery if name == "create_delivery" else load(name))
    yield admissions
    assert admissions, "The reconstruction path must first pass transfer admission."


def test_native_transfer_refusal_preserves_exact_staging_and_inputs(
        prepared, monkeypatch, downstream_integrity_only):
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
    assert len(downstream_integrity_only) == 2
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


def test_symlinked_metadata_parent_refuses_without_writing_outside(prepared, downstream_integrity_only):
    bundle, evidence, commit, output = prepared
    outside = bundle.parent / "outside-ocr"
    (bundle / "ocr").rename(outside)
    (bundle / "ocr").symlink_to(outside, target_is_directory=True)
    original = (outside / "ocr-manifest.json").read_bytes()
    with pytest.raises(ValueError, match="linked bundle paths"):
        package.deliver(*prepared)
    assert (outside / "ocr-manifest.json").read_bytes() == original
    assert not output.exists()


def test_changed_executable_is_not_adapted_or_published(prepared, downstream_integrity_only):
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


def test_qualified_native_profile_refuses_transfer_without_mutating_inputs(prepared):
    bundle, evidence, commit, output = prepared
    before = {path.relative_to(bundle): path.read_bytes() for path in bundle.rglob("*") if path.is_file()}
    observed = {path.relative_to(evidence): path.read_bytes() for path in evidence.rglob("*") if path.is_file()}
    # Successful local Windows qualification proves execution and integrity;
    # it does not authorize redistribution of the supplemental native runtime.
    with pytest.raises(ValueError, match="Supplemental native runtime distribution clearance"):
        package.deliver(*prepared)
    assert {path.relative_to(bundle): path.read_bytes() for path in bundle.rglob("*") if path.is_file()} == before
    assert {path.relative_to(evidence): path.read_bytes() for path in evidence.rglob("*") if path.is_file()} == observed
    assert not output.exists()
    assert not list(output.parent.glob("res10-qualified-*"))
    assert not list(output.parent.glob(".carr-delivery-*"))
    assert not list(output.parent.rglob("*.zip"))



def test_late_receipt_change_cannot_publish_qualified_native_profile(
        prepared, monkeypatch, downstream_integrity_only):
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
    assert len(downstream_integrity_only) == 2
    assert {path.relative_to(bundle): path.read_bytes() for path in bundle.rglob("*") if path.is_file()} == before
    observed[Path("qualification.json")] = b'{"status":"FAIL"}'
    assert {path.relative_to(evidence): path.read_bytes() for path in evidence.rglob("*") if path.is_file()} == observed
    assert not output.exists()
    assert not list(output.parent.glob("res10-qualified-*"))
    assert not list(output.parent.glob(".carr-delivery-*"))
    assert not list(output.parent.rglob("*.zip"))


@pytest.mark.parametrize("owner_base", [False, True])
def test_owner_base_keeps_full_lock_and_defers_native_install_to_sealed_helper(tmp_path, monkeypatch, capsys, owner_base):
    """Use the real lock/source checks; instrument downloads and binary builders."""
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    wheel = tmp_path / "universal_research_library-1.0-py3-none-any.whl"
    wheel.write_bytes(b"Inert first-party fixture: no wheel or native execution.")
    work = tmp_path / "assembly"
    processes, builders, downloads = [], [], []

    def observe_download(record, target):
        downloads.append(target.name)
        target.write_bytes(b"Inert download placeholder; never executed.")

    def observe_builder(name, *arguments):
        builders.append((name, arguments))
        if name in {"build_windows_bundle.py", "add_native_runtime.py"}:
            target = Path(arguments[arguments.index("--output") + 1])
            target.mkdir()
            for relative in ("bundle-manifest.json", "application-source.json", *package.METADATA):
                path = target / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(encoded({"synthetic": relative}))

    monkeypatch.setattr(package, "run", lambda *arguments: processes.append(arguments))
    monkeypatch.setattr(package, "tool", observe_builder)
    monkeypatch.setattr(package, "download", observe_download)
    package.assemble(work, commit, wheel, owner_base=owner_base)
    report = json.loads(capsys.readouterr().out)
    assert report["source_commit"] == commit and report["distribution"] == "PROHIBITED_LOCAL_ONLY"
    assert report["status"] == ("OWNER_LOCAL_BASE_NOT_QUALIFIED" if owner_base else "ASSEMBLED_NOT_QUALIFIED")
    assert len(processes) == 1 and "--require-hashes" in processes[0]
    lock = processes[0][processes[0].index("-r") + 1]
    pins = package.module("build_windows_bundle").read_lock(lock)
    assert lock == ROOT / "packaging/windows-semantic-cp311.lock"
    assert len(pins) == 55 and pins["numpy"][0] == "2.3.5"
    assert pins["py3langid"][0] == "0.4.0"
    assert processes[0][processes[0].index("--platform") + 1] == "win_amd64"
    native_builders = [name for name, _ in builders if name in {"prepare_native_runtime.py", "add_native_runtime.py"}]
    assert native_builders == ([] if owner_base else ["prepare_native_runtime.py", "add_native_runtime.py"])
    assert downloads == (["windows-python.tar.gz"] if owner_base else ["windows-python.tar.gz", "native-runtime.conda"])
    assert (work / "public-evidence" / wheel.name).read_bytes() == wheel.read_bytes()
    assert (work / "public-evidence/native-runtime/native-manifest.json").exists() is (not owner_base)
    assert (work / "bundle").is_dir() and not (work / "bundle/.venv").exists()


@pytest.mark.parametrize("value", [None, "yes", 0, 1])
def test_owner_base_is_explicit_before_any_acquisition(tmp_path, monkeypatch, value):
    monkeypatch.setattr(package, "source", lambda *a: pytest.fail("Selection must precede source or download access."))
    with pytest.raises(ValueError, match="explicit boolean"):
        package.assemble(tmp_path / "new", "a" * 40, owner_base=value)
    assert not list(tmp_path.iterdir())


def test_bind_core_cli_requires_actual_windows_before_touching_inputs(tmp_path, monkeypatch):
    core = package.module("res10_core_delivery")
    monkeypatch.setattr(core, "os", SimpleNamespace(name="posix"))
    load = package.module
    monkeypatch.setattr(package, "module", lambda name: core if name == "res10_core_delivery" else load(name))
    with pytest.raises(RuntimeError, match="actual Windows"):
        package.main(["bind-core", "--core", str(tmp_path / "absent-core"),
                      "--installed-bundle", str(tmp_path / "absent-install"),
                      "--qualification", str(tmp_path / "absent-receipt.json"),
                      "--source-commit", "a" * 40, "--output", str(tmp_path / "absent-output")])
    assert not list(tmp_path.iterdir())

