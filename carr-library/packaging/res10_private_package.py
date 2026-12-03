"""Assemble the existing OCR desktop bundle and reproduce qualified private bytes.

This orchestrates the existing builders. It publishes no runtime binaries.
Use ``assemble`` on Windows for qualification, then use the uploaded first-party
wheel with ``assemble --wheel`` locally. ``verify-local`` compares every byte
against the successful Windows receipt using disposable staging; it creates no
transfer archive and does not run the installer. ``deliver`` still requires the
separate distribution gate, which refuses this local-only native supplement.
The profile includes no semantic model, audio runtime or native EXE launcher.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
METADATA = ("ocr/ocr-manifest.json", "native-runtime/native-manifest.json",
            "notices/wheels/SOURCES.json")


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def module(name):
    spec = importlib.util.spec_from_file_location("res10_" + name, HERE / (name + ".py"))
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def run(*arguments):
    subprocess.run([str(value) for value in arguments], cwd=ROOT, check=True)


def tool(name, *arguments):
    run(sys.executable, "-B", HERE / name, *arguments)


def source(commit):
    actual = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    if actual != commit:
        raise ValueError("The checkout must match the selected exact source commit.")


def download(record, destination):
    if destination.exists():
        if digest(destination) != record["sha256"]:
            raise ValueError("Cached input differs: " + destination.name)
        return
    temporary = destination.with_suffix(destination.suffix + ".part")
    try:
        maximum = record.get("size", 512 * 1024 * 1024)
        with urllib.request.urlopen(record["url"], timeout=60) as response, temporary.open("xb") as output:
            total = 0
            while block := response.read(1024 * 1024):
                total += len(block)
                if total > maximum:
                    raise ValueError("Pinned input exceeds its size limit.")
                output.write(block)
        if ("size" in record and total != record["size"]) or digest(temporary) != record["sha256"]:
            raise ValueError("Pinned input checksum or size differs.")
        temporary.rename(destination)
    finally:
        temporary.unlink(missing_ok=True)


def assemble(work, commit, wheel=None):
    source(commit)
    work = work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    cache = work / "cache"
    cache.mkdir(exist_ok=True)
    bundle = work / "bundle"
    if bundle.exists() or (work / "base-bundle").exists():
        raise FileExistsError("Use a new assembly directory; only its download cache may exist.")
    build = module("build_windows_bundle")
    pins = build.read_lock(HERE / "windows-semantic-cp311.lock")
    if len(pins) != 55 or pins["numpy"][0] != "2.3.5" or pins["py3langid"][0] != "0.4.0":
        raise ValueError("This qualification profile requires the reviewed FULL 55-pin inventory.")
    wheelhouse = work / "wheelhouse"
    run(sys.executable, "-m", "pip", "download", "--only-binary=:all:", "--no-deps",
        "--require-hashes", "--platform", "win_amd64", "--python-version", "311",
        "--implementation", "cp", "--abi", "cp311", "-r", HERE / "windows-semantic-cp311.lock",
        "--dest", wheelhouse)
    if wheel is None:
        application = work / "application"
        application.mkdir()
        run(sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation",
            "--wheel-dir", application, ROOT)
        wheels = list(application.glob("universal_research_library-*.whl"))
        if len(wheels) != 1:
            raise ValueError("Expected exactly one first-party application wheel.")
        wheel = wheels[0]
    wheel = wheel.resolve()
    python_lock = json.loads((HERE / "windows-python.json").read_bytes())["download"]
    native_lock = json.loads((HERE / "native-runtime/source-lock.json").read_bytes())["package"]
    download(python_lock, cache / "windows-python.tar.gz")
    download(native_lock, cache / "native-runtime.conda")
    tool("prepare_windows_ocr.py", "--cache", cache / "ocr", "--output", work / "ocr",
         "--source-archive", work / "ocr-corresponding-source.tar", "--download")
    tool("prepare_native_runtime.py", "--package", cache / "native-runtime.conda",
         "--output", work / "native-runtime")
    tool("build_windows_bundle.py", "--wheel", wheel, "--wheelhouse", wheelhouse,
         "--lock", HERE / "windows-semantic-cp311.lock", "--sbom", HERE / "windows-semantic-sbom.cdx.json",
         "--python-archive", cache / "windows-python.tar.gz", "--ocr-dir", work / "ocr",
         "--ocr-source-archive", work / "ocr-corresponding-source.tar", "--source-commit", commit,
         "--output", work / "base-bundle")
    tool("add_native_runtime.py", "--bundle", work / "base-bundle",
         "--native-runtime", work / "native-runtime", "--output", bundle)
    evidence = work / "public-evidence"
    evidence.mkdir()
    shutil.copyfile(wheel, evidence / wheel.name)
    for relative in ("bundle-manifest.json", "application-source.json", *METADATA):
        target = evidence / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(bundle / relative, target)
    tool("audit_wheel_license_evidence.py", "--lock", HERE / "windows-semantic-cp311.lock",
         "--sbom", HERE / "windows-semantic-sbom.cdx.json", "--wheelhouse", wheelhouse,
         "--notices", HERE / "wheel-notices", "--output", evidence / "wheel-license-evidence.json")
    print(json.dumps({"status": "ASSEMBLED_NOT_QUALIFIED", "source_commit": commit,
                      "bundle": str(bundle), "manifest_sha256": digest(bundle / "bundle-manifest.json")}))


def _reconstruct(bundle, evidence, commit, output):
    source(commit)
    delivery, verifier = module("create_delivery"), module("install_windows")
    bundle, evidence = (delivery._absolute(path) for path in (bundle, evidence))
    parents = [*delivery._directories(bundle), *delivery._directories(evidence)]
    if bundle.is_relative_to(evidence) or evidence.is_relative_to(bundle):
        raise ValueError("Use separate ordinary input directories and a new outside delivery destination.")
    if output is not None:
        output = delivery._absolute(output)
        if (os.path.lexists(output) or any(output.is_relative_to(path) or path.is_relative_to(output)
                                         for path in (bundle, evidence))):
            raise ValueError("Use separate ordinary input directories and a new outside delivery destination.")
    stage_parent = bundle.parent if output is None else output.parent
    parents.extend(delivery._directories(stage_parent))
    receipt_raw = verifier._read_metadata(evidence, evidence / "qualification.json", 64 * 1024)
    receipt = verifier._decode_metadata(receipt_raw)
    raw = verifier._read_metadata(evidence, evidence / "bundle-manifest.json", verifier.MAX_MANIFEST)
    manifest = verifier._manifest(evidence, raw)
    gates = ("offline_install", "production_native_checks", "shipped_launchers", "installed_desktop",
             "installed_contracts", "native_ocr_controls", "installed_payload_integrity")
    if (type(receipt) is not dict or type(receipt.get("schema")) is not int
            or receipt["schema"] != 1
            or receipt.get("status") != "PASS" or receipt.get("platform") != "win32"
            or receipt.get("source_commit") != commit or manifest.get("source_commit") != commit
            or any(receipt.get(gate) != "PASS" for gate in gates)
            or type(receipt.get("full_dependency_count")) is not int or receipt["full_dependency_count"] != 55
            or receipt.get("manifest_sha256") != hashlib.sha256(raw).hexdigest()):
        raise ValueError("A successful Windows receipt for this exact manifest and source is required.")
    for flag, expected in (("bundled_python", True), ("bundled_ocr", True),
                           ("bundled_native_runtime", True), ("bundled_model", False),
                           ("bundled_audio_runtime", False), ("bundled_launcher", False)):
        if manifest.get(flag) is not expected:
            raise ValueError("Windows receipt does not describe this private OCR package profile.")
    local_raw = verifier._read_metadata(bundle, bundle / "bundle-manifest.json", verifier.MAX_MANIFEST)
    local = verifier._manifest(bundle, local_raw)
    if ({k: v for k, v in manifest.items() if k != "files"}
            != {k: v for k, v in local.items() if k != "files"}
            or set(manifest["files"]) != set(local["files"])):
        raise ValueError("Reconstructed package profile or file inventory differs from Windows.")
    verifier.verify(bundle, manifest_bytes=local_raw)
    # These three generated JSON files use host newline translation in existing
    # builders. Reuse the observed Windows bytes only when their parsed contents
    # are valid and bytes differ only by CRLF/LF; executable, model, source and license bytes are never adapted.
    adapted = {}
    for relative in METADATA:
        if local["files"][relative] != manifest["files"][relative]:
            original = verifier._read_metadata(bundle, bundle / relative, verifier.MAX_MANIFEST,
                                               expected=local["files"][relative])
            observed = verifier._read_metadata(evidence, evidence / relative, verifier.MAX_MANIFEST,
                                               expected=manifest["files"][relative])
            verifier._decode_metadata(original)
            verifier._decode_metadata(observed)
            # Python equality treats JSON true as equal to 1. Only actual
            # CRLF/LF translation is authorized, not a change of JSON bytes.
            if original.replace(b"\r\n", b"\n") != observed.replace(b"\r\n", b"\n"):
                raise ValueError("Generated metadata differs from the qualified content: " + relative)
            adapted[relative] = observed
    # Never rewrite the supplied input tree. Copy admitted bytes into a fresh,
    # exclusively created stage, then let the existing verifier and delivery
    # publisher check the entire exact Windows inventory again.
    with tempfile.TemporaryDirectory(prefix="res10-qualified-", dir=stage_parent) as temporary:
        staged = Path(temporary) / "bundle"
        staged.mkdir()
        for relative, expected in manifest["files"].items():
            target = staged / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as destination:
                if relative in adapted:
                    destination.write(adapted[relative])
                else:
                    with delivery._file(bundle / relative) as stream:
                        delivery._stream(stream, lambda: False, destination=destination, limit=delivery.MAX_FILE)
            if digest(target) != expected:
                raise ValueError("A reconstructed payload differs from Windows: " + relative)
        (staged / "bundle-manifest.json").write_bytes(raw)
        verifier.verify(staged, manifest_bytes=raw)
        delivery._unchanged_directories(parents)
        if output is None:
            # Exact byte reconstruction is not an entitlement to transfer, nor
            # a new installed Windows execution. Nothing leaves the temporary stage.
            return dict(status="VERIFIED_LOCAL_RECONSTRUCTION", source_commit=commit,
                        windows_manifest_sha256=hashlib.sha256(raw).hexdigest(),
                        local_manifest_sha256=hashlib.sha256(local_raw).hexdigest(),
                        windows_receipt_sha256=hashlib.sha256(receipt_raw).hexdigest(),
                        verified_payload_files=len(manifest["files"]),
                        adapted_metadata=sorted(adapted), transfer_clearance="NOT_ESTABLISHED",
                        installed_execution="NOT_RUN")
        ready = Path(temporary) / "delivery"
        result = delivery.create_delivery(staged, commit, ready)
        delivery._write_verified_bytes(ready / "windows-qualification.json", receipt_raw, lambda: False)
        delivery._unchanged_directories(parents)
        from carr_library.file_publication import publish_directory_no_replace
        publish_directory_no_replace(ready, output)
        result["output"] = str(output)
        return result


def verify_local(bundle, evidence, commit):
    """Verify a local assembly without publishing any payload or changing inputs."""
    return _reconstruct(bundle, evidence, commit, None)


def deliver(bundle, evidence, commit, output):
    if output is None:
        raise ValueError("A new delivery output directory is required.")
    result = _reconstruct(bundle, evidence, commit, output)
    print(json.dumps(result, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("assemble")
    build.add_argument("--work", required=True, type=Path)
    build.add_argument("--source-commit", required=True)
    build.add_argument("--wheel", type=Path, help="Exact first-party wheel from Windows qualification")
    delivery = commands.add_parser("deliver")
    delivery.add_argument("--bundle", required=True, type=Path)
    delivery.add_argument("--evidence", required=True, type=Path)
    delivery.add_argument("--source-commit", required=True)
    delivery.add_argument("--output", required=True, type=Path)
    local = commands.add_parser("verify-local", help="Verify reconstructed local bytes; never publish archives")
    local.add_argument("--bundle", required=True, type=Path)
    local.add_argument("--evidence", required=True, type=Path)
    local.add_argument("--source-commit", required=True)
    args = parser.parse_args()
    if args.command == "assemble":
        assemble(args.work, args.source_commit, args.wheel)
    elif args.command == "verify-local":
        print(json.dumps(verify_local(args.bundle, args.evidence, args.source_commit), indent=2))
    else:
        deliver(args.bundle, args.evidence, args.source_commit, args.output)


if __name__ == "__main__":
    main()
