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
def prepared(tmp_path):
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
    files = {name: b"SYNTHETIC NEVER-EXECUTED WINDOWS PAYLOAD\n" for name in names}
    files["install.lock"] = b"fixture==1.0 --hash=sha256:" + b"0" * 64 + b"\n"
    files.update({name: encoded({"synthetic": True}) for name in package.CORE_METADATA})
    for name, body in files.items():
        target = bundle / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
    manifest = dict(schema=1, source_commit=commit, source_tree="1" * 40,
                    target="Windows x64 / CPython 3.11", bundled_python=True, bundled_ocr=True,
                    bundled_model=False, bundled_audio_runtime=False, bundled_launcher=False,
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


def _proof_documents(evidence):
    return {name: json.loads((evidence / name).read_bytes()) for name in core.PROOFS}


def _rebind_proof_bytes(evidence, documents):
    """Refresh all byte bindings so a refusal tests the changed contract."""
    original, local, native, receipt, binding = (documents[name] for name in core.PROOFS)
    native_raw = encoded(native)
    local["files"]["native-runtime/native-manifest.json"] = sha(native_raw)
    receipt["manifest_sha256"] = sha(encoded(local))
    binding.update(core_manifest_sha256=sha(encoded(original)),
                   local_manifest_sha256=sha(encoded(local)),
                   native_manifest_sha256=sha(native_raw),
                   windows_qualification_sha256=sha(encoded(receipt)),
                   core_payload_files=len(original["files"]))
    for name, document in documents.items():
        (evidence / name).write_bytes(encoded(document))


def _rich_profile(prepared, monkeypatch, *, model=True, launcher=True, spelling=True):
    """Exercise real validators/ZIP publication with inert component fixtures.

    Only the model and spelling content pins are synthetic fixture identities;
    the production validators, source-bound PE check and publication code run
    unchanged. No model inference, wheel installation or native execution occurs.
    """
    bundle, evidence, commit, _output = prepared
    documents = _proof_documents(evidence)
    original, local = documents[core.PROOFS[0]], documents[core.PROOFS[1]]
    base = json.loads((bundle / "bundle-manifest.json").read_bytes())
    payload = {}
    if model:
        from carr_library import semantic
        approved = copy.deepcopy(semantic.APPROVED_MANIFEST)
        for name in approved["hashes"]:
            raw = ("SYNTHETIC NEVER-EXECUTED MODEL: " + name).encode("utf-8")
            payload["models/minilm/" + name] = raw
            approved["hashes"][name] = sha(raw)
        monkeypatch.setattr(semantic, "APPROVED_MANIFEST", approved)
        payload["models/minilm-manifest.json"] = encoded(approved)
        payload["models/MODEL_LICENSE.txt"] = b"SYNTHETIC MODEL LICENSE FIXTURE\n"
    if launcher:
        from tests.packaging.test_res14_pe_admission import image
        binary = bytes(image())
        identities = {}
        for name in ("launcher.c", "launcher_core.h", "launcher.rc", "launcher.manifest"):
            raw = subprocess.check_output(["git", "-C", str(ROOT.parent), "show",
                                           f"{commit}:carr-library/packaging/native-launcher/{name}"])
            identities[name] = sha(raw)
        payload["ResearchLibrary.exe"] = binary
        payload["native-launcher-build.json"] = encoded({
            "schema": 1, "release_status": "unsigned-private-candidate",
            "source_sha256": identities, "pe": {"sha256": sha(binary)}})
    if spelling:
        verifier = load("install_windows")
        wheel = b"SYNTHETIC NEVER-INSTALLED SPELLING WHEEL\n".ljust(224323, b"\0")
        monkeypatch.setattr(verifier, "SPELLCHECK_SHA256", sha(wheel))
        selected_package = core._module("res10_private_package")
        original_package_load = selected_package.module
        original_core_load = core._module
        selected_delivery = original_package_load("create_delivery")
        # The archive publisher independently reloads its trusted verifier.
        # Keep that real verifier on the same explicit synthetic fixture pin.
        monkeypatch.setattr(selected_delivery, "_trusted_installer", lambda: verifier)
        monkeypatch.setattr(selected_package, "module",
                            lambda name: verifier if name == "install_windows" else
                            selected_delivery if name == "create_delivery" else original_package_load(name))
        monkeypatch.setattr(core, "_module", lambda name:
                            verifier if name == "install_windows" else
                            selected_package if name == "res10_private_package" else original_core_load(name))
        payload["wheelhouse/" + verifier.SPELLCHECK_WHEEL] = wheel
        payload["spelling-component.json"] = encoded({
            "wheel": verifier.SPELLCHECK_WHEEL, "size": len(wheel), "sha256": sha(wheel),
            "provenance": {"version": "0.1.7+carr.1", "license": "MPL-2.0"}})
        payload["install.lock"] = ((bundle / "install.lock").read_bytes()
                                  + ("spylls==0.1.7+carr.1 --hash=sha256:" + sha(wheel) + "\n").encode())
        payload["notices/spelling/LICENSE"] = b"SYNTHETIC SPELLING LICENSE FIXTURE\n"
        payload["notices/spelling/spellcheck-sbom.json"] = encoded({"synthetic": True})
        payload["runtime-sbom.cdx.json"] = encoded({"synthetic": True})
    for document in (base, original, local):
        document["bundled_model"] = model
        document["bundled_launcher"] = launcher
    for name, raw in payload.items():
        target = bundle / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        for document in (base, original, local):
            document["files"][name] = sha(raw)
    (bundle / "bundle-manifest.json").write_bytes(encoded(base))
    documents[core.PROOFS[3]]["full_dependency_count"] = 55 + int(spelling)
    _rebind_proof_bytes(evidence, documents)
    return prepared


@pytest.mark.parametrize("model,launcher,spelling", [
    (False, False, False), (True, False, False), (False, True, False), (False, False, True),
    (True, True, False), (True, False, True), (False, True, True), (True, True, True),
], ids=["ocr", "model", "launcher", "spelling", "model-launcher", "model-spelling",
        "launcher-spelling", "model-launcher-spelling"])
def test_optional_core_profiles_publish_exact_inventory_and_keep_native_local(
        prepared, monkeypatch, model, launcher, spelling):
    _rich_profile(prepared, monkeypatch, model=model, launcher=launcher, spelling=spelling)
    bundle, evidence, commit, output = prepared
    before = {p.relative_to(bundle): p.read_bytes() for p in bundle.rglob("*") if p.is_file()}
    expected = json.loads((evidence / "core-bundle-manifest.json").read_bytes())
    core.deliver_core(*prepared)
    assert {p.relative_to(bundle): p.read_bytes() for p in bundle.rglob("*") if p.is_file()} == before
    prefix = "Universal-Research-Library/"
    with ZipFile(next(output.glob("*-Application-*.zip"))) as archive:
        assert {name for name in archive.namelist() if not name.endswith("/")} == {
            prefix + name for name in (*expected["files"], "bundle-manifest.json")
            if name != "ocr-corresponding-source.tar"}
        assert archive.read(prefix + "bundle-manifest.json") == (evidence / core.PROOFS[0]).read_bytes()
        for name, checksum in expected["files"].items():
            if name != "ocr-corresponding-source.tar":
                assert sha(archive.read(prefix + name)) == checksum
        assert not any(name.casefold().startswith(prefix.casefold() + component)
                       for name in archive.namelist()
                       for component in ("native-runtime/", "audio-runtime/"))
    with ZipFile(next(output.glob("*-Sources-*.zip"))) as archive:
        assert {name for name in archive.namelist() if not name.endswith("/")} == {
            prefix + "ocr-corresponding-source.tar"}
        assert sha(archive.read(prefix + "ocr-corresponding-source.tar")) == expected["files"]["ocr-corresponding-source.tar"]
    for name in core.PROOFS:
        assert (output / name).read_bytes() == (evidence / name).read_bytes()
    receipt = json.loads((output / "windows-qualification.json").read_bytes())
    assert receipt["full_dependency_count"] == 55 + int(spelling)


@pytest.mark.parametrize("case", ["model-bytes", "model-revision", "launcher-bytes",
                                  "launcher-source", "spelling-wheel", "spelling-declaration",
                                  "spelling-lock"])
def test_resealed_optional_payload_cannot_replace_the_reviewed_component(prepared, monkeypatch, case):
    _rich_profile(prepared, monkeypatch)
    bundle, evidence, commit, output = prepared
    if case == "model-bytes":
        name = "models/minilm/model_optimized.onnx"
        raw = (bundle / name).read_bytes() + b"changed"
    elif case == "model-revision":
        name = "models/minilm-manifest.json"
        value = json.loads((bundle / name).read_bytes())
        value["revision"] = "0" * 40
        raw = encoded(value)
    elif case == "launcher-bytes":
        name = "ResearchLibrary.exe"
        raw = (bundle / name).read_bytes() + b"changed"
    elif case == "launcher-source":
        name = "native-launcher-build.json"
        value = json.loads((bundle / name).read_bytes())
        value["source_sha256"]["launcher.c"] = "0" * 64
        raw = encoded(value)
    elif case == "spelling-wheel":
        name = "wheelhouse/" + load("install_windows").SPELLCHECK_WHEEL
        raw = b"!" + (bundle / name).read_bytes()[1:]
    elif case == "spelling-declaration":
        name = "spelling-component.json"
        value = json.loads((bundle / name).read_bytes())
        value["provenance"]["version"] = "0.1.7+unreviewed"
        raw = encoded(value)
    else:
        name = "install.lock"
        raw = (bundle / name).read_bytes().replace(b"spylls==0.1.7+carr.1", b"spylls==0.1.7+unreviewed")
    (bundle / name).write_bytes(raw)
    base = json.loads((bundle / "bundle-manifest.json").read_bytes())
    documents = _proof_documents(evidence)
    for document in (base, documents[core.PROOFS[0]], documents[core.PROOFS[1]]):
        document["files"][name] = sha(raw)
    (bundle / "bundle-manifest.json").write_bytes(encoded(base))
    _rebind_proof_bytes(evidence, documents)
    with pytest.raises(ValueError):
        core.deliver_core(*prepared)
    assert not output.exists() and not list(output.parent.glob("res10-qualified-*"))


@pytest.mark.parametrize("name", ["models/minilm/model_optimized.onnx",
                                  "ResearchLibrary.exe", "spelling-component.json"])
@pytest.mark.parametrize("mutation", ["changed", "missing", "extra"])
def test_rich_installed_copy_keeps_exact_component_coverage(prepared, monkeypatch, name, mutation):
    _rich_profile(prepared, monkeypatch)
    _bundle, evidence, _commit, output = prepared
    documents = _proof_documents(evidence)
    files = documents[core.PROOFS[1]]["files"]
    if mutation == "changed":
        files[name] = "0" * 64
    elif mutation == "missing":
        del files[name]
    else:
        files[name + ".unreviewed"] = "0" * 64
    _rebind_proof_bytes(evidence, documents)
    with pytest.raises(ValueError, match="preserve every core byte"):
        core.deliver_core(*prepared)
    assert not output.exists()


@pytest.mark.parametrize("spelling,count", [(False, 56), (True, 55), (True, 57),
                                            (False, 55.0), (True, True)])
def test_receipt_dependency_count_matches_the_exact_optional_spelling_selection(
        prepared, monkeypatch, spelling, count):
    _rich_profile(prepared, monkeypatch, spelling=spelling)
    _bundle, evidence, _commit, output = prepared
    documents = _proof_documents(evidence)
    documents[core.PROOFS[3]]["full_dependency_count"] = count
    _rebind_proof_bytes(evidence, documents)
    with pytest.raises(ValueError, match="successful Windows receipt"):
        core.deliver_core(*prepared)
    assert not output.exists()


def _trusted_profile(prepared, monkeypatch, *, spelling=False):
    """Real approved SBOM/profile and real ZIP publication; payloads remain inert."""
    _rich_profile(prepared, monkeypatch, model=False, launcher=False, spelling=spelling)
    bundle, evidence, _commit, _output = prepared
    builder = load("build_windows_bundle")
    raw = (ROOT / "packaging/windows-semantic-trusted-client-sbom.cdx.json").read_bytes()
    if spelling:
        component = json.loads((ROOT / "packaging/spellcheck-sbom.json").read_bytes())
        raw = builder.spellcheck_sbom_bytes(json.loads(raw), {
            "component": component["components"][0],
            "dependency": component["dependencies"][0],
        })
    name = "runtime-sbom.cdx.json"
    (bundle / name).write_bytes(raw)
    base = json.loads((bundle / "bundle-manifest.json").read_bytes())
    documents = _proof_documents(evidence)
    for value in (base, documents[core.PROOFS[0]], documents[core.PROOFS[1]]):
        value["files"][name] = sha(raw)
    (bundle / "bundle-manifest.json").write_bytes(encoded(base))
    documents[core.PROOFS[3]]["full_dependency_count"] = 57 + int(spelling)
    _rebind_proof_bytes(evidence, documents)
    return raw


@pytest.mark.parametrize("spelling", [False, True])
def test_exact_trusted_core_keeps_every_byte_and_original_native_transfer_boundary(
        prepared, monkeypatch, spelling):
    raw = _trusted_profile(prepared, monkeypatch, spelling=spelling)
    bundle, evidence, commit, output = prepared
    before = {p.relative_to(bundle): p.read_bytes() for p in bundle.rglob("*") if p.is_file()}
    core.deliver_core(*prepared)
    assert {p.relative_to(bundle): p.read_bytes() for p in bundle.rglob("*") if p.is_file()} == before
    with ZipFile(next(output.glob("*-Application-*.zip"))) as archive:
        assert archive.read("Universal-Research-Library/runtime-sbom.cdx.json") == raw
        assert not any(name.casefold().startswith("universal-research-library/native-runtime/")
                       for name in archive.namelist())
    receipt = json.loads((output / "windows-qualification.json").read_bytes())
    assert receipt["full_dependency_count"] == 57 + int(spelling)


@pytest.mark.parametrize("spelling,count", [(False, 55), (False, 58), (True, 56), (True, 57)])
def test_exact_trusted_inventory_cannot_borrow_a_different_dependency_count(
        prepared, monkeypatch, spelling, count):
    _trusted_profile(prepared, monkeypatch, spelling=spelling)
    _bundle, evidence, _commit, output = prepared
    documents = _proof_documents(evidence)
    documents[core.PROOFS[3]]["full_dependency_count"] = count
    _rebind_proof_bytes(evidence, documents)
    with pytest.raises(ValueError, match="successful Windows receipt"):
        core.deliver_core(*prepared)
    assert not output.exists()


@pytest.mark.parametrize("mutation", ["missing", "changed", "base-substitution"])
def test_trusted_receipt_requires_its_exact_sealed_extended_sbom(prepared, monkeypatch, mutation):
    _trusted_profile(prepared, monkeypatch)
    bundle, evidence, _commit, output = prepared
    name = "runtime-sbom.cdx.json"
    base = json.loads((bundle / "bundle-manifest.json").read_bytes())
    documents = _proof_documents(evidence)
    if mutation == "missing":
        (bundle / name).unlink()
        for value in (base, documents[core.PROOFS[0]], documents[core.PROOFS[1]]):
            value["files"].pop(name)
    else:
        raw = ((bundle / name).read_bytes() + b"\n" if mutation == "changed" else
               (ROOT / "packaging/windows-semantic-sbom.cdx.json").read_bytes())
        (bundle / name).write_bytes(raw)
        for value in (base, documents[core.PROOFS[0]], documents[core.PROOFS[1]]):
            value["files"][name] = sha(raw)
    (bundle / "bundle-manifest.json").write_bytes(encoded(base))
    _rebind_proof_bytes(evidence, documents)
    with pytest.raises(ValueError, match="successful Windows receipt"):
        core.deliver_core(*prepared)
    assert not output.exists()


def test_extended_core_lock_preserves_all_base_pins_and_only_adds_the_trust_client():
    builder = load("build_windows_bundle")
    base = builder.read_lock(ROOT / "packaging/windows-semantic-cp311.lock")
    extended = builder.read_lock(ROOT / "packaging/windows-semantic-trusted-client-cp311.lock")
    assert len(base) == 55 and len(extended) == 57
    assert set(extended) - set(base) == {"securesystemslib", "tuf"}
    assert {name: extended[name] for name in base} == base
    bom = builder.load_runtime_sbom(
        (ROOT / "packaging/windows-semantic-trusted-client-sbom.cdx.json").read_bytes())
    builder.validate_runtime_sbom(bom, extended)
