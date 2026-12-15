"""Compose existing builders into the owner-local installation base.

Run only after build authorization on an explicit Windows build host.
The local-only route obtains the locked dependencies on the owner's PC and
creates a non-transferable base. SetupOnThisPC prepares native/audio inputs
locally. A local base is never a delivery archive or redistribution clearance.
The transfer route retains the independent archive admission gate.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import stat
import subprocess
import sys
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def extract_toolchain(archive: Path, target: Path, expected: dict):
    """Extract the exact pinned compiler without inheriting PowerShell modules."""
    if target.exists() or target.is_symlink():
        raise FileExistsError("Choose a new compiler extraction directory.")
    with archive.open("rb") as stream:
        if (os.fstat(stream.fileno()).st_size != expected["bytes"] or
                hashlib.file_digest(stream, "sha256").hexdigest() != expected["sha256"]):
            raise ValueError("The compiler archive differs from its pinned identity.")
        stream.seek(0)
        with zipfile.ZipFile(stream) as packed:
            seen = set()
            for entry in packed.infolist():
                name = entry.filename
                path = PurePosixPath(name)
                key = name.rstrip("/").casefold()
                canonical = path.as_posix() + ("/" if entry.is_dir() else "")
                kind = stat.S_IFMT(entry.external_attr >> 16)
                if (entry.orig_filename != name or not path.parts or path.is_absolute() or "\\" in name or
                        name != canonical or any(part in (".", "..") or ":" in part or
                        part.rstrip(" .") != part for part in path.parts) or
                        kind not in (0, stat.S_IFREG, stat.S_IFDIR) or key in seen):
                    raise ValueError("The compiler archive contains an unsafe or ambiguous path.")
                seen.add(key)
            target.mkdir(parents=False, exist_ok=False)
            packed.extractall(target)


def _admit_base(base, commit, *, local_only):
    """Reuse the same manifest, payload and owner-local setup admission.

    Local assembly is not transfer. Actual delivery/update publication still
    independently invokes the fail-closed redistribution gate.
    """
    delivery = load("owner_delivery", HERE / "create_delivery.py")
    manifest_raw = (base / "bundle-manifest.json").read_bytes()
    manifest = delivery._manifest(manifest_raw, commit)
    if not local_only:
        delivery._require_transferable_runtime_inventory(manifest)
    delivery._trusted_verify(base, manifest_bytes=manifest_raw)
    delivery._require_owner_local_setup(manifest)


def _local_preflight(work: Path, commit: str) -> Path:
    """Refuse an accidental dirty/mismatched owner checkout before acquiring inputs."""
    if not isinstance(commit, str) or len(commit) != 40 or any(
            character not in "0123456789abcdef" for character in commit):
        raise ValueError("Select the exact approved 40-character source commit.")
    actual = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, encoding="utf-8").strip()
    if actual != commit:
        raise ValueError("The checkout must match the selected exact source commit.")
    repository = Path(subprocess.check_output(
        ["git", "rev-parse", "--show-toplevel"], cwd=ROOT, text=True,
        encoding="utf-8").rstrip("\r\n")).resolve(strict=True)
    if work.is_symlink():
        raise ValueError("Choose a new non-link build directory outside the checkout.")
    destination = work.resolve()
    if destination == repository or repository in destination.parents:
        raise ValueError("Choose a new build directory outside the checkout.")
    if subprocess.check_output(
            ["git", "status", "--porcelain=v1", "-z", "--untracked-files=all",
             "--ignore-submodules=none", "--ignored=matching"], cwd=ROOT):
        raise ValueError("Use a clean checkout: tracked changes, untracked or ignored files remain.")
    return destination


def _require_transferable_planned_profile():
    """Reject the actual sealed lock before any acquisition or package creation.

    This early negative gate does not certify a different lock as transferable.
    The completed manifest must still pass independent admission.
    The existing private assembler and final owner base use this same lock.
    """
    builder = load("owner_delivery_lock", HERE / "build_windows_bundle.py")
    pins = builder.read_lock(HERE / "windows-semantic-cp311.lock")
    delivery = load("owner_delivery_rights", HERE / "create_delivery.py")
    delivery._require_transferable_wheel_projects(pins)


def assemble(work: Path, commit: str, *, local_only=False, defer_dependencies=False):
    if type(local_only) is not bool:
        raise ValueError("Explicit local-only mode must be a boolean.")
    if type(defer_dependencies) is not bool:
        raise ValueError("Explicit deferred-dependency mode must be a boolean.")
    if local_only and defer_dependencies:
        raise ValueError("Choose either local-only assembly or the deferred-dependency bootstrap.")
    if local_only and (os.environ.get("GITHUB_ACTIONS") or os.environ.get("CI")):
        raise RuntimeError("Local-only assembly must run on the owner's PC, not CI.")
    if sys.platform != "win32":
        raise RuntimeError("Build and qualify this owner-install base on Windows x64.")
    if local_only:
        work = _local_preflight(work, commit)
    elif defer_dependencies:
        deferred = load("owner_deferred_delivery", HERE / "create_deferred_delivery.py")
        deferred.require_profile()
    else:
        _require_transferable_planned_profile()
    existing = load("owner_existing_profile", HERE / "res10_private_package.py")
    existing.source(commit)
    work = work.absolute()
    if work.exists():
        raise FileExistsError("Use a new owner-delivery build directory.")
    work.mkdir(parents=True, exist_ok=False)
    # Reuse input acquisition, exact wheel provenance, OCR and notices. This
    # local native-containing intermediate is never an upload/transfer input.
    inputs = work / "inputs"
    existing.assemble(inputs, commit)
    wheels = list((inputs / "application").glob("universal_research_library-*.whl"))
    if len(wheels) != 1:
        raise ValueError("Exactly one current first-party application wheel is required.")

    model, model_manifest = work / "model", work / "model-manifest.json"
    acquire = r'''
import importlib.util, json, pathlib, shutil, sys
from huggingface_hub import hf_hub_download
spec = importlib.util.spec_from_file_location('owner_model', pathlib.Path('packaging/model_bundle.py').resolve())
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)
target, manifest = map(pathlib.Path, sys.argv[1:])
target.mkdir(parents=True, exist_ok=False)
for name in sorted(helper.FILES):
    source = hf_hub_download(helper.REPO, name, revision=helper.REVISION,
                            cache_dir=target.parent / 'model-cache', token=False)
    shutil.copyfile(source, target / name)
proof = helper.seal(target)
with manifest.open('x', encoding='utf-8') as stream:
    json.dump(proof, stream, sort_keys=True)
print(json.dumps({'status': 'PASS', 'revision': helper.REVISION, 'files': len(proof['hashes'])}))
'''
    environment = dict(os.environ, HF_HUB_OFFLINE="0", HF_HUB_DISABLE_IMPLICIT_TOKEN="1",
                       HF_HUB_DISABLE_TELEMETRY="1")
    subprocess.run([sys.executable, "-I", "-B", "-c", acquire, str(model), str(model_manifest)],
                   cwd=ROOT, env=environment, check=True, timeout=600)

    launcher = work / "launcher"
    toolchain = json.loads((HERE / "native-launcher/toolchain.lock.json").read_bytes())["x86_64-windows"]
    archive = work / "zig-x86_64-windows-0.14.1.zip"
    existing.download({**toolchain, "size": toolchain["bytes"]}, archive)
    # Recheck the pinned bytes and extract with Python. A legacy PowerShell
    # process can inherit incompatible PowerShell 7 archive modules from CI.
    # The existing builder also verifies the selected compiler before execution.
    tools = work / "launcher-tools"
    extract_toolchain(archive, tools, toolchain)
    existing.tool("native-launcher/build_launcher.py", "--zig",
                  tools / "zig-x86_64-windows-0.14.1/zig.exe", "--toolchain-archive", archive,
                  "--output-dir", launcher, "--build-probe")
    existing.tool("native-launcher/probe_windows.py", "--launcher", launcher / "ResearchLibrary.exe",
                  "--child", launcher / "windows_child_probe.exe", "--report", launcher / "windows-probe.json")

    spelling = work / "spelling"
    spelling.mkdir()
    repacker = load("owner_spelling", ROOT / "scripts/repack_spellcheck.py")
    upstream = spelling / repacker.UPSTREAM_NAME
    existing.download({"url": "https://files.pythonhosted.org/packages/cd/19/ce6fcb4b86e188983bcfc1f84e4ac6f3038ca8d68b6d70a678cdc566f66c/spylls-0.1.7-py2.py3-none-any.whl",
                       "sha256": repacker.UPSTREAM_SHA256, "size": repacker.UPSTREAM_SIZE}, upstream)
    spelling_wheel = spelling / repacker.OUTPUT_NAME
    repacker.repack(upstream, spelling_wheel)

    base = work / ("local-only-base" if local_only else
                   "deferred-local-base" if defer_dependencies else "transfer-base")
    existing.tool("build_windows_bundle.py", "--wheel", wheels[0],
                  "--wheelhouse", inputs / "wheelhouse", "--lock", HERE / "windows-semantic-cp311.lock",
                  "--sbom", HERE / "windows-semantic-sbom.cdx.json",
                  "--python-archive", inputs / "cache/windows-python.tar.gz",
                  "--model-dir", model, "--model-manifest", model_manifest,
                  "--ocr-dir", inputs / "ocr", "--ocr-source-archive", inputs / "ocr-corresponding-source.tar",
                  "--launcher-dir", launcher, "--spellcheck-wheel", spelling_wheel,
                  "--source-commit", commit, "--output", base)
    if defer_dependencies:
        # This complete intermediate is local build material, never a transfer
        # input. The separate builder physically omits the two reviewed wheels
        # and reuses the unchanged redistribution gate for all retained bytes.
        deferred.validate_base(base, commit)
    else:
        _admit_base(base, commit, local_only=local_only)
    receipt = {"schema": 1,
               "status": ("LOCAL_ONLY_ASSEMBLED_NOT_QUALIFIED" if local_only else
                          "ASSEMBLED_NOT_QUALIFIED"),
               "distribution": ("PROHIBITED_LOCAL_ONLY" if local_only else
                                "DEFERRED_BOOTSTRAP_REQUIRED" if defer_dependencies else "TRANSFER_GATE_PASSED"),
               "source_commit": commit,
               "bundle": str(base), "manifest_sha256": existing.digest(base / "bundle-manifest.json"),
               "installation_route": "owner-local", "setup_entrypoint": "SetupOnThisPC.cmd",
               "source_wheel": str(wheels[0]), "local_native_runtime": "NOT_TRANSFERRED",
               "local_audio_runtime": "NOT_TRANSFERRED"}
    (work / "assembly.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--local-only", action="store_true",
                        help="After build authorization, acquire and assemble on the owner's PC only; never transfer the resulting bundle.")
    parser.add_argument("--defer-dependencies", action="store_true",
                        help="Build a local intermediate for create_deferred_delivery.py; never transfer the complete intermediate.")
    args = parser.parse_args(argv)
    options = dict(local_only=args.local_only)
    if args.defer_dependencies:
        options["defer_dependencies"] = True
    print(json.dumps(assemble(args.work, args.source_commit, **options), sort_keys=True))


if __name__ == "__main__":
    main()
