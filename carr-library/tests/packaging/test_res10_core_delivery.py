"""Exact local-only receipt admission with inert Windows-shaped payloads.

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
             "wheelhouse/universal_research_library-1.0-py3-none-any.whl", "ocr-corresponding-source.tar"}
    helpers = core._module("create_delivery").OWNER_LOCAL_SETUP_SOURCES
    names.update(helpers)
    files = {name: b"SYNTHETIC NEVER-EXECUTED WINDOWS PAYLOAD\n" for name in names}
    files["install.lock"] = b"fixture==1.0 --hash=sha256:" + b"0" * 64 + b"\n"
    files.update({name: (ROOT / "packaging" / source).read_bytes() for name, source in helpers.items()})
    # These are inert local wheel placeholders. Local receipt verification
    # must never turn them into a transferable archive.
    files["wheelhouse/numpy-2.3.5-cp311-cp311-win_amd64.whl"] = b"inert local numpy"
    files["wheelhouse/pypdfium2-5.13.0-py3-none-win_amd64.whl"] = b"inert local pdfium"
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
    receipt = dict(schema=2, status="PASS", platform="win32", source_commit=commit,
                   profile="owner-local-bootstrap-base", transferred_runtime_payloads=False,
                   full_dependency_count=55, manifest_sha256=sha(encoded(local)),
                   **{gate: "PASS" for gate in package.WINDOWS_GATES})
    binding = dict(schema=2, kind="owner-local-base-to-installation", status="PASS",
                   source_commit=commit, platform="win32", core_manifest_sha256=sha(encoded(observed)),
                   local_manifest_sha256=sha(encoded(local)), windows_qualification_sha256=sha(encoded(receipt)),
                   native_manifest_sha256=sha(native_raw), core_payload_files=len(observed["files"]),
                   native_additions=len(native_files) + 1, transferred_native_runtime=False,
                   transferred_runtime_payloads=False,
                   installed_scope="locally acquired and augmented bundle",
                   transferred_scope="first-party wheel, setup source and receipts only",
                   nvda="NOT_CLAIMED", signed_release="NOT_CLAIMED")
    raw = {"core-bundle-manifest.json": encoded(observed), "local-bundle-manifest.json": encoded(local),
           "native-runtime-manifest.json": native_raw, "windows-qualification.json": encoded(receipt),
           "core-installation-binding.json": encoded(binding)}
    for name, body in raw.items():
        (evidence / name).write_bytes(body)
    return bundle, evidence, commit, output


def test_local_receipts_preserve_exact_inputs_and_do_not_authorize_transfer(prepared):
    bundle, evidence, commit, output = prepared
    before = {p.relative_to(evidence): p.read_bytes() for p in evidence.rglob("*") if p.is_file()}
    manifest, binding, raw = core.read_proofs(evidence, commit)
    assert binding["schema"] == 2 and binding["transferred_runtime_payloads"] is False
    assert binding["kind"] == "owner-local-base-to-installation"
    assert raw[core.PROOFS[0]] == (evidence / core.PROOFS[0]).read_bytes()
    assert raw[core.PROOFS[1]] == (evidence / core.PROOFS[1]).read_bytes()
    assert {p.relative_to(evidence): p.read_bytes() for p in evidence.rglob("*") if p.is_file()} == before
    with pytest.raises(ValueError, match="NumPy/PDFium"):
        core._module("create_delivery")._require_transferable_runtime_inventory(manifest)
    assert not output.exists() and not list(output.parent.rglob("*.zip"))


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
        core.read_proofs(evidence, commit)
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
    elif case == "missing-setup": original["files"].pop("SetupOnThisPC.cmd")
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
        core.read_proofs(evidence, commit)
    assert not output.exists() and not list(output.parent.glob("res10-qualified-*"))


def test_current_install_helper_identity_cannot_be_substituted(prepared):
    _bundle, evidence, commit, output = prepared
    source = json.loads((evidence / core.PROOFS[0]).read_bytes())
    source["files"]["tools/install-setup/setup_local_install.py"] = "0" * 64
    (evidence / core.PROOFS[0]).write_bytes(encoded(source))
    with pytest.raises(ValueError, match="exact trusted source"):
        core.read_proofs(evidence, commit)
    assert not output.exists()


@pytest.mark.parametrize("field,value", [("schema", 1), ("profile", "historical-transfer-core"),
                                         ("transferred_runtime_payloads", True),
                                         ("transferred_runtime_payloads", 0)])
def test_historical_or_transferred_receipt_cannot_be_relabelled(prepared, field, value):
    _bundle, evidence, commit, output = prepared
    receipt = json.loads((evidence / core.PROOFS[3]).read_bytes())
    receipt[field] = value
    (evidence / core.PROOFS[3]).write_bytes(encoded(receipt))
    with pytest.raises(ValueError, match="successful Windows receipt"):
        core.read_proofs(evidence, commit)
    assert not output.exists()


def test_non_windows_host_cannot_create_actual_installed_binding(prepared, monkeypatch):
    bundle, evidence, commit, output = prepared
    monkeypatch.setattr(core, "os", SimpleNamespace(name="posix"))
    with pytest.raises(RuntimeError, match="actual Windows"):
        core.bind_core(bundle, bundle.parent / "local", evidence / "windows-qualification.json", commit, output)
    assert not output.exists()
