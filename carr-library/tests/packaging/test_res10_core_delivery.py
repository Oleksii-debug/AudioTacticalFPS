"""Actual core ZIP publication with synthetic, never-executed Windows payloads.

Receipts model the separate native Windows gate. These portable tests do not
claim execution of the installer or of the Microsoft DLLs.
"""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
from zipfile import ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[2]


def load(name):
    spec = importlib.util.spec_from_file_location("test_core_" + name, ROOT / "packaging" / (name + ".py"))
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


core = load("res10_core_delivery")
package = load("res10_private_package")


def encoded(value):
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode("utf-8")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


@pytest.fixture
def prepared(tmp_path, request):
    model, launcher = getattr(request, "param", (False, False))
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    bundle, evidence, output = (tmp_path / name for name in ("core", "evidence", "delivery"))
    bundle.mkdir()
    evidence.mkdir()
    names = {"install_windows.py", "Install.cmd", "ResearchLibrary.cmd", "CheckInstallation.cmd", "README.txt",
             "runtime/python.exe", "ocr/tesseract.exe", "ocr/tessdata/eng.traineddata",
             "wheelhouse/universal_research_library-1.0-py3-none-any.whl", "ocr-corresponding-source.tar",
             "SetupLocalNative.cmd", "LOCAL_NATIVE_SETUP.txt"}
    toolkit = {"setup_local_native.py", "prepare_native_runtime.py", "add_native_runtime.py",
               "install_windows.py", "setup-dependencies.json", "native-runtime/source-lock.json",
               "native-runtime/pe-compatibility.json", "native-runtime/README.txt"}
    names.update("tools/native-setup/" + name for name in toolkit)
    if model:
        names.update({"models/minilm/model_optimized.onnx", "models/minilm-manifest.json",
                      "models/MODEL_LICENSE.txt"})
    if launcher:
        names.update({"ResearchLibrary.exe", "native-launcher-build.json"})
    files = {name: b"SYNTHETIC NEVER-EXECUTED WINDOWS PAYLOAD\n" for name in names}
    files["install.lock"] = b"fixture==1.0 --hash=sha256:" + b"0" * 64 + b"\n"
    files.update({name: encoded({"synthetic": True}) for name in package.CORE_METADATA})
    for name, body in files.items():
        target = bundle / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
    manifest = dict(schema=1, source_commit=commit, source_tree="1" * 40,
                    target="Windows x64 / CPython 3.11", bundled_python=True, bundled_ocr=True,
                    bundled_model=model, bundled_audio_runtime=False, bundled_launcher=launcher,
                    files={name: sha(body) for name, body in files.items()})
    (bundle / "bundle-manifest.json").write_bytes(encoded(manifest))
    observed = copy.deepcopy(manifest)
    for name in package.CORE_METADATA:
        body = files[name].replace(b"\n", b"\r\n")
        target = evidence / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
        observed["files"][name] = sha(body)
    native_lock_raw = (ROOT / "packaging/native-runtime/source-lock.json").read_bytes()
    native_lock = json.loads(native_lock_raw)
    native_files = {item["destination"]: item["sha256"] for item in native_lock["selected_original_files"].values()}
    native_files.update({"provenance/source-lock.json": sha(native_lock_raw),
                         "provenance/pe-compatibility.json": sha((ROOT / "packaging/native-runtime/pe-compatibility.json").read_bytes()),
                         "README.txt": sha((ROOT / "packaging/native-runtime/README.txt").read_bytes())})
    native = dict(schema=1, target="Windows x64", use_scope="private-local-installation",
                  source_lock_sha256=sha(native_lock_raw), files=native_files)
    native_raw = encoded(native).replace(b"\n", b"\r\n")
    local = copy.deepcopy(observed)
    local["bundled_native_runtime"] = True
    local["files"].update({"native-runtime/" + name: checksum for name, checksum in native_files.items()})
    local["files"]["native-runtime/native-manifest.json"] = sha(native_raw)
    receipt = dict(schema=1, status="PASS", platform="win32", source_commit=commit,
                   full_dependency_count=55, manifest_sha256=sha(encoded(local)),
                   **{gate: "PASS" for gate in package.WINDOWS_GATES})
    binding = dict(schema=1, kind="transfer-core-to-owner-local-installation", status="PASS",
                   source_commit=commit, platform="win32", core_manifest_sha256=sha(encoded(observed)),
                   local_manifest_sha256=sha(encoded(local)), windows_qualification_sha256=sha(encoded(receipt)),
                   native_manifest_sha256=sha(native_raw), core_payload_files=len(observed["files"]),
                   native_additions=len(native_files) + 1, transferred_native_runtime=False,
                   installed_scope="locally augmented bundle", transferred_scope="unchanged core",
                   nvda="NOT_CLAIMED", signed_release="NOT_CLAIMED")
    raw = {"core-bundle-manifest.json": encoded(observed), "local-bundle-manifest.json": encoded(local),
           "native-runtime-manifest.json": native_raw, "windows-qualification.json": encoded(receipt),
           "core-installation-binding.json": encoded(binding)}
    for name, body in raw.items():
        (evidence / name).write_bytes(body)
    return bundle, evidence, commit, output


