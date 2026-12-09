#!/usr/bin/env python3
"""Prepare an explicit, disposable Windows CPU runtime for the existing MusicGen worker.

This is a qualification builder, not an application startup installer. It never
downloads model weights or registers a model. The shared audit-import gate must
pass before the separate, explicitly accepted six-asset acquisition command.
Original PyAV11 is built with MSVC. An explicitly named inference distribution
retains every upstream AudioCraft package byte, while omitting the PESQ training
metric dependency from its transparent metadata. The original model, worker and
attention backend are unchanged. This is not a full upstream development install.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import struct
import subprocess
import sys
import tarfile
import time
import urllib.parse
import urllib.request
import zipfile
from email.parser import BytesParser

HERE = Path(__file__).resolve().parent
GIB = 1024**3
MAX_ARCHIVE_BYTES = 512 * 1024**2
MAX_EXPANDED_BYTES = 512 * 1024**2
MAX_MEMBERS = 50000
HOSTS = frozenset(("github.com", "release-assets.githubusercontent.com",
                  "objects.githubusercontent.com", "files.pythonhosted.org",
                  "download.pytorch.org", "download-r2.pytorch.org", "www.gyan.dev", "ffmpeg.org"))
PYTHON_SHA256 = "f31751f4a8483f5ac7cd77ad83f8dfb80d9f2a7245bff1585e27516c777fb46f"
PYAV_REVISION = "de5a3b365fe6e0f5dd7398f1c34a4bfb736d5f4b"
AUDIOCRAFT_REVISION = "896ec7c47f5e5d1e5aa1e4b260c4405328bf009d"
PACKAGE_TREE = "5d0a93d140b19c73053d8ea4d22b699a7ddb8a90"
REQUIREMENTS_BLOB = "99c2bd64327f18de3989d7772b33fbaab547ab6e"
LICENSE_BLOB = "b93be90515ccd0b9daedaa589e42bf5929693f1f"
INFERENCE_NAME = "carr-audiocraft-inference"
INFERENCE_VERSION = "1.4.0a2+resonance.896ec7c47f5e"
INFERENCE_WHEEL = f"carr_audiocraft_inference-{INFERENCE_VERSION}-py3-none-any.whl"
ASSET_NAMES = frozenset(("pip", "setuptools", "wheel", "Cython", "numpy",
    "delvewheel", "pefile", "av", "pyav-ffmpeg",
    "torch", "torchaudio", "torchvision", "xformers"))


def emit(value):
    print(json.dumps(value, sort_keys=True, allow_nan=False), flush=True)


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def plain(path, *, directory=None):
    """Reject links, junctions and nonordinary ancestors before any writes."""
    path = Path(path)
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("Use an absolute path without parent traversal.")
    for item in (path, *path.parents):
        if not os.path.lexists(item):
            continue
        info = item.lstat()
        if (stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & 0x400):
            raise ValueError("Qualification paths must not contain links or reparse points.")
        if item != path and not stat.S_ISDIR(info.st_mode):
            raise ValueError("A qualification ancestor is not a directory.")
    if path.exists() and directory is not None:
        mode = path.stat().st_mode
        if not (stat.S_ISDIR(mode) if directory else stat.S_ISREG(mode)):
            raise ValueError("An ordinary qualification file or directory is required.")
    return path


def paths(source, root, work):
    source = plain(source, directory=True)
    if not source.is_dir():
        raise ValueError("The reviewed source directory is missing.")
    root, work = plain(root), plain(work)
    for target in (root, work):
        if os.path.lexists(target) or not plain(target.parent, directory=True).is_dir():
            raise ValueError("Select two fresh directories with existing ordinary parents.")
        if target.is_relative_to(source) or source.is_relative_to(target):
            raise ValueError("Keep disposable runtime and build stages outside the source tree.")
    if root.is_relative_to(work) or work.is_relative_to(root):
        raise ValueError("Runtime and build stages must be disjoint.")
    return source, root, work


def checked_url(value):
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != "https" or parsed.hostname not in HOSTS
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 443) or parsed.fragment):
        raise ValueError("A native build download left its reviewed HTTPS hosts.")
    return value


class Redirects(urllib.request.HTTPRedirectHandler):
    max_redirections, max_repeats = 4, 2

    def redirect_request(self, request, fp, code, message, headers, newurl):
        checked_url(newurl)
        return super().redirect_request(request, fp, code, message, headers, newurl)


def download(row, target):
    """Fixed identity, bounded transfer, no reuse or overwrite of existing files."""
    checked_url(row["url"])
    expected_size = row.get("size")
    maximum = expected_size if expected_size is not None else MAX_ARCHIVE_BYTES
    if (type(maximum) is not int or not 0 < maximum <= MAX_ARCHIVE_BYTES
            or not re.fullmatch(r"[a-f0-9]{64}", row["sha256"])):
        raise ValueError("Invalid pinned native dependency identity.")
    target = plain(target)
    if os.path.lexists(target):
        raise FileExistsError("A native dependency destination already exists.")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), Redirects())
    request = urllib.request.Request(row["url"], headers={"User-Agent": "Resonance-native-qualification"})
    started, count, hasher = time.monotonic(), 0, hashlib.sha256()
    with opener.open(request, timeout=30) as response, target.open("xb") as output:
        while block := response.read(1024 * 1024):
            count += len(block)
            if count > maximum or time.monotonic() - started > 600:
                raise ValueError("A pinned native dependency exceeded its transfer budget.")
            output.write(block)
            hasher.update(block)
    if (expected_size is not None and count != expected_size) or hasher.hexdigest() != row["sha256"]:
        raise ValueError("Native dependency size or SHA256 mismatch.")
    return {"file": target.name, "bytes": count, "sha256": hasher.hexdigest()}


def archive_members(archive, *, prefix=None):
    """Validate the entire tar inventory before creating an extraction directory."""
    records, seen, total = [], set(), 0
    reserved = {"CON", "PRN", "AUX", "NUL"} | {
        f"{kind}{number}" for kind in ("COM", "LPT") for number in range(1, 10)}
    for member in archive:
        if len(records) >= MAX_MEMBERS:
            raise ValueError("Native source archive member budget exceeded.")
        raw = member.name
        parts = PurePosixPath(raw).parts
        if (not parts or raw.startswith("/") or "\\" in raw or "//" in raw
                or any(part in (".", "..") or part.rstrip(" .") != part
                       or any(ord(char) < 32 or char in ':*?"<>|' for char in part)
                       or part.split(".", 1)[0].upper() in reserved for part in raw.split("/"))
                or (prefix is not None and parts[0] != prefix)
                or not (member.isfile() or member.isdir())
                or (member.isdir() and member.size != 0)
                or (member.isfile() and raw.endswith("/"))
                or member.size < 0):
            raise ValueError("Unsupported native source archive member.")
        key = "/".join(parts).casefold()
        if key in seen:
            raise ValueError("Duplicate or case-colliding native archive member.")
        seen.add(key)
        total += member.size
        if total > MAX_EXPANDED_BYTES:
            raise ValueError("Native source archive expanded byte budget exceeded.")
        records.append(member)
    # A file must never be used as a parent, regardless of member ordering.
    files = {"/".join(PurePosixPath(row.name).parts).casefold() for row in records if row.isfile()}
    for row in records:
        parts = PurePosixPath(row.name).parts
        if any("/".join(parts[:n]).casefold() in files for n in range(1, len(parts))):
            raise ValueError("A native archive file aliases a parent directory.")
    return records


def extract(archive_path, target, *, prefix=None):
    target = plain(target)
    if os.path.lexists(target):
        raise FileExistsError("Native extraction needs a fresh destination.")
    with tarfile.open(archive_path, "r:gz") as archive:
        members = archive_members(archive, prefix=prefix)
        target.mkdir(mode=0o700)
        for member in members:
            output = target.joinpath(*PurePosixPath(member.name).parts)
            if member.isdir():
                output.mkdir(parents=True, exist_ok=True)
                continue
            output.parent.mkdir(parents=True, exist_ok=True)
            with archive.extractfile(member) as incoming, output.open("xb") as stream:
                remaining = member.size
                while remaining:
                    block = incoming.read(min(1024 * 1024, remaining))
                    if not block:
                        raise ValueError("Truncated native archive member.")
                    stream.write(block)
                    remaining -= len(block)


def run(command, *, cwd, env, timeout=300):
    """Reuse the product's bounded process-family owner, including MSVC children."""
    from carr_library.audio.capture_process import run_process
    from carr_library.audio.capture_types import AudioBudget
    emit({"stage": "native_build_command", "command": list(map(str, command)),
          "timeout_seconds": timeout})
    result = run_process(list(map(str, command)), cwd=cwd, env=env,
        budget=AudioBudget(timeout=timeout, max_log_bytes=16 * 1024**2),
        owned_tree=True, allow_failure=True)
    if result.returncode:
        emit({"stage": "native_build_command_failed", "command": list(map(str, command)),
              "exit_code": result.returncode,
              "stdout_tail": result.stdout.decode("utf-8", "replace")[-16384:],
              "stderr_tail": result.stderr.decode("utf-8", "replace")[-16384:]})
        raise RuntimeError("The unchanged native dependency build failed.")
    return result.stdout.decode("utf-8", "strict")


