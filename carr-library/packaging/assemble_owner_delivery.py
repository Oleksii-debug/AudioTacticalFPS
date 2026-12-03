"""Compose existing builders into the owner-local installation base.

Run only on an explicit Windows build host. Reuse the pinned MiniLM, launcher,
spelling, OCR and wheel builders; the transferred base contains no supplemental
Microsoft runtime or FFmpeg. Its existing Install.cmd prepares native inputs on
the owner's computer. The completed local installation is never transferred.
"""
from __future__ import annotations

import argparse
from io import BytesIO
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STANDARD_GATES = (
    "actual_inno_install", "actual_offline_runtime_bootstrap", "per_user_start_menu",
    "per_user_repair_uninstall_registration", "fresh_shortcut_collision_refused",
    "uninstaller_wrapper_removed", "native_launcher_prelaunch_lease", "live_job_preserved",
    "repair_retains_modified_and_foreign_files", "actual_repair", "actual_uninstall",
    "populated_library_bytes_preserved",
)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _transfer_manifest(base, commit):
    delivery = load("owner_delivery", HERE / "create_delivery.py")
    raw = (base / "bundle-manifest.json").read_bytes()
    manifest = delivery._manifest(raw, commit)
    delivery._require_transferable_runtime_inventory(manifest)
    delivery._trusted_verify(base, manifest_bytes=raw)
    for flag, expected in (("bundled_python", True), ("bundled_ocr", True),
                           ("bundled_model", True), ("bundled_launcher", True),
                           ("bundled_native_runtime", False), ("bundled_audio_runtime", False)):
        if manifest.get(flag, False) is not expected:
            raise ValueError("The complete transfer core requires Python, OCR, MiniLM and the native launcher only.")
    if not delivery.LOCAL_NATIVE_SETUP_FILES.issubset(manifest["files"]):
        raise ValueError("The sealed core lacks the existing owner-local installation sources.")
    return manifest


def _standard_qualification(result, receipt, commit, manifest_sha256):
    if (type(result) is not dict or type(result.get("schema")) is not int or result["schema"] != 1
            or result.get("status") != "PASS" or result.get("source_commit") != commit
            or result.get("setup_sha256") != receipt["setup_sha256"]
            or result.get("bundle_manifest_sha256") != manifest_sha256
            or receipt["bundle_manifest_sha256"] != manifest_sha256
            or any(result.get(gate) is not True for gate in STANDARD_GATES)):
        raise ValueError("The complete native standard-installation lifecycle must qualify this exact core and setup.")
    signed = receipt.get("schema") == 2
    expected_status = "authenticode-verified-candidate" if signed else "unsigned-private-candidate"
    if (receipt.get("release_status") != expected_status
            or receipt.get("authenticode_verified") is not signed
            or result.get("release_status") != expected_status
            or result.get("authenticode_verified") is not signed
            or result.get("nvda_verified") is not False
            or result.get("unprivileged_account_qualification") != "NOT_RUN"
            or result.get("native_network_trace") != "NOT_RUN"):
        raise ValueError("Standard setup evidence must preserve its actual qualification scope.")
    if signed:
        evidence = result.get("authenticode")
        expected = receipt["authenticode"]
        if (type(evidence) is not dict
                or set(evidence) != {"profile", "setup", "cached_setup",
                                     "installed_uninstaller", "repaired_uninstaller",
                                     "installed_launcher", "repaired_launcher"}
                or evidence["profile"] != expected["profile"]
                or evidence["setup"] != expected["setup"]
                or evidence["cached_setup"] != expected["setup"]
                or evidence["installed_launcher"] != evidence["repaired_launcher"]):
            raise ValueError("The signed setup and installed repair copy need exact native signature evidence.")
        signing = load("owner_standard_authenticode", HERE / "windows_installer/authenticode.py")
        for name in ("installed_uninstaller", "repaired_uninstaller",
                     "installed_launcher", "repaired_launcher"):
            value = evidence[name]
            maximum = 2 * 1024**2 if name.endswith("launcher") else 32 * 1024**2
            if (type(value) is not dict or set(value) != signing.SIGNATURE_FIELDS
                    or type(value["bytes"]) is not int or not 0 < value["bytes"] <= maximum
                    or value["certificate_sha256"] != expected["setup"]["certificate_sha256"]):
                raise ValueError("The installed and repaired launch entry/uninstaller need the selected publisher signature.")
            signing.validate_signature(
                {key: item for key, item in value.items() if key not in ("sha256", "bytes")},
                expected["profile"], checksum=value["sha256"], size=value["bytes"])


