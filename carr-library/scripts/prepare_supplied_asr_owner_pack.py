"""Assemble the existing supplied-ASR Windows companion and a private owner ZIP.

The original worker must be supplied separately through the authorized private
input transfer. No private source is embedded in this qualification helper.
The companion builder, public dependency/model preparation and model settings
remain the existing application's implementations.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import zipfile

APP_COMMIT = "47616c6d0940060fe7286db22a475fbfc279778b"
APP_TREE = "9ad575d2cc2aacbd1bb2fc1aa6091e7b70dd4142"
WORKER_BYTES = 37974
WORKER_SHA = "1df2a1694b35bdf69dab614f91f1e8dea99716dfb039182ef5b83ca5ccb46ec9"
PREPARED_WORKER_SHA = "992f88f3442512afb08be9154210a71d0a3200561e6ae46c1c17b9829ad62a08"
SOURCES = {
    "packaging/build_supplied_asr_companion.py": "abd370ae7ab603c8fda2560187ec1f9b5337ca14",
    "scripts/prepare_supplied_asr.py": "c49028e44f6dbb83f8dc90973e5c1bd26fd6e7a4",
    "scripts/supplied_asr_v43_bridge.py": "c874820df429274e8433d67e549ff46bd82aac4d",
    "scripts/public_windows_asr_probe.py": "cf5f7ca0ce69c07a795062bb1fbb1166a12dc280",
    "packaging/windows_wheelhouse.py": "86a8ea2b4a4d533d6e454f4477b7c75665292985",
    "packaging/windows-python.json": "3945fc762a831fcf59c66a5f8afe88f7fef6c97a",
    "packaging/prepare_native_runtime.py": "535b8c03046e3b803cb2411cb47fb4c80d7421c2",
    "packaging/supplied-asr-build-requirements.txt": "ca4555842f98f51c6dd9f056ecee6440e1fc1027",
}
SCHEMA = "resonance-private-supplied-asr-owner-pack/1"
MAX_FILES = 40960
MAX_BYTES = 3 * 1024**3
MAX_JSON = 16 * 1024**2
ARCHIVE_SECONDS = 1200

# Original archive/input inspection receipt: 37b3329ee7e9d0d6b64e827e3abc1c69b061f373.
NATURAL_ARCHIVE_BYTES = 1753330
NATURAL_ARCHIVE_SHA = "1695f6c757f7af854b8886a4db65d8adcf56a90f07aed2970a83e391c8379a9d"
NATURAL_PINS = {
    "FLEURS-ATTRIBUTION.json": (1047, "5c63ed957360b7ac2b7d16ac80713dd9e04c840f68eaa4be6a24c26a17b56feb"),
    "FLEURS-ATTRIBUTION.txt": (561, "42ac33547e55c2a7a46640bb9a62d37f9997bc26e0105b1747642c7542e4cff4"),
    "fleurs-uk-cases.json": (1229, "102adaaa36f9ec8496777cd20b5434662f5185d14017f9a2f82c949efe810935"),
    "fleurs-uk-row-000.wav": (472378, "3fd525aa0804a05dbe27298c3ac15455a3ac6d16d4cdee572dd54b9a26c36535"),
    "fleurs-uk-row-001.wav": (453178, "20febf9e924690474134ba20a99bb53c1d8e558b70ea685ab7a22c050f77831f"),
    "fleurs-uk-row-002.wav": (606778, "7c4be286a4177c4ce2de4c28c4db375bc3dc4fd7912d9eb1711692249a99c88a"),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    with Path(path).open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def save(path, value):
    with Path(path).open("xb") as output:
        output.write(encoded(value))
        output.flush()
        os.fsync(output.fileno())


def git(root, *arguments):
    executable = shutil.which("git")
    require(executable and Path(executable).is_absolute(), "Use an absolute installed Git executable.")
    return subprocess.check_output([str(Path(executable).resolve(strict=True)), "--no-replace-objects",
        "-C", str(root), *arguments], timeout=20)


def local(path, *, exists=True):
    path = Path(path).absolute()
    require(not str(path).startswith(("\\\\", "//")) and ".." not in path.parts, "Use an ordinary local path.")
    for current in (path, *path.parents):
        try:
            info = current.lstat()
        except FileNotFoundError:
            continue
        require(not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
                "Linked or reparse paths are not admitted.")
    require(not exists or path.exists(), "The selected local input is missing.")
    return path


def relative(name):
    require(type(name) is str, "An archive path must be text.")
    path = PurePosixPath(name)
    require(name and name == path.as_posix() and not path.is_absolute()
            and "\\" not in name and ":" not in name and "\x00" not in name
            and all(part not in ("", ".", "..") and part == part.rstrip(" .") for part in path.parts),
            "An archive path is not portable and ordinary.")
    reserved = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
                *(f"lpt{i}" for i in range(1, 10))}
    require(all(part.split(".")[0].casefold() not in reserved for part in path.parts), "Reserved archive path.")
    return path


def require_source(project, qualification, qualification_commit):
    require(sys.flags.isolated and sys.dont_write_bytecode, "Use Python -I -B.")
    require(git(project.parent, "rev-parse", "HEAD").decode().strip() == APP_COMMIT
            and git(project.parent, "rev-parse", "HEAD^{tree}").decode().strip() == APP_TREE,
            "Use the exact current application source.")
    git(project.parent, "diff", "--exit-code", "HEAD", "--")
    require(git(qualification, "rev-parse", "HEAD").decode().strip() == qualification_commit,
            "The qualification source differs from its selected commit.")
    git(qualification, "diff", "--exit-code", "HEAD", "--")
    here = Path(__file__).resolve(strict=True)
    require(here.read_bytes() == git(qualification, "show",
        qualification_commit + ":" + here.relative_to(qualification).as_posix()),
        "The owner pack helper differs from its committed source.")
    for name, expected in SOURCES.items():
        raw = (project / name).read_bytes()
        actual = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
        require(actual == expected and raw == git(project.parent, "show", APP_COMMIT + ":carr-library/" + name),
                "A frozen companion preparation source changed.")
    return {"application_commit": APP_COMMIT, "application_tree": APP_TREE,
            "qualification_commit": qualification_commit, "source_helpers": dict(SOURCES)}


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def original_worker(source, destination):
    """Select only independently pinned original bytes; never execute an archive."""
    source = local(source)
    before = source.lstat()
    stamp = lambda info: (info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
                           info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and 0 < before.st_size <= 16 * 1024**2,
            "Choose the bounded private original or its small retained checkpoint.")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(source, flags)
    try:
        opened = os.fstat(descriptor)
        require(stamp(opened)[:-1] == stamp(before)[:-1],
                "The private checkpoint changed before reading.")
        with os.fdopen(descriptor, "rb", closefd=False) as incoming:
            snapshot = incoming.read(before.st_size + 1)
        require(len(snapshot) == before.st_size and stamp(os.fstat(descriptor)) == stamp(opened)
                and stamp(source.lstat()) == stamp(before),
                "The private checkpoint changed during reading.")
    finally:
        os.close(descriptor)
    checkpoint_sha = hashlib.sha256(snapshot).hexdigest()
    if before.st_size == WORKER_BYTES:
        candidate = snapshot
        require(hashlib.sha256(candidate).hexdigest() == WORKER_SHA, "The supplied original worker changed.")
        matches = [source.name]
    else:
        matches, candidate = [], None
        with zipfile.ZipFile(io.BytesIO(snapshot)) as archive:
            members = archive.infolist()
            require(len(members) <= 4096 and sum(row.file_size for row in members) <= 128 * 1024**2,
                    "The private source checkpoint exceeds its bounds.")
            for row in members:
                if row.is_dir() or row.file_size != WORKER_BYTES:
                    continue
                relative(row.filename)
                require(not row.flag_bits & 1 and stat.S_IFMT(row.external_attr >> 16) in (0, stat.S_IFREG),
                        "A candidate private source is not an ordinary archive member.")
                raw = archive.read(row)
                if hashlib.sha256(raw).hexdigest() == WORKER_SHA:
                    require(candidate is None or candidate == raw, "Ambiguous private source bytes.")
                    candidate = raw
                    matches.append(row.filename)
        require(candidate is not None, "The checkpoint contains no exact reviewed original V4.3 worker.")
    require(len(candidate) == WORKER_BYTES, "The reviewed source byte count changed.")
    with destination.open("xb") as output:
        output.write(candidate)
        output.flush()
        os.fsync(output.fileno())
    require(sha(destination) == WORKER_SHA, "The privately staged original changed.")
    return {"source_sha256": WORKER_SHA, "source_bytes": WORKER_BYTES,
            "checkpoint_sha256": checkpoint_sha, "matching_members": matches}



def natural_inputs(source, destination):
    """Recover only the six already inspected public fixture files from a small checkpoint."""
    source, destination = local(source), local(destination, exists=False)
    before = source.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and 0 < before.st_size <= 16 * 1024**2, "Use the existing small natural-input checkpoint.")
    snapshot = source.read_bytes()
    after = source.lstat()
    stamp = lambda info: (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    require(len(snapshot) == before.st_size and stamp(before) == stamp(after),
            "The natural-input checkpoint changed during its snapshot.")
    selected, nested_count = {}, 0

    def collect(raw, allow_nested):
        nonlocal nested_count
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            rows = archive.infolist()
            require(len(rows) <= 4096 and sum(row.file_size for row in rows) <= 128 * 1024**2,
                    "The natural-input checkpoint exceeds its bounded inventory.")
            for row in rows:
                if row.is_dir():
                    continue
                name = PurePosixPath(row.filename).name
                pin = NATURAL_PINS.get(name)
                potential_archive = allow_nested and row.file_size == NATURAL_ARCHIVE_BYTES
                if not ((pin and row.file_size == pin[0]) or potential_archive):
                    continue
                relative(row.filename)
                require(not row.flag_bits & 1 and stat.S_IFMT(row.external_attr >> 16) in (0, stat.S_IFREG),
                        "A selected natural-input member is not ordinary.")
                payload = archive.read(row)
                checksum = hashlib.sha256(payload).hexdigest()
                if pin and checksum == pin[1]:
                    require(name not in selected or selected[name] == payload, "Ambiguous natural-input bytes.")
                    selected[name] = payload
                elif potential_archive and checksum == NATURAL_ARCHIVE_SHA:
                    nested_count += 1
                    require(nested_count <= 4, "The natural checkpoint repeats too many original archives.")
                    collect(payload, False)

    collect(snapshot, True)
    require(set(selected) == set(NATURAL_PINS), "The checkpoint lacks an exact previously inspected natural fixture.")
    require(not os.path.lexists(destination), "Use a new natural-fixture directory.")
    destination.mkdir(parents=True)
    for name, raw in sorted(selected.items()):
        with (destination / name).open("xb") as output:
            output.write(raw)
            output.flush()
            os.fsync(output.fileno())
    report = verify_natural(destination)
    return {**report, "checkpoint_sha256": hashlib.sha256(snapshot).hexdigest(),
            "checkpoint_bytes": len(snapshot), "original_artifact_sha256": NATURAL_ARCHIVE_SHA,
            "root": str(destination)}


def verify_natural(root):
    root = local(root)
    require({path.name for path in root.iterdir()} == set(NATURAL_PINS),
            "The retained public natural fixture inventory differs.")
    for name, (size, checksum) in NATURAL_PINS.items():
        path = local(root / name)
        info = path.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                and info.st_size == size and sha(path) == checksum, "A retained natural input changed.")
    cases = json.loads((root / "fleurs-uk-cases.json").read_bytes())
    require(type(cases) is list and len(cases) == 3
            and [case["row_index"] for case in cases] == [0, 1, 2], "Use the exact three inspected FLEURS rows.")
    for index, case in enumerate(cases):
        name = "fleurs-uk-row-" + str(index).zfill(3) + ".wav"
        require(Path(case["audio"]).name == name and case["audio_sha256"] == NATURAL_PINS[name][1]
                and type(case["reference"]) is str and 0 < len(case["reference"]) <= 24000,
                "The retained natural source/reference binding differs.")
    attribution = json.loads((root / "FLEURS-ATTRIBUTION.json").read_bytes())
    require(attribution["revision"] == "fdd74f7cdf01fc7641ab3072b6a38d364b3667f6"
            and attribution["license"] == "CC-BY-4.0"
            and attribution["source_file"] == "uk_ua/test-00000-of-00001.parquet"
            and attribution["acquisition"]["bytes"] == 510536923
            and attribution["acquisition"]["sha256"] == "6b495a04bc8c630f978f6e3ec071bd08d00958ea7bce524eec90a0b5105b1049",
            "The original corpus acquisition and attribution changed.")
    return {"status": "EXACT_PREVIOUSLY_INSPECTED_NATURAL_INPUTS",
            "files": {name: {"bytes": pin[0], "sha256": pin[1]} for name, pin in NATURAL_PINS.items()},
            "rows": [0, 1, 2], "case_count": 3, "reference_words": 43,
            "source_inspection_receipt": "37b3329ee7e9d0d6b64e827e3abc1c69b061f373"}


def inventory(runtime):
    from carr_library.audio.model_manifest import LocalModelManifest
    from carr_library.audio.jobs import regular_file
    manifest = LocalModelManifest.load(runtime / "runtime-manifest.json", engine="supplied-whisper")
    verified = manifest.verify(require_complete=True, require_unlinked=True)
    files = {}
    for name, checksum in manifest.files:
        path = manifest.asset(name)
        info = regular_file(path)
        require(info.st_nlink == 1, "The sealed companion contains an alias.")
        files["installation/" + name] = {"bytes": info.st_size, "sha256": checksum}
    path = manifest.path
    files["installation/runtime-manifest.json"] = {"bytes": path.stat().st_size, "sha256": manifest.manifest_sha256}
    require(len(files) <= MAX_FILES and sum(row["bytes"] for row in files.values()) <= MAX_BYTES,
            "The complete companion exceeds the private delivery budget.")
    require(sha(runtime / "provenance/owner-original.py") == WORKER_SHA
            and sha(runtime / "supplied_v43.py") == PREPARED_WORKER_SHA,
            "The original or prepared supplied worker identity changed.")
    return manifest, verified, files


def build_archive(runtime, guides, destination, qualification_commit):
    from carr_library.audio.jobs import verified_reader, file_identity
    deadline = time.monotonic() + ARCHIVE_SECONDS
    runtime, destination = local(runtime), local(destination, exists=False)
    require(not os.path.lexists(destination) and destination.parent.is_dir()
            and not destination.is_relative_to(runtime), "Use a new archive outside the sealed companion.")
    manifest, verified, files = inventory(runtime)
    paths = {name: runtime.joinpath(*relative(name).parts[1:]) for name in files}
    for label, path in guides.items():
        path = local(path)
        files[label] = {"bytes": path.stat().st_size, "sha256": sha(path)}
        paths[label] = path
    record = {"schema": SCHEMA, "application_commit": APP_COMMIT, "application_tree": APP_TREE,
              "qualification_commit": qualification_commit, "runtime_manifest": "installation/runtime-manifest.json",
              "runtime_manifest_sha256": manifest.manifest_sha256, "runtime_inventory": verified,
              "worker_source_sha256": WORKER_SHA, "prepared_worker_sha256": PREPARED_WORKER_SHA,
              "handoff": "AUTHENTICATED_PRIVATE_OWNER_ONLY", "files": files}
    raw = encoded(record)
    require(len(raw) <= MAX_JSON, "The owner inventory exceeds its bound.")
    descriptor, name = tempfile.mkstemp(prefix=".asr-owner-", suffix=".zip", dir=destination.parent)
    stage = Path(name)
    owner = os.fstat(descriptor).st_dev, os.fstat(descriptor).st_ino
    try:
        with os.fdopen(descriptor, "w+b") as output:
            with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
                for name in sorted([*files, "asr-owner-pack.json"]):
                    require(time.monotonic() < deadline, "The private archive deadline expired.")
                    info = zipfile.ZipInfo(name, date_time=(2026, 12, 3, 0, 0, 0))
                    info.create_system = 3
                    info.external_attr = (stat.S_IFREG | 0o644) << 16
                    info.compress_type = zipfile.ZIP_DEFLATED
                    with archive.open(info, "w", force_zip64=True) as outgoing:
                        if name == "asr-owner-pack.json":
                            outgoing.write(raw)
                            continue
                        expected, path = files[name], paths[name]
                        digest, count = hashlib.sha256(), 0
                        with verified_reader(path, expected_identity=file_identity(path.stat())) as incoming:
                            while block := incoming.read(1024 * 1024):
                                require(time.monotonic() < deadline, "The private archive deadline expired.")
                                count += len(block)
                                require(count <= expected["bytes"], "An archive input grew.")
                                digest.update(block)
                                outgoing.write(block)
                        require(count == expected["bytes"] and digest.hexdigest() == expected["sha256"],
                                "An archive input changed.")
            output.flush()
            os.fsync(output.fileno())
        require(manifest.verify(require_complete=True, require_unlinked=True) == verified, "The companion changed.")
        audit_archive(stage, expected_record=record, deadline=deadline)
        require(not os.path.lexists(destination), "The archive destination appeared.")
        os.rename(stage, destination)
        return audit_archive(destination, expected_record=record, deadline=deadline)[1]
    finally:
        if os.path.lexists(stage) and (stage.lstat().st_dev, stage.lstat().st_ino) == owner:
            stage.unlink()


def audit_archive(path, *, expected_record=None, expected_sha=None, deadline=None):
    path = local(path)
    before = path.stat()
    checksum = sha(path)
    require(expected_sha is None or checksum == expected_sha, "The private delivery archive changed.")
    with zipfile.ZipFile(path) as archive:
        rows = archive.infolist()
        require(len(rows) <= MAX_FILES + 3 and len({row.filename.casefold() for row in rows}) == len(rows),
                "The owner archive repeats or exceeds its member inventory.")
        by_name = {}
        for row in rows:
            relative(row.filename)
            require(not row.is_dir() and not row.flag_bits & 1
                    and stat.S_ISREG(row.external_attr >> 16), "Only ordinary owner archive files are admitted.")
            by_name[row.filename] = row
        require("asr-owner-pack.json" in by_name and by_name["asr-owner-pack.json"].file_size <= MAX_JSON,
                "The owner pack record is absent or oversized.")
        raw = archive.read("asr-owner-pack.json")
        record = json.loads(raw)
        require(record.get("schema") == SCHEMA and record.get("application_commit") == APP_COMMIT
                and record.get("application_tree") == APP_TREE
                and record.get("runtime_manifest") == "installation/runtime-manifest.json",
                "The owner pack authority changed.")
        require(expected_record is None or record == expected_record, "The sealed owner inventory changed.")
        expected = dict(record["files"])
        expected["asr-owner-pack.json"] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
        require(set(by_name) == set(expected)
                and sum(row.file_size for row in rows) <= MAX_BYTES + 2 * MAX_JSON,
                "The complete owner archive inventory changed.")
        for name, pin in expected.items():
            require(type(pin) is dict and set(pin) == {"bytes", "sha256"}
                    and type(pin["bytes"]) is int and 0 <= pin["bytes"] <= MAX_BYTES
                    and by_name[name].file_size == pin["bytes"], "An owner archive member size differs.")
            digest, count = hashlib.sha256(), 0
            with archive.open(by_name[name]) as incoming:
                while block := incoming.read(1024 * 1024):
                    require(deadline is None or time.monotonic() < deadline, "Archive verification expired.")
                    count += len(block)
                    require(count <= pin["bytes"], "An archive member grew.")
                    digest.update(block)
            require(count == pin["bytes"] and digest.hexdigest() == pin["sha256"], "An archive member changed.")
    after = path.stat()
    require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
            == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)
            and sha(path) == checksum, "The archive changed during verification.")
    return record, {"path": str(path), "bytes": after.st_size, "sha256": checksum, "files": len(rows),
                    "pack_manifest_sha256": hashlib.sha256(raw).hexdigest(), "all_member_bytes_rechecked": True}


def extract_archive(archive, destination, expected_sha):
    require(os.name == "nt", "Materialize the Windows owner delivery on Windows.")
    deadline = time.monotonic() + ARCHIVE_SECONDS
    archive, destination = local(archive), local(destination, exists=False)
    require(destination.parent.is_dir() and not os.path.lexists(destination), "Use a new owner extraction directory.")
    record, proof = audit_archive(archive, expected_sha=expected_sha, deadline=deadline)
    stage = Path(tempfile.mkdtemp(prefix=".asr-owner-extract-", dir=destination.parent))
    owner = stage.stat().st_dev, stage.stat().st_ino
    try:
        with zipfile.ZipFile(archive) as container:
            for row in container.infolist():
                path = stage.joinpath(*relative(row.filename).parts)
                path.parent.mkdir(parents=True, exist_ok=True)
                with container.open(row) as incoming, path.open("xb") as outgoing:
                    count = 0
                    while block := incoming.read(1024 * 1024):
                        require(time.monotonic() < deadline, "Owner extraction expired.")
                        count += len(block)
                        require(count <= row.file_size, "An extracted member grew.")
                        outgoing.write(block)
                    require(count == row.file_size, "An extracted member is incomplete.")
                    outgoing.flush()
                    os.fsync(outgoing.fileno())
        actual_manifest, verified, _ = inventory(stage / "installation")
        require(actual_manifest.manifest_sha256 == record["runtime_manifest_sha256"]
                and verified == record["runtime_inventory"], "The extracted runtime changed.")
        for name, pin in record["files"].items():
            path = stage.joinpath(*relative(name).parts)
            require(path.stat().st_size == pin["bytes"] and sha(path) == pin["sha256"], "An extracted owner file changed.")
        require(sha(archive) == expected_sha and not os.path.lexists(destination), "The extraction boundary changed.")
        os.rename(stage, destination)
        return {"status": "PACK_MATERIALIZED", **proof, "root": str(destination),
                "runtime_manifest": str(destination / "installation/runtime-manifest.json"),
                "windows_runtime_execution": "NOT_RUN"}
    finally:
        if os.path.lexists(stage) and (stage.lstat().st_dev, stage.lstat().st_ino) == owner:
            shutil.rmtree(stage)


def prepare(args):
    require(sys.platform == "win32", "Use the reviewed native Windows preparation route.")
    binding = require_source(args.source_root, args.qualification_root, args.qualification_commit)
    require(not os.path.lexists(args.work) and not os.path.lexists(args.evidence), "Use new private work/evidence roots.")
    args.work.mkdir(parents=True)
    args.evidence.mkdir(parents=True)
    source_inputs = args.work / "private-inputs"
    source_inputs.mkdir()
    worker = source_inputs / "owner-original.py"
    worker_record = original_worker(args.worker, worker)
    save(args.evidence / "private-input.json", worker_record)
    natural = natural_inputs(args.natural_checkpoint, args.work / "natural-inputs")
    save(args.evidence / "natural-inputs.json", natural)
    probe = load("asr_owner_public_preparation", args.source_root / "scripts/public_windows_asr_probe.py")
    public_work, public_evidence = args.work / "public-inputs", args.evidence / "public-preparation"
    probe.host_probe(SimpleNamespace(work_dir=public_work, evidence_dir=public_evidence,
                                     source_commit=APP_COMMIT, imports_only=False))
    public = json.loads((public_evidence / "summary.json").read_bytes())
    require(public.get("status") == "PASS" and public.get("source_commit") == APP_COMMIT,
            "The existing public native preparation did not pass.")
    builder = load("asr_owner_existing_builder", args.source_root / "packaging/build_supplied_asr_companion.py")
    model = public_work / "faster-whisper-small"
    review = {"schema_version": 1, "engine": "supplied-whisper", "model_id": probe.MODEL_REPOSITORY,
              "revision": probe.MODEL_REVISION, "license": "MIT", "license_accepted": True,
              "trusted_weights": True, "files": {name: pin[1] for name, pin in probe.MODEL_FILES.items()},
              "settings": {"model": "small", "languages": ["en", "uk"]}}
    review_path = model / "model-review.json"
    save(review_path, review)
    outputs = args.work / "delivery"
    outputs.mkdir()
    companion = outputs / "companion"
    result = builder.build(worker=worker, python_archive=public_work / "windows-python.tar.gz",
        native_runtime=public_work / "provenance/native-runtime", wheelhouse=public_work / "wheelhouse",
        lock=public_evidence / "windows-asr-cp311.lock", reviewed_lock_sha256=probe.EXPECTED_LOCK_SHA256,
        model_manifest=review_path, reviewed_model_sha256=sha(review_path), output=companion,
        provenance=(public_evidence / "wheel-acquisition.json", public_evidence / "python-acquisition.json",
                    public_evidence / "model-acquisition.json"))
    require(result.get("status") == "PREPARED", "The existing companion builder did not complete.")
    guide_root = args.qualification_root / "carr-library/packaging"
    guides = {"START_UK.txt": guide_root / "SUPPLIED_ASR_OWNER_SETUP_UK.txt",
              "START_EN.txt": guide_root / "SUPPLIED_ASR_OWNER_SETUP_EN.txt"}
    for path in guides.values():
        require(path.read_bytes() == git(args.qualification_root, "show",
            args.qualification_commit + ":" + path.relative_to(args.qualification_root).as_posix()),
            "An owner guide changed.")
    archive = build_archive(companion, guides, args.work / "Resonance-Whisper-Small-Windows.zip",
                            args.qualification_commit)
    extracted = extract_archive(Path(archive["path"]), args.work / "extracted-pack", archive["sha256"])
    moved = args.work / "selected-pack"
    require(not os.path.lexists(moved), "The selected owner location already exists.")
    (args.work / "extracted-pack").rename(moved)
    manifest, verified, _ = inventory(moved / "installation")
    require(not os.path.lexists(args.work / "extracted-pack"), "The old unpacked location remains.")
    require_source(args.source_root, args.qualification_root, args.qualification_commit)
    report = {"status": "PREPARED", **binding, "private_worker": worker_record,
              "public_native_summary_sha256": sha(public_evidence / "summary.json"),
              "builder": result, "archive": archive, "extraction": extracted, "natural_fixture": natural,
              "selected_pack": str(moved), "selected_manifest": str(manifest.path),
              "runtime_manifest_sha256": manifest.manifest_sha256, "runtime_inventory": verified,
              "move_before_registration": "PASS", "supplied_worker_execution": "NOT_RUN"}
    save(args.evidence / "prepared.json", report)
    print(json.dumps({"status": "PREPARED", "archive_sha256": archive["sha256"],
                      "runtime_manifest_sha256": manifest.manifest_sha256,
                      "supplied_worker_execution": "NOT_RUN"}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source-root", "qualification-root", "worker", "natural-checkpoint", "work", "evidence"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    args = parser.parse_args()
    for name in ("source_root", "qualification_root", "worker", "natural_checkpoint"):
        setattr(args, name, local(getattr(args, name)).resolve(strict=True))
    for name in ("work", "evidence"):
        setattr(args, name, local(getattr(args, name), exists=False))
    require(args.work != args.evidence and not args.evidence.is_relative_to(args.work)
            and not args.work.is_relative_to(args.evidence), "Keep private payload and evidence separate.")
    for output in (args.work, args.evidence):
        for source in (args.source_root.parent, args.qualification_root, args.worker.parent, args.natural_checkpoint.parent):
            require(output != source and not output.is_relative_to(source)
                    and not source.is_relative_to(output), "Keep new outputs separate from every source.")
    prepare(args)


if __name__ == "__main__":
    main()