def source_identity(source, expected):
    if not re.fullmatch(r"[0-9a-f]{40}", expected):
        raise ValueError("Supply the exact reviewed product source commit.")
    git = shutil.which("git")
    if git is None:
        raise ValueError("Source identity requires Git.")
    options = dict(cwd=source, check=True, timeout=20, capture_output=True, text=True)
    actual = subprocess.run([git, "rev-parse", "HEAD"], **options).stdout.strip()
    if actual != expected:
        raise ValueError("The runtime builder source commit differs.")
    subprocess.run([git, "diff-index", "--quiet", "HEAD", "--"], **options)
    return git


def load_qualification(source):
    path = source / "scripts" / "musicgen_qualification.py"
    spec = importlib.util.spec_from_file_location("_musicgen_shared_qualification", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module



def load_source_sdk(source):
    path = source / "scripts" / "build_ffmpeg6_msvc_sdk.py"
    spec = importlib.util.spec_from_file_location("_musicgen_source_sdk", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def prepare_source_sdk(source, work, python, env, source_commit, msys2_root):
    """Build the fixed core SDK with the already admitted physical Python prefix."""
    module = load_source_sdk(source)
    pin = module.source_lock()
    archive = work / "archives" / "ffmpeg-6.0.tar.xz"
    observed = download(pin, archive)
    output = work / "ffmpeg6-sdk"
    run([python, "-I", "-B", "-X", "utf8", source / "scripts" / "build_ffmpeg6_msvc_sdk.py",
         "--source-archive", archive, "--source-commit", source_commit,
         "--msys2-root", msys2_root, "--work", work / "ffmpeg6-build", "--output", output],
        cwd=work, env=env, timeout=1860)
    selected_hash = digest(output / module.MANIFEST)
    admitted, report = module.verify_sdk(output, expected_manifest_sha256=selected_hash)
    if report["builder"]["source_commit"] != source_commit:
        raise ValueError("The selected source SDK was built by a different product checkout.")
    emit({"stage": "source_sdk_admitted", "manifest_sha256": selected_hash,
          "actual_pyav_import": "NOT_RUN", "actual_musicgen_inference": "NOT_RUN"})
    return admitted, {"profile": "source-msvc", "manifest_sha256": selected_hash,
        "source_archive": observed, "source_commit": source_commit}


def one_wheel(directory, name):
    wheels = list(directory.glob(name + "-*.whl"))
    if len(wheels) != 1 or not wheels[0].name.endswith("-cp311-cp311-win_amd64.whl"):
        raise ValueError("The native build did not produce one exact Windows CPython3.11 wheel.")
    return wheels[0]



def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def package_tree(blobs):
    """Reconstruct the pinned all-100644 subtree, never trust its claimed label."""
    tree = {}
    for name, identity in blobs.items():
        parts = PurePosixPath(name).parts
        if (not name.startswith("audiocraft/") or "\\" in name or len(parts) < 2
                or len(parts) > 16 or len(name) > 1024
                or any(p in ("", ".", "..") for p in name.split("/"))
                or not re.fullmatch(r"[0-9a-f]{40}", identity)):
            raise ValueError("Invalid original package path or Git identity.")
        current = tree
        for part in parts[1:-1]:
            current = current.setdefault(part, {})
            if type(current) is not dict:
                raise ValueError("A package file aliases its parent.")
        if parts[-1] in current:
            raise ValueError("Duplicate original package path.")
        current[parts[-1]] = bytes.fromhex(identity)

    def finish(node):
        raw = bytearray()
        ordered = sorted(node, key=lambda name: name.encode("utf-8") + (
            b"/" if type(node[name]) is dict else b""))
        for name in ordered:
            child = node[name]
            directory = type(child) is dict
            raw.extend((b"40000 " if directory else b"100644 ") + name.encode("utf-8") + b"\0")
            raw.extend(finish(child) if directory else child)
        return hashlib.sha1(b"tree " + str(len(raw)).encode("ascii") + b"\0" + raw).digest()
    return finish(tree).hex()


def verify_inference_files(wheel, site=None):
    """Admit the complete source wheel before install; optionally verify installed bytes."""
    if wheel.stat().st_size > 16 * 1024**2:
        raise ValueError("The code-only inference wheel exceeded its byte budget.")
    prefix = f"carr_audiocraft_inference-{INFERENCE_VERSION}.dist-info/"
    with zipfile.ZipFile(wheel) as archive:
        rows = archive.infolist()
        names = {row.filename for row in rows}
        metadata_names = {prefix + name for name in ("METADATA", "WHEEL", "RECORD",
            "top_level.txt", "carr-inference-profile.json", "original-requirements.txt", "licenses/LICENSE")}
        source_names = {name for name in names if name.startswith("audiocraft/")}
        if (len(rows) != 142 or len(names) != len(rows) or len(source_names) != 135
                or names != source_names | metadata_names
                or len({name.casefold() for name in names}) != len(names)
                or any(row.is_dir() or stat.S_IFMT(row.external_attr >> 16) not in (0, stat.S_IFREG)
                       for row in rows)
                or any("\\" in name or name.startswith("/")
                       or any(part in ("", ".", "..") for part in name.split("/")) for name in names)
                or sum(row.file_size for row in rows) > 32 * 1024**2):
            raise ValueError("The code-only inference wheel inventory is invalid.")
        profile_raw = archive.read(prefix + "carr-inference-profile.json")
        if len(profile_raw) > 1024 * 1024:
            raise ValueError("Inference provenance is oversized.")
        profile = json.loads(profile_raw.decode("utf-8"))
        if (profile["schema"] != "resonance.audiocraft-inference-profile/1"
                or profile["source_revision"] != AUDIOCRAFT_REVISION
                or profile["source_package_tree"] != PACKAGE_TREE
                or profile["distribution"] != {"name": INFERENCE_NAME, "version": INFERENCE_VERSION}
                or profile["upstream_distribution"] != {"name": "audiocraft", "version": "1.4.0a2"}
                or profile["omitted_requirements"] != ["pesq"]):
            raise ValueError("The distinct inference profile does not match its original source.")
        original = profile["original_requirements"].encode("utf-8")
        if git_blob(original) != REQUIREMENTS_BLOB:
            raise ValueError("The original upstream dependency declaration changed.")
        requirements = [line.split("#", 1)[0].strip() for line in original.decode("utf-8").splitlines()]
        if requirements.count("pesq") != 1:
            raise ValueError("The explicitly omitted training metric differs.")
        declared = [line for line in requirements if line and line != "pesq"]
        license_path = prefix + "licenses/LICENSE"
        license_raw = archive.read(license_path)
        if (profile["license"]["source_path"] != "LICENSE"
                or profile["license"]["wheel_path"] != license_path
                or profile["license"]["git_blob"] != LICENSE_BLOB
                or git_blob(license_raw) != LICENSE_BLOB
                or hashlib.sha256(license_raw).hexdigest() != profile["license"]["sha256"]
                or archive.read(prefix + "original-requirements.txt") != original):
            raise ValueError("An original upstream notice or requirement record changed.")
        metadata_raw = archive.read(prefix + "METADATA")
        metadata = BytesParser().parsebytes(metadata_raw)
        if (profile["declared_requirements"] != declared
                or metadata["Name"] != INFERENCE_NAME or metadata["Version"] != INFERENCE_VERSION
                or metadata.get_all("Requires-Dist", []) != declared):
            raise ValueError("The real installed distribution dependency contract differs.")
        expected = profile["package_files"]
        if (type(expected) is not dict or len(expected) != 135
                or set(expected) != set(profile["package_git_blobs"])
                or set(expected) != {row.filename for row in rows if row.filename.startswith("audiocraft/")}):
            raise ValueError("The original source package inventory is incomplete.")
        original_blobs = {}
        for name, expected_sha in expected.items():
            parts = PurePosixPath(name).parts
            if (not name.startswith("audiocraft/") or "\\" in name
                    or any(part in ("", ".", "..") for part in name.split("/"))):
                raise ValueError("An original source package path is unsafe.")
            raw = archive.read(name)
            original_blobs[name] = git_blob(raw)
            if (hashlib.sha256(raw).hexdigest() != expected_sha
                    or original_blobs[name] != profile["package_git_blobs"][name]):
                raise ValueError("The code-only wheel changed an original package byte.")
            if site is not None:
                installed = plain(site.joinpath(*parts), directory=False)
                if not installed.is_file() or digest(installed) != expected_sha:
                    raise ValueError("An installed original source module changed.")
        if package_tree(original_blobs) != PACKAGE_TREE:
            raise ValueError("The actual package bytes do not reproduce the immutable upstream Git tree.")
        if site is not None:
            observed = set()
            for count, item in enumerate((site / "audiocraft").rglob("*"), 1):
                if count > 2048:
                    raise ValueError("The installed source package inventory is oversized.")
                plain(item)
                if item.is_file():
                    observed.add(item.relative_to(site).as_posix())
            if observed != set(expected):
                raise ValueError("Extra or missing files appeared in the installed original source package.")
            for name, expected_raw in ((prefix + "METADATA", metadata_raw),
                                       (prefix + "carr-inference-profile.json", profile_raw),
                                       (prefix + "original-requirements.txt", original),
                                       (license_path, license_raw)):
                installed = plain(site.joinpath(*PurePosixPath(name).parts), directory=False)
                if installed.read_bytes() != expected_raw:
                    raise ValueError("Installed inference metadata changed.")
    return {"source_revision": AUDIOCRAFT_REVISION, "source_package_tree": PACKAGE_TREE,
            "verified_original_package_files": len(expected), "distribution": profile["distribution"],
            "omitted_upstream_requirements": ["pesq"]}


def audit_inference(args):
    if (sys.platform != "win32" or sys.version_info[:3] != (3, 11, 18)
            or not sys.flags.isolated or not sys.dont_write_bytecode):
        raise ValueError("Use the isolated installed Windows CPython3.11.18 for this audit.")
    source_identity(plain(args.source_root, directory=True), args.source_commit)
    root, work = plain(args.root, directory=True), plain(args.work, directory=True)
    if (Path(sys.executable).resolve() != root / "runtime" / "python.exe"
            or Path(sys.prefix).resolve() != root / "runtime"
            or Path(sys.base_prefix).resolve() != root / "runtime"):
        raise ValueError("The audit interpreter escapes the complete reviewed runtime.")
    provenance_path = plain(root / "windows-runtime-provenance.json", directory=False)
    if provenance_path.stat().st_size > 512 * 1024:
        raise ValueError("The runtime preparation receipt is oversized.")
    provenance = json.loads(provenance_path.read_bytes())
    if provenance["source_commit"] != args.source_commit or provenance["upstream_source"] != AUDIOCRAFT_REVISION:
        raise ValueError("The runtime preparation belongs to another source.")
    if provenance["sdk"]["profile"] == "source-msvc":
        sdk = load_source_sdk(args.source_root)
        _, observed = sdk.verify_sdk(root / "notices" / "ffmpeg6-sdk",
            expected_manifest_sha256=provenance["sdk"]["manifest_sha256"])
        if observed["builder"]["source_commit"] != args.source_commit:
            raise ValueError("The retained SDK source receipt belongs to another checkout.")
    wheel = plain(work / "built-wheels" / INFERENCE_WHEEL, directory=False)
    identity = provenance["built_wheels"][INFERENCE_WHEEL]
    if wheel.stat().st_size != identity["bytes"] or digest(wheel) != identity["sha256"]:
        raise ValueError("The original inference wheel no longer matches preparation.")
    report = verify_inference_files(wheel, root / "runtime" / "Lib" / "site-packages")
    distribution = importlib.metadata.distribution(INFERENCE_NAME)
    if distribution.version != INFERENCE_VERSION:
        raise ValueError("The active inference distribution has a different version.")
    for absent in ("pesq", "audiocraft"):
        try:
            importlib.metadata.distribution(absent)
        except importlib.metadata.PackageNotFoundError:
            pass
        else:
            raise ValueError("An omitted backend or full upstream distribution is installed.")
    if importlib.util.find_spec("pesq") is not None or "pesq" in sys.modules:
        raise ValueError("PESQ must be absent, not substituted by a stub.")
    emit({"status": "INFERENCE_PROFILE_VERIFIED", **report,
          "pesq_distribution": "ABSENT", "pesq_import_spec": "ABSENT",
          "actual_worker_import": "NOT_RUN", "actual_musicgen_inference": "NOT_RUN"})



def code_inventory(root, manifest_module, *, omit=frozenset()):
    """Reuse complete traversal and byte snapshots with unchanged application caps."""
    root = manifest_module.local_path(root)
    # This sentinel is outside root, so no regular runtime file is excluded.
    paths = manifest_module._complete_inventory(root,
        root.parent / ".musicgen-code-inventory-sentinel", cancelled=lambda: False)
    if len(paths) > manifest_module.MAX_MODEL_FILES:
        raise ValueError("The code inventory exceeds the application file budget.")
    files, names, total = {}, {}, 0
    for relative in sorted(paths):
        parts = PurePosixPath(relative).parts
        for depth in range(1, len(parts) + 1):
            prefix = "/".join(parts[:depth])
            previous = names.setdefault(prefix.casefold(), prefix)
            if previous != prefix:
                raise ValueError("The code inventory contains Windows case aliases.")
        if relative in omit:
            continue
        path = root.joinpath(*parts)
        sha256, size = manifest_module._digest_snapshot(path, expected_root=root,
            require_unlinked=True, max_bytes=8 * GIB - total)
        files[relative] = {"bytes": size, "sha256": sha256}
        total += size
    return files


def model_additions(root, shared):
    return {shared.asset_target(root, row[3]).relative_to(root).as_posix() for row in shared.ASSETS} | {
        "hf-cache/hub/models--t5-base/refs/main", "hf-cache/hub/version.txt", "local-model.json"}


def code_payload(root, files, source_commit, shared):
    forbidden = model_additions(root, shared) - {"hf-cache/hub/version.txt"}
    allowed_roots = {"qualification-constraints.txt", "windows-build-recipe.json",
        "python-provenance.json", "windows-runtime-provenance.json", "hf-cache/hub/version.txt"}
    if (not files or forbidden & set(files)
            or any(not name.startswith(("runtime/", "notices/")) and name not in allowed_roots for name in files)):
        raise ValueError("Capture a complete code-only tree before acquiring model assets.")
    if "runtime/python.exe" not in files or "windows-runtime-provenance.json" not in files:
        raise ValueError("The complete interpreter or native preparation receipt is missing.")
    cache = files.get("hf-cache/hub/version.txt")
    if cache is not None and cache != {"bytes": 1, "sha256": hashlib.sha256(b"1").hexdigest()}:
        raise ValueError("Unexpected pre-assets tokenizer cache metadata.")
    return {"schema": "resonance.musicgen-code/1", "source_commit": source_commit,
        "audiocraft_revision": AUDIOCRAFT_REVISION, "platform": "win_amd64",
        "python": "3.11.18", "files": files}


def verify_code_payload(root, report, source_commit, shared, manifest_module):
    keys = {"schema", "source_commit", "audiocraft_revision", "platform", "python", "files"}
    if (type(report) is not dict or set(report) != keys
            or report["schema"] != "resonance.musicgen-code/1"
            or report["source_commit"] != source_commit
            or report["audiocraft_revision"] != AUDIOCRAFT_REVISION
            or report["platform"] != "win_amd64" or report["python"] != "3.11.18"
            or type(report["files"]) is not dict
            or not 1 <= len(report["files"]) <= manifest_module.MAX_MODEL_FILES):
        raise ValueError("The selected code receipt does not match this runtime profile.")
    before = report["files"]
    for name, row in before.items():
        if (type(name) is not str or type(row) is not dict or set(row) != {"bytes", "sha256"}
                or type(row["bytes"]) is not int or not 0 <= row["bytes"] <= 8 * GIB
                or type(row["sha256"]) is not str or not re.fullmatch(r"[0-9a-f]{64}", row["sha256"])):
            raise ValueError("The code receipt has an invalid file identity.")
    code_payload(root, before, source_commit, shared)
    additions = model_additions(root, shared) - set(before)
    # Model bytes have their separate fixed-asset and complete-manifest checks.
    # Here all other files must be the exact code snapshot taken before weights.
    actual = code_inventory(root, manifest_module, omit=additions)
    if actual != before or any(not (root / path).is_file() for path in additions):
        raise ValueError("The code changed or the complete model addition set is missing.")
    return {"status": "CODE_UNCHANGED", "checked_code_files": len(before),
            "checked_code_bytes": sum(row["bytes"] for row in before.values()),
            "source_commit": source_commit, "native_acceptance": "SEPARATE_RECEIPT_REQUIRED"}


def code_receipt(args):
    audit_inference(args)
    root = plain(args.root, directory=True)
    shared = load_qualification(args.source_root)
    manifest_module, _ = shared.source_modules(args)
    provenance = json.loads((root / "windows-runtime-provenance.json").read_bytes())
    if provenance["sdk"]["profile"] != "source-msvc":
        raise ValueError("The vendor qualification-only SDK cannot become a source-bound code companion.")
    selected = plain(args.capture_code or args.verify_code)
    if selected.is_relative_to(root):
        raise ValueError("Keep the code receipt outside the inventoried runtime.")
    if args.capture_code is not None:
        if os.path.lexists(selected):
            raise FileExistsError("A code receipt already exists.")
        files = code_inventory(root, manifest_module)
        report = code_payload(root, files, args.source_commit, shared)
        raw = (json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
        if len(raw) > manifest_module.MAX_MODEL_MANIFEST_BYTES:
            raise ValueError("The code receipt exceeds the application's manifest byte budget.")
        with selected.open("xb") as output:
            output.write(raw)
        emit({"status": "CODE_CAPTURED_BEFORE_ASSETS", "files": len(files),
              "bytes": sum(row["bytes"] for row in files.values()), "receipt_sha256": digest(selected),
              "actual_musicgen_inference": "NOT_RUN", "distribution_qualification": "NOT_RUN"})
    else:
        report, receipt_sha256 = manifest_module._read_json_snapshot(selected,
            max_bytes=manifest_module.MAX_MODEL_MANIFEST_BYTES)
        result = verify_code_payload(root, report, args.source_commit, shared, manifest_module)
        emit({**result, "receipt_sha256": receipt_sha256})


def prepare(args):
    if sys.platform != "win32" or struct.calcsize("P") != 8:
        raise ValueError("Native dependency preparation requires a Windows x64 controller.")
    if args.sdk_profile not in ("source-msvc", "official-pyav-qa"):
        raise ValueError("Select the source MSVC SDK or the explicit vendor qualification-only profile.")
    if args.sdk_profile == "source-msvc" and args.msys2_root is None:
        raise ValueError("The source SDK needs the explicitly selected existing MSYS2 root.")
    source, root, work = paths(args.source_root, args.root, args.work)
    git = source_identity(source, args.source_commit)
    if shutil.disk_usage(root.parent).free < 10 * GIB:
        raise OSError("Windows MusicGen qualification requires at least 10 GiB free.")
    if shutil.which("cl") is None:
        raise ValueError("Use the explicit x64 MSVC developer environment.")
    shared = load_qualification(source)
    model_manifest, _ = shared.source_modules(args)
    raw = (source / "scripts" / "musicgen-windows-build.json").read_bytes()
    if len(raw) > 64 * 1024:
        raise ValueError("Native build recipe exceeds its byte budget.")
    lock = json.loads(raw)
    if (lock["schema"] != "carr-musicgen-windows-inference-build/1"
            or set(lock["assets"]) != ASSET_NAMES
            or lock["audiocraft_revision"] != shared.AUDIOCRAFT_REVISION
            or lock["pyav_source_revision"] != PYAV_REVISION):
        raise ValueError("The Windows native recipe does not match the existing worker.")
    python_lock = json.loads((source / "packaging" / "windows-python.json").read_bytes())
    python_row = python_lock["download"]
    if ((python_row["major"], python_row["minor"], python_row["patch"]) != (3, 11, 18)
            or python_row["sha256"] != PYTHON_SHA256):
        raise ValueError("The reviewed CPython runtime identity changed.")
    work.mkdir(mode=0o700)
    root.mkdir(mode=0o700)
    archive_dir = work / "archives"
    archive_dir.mkdir()
    inputs = {"python": download(python_row, archive_dir / "python.tar.gz")}
    expanded = work / "python-expanded"
    extract(archive_dir / "python.tar.gz", expanded, prefix="python")
    shutil.move(str(expanded / "python"), root / "runtime")
    expanded.rmdir()
    python = root / "runtime" / "python.exe"
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith(("PYTHON", "PIP_", "UV_", "HF_", "TRANSFORMERS_"))
           and key.upper() not in ("FFREPORT", "SSLKEYLOGFILE")}
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
        GIT_TERMINAL_PROMPT="0", OMP_NUM_THREADS="2", MKL_NUM_THREADS="2",
        OPENBLAS_NUM_THREADS="1")
    check = ("import json,pathlib,sys; "
             "assert sys.version_info[:3]==(3,11,18); "
             "assert pathlib.Path(sys.executable).parent==pathlib.Path(sys.prefix)==pathlib.Path(sys.base_prefix); "
             "print(json.dumps({'python':sys.version,'prefix':sys.prefix}))")
    interpreter = json.loads(run([python, "-I", "-B", "-X", "utf8", "-c", check], cwd=work, env=env, timeout=30))
    if args.sdk_profile == "source-msvc":
        # Fail the finite native source build before downloading Torch or weights.
        vendor, sdk_identity = prepare_source_sdk(source, work, python, env,
            args.source_commit, args.msys2_root)
        inputs["ffmpeg6-source"] = sdk_identity["source_archive"]
    else:
        sdk_identity = {"profile": "official-pyav-qa", "distribution_review": "NOT_ESTABLISHED"}
    for name, row in lock["assets"].items():
        if name == "pyav-ffmpeg" and args.sdk_profile == "source-msvc":
            continue
        inputs[name] = download(row, archive_dir / row["filename"])
        emit({"stage": "native_input_verified", "name": name, **inputs[name]})
    constraints = root / "qualification-constraints.txt"
    constraints.write_text(shared.CONSTRAINTS, encoding="ascii")
    pip = [python, "-I", "-B", "-X", "utf8", "-m", "pip", "--isolated", "--disable-pip-version-check",
           "install", "--no-cache-dir", "--no-compile"]
    bootstrap = ("pip", "setuptools", "wheel", "Cython", "numpy", "delvewheel", "pefile")
    run(pip + ["--no-index", "--no-deps"] +
        [archive_dir / lock["assets"][name]["filename"] for name in bootstrap],
        cwd=work, env=env)
    cpu = ("torch", "torchaudio", "torchvision", "xformers")
    run(pip + ["--index-url", "https://pypi.org/simple", "-c", constraints] +
        [archive_dir / lock["assets"][name]["filename"] for name in cpu],
        cwd=work, env=env, timeout=600)
    if args.sdk_profile == "official-pyav-qa":
        vendor = work / "pyav-vendor"
        extract(archive_dir / lock["assets"]["pyav-ffmpeg"]["filename"], vendor)
    av_stage = work / "av-source"
    extract(archive_dir / lock["assets"]["av"]["filename"], av_stage, prefix="av-11.0.0")
    built, repaired = work / "built-wheels", work / "repaired-wheels"
    built.mkdir()
    repaired.mkdir()
    run([python, "-I", "-B", "-X", "utf8", "setup.py", "--ffmpeg-dir=" + str(vendor),
         "bdist_wheel", "--dist-dir=" + str(built)],
        cwd=av_stage / "av-11.0.0", env=env, timeout=900)
    av_unrepaired = one_wheel(built, "av")
    run([python, "-I", "-B", "-X", "utf8", "-m", "delvewheel", "repair", "--add-path", vendor / "bin",
         "-w", repaired, av_unrepaired], cwd=work, env=env, timeout=180)
    av_wheel = one_wheel(repaired, "av")
    run(pip + ["--no-index", "--no-deps", av_wheel], cwd=work, env=env)
    upstream = work / "audiocraft-source"
    run([git, "init", upstream], cwd=work, env=env, timeout=30)
    run([git, "-C", upstream, "-c", "credential.helper=", "fetch", "--depth=1",
         "https://github.com/facebookresearch/audiocraft.git", shared.AUDIOCRAFT_REVISION],
        cwd=work, env=env, timeout=180)
    run([git, "-C", upstream, "checkout", "--detach", "FETCH_HEAD"], cwd=work, env=env, timeout=30)
    if run([git, "-C", upstream, "rev-parse", "HEAD"], cwd=work, env=env).strip() != shared.AUDIOCRAFT_REVISION:
        raise ValueError("AudioCraft source does not match the existing adapter revision.")
    inference_wheel = built / INFERENCE_WHEEL
    run([python, "-I", "-B", "-X", "utf8", source / "scripts" / "repack_audiocraft_inference.py",
         "--source", upstream, "--output", inference_wheel], cwd=work, env=env, timeout=120)
    source_report = verify_inference_files(inference_wheel)
    emit({"stage": "preinstall_original_source_verified", **source_report})
    inference_identity = {"bytes": inference_wheel.stat().st_size, "sha256": digest(inference_wheel)}
    # The distinct wheel declares every original dependency except the one
    # explicitly excluded training metric. Pip still resolves and checks that
    # real metadata; it never pretends the full upstream distribution is present.
    run(pip + ["--index-url", "https://pypi.org/simple", "--no-build-isolation",
               "-c", constraints, inference_wheel], cwd=work, env=env, timeout=900)
    run([python, "-I", "-B", "-X", "utf8", "-m", "pip", "check"], cwd=work, env=env, timeout=60)
    versions = json.loads(run([python, "-I", "-B", "-X", "utf8", "-m", "pip", "--disable-pip-version-check",
                               "list", "--format=json"], cwd=work, env=env, timeout=60))
    notices = root / "notices"
    shutil.copytree(source / "packaging" / "runtime-notices", notices / "python")
    (notices / "pyav").mkdir()
    shutil.copyfile(av_stage / "av-11.0.0" / "LICENSE.txt", notices / "pyav" / "LICENSE.txt")
    shutil.copyfile(archive_dir / lock["assets"]["av"]["filename"],
                    notices / "pyav" / "av-11.0.0-original-source.tar.gz")
    if args.sdk_profile == "source-msvc":
        sdk = load_source_sdk(source)
        sdk.verify_sdk(vendor, expected_manifest_sha256=sdk_identity["manifest_sha256"])
        retained = notices / "ffmpeg6-sdk"
        shutil.copytree(vendor, retained)
        sdk.verify_sdk(retained, expected_manifest_sha256=sdk_identity["manifest_sha256"])
    (root / "windows-build-recipe.json").write_bytes(raw)
    (root / "python-provenance.json").write_text(json.dumps(python_lock, indent=2) + "\n", encoding="utf-8")
    cleaned = shared.remove_redundant_bytecode(root / "runtime")
    # The normal manifest rejects all external links. Do not prune tests or
    # relax its caps to fit a candidate runtime.
    inventory = shared.measure_inventory(root, model_manifest)
    if (inference_wheel.stat().st_size != inference_identity["bytes"]
            or digest(inference_wheel) != inference_identity["sha256"]):
        raise ValueError("The source-bound inference wheel changed during installation.")
    provenance = {"schema": "carr-musicgen-windows-runtime/1", "source_commit": args.source_commit,
        "status": "RUNTIME_PREPARED", "actual_framework_import": "NOT_RUN",
        "actual_musicgen_inference": "NOT_RUN", "windows_distribution_qualification": "NOT_RUN",
        "interpreter": interpreter, "downloaded_inputs": inputs, "installed_versions": versions,
        "built_wheels": {av_wheel.name: {"bytes": av_wheel.stat().st_size, "sha256": digest(av_wheel)},
                         INFERENCE_WHEEL: inference_identity},
        "distribution_profile": {"name": INFERENCE_NAME, "version": INFERENCE_VERSION,
                                 "omitted_upstream_requirements": ["pesq"]},
        "sdk": sdk_identity,
        "recipe_sha256": hashlib.sha256(raw).hexdigest(),
        "upstream_source": shared.AUDIOCRAFT_REVISION,
        "native_recipe": lock["pyav_recipe"], "inventory_before_manifest": inventory,
        "bytecode_cleanup": cleaned}
    (root / "windows-runtime-provenance.json").write_text(
        json.dumps(provenance, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    emit({"stage": "windows_runtime_prepared", "source_commit": args.source_commit,
          "provenance_sha256": digest(root / "windows-runtime-provenance.json"),
          "actual_framework_import": "NOT_RUN", "actual_musicgen_inference": "NOT_RUN",
          **inventory})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--sdk-profile", choices=("source-msvc", "official-pyav-qa"),
                        help="Required for preparation. Vendor SDK is qualification-only.")
    parser.add_argument("--msys2-root", type=Path,
                        help="Existing MSYS2 tools for the source MSVC SDK profile.")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--audit-inference", action="store_true", help="Verify the installed original source and absent PESQ before worker import.")
    modes.add_argument("--capture-code", type=Path, help="Write a new external code-only receipt before assets.")
    modes.add_argument("--verify-code", type=Path, help="Recheck that code receipt after the genuine render.")
    args = parser.parse_args(argv)
    if args.capture_code is not None or args.verify_code is not None:
        code_receipt(args)
    else:
        (audit_inference if args.audit_inference else prepare)(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

