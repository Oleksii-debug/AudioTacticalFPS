"""Retain the exact qualified Windows MusicGen runtime for explicit local setup.

Source preparation runs before inference network blocks. Packaging runs only
after native qualification PASS. No model checkpoint, generated audio, user
library or private worker is included. The full runtime is retained unchanged.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from email.parser import Parser
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import zipfile

GIB = 1024 ** 3
MAX_FILES = 40960
MAX_ENTRIES = 65536
MAX_BYTES = 8 * GIB
MAX_ARCHIVE = 4 * GIB
MAX_JSON = 16 * 1024 ** 2
ROOT_FILES = ("qualification-constraints.txt", "windows-runtime-provenance.json")
PACK_NAME = "MusicGenRuntime-Windows-x64.zip"
PACK_SCHEMA = "resonance-musicgen-runtime-pack/1"
VENDOR_SOURCE = "24c41af9a91e8abd3d3551a221bb049e221a779b"
PYAV_SOURCE = "de5a3b365fe6e0f5dd7398f1c34a4bfb736d5f4b"
AUDIOCRAFT_SOURCE = "896ec7c47f5e5d1e5aa1e4b260c4405328bf009d"
PESQ_SHA256 = "b724b28f73fb638522982bd68e8c3c0957e2f45210639a460233b17aa7fc890b"


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key.")
        result[key] = value
    return result


def read_json(path):
    raw = plain(path).read_bytes()
    if len(raw) > MAX_JSON:
        raise ValueError("Metadata exceeds its byte budget.")
    return json.loads(raw, object_pairs_hook=unique)


def write_json(path, value):
    raw = (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
    if len(raw) > MAX_JSON:
        raise ValueError("Metadata exceeds its byte budget.")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with Path(path).open("xb") as stream:
        stream.write(raw)


def plain(path):
    path = Path(path).absolute()
    for entry in (path, *path.parents):
        info = entry.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError("Runtime input uses a link or reparse point.")
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Expected an independent regular runtime file.")
    return path


def identity(path):
    path = plain(path)
    info = path.stat()
    with path.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    current = plain(path).stat()
    if (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns) != (
            current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns):
        raise ValueError("A runtime file changed during hashing.")
    return {"bytes": info.st_size, "sha256": checksum}


def member_name(name):
    if type(name) is not str or not name or "\\" in name or ":" in name or "\0" in name:
        raise ValueError("Invalid runtime archive name.")
    path = PurePosixPath(name)
    if path.is_absolute() or path.as_posix() != name:
        raise ValueError("Noncanonical runtime archive name.")
    for part in name.split("/"):
        if (part in ("", ".", "..") or part.endswith((".", " "))
                or any(ord(ch) < 32 for ch in part)
                or part.split(".")[0].casefold() in
                   {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
                    *(f"lpt{i}" for i in range(1, 10))}):
            raise ValueError("Unsupported Windows runtime archive component.")
    return name


def check_rows(rows):
    if type(rows) is not dict or not rows or len(rows) > MAX_FILES:
        raise ValueError("Runtime file count exceeds its acceptance boundary.")
    folded, total, directories = set(), 0, set()
    for name, record in rows.items():
        member_name(name)
        key = name.casefold()
        if key in folded:
            raise ValueError("Aliased runtime archive members.")
        folded.add(key)
        if (type(record) is not dict or set(record) != {"bytes", "sha256"}
                or type(record["bytes"]) is not int or not 0 <= record["bytes"] <= MAX_BYTES
                or type(record["sha256"]) is not str
                or re.fullmatch("[0-9a-f]{64}", record["sha256"]) is None):
            raise ValueError("Invalid runtime member identity.")
        total += record["bytes"]
        directories.update(p.as_posix().casefold() for p in PurePosixPath(name).parents if p != PurePosixPath("."))
    if total > MAX_BYTES or len(rows) + len(directories) + 32 > MAX_ENTRIES:
        raise ValueError("Runtime archive exceeds its installed inventory allowance.")
    if folded & directories:
        raise ValueError("A runtime member is also another member's parent.")
    # Reserve fixed model/cache files and the two small installation manifests.
    if len(rows) + 16 > MAX_FILES:
        raise ValueError("Runtime archive leaves no room for the reviewed model inventory.")
    return total


def write_archive(destination, sources, rows, manifest):
    """Write reviewed files with fixed ZIP timestamps, then re-read every byte."""
    check_rows(rows)
    if set(sources) != set(rows):
        raise ValueError("Runtime input map differs from its reviewed inventory.")
    raw = (json.dumps(manifest, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()
    if len(raw) > MAX_JSON or manifest.get("schema") != PACK_SCHEMA or manifest.get("files") != rows:
        raise ValueError("Invalid runtime pack manifest.")
    destination = Path(destination)
    with zipfile.ZipFile(destination, "x", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=6, allowZip64=True) as archive:
        for name in sorted(rows):
            if identity(sources[name]) != rows[name]:
                raise ValueError("A runtime input differs from the qualified identity.")
            item = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            item.compress_type = zipfile.ZIP_DEFLATED
            item.create_system = 3
            item.external_attr = (stat.S_IFREG | 0o644) << 16
            checksum, count = hashlib.sha256(), 0
            with plain(sources[name]).open("rb") as incoming, archive.open(item, "w", force_zip64=True) as output:
                for block in iter(lambda: incoming.read(1024 * 1024), b""):
                    count += len(block)
                    if count > rows[name]["bytes"]:
                        raise ValueError("A runtime member grew during archival.")
                    checksum.update(block)
                    output.write(block)
            if {"bytes": count, "sha256": checksum.hexdigest()} != rows[name]:
                raise ValueError("A runtime member changed during archival.")
            if destination.stat().st_size > MAX_ARCHIVE:
                raise ValueError("Runtime ZIP exceeds its transfer byte allowance.")
        item = zipfile.ZipInfo("runtime-pack.json", date_time=(1980, 1, 1, 0, 0, 0))
        item.compress_type = zipfile.ZIP_DEFLATED
        item.create_system = 3
        item.external_attr = (stat.S_IFREG | 0o644) << 16
        archive.writestr(item, raw)
    if destination.stat().st_size > MAX_ARCHIVE:
        raise ValueError("Runtime ZIP exceeds its transfer byte allowance.")
    verify_archive(destination, raw)
    return raw


def verify_archive(path, expected_manifest):
    """No extraction or execution: exact names, ZIP CRC, lengths and SHA-256."""
    with plain(path).open("rb") as stream, zipfile.ZipFile(stream) as archive:
        members = archive.infolist()
        if len(members) > MAX_FILES + 1:
            raise ValueError("Too many runtime ZIP members.")
        names = [member_name(item.filename) for item in members]
        if len(names) != len(set(name.casefold() for name in names)):
            raise ValueError("Aliased runtime ZIP members.")
        for item in members:
            mode = item.external_attr >> 16
            if item.is_dir() or item.flag_bits & 1 or stat.S_IFMT(mode) not in (0, stat.S_IFREG):
                raise ValueError("Nonregular or encrypted runtime ZIP member.")
        info = archive.getinfo("runtime-pack.json")
        if info.file_size > MAX_JSON:
            raise ValueError("Runtime ZIP manifest exceeds its byte allowance.")
        raw = archive.read(info)
        if raw != expected_manifest:
            raise ValueError("Runtime ZIP manifest differs from its qualified bytes.")
        manifest = json.loads(raw, object_pairs_hook=unique)
        if manifest.get("schema") != PACK_SCHEMA:
            raise ValueError("Unknown runtime ZIP schema.")
        rows = manifest["files"]
        check_rows(rows)
        if set(names) != set(rows) | {"runtime-pack.json"}:
            raise ValueError("Runtime ZIP inventory is incomplete or contains unlisted files.")
        for name, record in rows.items():
            if archive.getinfo(name).file_size != record["bytes"]:
                raise ValueError("Runtime ZIP member length differs.")
            checksum, count = hashlib.sha256(), 0
            with archive.open(name) as incoming:
                for block in iter(lambda: incoming.read(1024 * 1024), b""):
                    count += len(block)
                    if count > record["bytes"]:
                        raise ValueError("Runtime ZIP member exceeds its allowance.")
                    checksum.update(block)
            if {"bytes": count, "sha256": checksum.hexdigest()} != record:
                raise ValueError("Runtime ZIP member hash differs.")


def builder(source_root):
    spec = importlib.util.spec_from_file_location("res05_native_builder",
        source_root / "scripts" / "prepare_windows_musicgen_runtime.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def copy_file(source, destination):
    source = plain(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with source.open("rb") as incoming, destination.open("xb") as output:
        shutil.copyfileobj(incoming, output, 1024 * 1024)
    if identity(source) != identity(destination):
        raise ValueError("Source preservation changed file bytes.")


def prepare_sources(args):
    """Capture actual upstream source/notices without changing the component."""
    helper = builder(args.source_root)
    build = read_json(args.evidence / "component-build.json")
    if (build["status"] != "BUILT_NOT_QUALIFIED" or build["pyav_source"] != PYAV_SOURCE
            or build["audiocraft_source"] != AUDIOCRAFT_SOURCE or build["pesq_sdist_sha256"] != PESQ_SHA256):
        raise ValueError("The runtime build provenance changed.")
    material = args.work / "component-materials"
    material.mkdir()
    source_dir = material / "sources"
    source_dir.mkdir()
    git = shutil.which("git")
    if not git:
        raise ValueError("Git is required on the build host to retain exact public sources.")
    vendor = args.work / "pyav-vendor-source"
    helper.git_checkout("https://github.com/PyAV-Org/pyav-ffmpeg.git", VENDOR_SOURCE,
                        vendor, args.evidence, "vendor-source")
    records = []
    for label, folder, revision, repository in (
            ("pyav", args.work / "pyav-source", PYAV_SOURCE, "PyAV-Org/PyAV"),
            ("audiocraft", args.work / "audiocraft-source", AUDIOCRAFT_SOURCE, "facebookresearch/audiocraft"),
            ("pyav-ffmpeg-recipe", vendor, VENDOR_SOURCE, "PyAV-Org/pyav-ffmpeg")):
        actual = subprocess.check_output([git, "-C", str(folder), "rev-parse", "HEAD"], text=True).strip()
        if actual != revision:
            raise ValueError("A retained source checkout has the wrong immutable commit.")
        archive = source_dir / (label + "-" + revision + ".zip")
        helper.run([git, "-C", folder, "archive", "--format=zip", "--output=" + str(archive), revision],
                   log=args.evidence / (label + "-source-archive.log"), timeout=120)
        records.append({"component": label, "source_commit": revision,
                        "url": "https://github.com/" + repository + "/tree/" + revision,
                        "path": archive.relative_to(material).as_posix(), **identity(archive)})
        # These are the original source notices, copied byte for byte.
        for path in sorted(folder.iterdir()):
            if path.is_file() and any(token in path.name.upper() for token in ("LICENSE", "LICENCE", "COPYING", "NOTICE")):
                copy_file(path, material / "notices" / label / path.name)
    for repository, revision, label in (
            ("facebook/musicgen-small", "4c8334b02c6ec4e8664a91979669a501ec497792", "musicgen-small"),
            ("google-t5/t5-base", "a9723ea7f1b39c1eae772870f3b547bf6ef7e6c1", "t5-base")):
        url = "https://huggingface.co/" + repository + "/resolve/" + revision + "/README.md"
        target = material / "notices" / "models" / (label + "-README.md")
        target.parent.mkdir(parents=True, exist_ok=True)
        observed = helper.download(url, target, maximum=256 * 1024)
        records.append({"component": label + "-model-card", "source_commit": revision, "url": url,
                        "path": target.relative_to(material).as_posix(), **observed,
                        "sha256_authority": "observed bytes at the exact model repository revision"})
    metadata = helper.api_json("https://pypi.org/pypi/pesq/0.0.4/json")
    matches = [row for row in metadata["urls"] if row["packagetype"] == "sdist"
               and row["filename"] == "pesq-0.0.4.tar.gz" and row["digests"]["sha256"] == PESQ_SHA256]
    if len(matches) != 1 or not matches[0]["url"].startswith("https://files.pythonhosted.org/"):
        raise ValueError("The retained PESQ source differs from the actual build pin.")
    row = matches[0]
    archive = source_dir / row["filename"]
    observed = helper.download(row["url"], archive, maximum=8 * 1024 ** 2, expected_sha=PESQ_SHA256)
    if observed["bytes"] != row["size"]:
        raise ValueError("PESQ source metadata size differs.")
    records.append({"component": "pesq", "version": "0.0.4", "path": archive.relative_to(material).as_posix(),
                    "url": row["url"], "source_sha256_authority": "upstream PyPI hash retained from the actual build pin",
                    **identity(archive)})
    # The exact vendor input is retained for relinking/review; it is a binary input,
    # not mislabeled as complete historical corresponding source.
    vendor_archive, observation = helper.admitted_vendor(args.work, args.evidence)
    copy_file(vendor_archive, material / "provenance" / vendor_archive.name)
    for row in build["wheels"]:
        base = args.work / ("repaired-wheels" if row["stage"] == "repaired" else "built-wheels")
        source = base / row["name"]
        if identity(source) != {key: row[key] for key in ("bytes", "sha256")}:
            raise ValueError("A built native wheel changed.")
        copy_file(source, material / "built-wheels" / row["stage"] / row["name"])
    for name in ("pip-bootstrap.json", "pip-torch.json", "pip-audiocraft-dependencies.json", "pip-audiocraft.json",
                 "component-build.json", "vendor-observation.json"):
        copy_file(args.evidence / name, material / "provenance" / name)
    copy_file(args.source_root / "packaging" / "windows-python.json", material / "provenance" / "windows-python.json")
    for name in ("prepare_windows_musicgen_runtime.py", "musicgen_qualification.py", "package_windows_musicgen_runtime.py"):
        copy_file(args.source_root / "scripts" / name, material / "source-recipe" / name)
    # Installed metadata and notice paths refer to full unchanged runtime bytes
    # in the ZIP. The index makes no license reclassification or approval claim.
    distributions, notices = [], []
    for path in sorted((args.root / "runtime").rglob("*")):
        if path.is_file():
            plain(path)
            if any(token in path.name.upper() for token in ("LICENSE", "LICENCE", "COPYING", "NOTICE", "COPYRIGHT")):
                notices.append({"path": path.relative_to(args.root).as_posix(), **identity(path)})
            if path.name == "METADATA" and path.parent.name.endswith(".dist-info"):
                if path.stat().st_size > 4 * 1024 ** 2:
                    raise ValueError("A distribution metadata file exceeds its allowance.")
                document = Parser().parsestr(path.read_text(encoding="utf-8", errors="replace"))
                distributions.append({"name": document.get("Name"), "version": document.get("Version"),
                    "license": document.get("License"), "license_expression": document.get("License-Expression"),
                    "classifiers": document.get_all("Classifier", []), "project_urls": document.get_all("Project-URL", []),
                    "metadata": path.relative_to(args.root).as_posix(), **identity(path)})
    if not distributions or not notices:
        raise ValueError("The runtime does not expose its original distribution metadata and notices.")
    write_json(material / "notices" / "runtime-notice-index.json",
               {"schema": "res05-runtime-notices/1", "preservation": "all original runtime files retained unchanged",
                "distributions": distributions, "notice_files": notices})
    report = {"schema": "res05-runtime-source-materials/1", "source_commit": os.environ["GITHUB_SHA"],
        "materials": records, "original_native_wheels_preserved": build["wheels"],
        "vendor": observation,
        "vendor_source_scope": {
            "recipe_and_patches": "complete exact upstream Git tree",
            "binary_input": "exact observed upstream asset retained",
            "historical_corresponding_sources": "NOT_FULLY_BOUND",
            "reason": "The pinned upstream recipe uses x264 master and copies MinGW DLLs from its build host; their historical source commits are not identified by that recipe.",
            "claim": "These source materials and original notices accompany personal-local use; this record makes no general redistribution clearance assertion."},
        "models_in_archive": False, "generated_audio_in_archive": False,
        "personal_noncommercial_model_profile": True,
        "model_license": "CC-BY-NC-4.0; complete original AudioCraft LICENSE_weights retained",
        "runtime_license_scope": "Original per-dependency licenses retained; no blanket relicensing.",
        "standard_installed_product": "NOT_RUN"}
    write_json(material / "SOURCE-MATERIALS.json", report)
    write_json(args.evidence / "source-materials.json", report)
    print(json.dumps({"stage": "source_materials_preserved", "source_archives": len(records),
                      "distributions": len(distributions), "notice_files": len(notices)}, sort_keys=True))


def bind_qualified_inventory(observed, evidence):
    expected = evidence["native_inference"]["inventory"]
    if (observed != expected or expected != evidence["model_runtime_manifest"]
            or type(expected) is not dict or set(expected) != {"files", "bytes", "manifest_sha256"}
            or type(expected["files"]) is not int or expected["files"] <= 0
            or type(expected["bytes"]) is not int or expected["bytes"] <= 0
            or re.fullmatch("[0-9a-f]{64}", str(expected["manifest_sha256"])) is None):
        raise ValueError("Runtime inventory differs from the actual qualified inference identity.")
    return observed


def pack(args):
    from carr_library.audio.model_manifest import LocalModelManifest
    evidence = read_json(args.evidence / "qualification.json")
    if (evidence["status"] != "PASS" or evidence["source"]["source_commit"] != os.environ["GITHUB_SHA"]
            or evidence["native_inference"]["windows_inference"] != "PASS"
            or evidence["native_inference"]["application_origin"] != "installed-wheel"):
        raise ValueError("A successful native installed-wheel qualification is required before packing.")
    model = LocalModelManifest.load(args.root / "local-model.json", engine="musicgen")
    bind_qualified_inventory(model.verify(require_complete=True, require_unlinked=True), evidence)
    original = dict(model.files)
    material = args.work / "component-materials"
    source_materials = read_json(material / "SOURCE-MATERIALS.json")
    if source_materials["source_commit"] != os.environ["GITHUB_SHA"]:
        raise ValueError("Source material capture belongs to another candidate.")
    for name in ("qualification.json", "source.json", "regressions.json", "inference.json", "egress.json"):
        copy_file(args.evidence / name, material / "qualification" / name)
    sources = {}
    for name in sorted(original):
        if name.startswith("runtime/") or name in ROOT_FILES:
            sources[member_name(name)] = args.root.joinpath(*PurePosixPath(name).parts)
    if not all(name in sources for name in ("runtime/python.exe", "runtime/pythonw.exe", *ROOT_FILES)):
        raise ValueError("The complete qualified Windows runtime was not selected.")
    for path in sorted(material.rglob("*")):
        if path.is_file():
            name = member_name(path.relative_to(material).as_posix())
            if name in sources or name.casefold() in {entry.casefold() for entry in sources}:
                raise ValueError("Source materials overlap the runtime.")
            sources[name] = plain(path)
    rows = {name: identity(path) for name, path in sources.items()}
    total = check_rows(rows)
    for name in original:
        if name in rows and rows[name]["sha256"] != original[name]:
            raise ValueError("Packed runtime bytes differ from the actual model admission.")
    descriptor = {"schema": PACK_SCHEMA, "platform": "windows-x64", "python": "3.11",
        "engine": "musicgen", "profile": "personal-noncommercial",
        "source_commit": os.environ["GITHUB_SHA"], "workflow_run_id": int(os.environ["GITHUB_RUN_ID"]),
        "audiocraft_source": AUDIOCRAFT_SOURCE,
        "model_revision": model.revision, "model_id": model.model_id,
        "qualified_model_manifest_sha256": model.manifest_sha256,
        "qualification": {"native_component_inference": "PASS", "seconds": 2,
                          "application_origin": "installed-wheel", "standard_installed_product": "NOT_RUN",
                          "listening": "NOT_RUN", "multi_hour_neural_generation": "NOT_RUN"},
        "files": rows, "unpacked_bytes": total,
        "model_files_included": False, "generated_audio_included": False,
        "source_materials": "SOURCE-MATERIALS.json",
        "setup": "Select this exact reviewed ZIP in Resonance; the fixed model assets are acquired separately after explicit consent."}
    delivery = args.work / "delivery"
    delivery.mkdir()
    if shutil.disk_usage(delivery).free < total + 512 * 1024 ** 2:
        raise OSError("Not enough space to retain and verify the qualified runtime ZIP.")
    archive = delivery / PACK_NAME
    manifest_raw = write_archive(archive, sources, rows, descriptor)
    # Re-admit the original component after archive creation to bind all runtime
    # inputs to the inference identity; source materials never enter that runtime.
    bind_qualified_inventory(model.verify(require_complete=True, require_unlinked=True), evidence)
    report = {"schema": "res05-musicgen-runtime-transfer/1", "status": "PASS",
        "source_commit": os.environ["GITHUB_SHA"], "workflow_run_id": int(os.environ["GITHUB_RUN_ID"]),
        "archive": {"name": PACK_NAME, **identity(archive)},
        "runtime_pack_manifest_sha256": hashlib.sha256(manifest_raw).hexdigest(),
        "files": len(rows), "unpacked_bytes": total, "model_files_included": False,
        "generated_audio_included": False, "native_component_inference": "PASS",
        "standard_installed_product": "NOT_RUN", "automatic_download_url": None,
        "source_materials_sha256": identity(material / "SOURCE-MATERIALS.json")["sha256"]}
    write_json(delivery / "MusicGenRuntime-Windows-x64.json", report)
    write_json(args.evidence / "runtime-transfer.json", report)
    (delivery / "START_HERE_UK.txt").write_text(
        "MusicGen для Resonance — готовий локальний runtime Windows x64\n\n"
        "Цей ZIP містить Python і готові залежності. MSVC або pip не потрібні.\n"
        "Збережіть ZIP разом із JSON перевірки. У Resonance виберіть встановлення MusicGen "
        "та цей локальний ZIP; використовуйте лише версію програми з таким самим опублікованим SHA-256.\n"
        "Програма окремо покаже й завантажить точні файли моделі MusicGen-small/T5 "
        "після вашого підтвердження. Профіль моделі — особисте некомерційне використання.\n"
        "Оригінальні умови, вихідні матеріали й provenance збережено всередині ZIP. "
        "SOURCE-MATERIALS.json точно описує доступні джерела та їхні межі.\n"
        "Архів підтверджує двосекундний native component inference через встановлене wheel. "
        "Встановлення цього ZIP із майбутнього вікна програми ще потребує окремої перевірки.\n",
        encoding="utf-8", newline="\n")
    print(json.dumps(report, sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare-sources", "pack"))
    for name in ("source-root", "work", "root", "evidence"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    for name in ("source_root", "work", "root", "evidence"):
        setattr(args, name, getattr(args, name).absolute())
    {"prepare-sources": prepare_sources, "pack": pack}[args.command](args)


if __name__ == "__main__":
    main()
