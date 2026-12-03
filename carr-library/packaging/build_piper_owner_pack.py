"""Seal and re-materialize the exact private Windows Piper owner pack.

This data-only tool never runs a voice engine. It preserves the already reviewed
standalone runtime/model manifest and original native archive. Actual installed
Studio execution is a separate mandatory qualification before private handoff.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import tempfile
import time
import zipfile

SCHEMA = "resonance-piper-owner-pack/1"
APP_COMMIT = "47616c6d0940060fe7286db22a475fbfc279778b"
APP_TREE = "9ad575d2cc2aacbd1bb2fc1aa6091e7b70dd4142"
RUNTIME_SHA = "2db87c35283d31308dc477b1b72149855205d402bade4bb43ca9c9f5b054fac9"
RUNTIME_FILES = 365
RUNTIME_BYTES = 115585224
MODEL_REVISION = "0f820d155f56c1eff931a0089e248431b2194181"
NATIVE_NAME = "piper_windows_amd64.zip"
NATIVE_BYTES = 22477236
NATIVE_SHA = "f3c58906402b24f3a96d92145f58acba6d86c9b5db896d207f78dc80811efcea"
PREPARER_BLOB = "e7a5da286fb1e5ba07b8cf6472544b4ddf193db3"
PREPARER_SHA = "9cfa3f086119e42aba9c243626cf3be10a5808a9a36d2eaf70bca88394bef414"
GUIDE_SHA = {
    "START_UK.txt": "3d4753a71e7f1822c9c4210eee763120bfc71b1f7417ff11a3e8c17e4806a4b2",
    "START_EN.txt": "73ef66775cbb48d09e393250906455997f167fda86ec518ad007cd97dcd90175",
}
MAX_BYTES = 256 * 1024 * 1024
MAX_FILES = 1024
MAX_ENTRIES = 2048
MAX_JSON = 2 * 1024 * 1024
SECONDS = 600


def require(value, message):
    if not value:
        raise ValueError(message)


def unique(items):
    result = {}
    for key, value in items:
        require(key not in result, "Duplicate JSON field.")
        result[key] = value
    return result


def decode(raw):
    require(len(raw) <= MAX_JSON, "Metadata exceeds its byte limit.")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def encoded(value):
    raw = (json.dumps(value, ensure_ascii=False, sort_keys=True,
                      indent=2, allow_nan=False) + "\n").encode("utf-8")
    require(len(raw) <= MAX_JSON, "Metadata exceeds its byte limit.")
    return raw


def relative(value):
    require(type(value) is str and 0 < len(value) <= 1024
            and not any(ch in value for ch in "\\:\x00"), "Unsafe pack member.")
    path = PurePosixPath(value)
    require(not path.is_absolute() and str(path) == value
            and all(part not in ("", ".", "..") and not part.endswith((" ", "."))
                    and part.split(".")[0].upper() not in
                    {"CON", "PRN", "AUX", "NUL", *("COM" + str(i) for i in range(1, 10)),
                     *("LPT" + str(i) for i in range(1, 10))}
                    for part in value.split("/")), "Unsafe Windows pack member.")
    return path


def local(value, *, exists=True):
    path = Path(value).absolute()
    require(not str(path).startswith(("\\\\", "//")) and ".." not in path.parts,
            "Use an ordinary absolute local path.")
    for parent in (path, *path.parents):
        try:
            info = parent.lstat()
        except FileNotFoundError:
            continue
        require(not stat.S_ISLNK(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & 0x400,
                "Linked or reparse paths are not accepted.")
    require(not exists or path.exists(), "The selected input is missing.")
    return path


def identity(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def ordinary(path):
    info = local(path).lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
            "Expected an ordinary single-link file.")
    return info


def bound_file(path, *, target=None, deadline=None):
    before = ordinary(path)
    checksum, size = hashlib.sha256(), 0
    with Path(path).open("rb") as incoming:
        require(identity(os.fstat(incoming.fileno())) == identity(before), "Input changed before reading.")
        while block := incoming.read(1024 * 1024):
            require(deadline is None or time.monotonic() < deadline, "The pack operation exceeded its deadline.")
            size += len(block)
            require(size <= before.st_size and size <= MAX_BYTES, "An input grew or exceeded its byte budget.")
            checksum.update(block)
            if target is not None:
                target.write(block)
        require(identity(os.fstat(incoming.fileno())) == identity(before)
                and identity(ordinary(path)) == identity(before)
                and size == before.st_size, "An input changed while reading.")
    return {"bytes": size, "sha256": checksum.hexdigest()}


def tree(root):
    root = local(root)
    require(root.is_dir(), "The selected pack root is not a directory.")
    pending, result, folded, entries, total = [root], {}, set(), 0, 0
    while pending:
        directory = local(pending.pop())
        with os.scandir(directory) as children:
            for entry in children:
                entries += 1
                require(entries <= MAX_ENTRIES, "Too many pack entries.")
                path = Path(entry.path)
                name = path.relative_to(root).as_posix()
                relative(name)
                require(name.casefold() not in folded, "Case-colliding pack entries.")
                folded.add(name.casefold())
                info = path.lstat()
                require(not stat.S_ISLNK(info.st_mode)
                        and not getattr(info, "st_file_attributes", 0) & 0x400,
                        "A pack entry is linked or a reparse point.")
                if stat.S_ISDIR(info.st_mode):
                    pending.append(path)
                else:
                    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "A pack entry is not ordinary.")
                    total += info.st_size
                    require(len(result) < MAX_FILES and total <= MAX_BYTES, "Pack inventory budget exceeded.")
                    result[name] = (path, identity(info))
    return result


def runtime_record(raw):
    require(hashlib.sha256(raw).hexdigest() == RUNTIME_SHA, "The exact accepted standalone Piper manifest changed.")
    value = decode(raw)
    require(value["engine"] == "piper" and value["revision"] == MODEL_REVISION
            and value["settings"]["executable"] == "piper.exe"
            and value["settings"]["speaker_ids"] == [0, 1, 2]
            and value["settings"]["language"] == "uk-UA"
            and value["settings"]["cli"] == "standalone"
            and len(value["files"]) == RUNTIME_FILES, "Use the accepted three-speaker Windows runtime.")
    for name in value["files"]:
        relative(name)
    return value


def provenance(qualification_commit):
    require(type(qualification_commit) is str and re.fullmatch(r"[0-9a-f]{40}", qualification_commit),
            "Record the exact qualification source commit.")
    base = ("https://huggingface.co/rhasspy/piper-voices/resolve/" + MODEL_REVISION
            + "/uk/uk_UA/ukrainian_tts/medium/")
    return {
        "schema": 1, "application_commit": APP_COMMIT, "application_tree": APP_TREE,
        "packaging_qualification_commit": qualification_commit,
        "preparer": {"path": "carr-library/scripts/prepare_piper_studio_runtime.py",
                     "git_blob": PREPARER_BLOB, "sha256": PREPARER_SHA},
        "native_archive": {"filename": NATIVE_NAME, "bytes": NATIVE_BYTES, "sha256": NATIVE_SHA,
                           "url": "https://github.com/rhasspy/piper/releases/download/2023.11.14-2/" + NATIVE_NAME},
        "model_revision": MODEL_REVISION, "model_source": base,
        "piper_source_license": {
            "url": "https://raw.githubusercontent.com/rhasspy/piper/38917ffd8c0e219c6581d73e07b30ef1d572fce1/LICENSE.md",
            "retained_file": "installation/PIPER_LICENSE", "declared_license": "MIT"},
        "model_license": {"retained_file": "installation/MODEL_CARD", "declared_license": "CC0"},
        "historical_native_observation": {
            "application_commit": "79a7a49197f9400184aceb567b2a54c003c2b473",
            "job_id": 144203275280, "piper_phases": 7, "piper_status": "PASS",
            "whole_job_status": "FAIL_UNRELATED_OCR_FIXTURE",
            "raw_log_git_blob": "c806acf89e5d6c7ec8a924ada40afb5de00fa4e3"},
        "current_pack_inference": "REQUIRES_SEPARATE_EXACT_ZIP_QUALIFICATION",
        "handoff": "AUTHENTICATED_PRIVATE_OWNER_ONLY", "public_redistribution": "NOT_ASSERTED",
    }


def admit_record(record, runtime_raw):
    runtime = runtime_record(runtime_raw)
    require(type(record) is dict and record.get("schema") == SCHEMA
            and record.get("application_commit") == APP_COMMIT and record.get("application_tree") == APP_TREE
            and record.get("runtime_manifest") == "installation/manifest.json"
            and record.get("runtime_manifest_sha256") == RUNTIME_SHA
            and record.get("runtime_files") == RUNTIME_FILES and record.get("runtime_bytes") == RUNTIME_BYTES
            and record.get("handoff") == "AUTHENTICATED_PRIVATE_OWNER_ONLY", "The pack authority changed.")
    prov = encoded(provenance(record["qualification_commit"]))
    fixed = {"installation/" + name: sha for name, sha in runtime["files"].items()}
    fixed.update({"installation/manifest.json": RUNTIME_SHA,
                  "sources/" + NATIVE_NAME: NATIVE_SHA,
                  "sources/source-provenance.json": hashlib.sha256(prov).hexdigest(), **GUIDE_SHA})
    files = record.get("files")
    require(type(files) is dict and set(files) == set(fixed) and len(files) == 370,
            "The exact complete owner pack inventory changed.")
    folded, total, runtime_total = set(), 0, 0
    for name, value in files.items():
        relative(name)
        require(name.casefold() not in folded and type(value) is dict and set(value) == {"bytes", "sha256"}
                and type(value["bytes"]) is int and 0 <= value["bytes"] <= MAX_BYTES
                and value["sha256"] == fixed[name], "A pack file pin changed.")
        folded.add(name.casefold())
        total += value["bytes"]
        if name.startswith("installation/") and name != "installation/manifest.json":
            runtime_total += value["bytes"]
    require(total <= MAX_BYTES and runtime_total == RUNTIME_BYTES
            and files["sources/" + NATIVE_NAME]["bytes"] == NATIVE_BYTES
            and files["sources/source-provenance.json"]["bytes"] == len(prov),
            "The complete pack byte counts changed.")
    return record


def verify_pack(root, *, deadline=None):
    root = local(root)
    paths = tree(root)
    require("piper-owner-pack.json" in paths and "installation/manifest.json" in paths, "The complete pack metadata is missing.")
    raw = (root / "piper-owner-pack.json").read_bytes()
    record = admit_record(decode(raw), (root / "installation/manifest.json").read_bytes())
    require(set(paths) == set(record["files"]) | {"piper-owner-pack.json"}, "Unannounced or missing extracted pack files.")
    for name, expected in sorted(record["files"].items()):
        require(bound_file(paths[name][0], deadline=deadline) == expected, "Extracted pack bytes changed: " + name)
    require(tree(root) == paths and (root / "piper-owner-pack.json").read_bytes() == raw,
            "The extracted pack changed during verification.")
    return record, hashlib.sha256(raw).hexdigest()


def audit_archive(path, *, expected_sha=None, deadline=None):
    path = local(path)
    whole = bound_file(path, deadline=deadline)
    require(expected_sha is None or whole["sha256"] == expected_sha, "The owner ZIP checksum changed.")
    with zipfile.ZipFile(path) as archive:
        members = archive.infolist()
        require(len(members) == 371, "The exact owner ZIP member count changed.")
        names, folded, total = {}, set(), 0
        for item in members:
            relative(item.filename)
            mode = item.external_attr >> 16
            require(not item.is_dir() and not item.flag_bits & 1
                    and stat.S_ISREG(mode) and item.filename.casefold() not in folded,
                    "Linked, encrypted, duplicate or nonordinary ZIP member.")
            folded.add(item.filename.casefold())
            names[item.filename] = item
            total += item.file_size
        require(total <= MAX_BYTES and names["piper-owner-pack.json"].file_size <= MAX_JSON
                and names["installation/manifest.json"].file_size <= MAX_JSON, "ZIP metadata or expansion budget exceeded.")
        raw = archive.read("piper-owner-pack.json")
        record = admit_record(decode(raw), archive.read("installation/manifest.json"))
        expected = dict(record["files"])
        expected["piper-owner-pack.json"] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
        require(set(names) == set(expected), "The ZIP contains unannounced files.")
        for name, pin in sorted(expected.items()):
            require(names[name].file_size == pin["bytes"], "ZIP member size changed.")
            checksum, count = hashlib.sha256(), 0
            with archive.open(names[name]) as incoming:
                while block := incoming.read(1024 * 1024):
                    require(deadline is None or time.monotonic() < deadline, "ZIP verification deadline exceeded.")
                    count += len(block)
                    require(count <= pin["bytes"], "ZIP member grew.")
                    checksum.update(block)
            require(count == pin["bytes"] and checksum.hexdigest() == pin["sha256"], "ZIP member checksum changed: " + name)
    require(bound_file(path, deadline=deadline) == whole, "The ZIP changed during verification.")
    return record, {"path": str(path), **whole, "files": 371,
                    "pack_manifest_sha256": hashlib.sha256(raw).hexdigest(),
                    "all_member_bytes_rechecked": True}


def build(runtime, native_archive, instructions_uk, instructions_en, archive, qualification_commit):
    require(os.name == "nt", "Build the exact Windows owner pack on Windows.")
    deadline = time.monotonic() + SECONDS
    runtime, native_archive = local(runtime), local(native_archive)
    archive = local(archive, exists=False)
    require(not os.path.lexists(archive) and archive.parent.is_dir()
            and not archive.is_relative_to(runtime), "Use a new archive outside the prepared runtime.")
    original = tree(runtime)
    runtime_raw = (runtime / "manifest.json").read_bytes()
    manifest = runtime_record(runtime_raw)
    require(set(original) == set(manifest["files"]) | {"manifest.json"}, "The prepared runtime inventory is not exact.")
    sources = {"installation/" + name: path for name, (path, _) in original.items()}
    sources.update({"sources/" + NATIVE_NAME: native_archive,
                    "START_UK.txt": local(instructions_uk), "START_EN.txt": local(instructions_en)})
    prov = encoded(provenance(qualification_commit))
    memory = {"sources/source-provenance.json": prov}
    files = {name: bound_file(path, deadline=deadline) for name, path in sorted(sources.items())}
    files.update({name: {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()} for name, raw in memory.items()})
    record = {"schema": SCHEMA, "application_commit": APP_COMMIT, "application_tree": APP_TREE,
              "qualification_commit": qualification_commit, "runtime_manifest": "installation/manifest.json",
              "runtime_manifest_sha256": RUNTIME_SHA, "runtime_files": RUNTIME_FILES,
              "runtime_bytes": RUNTIME_BYTES, "handoff": "AUTHENTICATED_PRIVATE_OWNER_ONLY", "files": files}
    admit_record(record, runtime_raw)
    memory["piper-owner-pack.json"] = encoded(record)
    descriptor, name = tempfile.mkstemp(prefix=".piper-owner-", suffix=".zip", dir=archive.parent)
    stage = Path(name)
    owned = os.fstat(descriptor).st_dev, os.fstat(descriptor).st_ino
    try:
        with os.fdopen(descriptor, "w+b") as stream:
            with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as container:
                for relative_name in sorted(set(sources) | set(memory)):
                    item = zipfile.ZipInfo(relative_name, date_time=(2026, 12, 3, 0, 0, 0))
                    item.create_system = 3
                    item.external_attr = (stat.S_IFREG | 0o644) << 16
                    item.compress_type = zipfile.ZIP_DEFLATED
                    with container.open(item, "w", force_zip64=True) as output:
                        if relative_name in sources:
                            require(bound_file(sources[relative_name], target=output, deadline=deadline) == files[relative_name],
                                    "A source changed while sealing the owner pack.")
                        else:
                            output.write(memory[relative_name])
            stream.flush()
            os.fsync(stream.fileno())
        require(tree(runtime) == original, "The original prepared runtime changed.")
        admitted, _ = audit_archive(stage, deadline=deadline)
        require(admitted == record and not os.path.lexists(archive), "The archive authority or destination changed.")
        os.rename(stage, archive)
        return audit_archive(archive, deadline=deadline)[1]
    finally:
        if os.path.lexists(stage) and (stage.lstat().st_dev, stage.lstat().st_ino) == owned:
            stage.unlink()


def extract(archive, destination, expected_sha):
    require(os.name == "nt", "Materialize this Windows owner pack on Windows.")
    deadline = time.monotonic() + SECONDS
    archive, destination = local(archive), local(destination, exists=False)
    require(destination.parent.is_dir() and not os.path.lexists(destination)
            and not archive.is_relative_to(destination), "Use a new ordinary extraction directory.")
    record, proof = audit_archive(archive, expected_sha=expected_sha, deadline=deadline)
    stage = Path(tempfile.mkdtemp(prefix=".piper-owner-extract-", dir=destination.parent))
    owned = stage.stat().st_dev, stage.stat().st_ino
    try:
        with zipfile.ZipFile(archive) as container:
            for item in container.infolist():
                target = stage.joinpath(*relative(item.filename).parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                with container.open(item) as incoming, target.open("xb") as output:
                    count = 0
                    while block := incoming.read(1024 * 1024):
                        require(time.monotonic() < deadline, "Owner pack extraction deadline exceeded.")
                        count += len(block)
                        require(count <= item.file_size, "Extracted member grew.")
                        output.write(block)
                    require(count == item.file_size, "Extracted member is incomplete.")
                    output.flush()
                    os.fsync(output.fileno())
        actual, checksum = verify_pack(stage, deadline=deadline)
        require(actual == record and checksum == proof["pack_manifest_sha256"], "The extracted pack differs.")
        require(bound_file(archive, deadline=deadline)["sha256"] == expected_sha
                and not os.path.lexists(destination), "Archive or destination changed before publication.")
        os.rename(stage, destination)
        require(verify_pack(destination, deadline=deadline) == (record, checksum), "The published extracted pack changed.")
        return {"status": "PACK_MATERIALIZED", **proof, "root": str(destination),
                "runtime_manifest": str(destination / "installation/manifest.json"), "inference": "NOT_RUN"}
    finally:
        if os.path.lexists(stage) and (stage.lstat().st_dev, stage.lstat().st_ino) == owned:
            shutil.rmtree(stage)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="stage", required=True)
    builder = sub.add_parser("build")
    for name in ("runtime", "native-archive", "instructions-uk", "instructions-en", "archive"):
        builder.add_argument("--" + name, type=Path, required=True)
    builder.add_argument("--qualification-commit", required=True)
    materializer = sub.add_parser("extract")
    materializer.add_argument("--archive", type=Path, required=True)
    materializer.add_argument("--output", type=Path, required=True)
    materializer.add_argument("--sha256", required=True)
    verifier = sub.add_parser("verify")
    verifier.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    if args.stage == "build":
        result = {"status": "PACK_SEALED", "archive": build(
            args.runtime, args.native_archive, args.instructions_uk, args.instructions_en,
            args.archive, args.qualification_commit), "inference": "NOT_RUN"}
    elif args.stage == "extract":
        result = extract(args.archive, args.output, args.sha256)
    else:
        record, checksum = verify_pack(args.root, deadline=time.monotonic() + SECONDS)
        result = {"status": "PACK_VERIFIED", "files": len(record["files"]) + 1,
                  "pack_manifest_sha256": checksum, "inference": "NOT_RUN"}
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