def qualify_standard_setup(prepared, qualification, core, commit, output):
    """Reuse the guarded target builder after the exact native lifecycle passed."""
    existing = load("owner_existing_profile", HERE / "res10_private_package.py")
    existing.source(commit)
    _transfer_manifest(core, commit)
    manifest_sha256 = existing.digest(core / "bundle-manifest.json")
    target = load("owner_standard_target", HERE / "windows_installer/create_update_target.py")
    _, receipt, _ = target._checked_source(prepared, commit)
    raw = target.builder.maintenance.read(qualification, 128 * 1024)
    result = target.builder.maintenance.verifier._decode_metadata(raw)
    _standard_qualification(result, receipt, commit, manifest_sha256)
    report = target.create_update_target(prepared, commit, output)
    # Keep the native result beside the exact two-member archive. The existing
    # target builder rechecks the private-runtime guard even for the opaque EXE.
    with (output / "standard-installer-qualification.json").open("xb") as stream:
        stream.write(raw)
    report = dict(report, actual_standard_lifecycle="PASS",
                  native_qualification_sha256=hashlib.sha256(raw).hexdigest())
    with (output / "standard-delivery-verification.json").open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, sort_keys=True)
        stream.write("\n")
    instructions = (
        "Резонанс — звичайне встановлення Windows x64\n\n"
        "1. Розпакуйте managed-update.zip у нову папку та запустіть ResonanceSetup.exe.\n"
        "2. Якщо інсталятор просить Microsoft Visual C++ x64 Runtime, встановіть його з\n"
        "   https://aka.ms/vc14/vc_redist.x64.exe та повторіть запуск ResonanceSetup.exe.\n"
        "3. Після встановлення відкрийте Resonance через меню Пуск. Repair Resonance\n"
        "   відновлює програму; Uninstall Resonance видаляє її зі збереженням бібліотек.\n"
        "4. Для українського інтерфейсу виберіть Options → Interface language...\n"
        "   → Українська. Програма запам’ятає вибір для наступного запуску.\n"
        "5. Для аудіо запустіть SetupLocalAudio.cmd у папці програми app,\n"
        "   підтвердьте завантаження та дочекайтеся активації перевіреного FFmpeg.\n\n"
        "Цей комплект містить MiniLM, OCR, перевірку правопису та власний EXE-запускач.\n"
        "Приватні native DLL і FFmpeg до переданого інсталятора не включені.\n"
    )
    instructions += (
        "Підписи інсталятора, файлу запуску програми та деінсталятора перевірено у Windows.\n"
        if receipt["authenticode_verified"] else
        "Інсталятор не має підтвердженого Authenticode-підпису.\n"
    )
    with (output / "INSTALL_STANDARD_UK.txt").open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(instructions)
    return report



def _launcher_toolchain():
    lock = json.loads((HERE / "native-launcher/toolchain.lock.json").read_bytes())
    return "zig-x86_64-windows-" + lock["version"], lock["x86_64-windows"]


