"""Build and reproduce the qualified, transferable Resonance Windows product.

The transferred core contains Python, the full dependency profile, OCR and its
corresponding source, and the first-party launcher. Restricted native/audio
runtimes are prepared only by the owner-local setup flow. No gate is relaxed.
Only a receipt for the exact Windows-tested core permits final ZIP creation.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

import res10_private_package as common

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
GATES = (
    "online_installer", "owner_local_setup", "production_native_checks", "production_self_test",
    "installed_desktop", "installed_shortcut", "shipped_launchers", "installed_contracts",
    "native_ocr_controls", "installed_nvda", "installed_payload_integrity",
)
GENERATED_METADATA = ("ocr/ocr-manifest.json", "notices/wheels/SOURCES.json")


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def profile(manifest):
    for flag in ("bundled_python", "bundled_ocr", "bundled_launcher"):
        if manifest.get(flag) is not True:
            raise ValueError("The product requires the complete core profile: " + flag)
    for flag in ("bundled_native_runtime", "bundled_audio_runtime", "bundled_model"):
        if manifest.get(flag, False) is not False:
            raise ValueError("The transferable core must exclude owner-local components: " + flag)
    common.module("create_delivery")._require_transferable_runtime_inventory(manifest)
    for name in ("tools/native-setup/setup_local_native.py", "Install.cmd", "ResearchLibrary.exe"):
        if name not in manifest["files"]:
            raise ValueError("The product is missing its usable setup or launcher: " + name)


def assemble(work, commit, *, inputs=None, wheel=None, launcher):
    common.source(commit)
    work = work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    bundle, evidence = work / "bundle", work / "evidence"
    if bundle.exists() or evidence.exists():
        raise FileExistsError("Use a new product assembly directory.")
    inputs = (inputs or work / "inputs").resolve()
    inputs.mkdir(parents=True, exist_ok=True)
    build = common.module("build_windows_bundle")
    pins = build.read_lock(HERE / "windows-semantic-cp311.lock")
    if len(pins) != 55:
        raise ValueError("The complete reviewed 55-dependency profile is required.")
    wheels = inputs / "wheelhouse"
    common.run(sys.executable, "-m", "pip", "download", "--only-binary=:all:",
               "--no-deps", "--require-hashes", "--platform", "win_amd64",
               "--python-version", "311", "--implementation", "cp", "--abi", "cp311",
               "-r", HERE / "windows-semantic-cp311.lock", "--dest", wheels)
    if wheel is None:
        application = work / "application"
        application.mkdir()
        common.run(sys.executable, "-m", "pip", "wheel", "--no-deps",
                   "--no-build-isolation", "--wheel-dir", application, ROOT)
        candidates = list(application.glob("universal_research_library-*.whl"))
        if len(candidates) != 1:
            raise ValueError("Expected exactly one first-party product wheel.")
        wheel = candidates[0]
    wheel = wheel.resolve(strict=True)
    runtime = json.loads((HERE / "windows-python.json").read_bytes())["download"]
    common.download(runtime, inputs / "windows-python.tar.gz")
    if not (inputs / "ocr").exists():
        common.tool("prepare_windows_ocr.py", "--cache", inputs / "ocr-cache",
                    "--output", inputs / "ocr", "--source-archive",
                    inputs / "ocr-corresponding-source.tar", "--download")
    common.tool("build_windows_bundle.py", "--wheel", wheel, "--wheelhouse", wheels,
                "--lock", HERE / "windows-semantic-cp311.lock", "--sbom",
                HERE / "windows-semantic-sbom.cdx.json", "--python-archive",
                inputs / "windows-python.tar.gz", "--ocr-dir", inputs / "ocr",
                "--ocr-source-archive", inputs / "ocr-corresponding-source.tar",
                "--source-commit", commit, "--launcher-dir", launcher, "--output", bundle)
    manifest = json.loads((bundle / "bundle-manifest.json").read_bytes())
    profile(manifest)
    evidence.mkdir()
    for name in ("bundle-manifest.json", "application-source.json", "native-launcher-build.json",
                 *GENERATED_METADATA):
        target = evidence / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(bundle / name, target)
    shutil.copyfile(wheel, evidence / wheel.name)
    # First-party compiled bytes only; third-party runtimes remain private.
    shutil.copyfile(bundle / "ResearchLibrary.exe", evidence / "ResearchLibrary.exe")
    common.tool("audit_wheel_license_evidence.py", "--lock", HERE / "windows-semantic-cp311.lock",
                "--sbom", HERE / "windows-semantic-sbom.cdx.json", "--wheelhouse", wheels,
                "--notices", HERE / "wheel-notices", "--output", evidence / "wheel-license-evidence.json")
    result = dict(status="ASSEMBLED_NOT_QUALIFIED", source_commit=commit, bundle=str(bundle),
                  manifest_sha256=common.digest(bundle / "bundle-manifest.json"))
    print(json.dumps(result))
    return result


def qualified_manifest(evidence, commit):
    verifier = common.module("install_windows")
    raw = verifier._read_metadata(evidence, evidence / "bundle-manifest.json", verifier.MAX_MANIFEST)
    manifest = verifier._manifest(evidence, raw)
    receipt_raw = verifier._read_metadata(evidence, evidence / "qualification.json", 64 * 1024)
    receipt = verifier._decode_metadata(receipt_raw)
    if (type(receipt) is not dict or type(receipt.get("schema")) is not int or receipt["schema"] != 1
            or receipt.get("status") != "PASS" or receipt.get("platform") != "win32"
            or receipt.get("source_commit") != commit or manifest.get("source_commit") != commit
            or receipt.get("manifest_sha256") != hashlib.sha256(raw).hexdigest()
            or type(receipt.get("dependency_count")) is not int or receipt["dependency_count"] != 55
            or any(receipt.get(gate) != "PASS" for gate in GATES)):
        raise ValueError("Every installed Windows gate must pass for this exact source and core manifest.")
    profile(manifest)
    return raw, manifest, receipt_raw


def deliver(bundle, evidence, commit, output):
    """Reproduce the exact tested core, then publish one complete verified ZIP."""
    common.source(commit)
    delivery = common.module("create_delivery")
    verifier = common.module("install_windows")
    bundle, evidence, output = (delivery._absolute(p) for p in (bundle, evidence, output))
    parents = [*delivery._directories(bundle), *delivery._directories(evidence),
               *delivery._directories(output.parent)]
    if (os.path.lexists(output) or bundle.is_relative_to(evidence) or evidence.is_relative_to(bundle)
            or any(output.is_relative_to(p) or p.is_relative_to(output) for p in (bundle, evidence))):
        raise ValueError("Use separate input directories and a new outside delivery destination.")
    raw, expected, receipt_raw = qualified_manifest(evidence, commit)
    local_raw = verifier._read_metadata(bundle, bundle / "bundle-manifest.json", verifier.MAX_MANIFEST)
    local = verifier._manifest(bundle, local_raw)
    verifier.verify(bundle, manifest_bytes=local_raw)
    if ({k: v for k, v in expected.items() if k != "files"}
            != {k: v for k, v in local.items() if k != "files"}
            or set(expected["files"]) != set(local["files"])):
        raise ValueError("The local product profile differs from the exact Windows-tested profile.")
    adaptations = {}
    for name, checksum in expected["files"].items():
        if local["files"][name] == checksum:
            continue
        if name not in GENERATED_METADATA:
            raise ValueError("Executable or other payload differs from Windows: " + name)
        observed = verifier._read_metadata(evidence, evidence / name, verifier.MAX_MANIFEST, expected=checksum)
        original = verifier._read_metadata(bundle, bundle / name, verifier.MAX_MANIFEST,
                                          expected=local["files"][name])
        if verifier._decode_metadata(observed) != verifier._decode_metadata(original):
            raise ValueError("Generated metadata differs from Windows: " + name)
        adaptations[name] = observed
    with tempfile.TemporaryDirectory(prefix="resonance-qualified-", dir=output.parent) as temporary:
        stage = Path(temporary) / "bundle"
        stage.mkdir()
        for name, checksum in expected["files"].items():
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as destination:
                if name in adaptations:
                    destination.write(adaptations[name])
                else:
                    with delivery._file(bundle / name) as source:
                        delivery._stream(source, lambda: False, destination=destination, limit=delivery.MAX_FILE)
            if common.digest(target) != checksum:
                raise ValueError("Product bytes changed during reconstruction: " + name)
        (stage / "bundle-manifest.json").write_bytes(raw)
        verifier.verify(stage, manifest_bytes=raw)
        admitted = delivery._manifest(raw, commit)
        delivery._require_transferable_runtime_inventory(admitted)
        ready = Path(temporary) / "delivery"
        ready.mkdir()
        name = "Resonance-Windows-" + commit[:12] + ".zip"
        delivery._write_archive(ready / name, stage, {*expected["files"], delivery.MANIFEST},
                                expected["files"], raw, lambda: False)
        inventory = {delivery.PREFIX + n: h for n, h in expected["files"].items()}
        inventory[delivery.PREFIX + delivery.MANIFEST] = hashlib.sha256(raw).hexdigest()
        archive = delivery._verify_archive(ready / name, inventory, lambda: False)
        archive.pop("_verified_stamp")
        (ready / "windows-qualification.json").write_bytes(receipt_raw)
        shutil.copyfile(stage / "START_UK.txt", ready / "Resonance-START-UK.txt")
        result = dict(schema=1, status="QUALIFIED_TRANSFERABLE_CORE", source_commit=commit,
                      manifest_sha256=hashlib.sha256(raw).hexdigest(), archive=dict(name=name, **archive),
                      payload_files=len(expected["files"]), owner_local_native_setup=True,
                      native_and_audio_runtime_transferred=False)
        (ready / "delivery-verification.json").write_bytes(encoded(result))
        (ready / "SHA256SUMS.txt").write_text(archive["sha256"] + "  " + name + "\n", encoding="ascii")
        delivery._unchanged_directories(parents)
        from carr_library.file_publication import publish_directory_no_replace
        publish_directory_no_replace(ready, output)
    print(json.dumps(result))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("assemble")
    build.add_argument("--work", type=Path, required=True)
    build.add_argument("--inputs", type=Path)
    build.add_argument("--wheel", type=Path)
    build.add_argument("--launcher", type=Path, required=True)
    build.add_argument("--source-commit", required=True)
    final = commands.add_parser("deliver")
    for name in ("bundle", "evidence", "output"):
        final.add_argument("--" + name, type=Path, required=True)
    final.add_argument("--source-commit", required=True)
    args = parser.parse_args(argv)
    if args.command == "assemble":
        assemble(args.work, args.source_commit, inputs=args.inputs, wheel=args.wheel, launcher=args.launcher)
    else:
        deliver(args.bundle, args.evidence, args.source_commit, args.output)


if __name__ == "__main__":
    main()