@pytest.mark.parametrize("prepared", [(False, False), (True, False), (False, True), (True, True)],
                         ids=["ocr", "ocr-model", "ocr-launcher", "full-core"], indirect=True)
def test_core_delivery_preserves_every_observed_byte_and_transfers_no_native_payload(prepared):
    bundle, evidence, commit, output = prepared
    before = {p.relative_to(bundle): p.read_bytes() for p in bundle.rglob("*") if p.is_file()}
    result = core.deliver_core(*prepared)
    assert {p.relative_to(bundle): p.read_bytes() for p in bundle.rglob("*") if p.is_file()} == before
    with ZipFile(next(output.glob("*-Application-*.zip"))) as archive:
        observed = json.loads((evidence / "core-bundle-manifest.json").read_bytes())
        assert archive.read("Universal-Research-Library/bundle-manifest.json") == (evidence / "core-bundle-manifest.json").read_bytes()
        for name, checksum in observed["files"].items():
            if name != "ocr-corresponding-source.tar":
                assert sha(archive.read("Universal-Research-Library/" + name)) == checksum
        assert not any(name.casefold().startswith("universal-research-library/native-runtime/") for name in archive.namelist())
        assert not any(name.lower().endswith(".dll") for name in archive.namelist())
    for name in core.PROOFS:
        assert (output / name).read_bytes() == (evidence / name).read_bytes()
    assert "SetupLocalNative.cmd" in result["instructions"]
    assert "SetupLocalNative.cmd" in (output / "START_HERE_UK.txt").read_text(encoding="utf-8")
    assert not list(output.parent.glob("res10-qualified-*"))


@pytest.mark.parametrize("gate", package.WINDOWS_GATES)
@pytest.mark.parametrize("value", ["FAIL", None])
def test_failed_or_missing_installed_gate_refuses_core_delivery(prepared, gate, value):
    bundle, evidence, commit, output = prepared
    path = evidence / "windows-qualification.json"
    data = json.loads(path.read_bytes())
    if value is None:
        data.pop(gate)
    else:
        data[gate] = value
    path.write_bytes(encoded(data))
    with pytest.raises(ValueError, match="successful Windows receipt"):
        core.deliver_core(*prepared)
    assert not output.exists()


@pytest.mark.parametrize("case", ["core-source", "installed-source", "core-profile", "installed-profile",
                                  "core-launcher", "installed-launcher",
                                  "missing-local-runtime", "core-native-flag", "core-native-payload",
                                  "core-audio-payload", "missing-setup", "changed-core-file",
                                  "extra-local-file", "missing-local-file", "wrong-native-license",
                                  "wrong-native-dll", "foreign-native-file", "core-count", "manifest-binding",
                                  "installed-claim", "native-transferred-claim", "wrong-receipt-source",
                                  "wrong-receipt-platform", "wrong-installed-manifest", "boolean-schema",
                                  "numeric-boolean"])
def test_receipts_cannot_broaden_what_is_installed_or_transferred(prepared, case):
    bundle, evidence, commit, output = prepared
    documents = {name: json.loads((evidence / name).read_bytes()) for name in core.PROOFS}
    original = documents[core.PROOFS[0]]
    local = documents[core.PROOFS[1]]
    native = documents[core.PROOFS[2]]
    receipt = documents[core.PROOFS[3]]
    binding = documents[core.PROOFS[4]]
    if case == "core-source": original["source_commit"] = "0" * 40
    elif case == "installed-source": local["source_commit"] = "0" * 40
    elif case == "core-profile": original["bundled_model"] = True
    elif case == "installed-profile": local["bundled_model"] = True
    elif case == "core-launcher": original["bundled_launcher"] = True
    elif case == "installed-launcher": local["bundled_launcher"] = True
    elif case == "missing-local-runtime": local["bundled_native_runtime"] = False
    elif case == "core-native-flag": original["bundled_native_runtime"] = True
    elif case == "core-native-payload": original["files"]["Native-Runtime/foreign.dll"] = "0" * 64
    elif case == "core-audio-payload": original["files"]["audio-runtime/ffmpeg.exe"] = "0" * 64
    elif case == "missing-setup": original["files"].pop("SetupLocalNative.cmd")
    elif case == "changed-core-file": local["files"]["runtime/python.exe"] = "0" * 64
    elif case == "extra-local-file": local["files"]["foreign-secret.txt"] = "0" * 64
    elif case == "missing-local-file": local["files"].pop("README.txt")
    elif case == "wrong-native-license": native["files"]["licenses/LICENSE.TXT"] = "0" * 64
    elif case == "wrong-native-dll": native["files"]["bin/msvcp140.dll"] = "0" * 64
    elif case == "foreign-native-file": native["files"]["bin/foreign.dll"] = "0" * 64
    elif case == "core-count": binding["core_payload_files"] += 1
    elif case == "manifest-binding": binding["core_manifest_sha256"] = "0" * 64
    elif case == "installed-claim": binding["installed_scope"] = "transmitted core"
    elif case == "native-transferred-claim": binding["transferred_native_runtime"] = True
    elif case == "wrong-receipt-source": receipt["source_commit"] = "0" * 40
    elif case == "wrong-receipt-platform": receipt["platform"] = "linux"
    elif case == "wrong-installed-manifest": receipt["manifest_sha256"] = "0" * 64
    elif case == "boolean-schema": binding["schema"] = True
    elif case == "numeric-boolean": binding["transferred_native_runtime"] = 0
    # Rebind unrelated byte identities, including the CRLF-to-LF JSON rewrite,
    # so rejection must follow the altered contract rather than a stale hash.
    local["files"]["native-runtime/native-manifest.json"] = sha(encoded(native))
    if case != "wrong-installed-manifest":
        receipt["manifest_sha256"] = sha(encoded(local))
    if case != "manifest-binding":
        binding["core_manifest_sha256"] = sha(encoded(original))
    binding["local_manifest_sha256"] = sha(encoded(local))
    binding["native_manifest_sha256"] = sha(encoded(native))
    binding["windows_qualification_sha256"] = sha(encoded(receipt))
    for name, document in documents.items():
        (evidence / name).write_bytes(encoded(document))
    with pytest.raises(ValueError):
        core.deliver_core(*prepared)
    assert not output.exists() and not list(output.parent.glob("res10-qualified-*"))


