"""Compose existing builders into the owner-local installation base.

Run only on an explicit Windows build host. The transferred base excludes the
supplemental Microsoft runtime and FFmpeg; SetupOnThisPC prepares them locally.
The completed local installation is never passed to the delivery archiver.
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
                # ZipInfo normalizes Windows separators and truncates NULs.
                # Admit the original archive spelling before extraction.
                name = entry.orig_filename
                path = PurePosixPath(name)
                key = name.rstrip("/").casefold()
                canonical = path.as_posix() + ("/" if entry.is_dir() else "")
                kind = stat.S_IFMT(entry.external_attr >> 16)
                if (name != entry.filename or not path.parts or path.is_absolute() or "\\" in name or
                        name != canonical or any(part in (".", "..") or ":" in part or
                        part.rstrip(" .") != part for part in path.parts) or
                        kind not in (0, stat.S_IFREG, stat.S_IFDIR) or key in seen):
                    raise ValueError("The compiler archive contains an unsafe or ambiguous path.")
                seen.add(key)
            target.mkdir(parents=False, exist_ok=False)
            packed.extractall(target)


def assemble(work: Path, commit: str, *, translation_models=None, translation_evidence=None):
    if sys.platform != "win32":
        raise RuntimeError("Build and qualify this owner-install base on Windows x64.")
    if (translation_models is None) != (translation_evidence is None):
        raise ValueError("Supply both qualified translation models and their reviewed evidence.")
    if translation_models is not None:
        translation_setup = load("owner_translation_review", HERE / "setup_local_translation.py")
        translation_setup.inspect_qualified_inputs(translation_models, translation_evidence,
            expected_review=HERE / "translation-quality-review.json")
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

    base = work / "transfer-base"
    translation_options = (["--translation-models", translation_models,
                            "--translation-evidence", translation_evidence]
                           if translation_models is not None else [])
    existing.tool("build_windows_bundle.py", "--wheel", wheels[0],
                  "--wheelhouse", inputs / "wheelhouse", "--lock", HERE / "windows-semantic-cp311.lock",
                  "--sbom", HERE / "windows-semantic-sbom.cdx.json",
                  "--python-archive", inputs / "cache/windows-python.tar.gz",
                  "--model-dir", model, "--model-manifest", model_manifest,
                  "--ocr-dir", inputs / "ocr", "--ocr-source-archive", inputs / "ocr-corresponding-source.tar",
                  "--launcher-dir", launcher, "--spellcheck-wheel", spelling_wheel,
                  "--source-commit", commit, "--output", base, *translation_options)
    delivery = load("owner_delivery", HERE / "create_delivery.py")
    manifest_raw = (base / "bundle-manifest.json").read_bytes()
    manifest = delivery._manifest(manifest_raw, commit)
    delivery._require_transferable_runtime_inventory(manifest)
    delivery._trusted_verify(base, manifest_bytes=manifest_raw)
    required = ("SetupOnThisPC.cmd", "tools/install-setup/setup_local_install.py",
                "tools/install-setup/local-install-helper.lock.json")
    if translation_models is not None:
        required += ("SetupLocalTranslation.cmd", "tools/translation-setup/setup_local_translation.py",
                     "tools/translation-setup/opus/models/en-uk/model.bin",
                     "tools/translation-setup/opus/models/uk-en/model.bin")
    if not all(name in manifest["files"] for name in required):
        raise ValueError("Owner-local installation sources are missing from the sealed base.")
    receipt = {"schema": 1, "status": "ASSEMBLED_NOT_QUALIFIED", "source_commit": commit,
               "bundle": str(base), "manifest_sha256": existing.digest(base / "bundle-manifest.json"),
               "source_wheel": str(wheels[0]), "local_native_runtime": "NOT_TRANSFERRED",
               "local_audio_runtime": "NOT_TRANSFERRED",
               "translation_models": "INCLUDED" if translation_models is not None else "NOT_INCLUDED",
               "local_translation_runtime": "OWNER_LOCAL_SETUP" if translation_models is not None else "NOT_INCLUDED"}
    (work / "assembly.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--translation-models", type=Path)
    parser.add_argument("--translation-evidence", type=Path)
    args = parser.parse_args(argv)
    print(json.dumps(assemble(args.work, args.source_commit,
        translation_models=args.translation_models, translation_evidence=args.translation_evidence), sort_keys=True))


if __name__ == "__main__":
    main()