def _extract_launcher_toolchain(archive_path, output):
    """Extract this pinned SDK in the bounded owner child, before any execution."""
    archive_path, output = Path(archive_path).absolute(), Path(output).absolute()
    root, pin = _launcher_toolchain()
    verifier = load("owner_toolchain_paths", HERE / "install_windows.py")
    verifier._plain(archive_path.parent, directory=True)
    verifier._plain(output.parent, directory=True)
    if output.parent != archive_path.parent or os.path.lexists(output):
        raise FileExistsError("Use a new toolchain directory beside its pinned archive.")
    # Admission returns one immutable, size/hash-bound ordinary-file snapshot.
    # ZIP parsing and extraction below use only those same bytes.
    raw = verifier._read_metadata(archive_path.parent, archive_path, pin["bytes"],
                                  expected=pin["sha256"])
    if len(raw) != pin["bytes"]:
        raise ValueError("The toolchain archive size differs from its exact pin.")
    source = BytesIO(raw)
    end = zipfile._EndRecData(source)
    if (end is None or not 1 <= end[zipfile._ECD_ENTRIES_TOTAL] <= 30000
            or end[zipfile._ECD_SIZE] > 8 * 1024**2
            or end[zipfile._ECD_DISK_NUMBER] or end[zipfile._ECD_DISK_START]):
        raise ValueError("Invalid or oversized toolchain ZIP directory.")
    source.seek(0)
    with zipfile.ZipFile(source) as archive:
        members = archive.infolist()
        if len(members) != end[zipfile._ECD_ENTRIES_TOTAL] or not 1 <= len(members) <= 30000:
            raise ValueError("The toolchain ZIP member count differs from its directory.")
        files, directories, entries, prefixes = {}, set(), set(), {}
        total = 0
        for member in members:
            name = member.filename[:-1] if member.is_dir() else member.filename
            relative = verifier._relative_path(name)
            kind = stat.S_IFMT(member.external_attr >> 16)
            key = verifier._path_key(name)
            if (member.orig_filename != member.filename or relative.parts[0] != root
                    or key in entries or member.flag_bits & (1 | 0x40 | 0x2000)
                    or member.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                    or member.external_attr & stat.FILE_ATTRIBUTE_REPARSE_POINT
                    or (member.is_dir() and (kind not in (0, stat.S_IFDIR) or member.file_size))
                    or (not member.is_dir() and (kind not in (0, stat.S_IFREG)
                                                or member.external_attr & stat.FILE_ATTRIBUTE_DIRECTORY))
                    or member.file_size > 256 * 1024**2):
                raise ValueError("Unexpected, aliased or nonordinary toolchain ZIP member.")
            entries.add(key)
            total += member.file_size
            if total > 512 * 1024**2:
                raise ValueError("The toolchain exceeds its expanded byte allowance.")
            # Match the existing installer policy at every directory prefix,
            # including explicitly listed empty directories.
            for index in range(1, len(relative.parts) + 1):
                prefix = "/".join(relative.parts[:index])
                entry = (prefix, not member.is_dir() and index == len(relative.parts))
                folded = verifier._path_key(prefix)
                if folded not in prefixes and len(prefixes) >= verifier.MAX_PATHS:
                    raise ValueError("The toolchain exceeds its path allowance.")
                if prefixes.setdefault(folded, entry) != entry:
                    raise ValueError("Ambiguous toolchain path or file/directory collision.")
                if not entry[1]:
                    directories.add(prefix)
            if not member.is_dir():
                files[name] = member
        verifier._inventory_paths({name: "0" * 64 for name in files})
        required = {root + "/zig.exe", root + "/lib/libc/include/any-windows-any/windows.h"}
        if not required <= files.keys():
            raise ValueError("The pinned toolchain lacks its compiler or Windows SDK.")
        output.mkdir(mode=0o700)
        owned = verifier._plain(output, directory=True)
        identity = (owned.st_dev, owned.st_ino)
        directory_identities = {}
        # Keep an incomplete owned target on failure. The enclosing assembler
        # refuses reused work directories; no timeout cleanup deletes paths.
        for name in sorted(directories, key=lambda value: (value.count("/"), value)):
            path = output / name
            path.mkdir(mode=0o700)
            info = verifier._plain(path, directory=True)
            directory_identities[name] = (info.st_dev, info.st_ino)
        for name, member in files.items():
            current = verifier._plain(output, directory=True)
            if (current.st_dev, current.st_ino) != identity:
                raise ValueError("The owned toolchain directory changed.")
            target = output / name
            parent = verifier._plain(target.parent, directory=True)
            if (parent.st_dev, parent.st_ino) != directory_identities[target.parent.relative_to(output).as_posix()]:
                raise ValueError("A toolchain directory changed during extraction.")
            count = 0
            with archive.open(member) as incoming, target.open("xb") as destination:
                while block := incoming.read(1024**2):
                    count += len(block)
                    if count > member.file_size:
                        raise ValueError("A toolchain member exceeded its admitted size.")
                    destination.write(block)
                destination.flush()
                opened = os.fstat(destination.fileno())
            closed = verifier._plain(target)
            # Windows may commit LastWriteTime when the writer closes.
            # Bind the stable file identity and the exact written length.
            if (count != member.file_size or closed.st_size != member.file_size
                    or (closed.st_dev, closed.st_ino, closed.st_nlink)
                    != (opened.st_dev, opened.st_ino, opened.st_nlink)):
                raise ValueError("A toolchain member changed during extraction.")
        if verifier._tree_files(output, output) != set(files):
            raise ValueError("The extracted toolchain inventory changed.")
    return dict(status="EXTRACTED_NOT_EXECUTED", archive_sha256=pin["sha256"],
                archive_bytes=len(raw), entries=len(members), files=len(files),
                expanded_bytes=total)


_TOOLCHAIN_EXTRACTION = r"""
import importlib.util, json, pathlib, sys
spec = importlib.util.spec_from_file_location("owner_toolchain_extraction", sys.argv[1])
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)
print(json.dumps(helper._extract_launcher_toolchain(pathlib.Path(sys.argv[2]), pathlib.Path(sys.argv[3]))))
"""


