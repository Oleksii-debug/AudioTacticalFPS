"""Materialize one already built private MusicGen kit ZIP into a new directory.

No archive payload is imported or executed. The caller supplies either the
original built kit or explicitly selects the exact retained owner archive.
The existing reviewed setup verifies every extracted file before publication.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import stat
import subprocess
import tempfile
import time
import zipfile


def require(value, message):
    if not value:
        raise ValueError(message)


def stamp(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


RETAINED_OWNER_KIT = {
    "archive_bytes": 760269278,
    "archive_sha256": "a4b9f2c72dd4b36eddfb8209ec171941215129ca60978dc35ef644f2faabe4cb",
    "manifest_sha256": "b3ba0352cbf80ce1bc5646f0018fd1bd9c43856d6ecee525ca204781b36b8810",
    "files": 35087,
    "expanded_bytes": 2537036258,
    "release_id": 467971439,
    "asset_id": 827850586,
    "code_runtime_application": "79a7a49197f9400184aceb567b2a54c003c2b473",
    "original_consumer_application": "47616c6d0940060fe7286db22a475fbfc279778b",
}


def retained_manifest(archive, before, tools, *, deadline):
    """Read only the exact admitted donor manifest through the unchanged parser."""
    require(before.st_size == RETAINED_OWNER_KIT["archive_bytes"],
            "The retained owner archive size changed.")
    require(time.monotonic() < deadline, "Kit admission exceeded its deadline.")
    with archive.open("rb") as incoming:
        stream_before = os.fstat(incoming.fileno())
        require(stamp(stream_before)[:4] == stamp(before)[:4],
                "The admitted archive file was replaced before manifest admission.")
        with zipfile.ZipFile(incoming) as zipped:
            members = zipped.infolist()
            require(len(members) == RETAINED_OWNER_KIT["files"]
                    and len(members) == len({row.filename.casefold() for row in members})
                    and all(row.orig_filename == row.filename for row in members),
                    "The retained owner archive member inventory changed.")
            selected = [row for row in members if row.filename == "musicgen-kit.json"]
            require(len(selected) == 1, "The retained owner manifest is missing or ambiguous.")
            row = selected[0]
            require(not row.is_dir() and stat.S_IFMT(row.external_attr >> 16) in (0, stat.S_IFREG)
                    and not row.flag_bits & 1
                    and row.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                    and 0 < row.file_size <= tools["MAX_JSON"],
                    "The retained owner manifest has an unadmitted type or byte bound.")
            with zipped.open(row) as manifest:
                manifest_bytes = manifest.read(row.file_size + 1)
            require(len(manifest_bytes) == row.file_size
                    and hashlib.sha256(manifest_bytes).hexdigest() == RETAINED_OWNER_KIT["manifest_sha256"],
                    "The retained owner manifest differs from its qualified identity.")
        require(stamp(os.fstat(incoming.fileno())) == stamp(stream_before)
                and stamp(archive.stat()) == stamp(before),
                "The archive changed during manifest admission.")
    # This private temporary directory contains only bounded JSON metadata.
    # kit_record checks the exact runtime, six assets, setup digest and inventory.
    with tempfile.TemporaryDirectory(prefix=".musicgen-manifest-", dir=archive.parent) as temporary:
        metadata = Path(temporary)
        with (metadata / "musicgen-kit.json").open("xb") as output:
            output.write(manifest_bytes)
            output.flush()
            os.fsync(output.fileno())
        record, manifest_sha = tools["kit_record"](metadata)
    require(manifest_sha == RETAINED_OWNER_KIT["manifest_sha256"]
            and len(record["files"]) + 1 == RETAINED_OWNER_KIT["files"]
            and sum(value["bytes"] for value in record["files"].values()) + len(manifest_bytes)
                == RETAINED_OWNER_KIT["expanded_bytes"],
            "The retained owner manifest inventory differs from its qualification.")
    expected = dict(record["files"])
    expected["musicgen-kit.json"] = {"bytes": len(manifest_bytes), "sha256": manifest_sha}
    require({row.filename for row in members} == set(expected),
            "The retained ZIP metadata differs from its sealed manifest inventory.")
    for row in members:
        tools["relative"](row.filename)
        require(not row.is_dir() and stat.S_IFMT(row.external_attr >> 16) in (0, stat.S_IFREG)
                and not row.flag_bits & 1
                and row.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                and row.file_size == expected[row.filename]["bytes"],
                "A retained ZIP member has an unadmitted type, compression, name or size.")
    require(time.monotonic() < deadline, "Kit admission exceeded its deadline.")
    return record, manifest_sha, manifest_bytes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("qualification-source", "archive", "output", "receipt"):
        parser.add_argument("--" + name, type=Path, required=True)
    origin = parser.add_mutually_exclusive_group(required=True)
    origin.add_argument("--source-kit", type=Path)
    origin.add_argument("--retained-owner-kit", action="store_true")
    parser.add_argument("--qualification-commit", required=True)
    parser.add_argument("--archive-sha256", required=True)
    args = parser.parse_args()
    require(os.name == "nt", "This no-replace publication uses the existing Windows directory-rename contract.")
    source = args.qualification_source.resolve(strict=True)
    executable = shutil.which("git")
    require(executable is not None and Path(executable).is_absolute(), "Use absolute Git.")
    git = str(Path(executable).resolve(strict=True))
    def committed(relative):
        path = source / relative
        expected = subprocess.check_output([git, "--no-replace-objects", "-C", str(source.parent), "show",
                                            args.qualification_commit + ":carr-library/" + relative], timeout=15)
        require(path.read_bytes() == expected, "The committed qualification helper changed.")
        return expected
    current = subprocess.check_output([git, "--no-replace-objects", "-C", str(source.parent),
                                       "rev-parse", "HEAD"], timeout=15).decode().strip()
    require(current == args.qualification_commit, "The qualification checkout changed.")
    own = Path(__file__).resolve(strict=True).relative_to(source).as_posix()
    committed(own)
    expected_setup = committed("packaging/setup_musicgen.py")
    tools = runpy.run_path(str(source / "packaging/setup_musicgen.py"), run_name="exact_kit_materializer")
    local_path, relative, digest = tools["local_path"], tools["relative"], tools["digest"]
    source_kit = None
    if not args.retained_owner_kit:
        source_kit = local_path(args.source_kit)
        require((source_kit / "tools/setup_musicgen.py").read_bytes() == expected_setup,
                "The built kit setup differs from its reviewed source.")
        record, manifest_sha = tools["kit_record"](source_kit)
        deadline = time.monotonic() + 600
        tools["verify_kit"](source_kit, record, deadline=deadline)
        manifest_bytes = (source_kit / "musicgen-kit.json").read_bytes()
        require(hashlib.sha256(manifest_bytes).hexdigest() == manifest_sha,
                "The captured kit manifest changed.")
    else:
        deadline = time.monotonic() + 600
        require(args.archive_sha256 == RETAINED_OWNER_KIT["archive_sha256"],
                "Retained mode requires the exact previously qualified owner ZIP.")
    archive = local_path(args.archive)
    require(len(args.archive_sha256) == 64
            and all(ch in "0123456789abcdef" for ch in args.archive_sha256),
            "The archive needs its exact builder SHA256.")
    before = archive.stat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1,
            "The retained ZIP must be an ordinary unlinked file.")
    if args.retained_owner_kit:
        require(before.st_size == RETAINED_OWNER_KIT["archive_bytes"],
                "The retained owner archive size changed.")
    require(digest(archive, expected_size=before.st_size, deadline=deadline)[0] == args.archive_sha256,
            "The retained archive differs from the builder receipt.")
    require(stamp(archive.stat()) == stamp(before), "The archive identity changed during admission.")
    if args.retained_owner_kit:
        record, manifest_sha, manifest_bytes = retained_manifest(archive, before, tools, deadline=deadline)
    expected = dict(record["files"])
    expected["musicgen-kit.json"] = {"bytes": len(manifest_bytes), "sha256": manifest_sha}
    total = sum(row["bytes"] for row in expected.values())
    output = local_path(args.output, exists=False)
    require(not os.path.lexists(output), "Use a new separate extracted-kit directory.")
    if source_kit is not None:
        require(not output.is_relative_to(source_kit) and not source_kit.is_relative_to(output),
                "Use a new separate extracted-kit directory.")
    output.parent.mkdir(parents=True, exist_ok=True)
    parent = local_path(output.parent)
    parent_stamp = parent.stat().st_dev, parent.stat().st_ino
    require(shutil.disk_usage(parent).free >= total + 512 * 1024 * 1024,
            "Insufficient space for the independent extracted kit.")
    stage = Path(tempfile.mkdtemp(prefix=".musicgen-kit-extract-", dir=parent))
    stage_stamp = stage.stat().st_dev, stage.stat().st_ino
    try:
        with archive.open("rb") as incoming:
            stream_before = os.fstat(incoming.fileno())
            require(stamp(stream_before)[:4] == stamp(before)[:4],
                    "The admitted archive file was replaced.")
            with zipfile.ZipFile(incoming) as zipped:
                members = zipped.infolist()
                require(len(members) == len(expected)
                        and len(members) == len({row.filename.casefold() for row in members})
                        and {row.filename for row in members} == set(expected),
                        "The archive members differ from the exact sealed kit inventory.")
                for row in members:
                    name = relative(row.filename)
                    mode = row.external_attr >> 16
                    require(not row.is_dir() and stat.S_IFMT(mode) in (0, stat.S_IFREG)
                            and not row.flag_bits & 1
                            and row.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                            and row.file_size == expected[row.filename]["bytes"],
                            "A ZIP member has an unadmitted type, compression, name or size.")
                    target = stage / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    local_path(target.parent)
                    checksum, count = hashlib.sha256(), 0
                    with zipped.open(row) as original, target.open("xb") as destination:
                        while True:
                            require(time.monotonic() < deadline, "Kit extraction exceeded its deadline.")
                            block = original.read(min(1024 * 1024, row.file_size - count + 1))
                            if not block:
                                break
                            count += len(block)
                            require(count <= row.file_size, "An extracted member exceeded its declared bound.")
                            checksum.update(block)
                            destination.write(block)
                        destination.flush()
                        os.fsync(destination.fileno())
                    require(count == row.file_size and checksum.hexdigest() == expected[row.filename]["sha256"],
                            "An extracted member failed its exact byte identity.")
            require(stamp(os.fstat(incoming.fileno())) == stamp(stream_before)
                    and stamp(archive.stat()) == stamp(before), "The archive changed while extracting.")
        require((stage / "musicgen-kit.json").read_bytes() == manifest_bytes,
                "The extracted kit manifest differs.")
        tools["verify_kit"](stage, record, deadline=deadline)
        require((parent.stat().st_dev, parent.stat().st_ino) == parent_stamp
                and (stage.stat().st_dev, stage.stat().st_ino) == stage_stamp
                and not os.path.lexists(output), "The private destination changed before publication.")
        os.rename(stage, output)
        tools["verify_kit"](output, record, deadline=deadline)
        require((output / "musicgen-kit.json").read_bytes() == manifest_bytes,
                "The published kit manifest differs.")
        receipt = {"schema": 1, "status": "PASS", "archive_sha256": args.archive_sha256,
                   "archive_bytes": before.st_size, "kit_manifest_sha256": manifest_sha,
                   "files": len(expected), "expanded_bytes": total,
                   "qualification_commit": args.qualification_commit,
                   "setup_sha256": hashlib.sha256(expected_setup).hexdigest(),
                   "payload_execution": "NOT_RUN", "public_upload": "NONE"}
        if args.retained_owner_kit:
            receipt["input_mode"] = "exact-retained-owner-kit"
            receipt["donor_provenance"] = dict(RETAINED_OWNER_KIT)
        args.receipt.parent.mkdir(parents=True, exist_ok=True)
        with args.receipt.open("x", encoding="utf-8") as stream:
            json.dump(receipt, stream, sort_keys=True, indent=2)
            stream.write("\n")
        print(json.dumps(receipt, sort_keys=True))
    finally:
        if os.path.lexists(stage):
            info = stage.lstat()
            if stat.S_ISDIR(info.st_mode) and (info.st_dev, info.st_ino) == stage_stamp:
                shutil.rmtree(stage)


if __name__ == "__main__":
    main()
