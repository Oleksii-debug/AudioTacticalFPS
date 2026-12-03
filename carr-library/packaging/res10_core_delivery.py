"""Bind a transferable core to its separately qualified local Windows install.

Only source, receipts and hashes cross the delivery boundary. The installed
bundle's exact native supplement remains on the computer that prepared it.
Existing native activation, offline installation and transfer gates are reused.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile


HERE = Path(__file__).resolve().parent
PROOFS = ("core-bundle-manifest.json", "local-bundle-manifest.json",
          "native-runtime-manifest.json", "windows-qualification.json",
          "core-installation-binding.json")


def _module(name):
    spec = importlib.util.spec_from_file_location("res10_core_" + name, HERE / (name + ".py"))
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _read(verifier, root, name):
    return verifier._read_metadata(root, root / name, verifier.MAX_MANIFEST)


def _native_inventory(verifier, raw):
    """Derive permitted additions from the current pinned source, not a flag."""
    from carr_library import native_runtime
    lock_raw = _read(verifier, HERE, "native-runtime/source-lock.json")
    if _sha(lock_raw) != native_runtime.SOURCE_LOCK_SHA256:
        raise ValueError("The native source lock differs from the reviewed application.")
    lock = verifier._decode_metadata(lock_raw)
    expected = {entry["destination"]: entry["sha256"]
                for entry in lock["selected_original_files"].values()}
    expected.update({"provenance/source-lock.json": _sha(lock_raw),
                     "provenance/pe-compatibility.json": _sha(_read(verifier, HERE, "native-runtime/pe-compatibility.json")),
                     "README.txt": _sha(_read(verifier, HERE, "native-runtime/README.txt"))})
    inner = verifier._decode_metadata(raw)
    expected_inner = {"schema": 1, "target": "Windows x64",
                      "use_scope": "private-local-installation",
                      "source_lock_sha256": native_runtime.SOURCE_LOCK_SHA256,
                      "files": expected}
    if (set(expected) != native_runtime.FILES or type(inner) is not dict
            or type(inner.get("schema")) is not int or inner != expected_inner):
        raise ValueError("The local native inventory differs from the reviewed exact supplement.")
    return {"native-runtime/" + name: checksum for name, checksum in
            dict(expected, **{native_runtime.MANIFEST: _sha(raw)}).items()}


def _relationship(verifier, core_raw, local_raw, native_raw, receipt_raw, commit):
    core = verifier._manifest(HERE, core_raw)
    local = verifier._manifest(HERE, local_raw)
    receipt = verifier._decode_metadata(receipt_raw)
    package = _module("res10_private_package")
    if (type(receipt) is not dict or type(receipt.get("schema")) is not int or receipt["schema"] != 1
            or receipt.get("status") != "PASS" or receipt.get("platform") != "win32"
            or receipt.get("source_commit") != commit or local.get("source_commit") != commit
            or core.get("source_commit") != commit
            or type(receipt.get("full_dependency_count")) is not int or receipt["full_dependency_count"] != 55
            or any(receipt.get(gate) != "PASS" for gate in package.WINDOWS_GATES)
            or receipt.get("manifest_sha256") != _sha(local_raw)):
        raise ValueError("A successful Windows receipt for the exact locally installed manifest is required.")
    for flag, expected in (("bundled_python", True), ("bundled_ocr", True),
                           ("bundled_audio_runtime", False),
                           ("bundled_launcher", False)):
        if core.get(flag) is not expected or local.get(flag) is not expected:
            raise ValueError("The evidence does not describe the reviewed OCR transfer-core profile.")
    if type(core.get("bundled_model")) is not bool or local.get("bundled_model") is not core["bundled_model"]:
        raise ValueError("Core and installed semantic model profiles must agree.")
    semantic_manifest = core["files"].get("models/minilm-manifest.json")
    if core["bundled_model"] and (
            semantic_manifest is None or receipt.get("semantic_inference") != "PASS"
            or receipt.get("semantic_model_manifest_sha256") != semantic_manifest):
        raise ValueError("Actual installed semantic inference must qualify this exact model manifest.")
    delivery = _module("create_delivery")
    delivery._require_transferable_runtime_inventory(core)
    if local.get("bundled_native_runtime") is not True:
        raise ValueError("The local installed receipt must contain the reviewed native supplement.")
    support = {"SetupLocalNative.cmd", "LOCAL_NATIVE_COPY_SETUP.txt",
               "tools/native-copy/setup_local_native_copy.py",
               "tools/native-copy/prepare_native_runtime.py",
               "tools/native-copy/add_native_runtime.py",
               "tools/native-copy/install_windows.py",
               "tools/native-copy/native-runtime/source-lock.json"}
    if not support.issubset(core["files"]):
        raise ValueError("The transfer core lacks the explicit owner-local native setup route.")
    ignored = {"files", "bundled_native_runtime"}
    if ({key: value for key, value in core.items() if key not in ignored}
            != {key: value for key, value in local.items() if key not in ignored}):
        raise ValueError("Local native preparation changed the source or core profile.")
    additions = _native_inventory(verifier, native_raw)
    if local["files"] != {**core["files"], **additions}:
        raise ValueError("Local preparation must preserve every core byte and add only the exact native inventory.")
    binding = {"schema": 1, "kind": "transfer-core-to-owner-local-installation",
               "status": "PASS", "source_commit": commit, "platform": "win32",
               "core_manifest_sha256": _sha(core_raw),
               "local_manifest_sha256": _sha(local_raw),
               "windows_qualification_sha256": _sha(receipt_raw),
               "native_manifest_sha256": _sha(native_raw),
               "core_payload_files": len(core["files"]), "native_additions": len(additions),
               "transferred_native_runtime": False,
               "installed_scope": "locally augmented bundle",
               "transferred_scope": "unchanged core",
               "nvda": "NOT_CLAIMED", "signed_release": "NOT_CLAIMED"}
    if core["bundled_model"]:
        binding.update(semantic_inference="PASS", semantic_model_manifest_sha256=semantic_manifest)
    return core, binding


def _verify_semantic_model(root, verifier, manifest):
    """Admit only the approved MiniLM snapshot and the current reviewed notice."""
    from carr_library.semantic import APPROVED_MANIFEST, verify_model_bundle
    paths = {name for name in manifest["files"] if name.casefold().startswith("models/")}
    if manifest.get("bundled_model") is False:
        if paths:
            raise ValueError("The model-free core cannot contain undeclared model payload.")
        return
    expected = {"models/minilm/" + name for name in APPROVED_MANIFEST["hashes"]}
    expected.update(("models/minilm-manifest.json", "models/MODEL_LICENSE.txt"))
    if manifest.get("bundled_model") is not True or paths != expected:
        raise ValueError("The semantic core must contain exactly the approved MiniLM inventory and notice.")
    root = _module("create_delivery")._absolute(root)
    inner_name = "models/minilm-manifest.json"
    inner = verifier._read_metadata(root, root / inner_name, 64_000,
                                    expected=manifest["files"][inner_name])
    verify_model_bundle(root / "models" / "minilm", verifier._decode_metadata(inner))
    notice_name = "models/MODEL_LICENSE.txt"
    notice = verifier._read_metadata(root, root / notice_name, 128 * 1024,
                                     expected=manifest["files"][notice_name])
    reviewed = verifier._read_metadata(HERE, HERE / "MODEL_LICENSE.txt", 128 * 1024)
    if notice != reviewed:
        raise ValueError("The semantic core must preserve the current reviewed MiniLM license notice.")


def _require_windows():
    if os.name != "nt":
        raise RuntimeError("Bind the core after the actual Windows installation qualification.")


def bind_core(core, installed, qualification, commit, output):
    """Capture the exact relationship only after native Windows acceptance."""
    _require_windows()
    package = _module("res10_private_package")
    package.source(commit)
    delivery, verifier = _module("create_delivery"), _module("install_windows")
    core, installed, qualification, output = (delivery._absolute(p) for p in
                                             (core, installed, qualification, output))
    parents = [*delivery._directories(core), *delivery._directories(installed),
               *delivery._directories(qualification.parent), *delivery._directories(output.parent)]
    if (os.path.lexists(output) or core.is_relative_to(installed) or installed.is_relative_to(core)
            or any(output.is_relative_to(p) or p.is_relative_to(output)
                   for p in (core, installed, qualification))):
        raise ValueError("Core, local installation, qualification and new evidence need separate paths.")
    raw = {"core-bundle-manifest.json": _read(verifier, core, "bundle-manifest.json"),
           "local-bundle-manifest.json": _read(verifier, installed, "bundle-manifest.json"),
           "native-runtime-manifest.json": _read(verifier, installed, "native-runtime/native-manifest.json"),
           "windows-qualification.json": _read(verifier, qualification.parent, qualification.name)}
    manifest, binding = _relationship(verifier, raw[PROOFS[0]], raw[PROOFS[1]],
                                       raw[PROOFS[2]], raw[PROOFS[3]], commit)
    verifier.verify(core, manifest_bytes=raw[PROOFS[0]])
    verifier.verify(installed, manifest_bytes=raw[PROOFS[1]])
    _verify_semantic_model(core, verifier, manifest)
    from carr_library import native_runtime
    native_runtime.verify_native_runtime(installed / "native-runtime")
    marker = installed / ".venv" / ".installation-complete"
    if verifier._file_info(installed, marker).st_size != 0:
        raise ValueError("The actual local installation marker is missing or invalid.")
    for name in package.CORE_METADATA:
        raw[name] = verifier._read_metadata(core, core / name, verifier.MAX_MANIFEST,
                                             expected=manifest["files"][name])
    raw[PROOFS[4]] = (json.dumps(binding, indent=2, sort_keys=True) + "\n").encode("utf-8")
    with tempfile.TemporaryDirectory(prefix="res10-core-evidence-", dir=output.parent) as temporary:
        staged = Path(temporary) / "evidence"
        staged.mkdir()
        for name, body in raw.items():
            target = staged / name
            target.parent.mkdir(parents=True, exist_ok=True)
            delivery._write_verified_bytes(target, body, lambda: False)
        if (_read(verifier, core, "bundle-manifest.json") != raw[PROOFS[0]]
                or _read(verifier, installed, "bundle-manifest.json") != raw[PROOFS[1]]):
            raise ValueError("Core or local installation manifest changed before receipt publication.")
        delivery._unchanged_directories(parents)
        from carr_library.file_publication import publish_directory_no_replace
        publish_directory_no_replace(staged, output)
    print(json.dumps({"output": str(output), **binding}, indent=2))
    return binding


def deliver_core(bundle, evidence, commit, output):
    """Publish the exact core only; retain native qualification as separate proof."""
    package, verifier = _module("res10_private_package"), _module("install_windows")
    package.source(commit)
    evidence = _module("create_delivery")._absolute(evidence)
    raw = {name: _read(verifier, evidence, name) for name in PROOFS}
    manifest, expected = _relationship(verifier, raw[PROOFS[0]], raw[PROOFS[1]],
                                        raw[PROOFS[2]], raw[PROOFS[3]], commit)
    binding = verifier._decode_metadata(raw[PROOFS[4]])
    if (type(binding) is not dict or type(binding.get("schema")) is not int
            or type(binding.get("transferred_native_runtime")) is not bool
            or type(binding.get("core_payload_files")) is not int
            or type(binding.get("native_additions")) is not int or binding != expected):
        raise ValueError("The core-to-installation receipt does not match these exact manifests.")
    _verify_semantic_model(bundle, verifier, manifest)
    return package.publish_qualified(bundle, evidence, commit, output,
                                     raw=raw[PROOFS[0]], manifest=manifest,
                                     metadata=package.CORE_METADATA, proofs=raw)