def _prepare_launcher_toolchain(archive, output):
    # Reuse the same native Job ownership and bounded diagnostics as the
    # compiler/signature tools; no signing profile or credential is involved.
    runner = load("owner_toolchain_process", HERE / "windows_installer/authenticode.py")
    environment = {key: value for key, value in os.environ.items()
                   if key.upper() != "PSMODULEPATH"}
    result = runner.run_owned(
        [sys.executable, "-I", "-B", "-c", _TOOLCHAIN_EXTRACTION,
         str(Path(__file__).resolve()), str(archive), str(output)],
        cwd=ROOT, env=environment, timeout=180, capture=True, max_output=16 * 1024)
    print(result.stdout, end="")


def assemble(work: Path, commit: str, *, signing_profile=None):
    if sys.platform != "win32":
        raise RuntimeError("Build and qualify this owner-install base on Windows x64.")
    if signing_profile is not None:
        signing_profile = Path(signing_profile).absolute()
    existing = load("owner_existing_profile", HERE / "res10_private_package.py")
    existing.source(commit)
    work = work.absolute()
    if work.exists():
        raise FileExistsError("Use a new owner-delivery build directory.")
    work.mkdir(parents=True, exist_ok=False)
    # Reuse input acquisition, exact wheel provenance, OCR and notices without
    # acquiring or preparing any private native supplement on the build host.
    inputs = work / "inputs"
    existing.assemble(inputs, commit, transfer_core=True)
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
    toolchain_root, toolchain = _launcher_toolchain()
    archive = work / (toolchain_root + ".zip")
    existing.download({**toolchain, "size": toolchain["bytes"]}, archive)
    tools = work / "launcher-tools"
    _prepare_launcher_toolchain(archive, tools)
    launcher_signing = (() if signing_profile is None else
                        ("--signing-profile", signing_profile))
    existing.tool("native-launcher/build_launcher.py", "--zig",
                  tools / toolchain_root / "zig.exe", "--toolchain-archive", archive,
                  "--output-dir", launcher, "--build-probe", *launcher_signing)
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
    # Verify the selected signed launcher before the final core inventory seals it.
    bundle_signing = (() if signing_profile is None else
                      ("--launcher-signing-profile", signing_profile))
    existing.tool("build_windows_bundle.py", "--wheel", wheels[0],
                  "--wheelhouse", inputs / "wheelhouse", "--lock", HERE / "windows-semantic-cp311.lock",
                  "--sbom", HERE / "windows-semantic-sbom.cdx.json",
                  "--python-archive", inputs / "cache/windows-python.tar.gz",
                  "--model-dir", model, "--model-manifest", model_manifest,
                  "--ocr-dir", inputs / "ocr", "--ocr-source-archive", inputs / "ocr-corresponding-source.tar",
                  "--launcher-dir", launcher, "--spellcheck-wheel", spelling_wheel,
                  "--source-commit", commit, "--output", base, *bundle_signing)
    _transfer_manifest(base, commit)
    # Capture the complete core's metadata, not the earlier OCR-only input
    # bundle's manifest. The same Windows bytes feed bind-core and deliver-core.
    evidence = work / "public-evidence"
    evidence.mkdir()
    shutil.copyfile(wheels[0], evidence / wheels[0].name)
    for relative in ("bundle-manifest.json", "application-source.json",
                     "models/minilm-manifest.json", "native-launcher-build.json",
                     *existing.CORE_METADATA):
        target = evidence / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(base / relative, target)
    shutil.copyfile(inputs / "public-evidence/wheel-license-evidence.json",
                    evidence / "wheel-license-evidence.json")
    receipt = {"schema": 1, "status": "ASSEMBLED_NOT_QUALIFIED", "source_commit": commit,
               "bundle": str(base), "manifest_sha256": existing.digest(base / "bundle-manifest.json"),
               "source_wheel": str(wheels[0]), "local_native_runtime": "NOT_TRANSFERRED",
               "local_audio_runtime": "NOT_TRANSFERRED"}
    (work / "assembly.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--work", type=Path)
    mode.add_argument("--prepared-setup", type=Path)
    parser.add_argument("--setup-result", type=Path)
    parser.add_argument("--core", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--signing-profile", type=Path,
                        help="Explicit public profile for native launcher signing before --work core sealing.")
    args = parser.parse_args(argv)
    extra = (args.setup_result, args.core, args.output)
    if args.work:
        if any(value is not None for value in extra):
            parser.error("Standard setup evidence arguments require --prepared-setup.")
        result = assemble(args.work, args.source_commit, signing_profile=args.signing_profile)
    else:
        if args.signing_profile is not None:
            parser.error("--signing-profile is only used with --work before core sealing.")
        if any(value is None for value in extra):
            parser.error("--prepared-setup requires --setup-result, --core and --output.")
        result = qualify_standard_setup(args.prepared_setup, args.setup_result, args.core,
                                        args.source_commit, args.output)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