def test_receipt_mutation_after_admission_does_not_change_delivered_proof(prepared, monkeypatch):
    bundle, evidence, commit, output = prepared
    captured = {name: (evidence / name).read_bytes() for name in core.PROOFS}
    selected_package = core._module("res10_private_package")
    original_module = selected_package.module
    delivery = original_module("create_delivery")
    create = delivery.create_delivery

    def replace_evidence(*args, **kwargs):
        for name in core.PROOFS:
            (evidence / name).write_bytes(b'{"status":"FAIL"}')
        return create(*args, **kwargs)

    monkeypatch.setattr(delivery, "create_delivery", replace_evidence)
    monkeypatch.setattr(selected_package, "module", lambda name: delivery if name == "create_delivery" else original_module(name))
    original_load = core._module
    monkeypatch.setattr(core, "_module", lambda name: selected_package if name == "res10_private_package" else original_load(name))
    core.deliver_core(*prepared)
    for name, body in captured.items():
        assert (output / name).read_bytes() == body


def test_changed_core_executable_is_never_adapted_as_metadata(prepared):
    bundle, evidence, commit, output = prepared
    (bundle / "runtime/python.exe").write_bytes(b"CHANGED EXECUTABLE")
    with pytest.raises(ValueError, match="checksum failed"):
        core.deliver_core(*prepared)
    assert not output.exists()


def test_non_windows_host_cannot_create_actual_installed_binding(prepared, monkeypatch):
    bundle, evidence, commit, output = prepared
    monkeypatch.setattr(core, "os", SimpleNamespace(name="posix"))
    with pytest.raises(RuntimeError, match="actual Windows"):
        core.bind_core(bundle, bundle.parent / "local", evidence / "windows-qualification.json", commit, output)
    assert not output.exists()


@pytest.mark.parametrize("prepared", [(True, True)], ids=["full-core"], indirect=True)
@pytest.mark.parametrize("missing", ["models/minilm/model_optimized.onnx", "ResearchLibrary.exe"],
                         ids=["model", "launcher"])
def test_matching_profile_flags_cannot_hide_missing_component_payload(prepared, missing):
    bundle, evidence, commit, output = prepared
    original = json.loads((evidence / core.PROOFS[0]).read_bytes())
    local = json.loads((evidence / core.PROOFS[1]).read_bytes())
    receipt = json.loads((evidence / core.PROOFS[3]).read_bytes())
    binding = json.loads((evidence / core.PROOFS[4]).read_bytes())
    actual = json.loads((bundle / "bundle-manifest.json").read_bytes())
    for manifest in (original, local, actual):
        manifest["files"].pop(missing)
    (bundle / missing).unlink()
    (bundle / "bundle-manifest.json").write_bytes(encoded(actual))
    original_raw, local_raw = encoded(original), encoded(local)
    receipt["manifest_sha256"] = sha(local_raw)
    receipt_raw = encoded(receipt)
    # Keep every proof hash coherent so the actual installer inventory must
    # reject the missing payload, even though both profile flags still agree.
    binding.update(core_manifest_sha256=sha(original_raw), local_manifest_sha256=sha(local_raw),
                   windows_qualification_sha256=sha(receipt_raw),
                   core_payload_files=len(original["files"]))
    for name, raw in ((core.PROOFS[0], original_raw), (core.PROOFS[1], local_raw),
                      (core.PROOFS[3], receipt_raw), (core.PROOFS[4], encoded(binding))):
        (evidence / name).write_bytes(raw)
    with pytest.raises(ValueError, match="bundled model|native launcher"):
        core.deliver_core(*prepared)
    assert not output.exists() and not list(output.parent.glob("res10-qualified-*"))
