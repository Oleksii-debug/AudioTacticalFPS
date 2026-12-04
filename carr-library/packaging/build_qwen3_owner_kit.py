"""Build and re-extract the finite owner Qwen3 setup kit from admitted data.

This stdlib-only packaging process never imports application/model code and
never fetches assets. Converted model shards remain separate original files.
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
import subprocess
import sys
import time
import zipfile

MODEL = "Qwen/Qwen3-4B-Instruct-2507"
REVISION = "cdbee75f17c01a7cc42f958dc650907174af0554"
ALIAS = "qwen3-4b-instruct-2507-q8_0"
UPSTREAM = "4762ad7316dcdec20016ab5985fb46a27902204d"
METADATA_SHA = "3d4b41b8f96529b40ca2a0abe077ac2353d10be76c18681d33ba5f548cfed1f7"
DONOR_APP = "545fafb5bdb7664cef545ca67518c6fd0289a4a3"
DONOR_TREE = "2883f67fe235361de7d3245857f780fce3e34548"
MAX_JSON = 8 * 1024**2
MAX_KIT = 128 * 1024**2
KIT_MANIFEST = "qwen3-kit.json"
SOURCE_PINS = {
    "packaging/qwen3-translation-setup/setup_qwen3_translation.py.in": "1def596e8680f1035326b6d43361149dbcfebd2b",
    "packaging/qwen3-translation-setup/qwen3-owner.ps1": "4b66de1c66db90132000530c4816a63cfe609674",
    "packaging/qwen3-translation-setup/SetupQwen3Translation.cmd": "bc8033e7a60fd9708cf50d3eb3108f1fdb50cb35",
    "packaging/qwen3-translation-setup/StartQwen3Translation.cmd": "1c41b5f9d124da114e5bd2da34ab93d9e65d4d1a",
    "packaging/qwen3-translation-setup/QWEN3_OWNER_SETUP.txt": "7c36d13e694eec456b108c2660c100dfd40deb59",
    "packaging/qwen-setup/source-lock.json": "fe41486242086f745062a45c06d460fbad36c749",
    "packaging/qwen-setup/LLAMA_LICENSE.txt": "acb96ce78e0486e9dc7602cdcdd2f491c34f335a",
    "packaging/qwen-setup/LLVM_LICENSE.txt": "fa6ac540007032cbd0ec772a1c72e6cb5527a4fe",
    "scripts/qualification/res09/qwen3-input-metadata.json": "727b238dce7c21bc41f8adad551002d0ec6e55bc",
}


def require(value, message):
    if not value:
        raise RuntimeError(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON key.")
        result[key] = value
    return result


def decode(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Nonfinite JSON.")))


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def plain(value, *, directory=False):
    path = Path(value).absolute()
    require(".." not in path.parts, "Parent traversal is forbidden.")
    for item in reversed((path, *path.parents)):
        info = item.lstat()
        expected = stat.S_ISDIR if item != path or directory else stat.S_ISREG
        require(expected(info.st_mode) and not item.is_symlink()
                and not getattr(info, "st_file_attributes", 0) & 0x400,
                "Packaging paths must be ordinary files and directories.")
        if item == path and not directory:
            require(info.st_nlink == 1, "Hard-linked inputs are not admitted.")
    return info


def stable(left, right):
    return (left.st_dev, left.st_ino, left.st_size, left.st_mtime_ns) == (
        right.st_dev, right.st_ino, right.st_size, right.st_mtime_ns)


def digest(path):
    before = plain(path)
    value, count = hashlib.sha256(), 0
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        require(stable(before, opened), "Input changed before reading.")
        while block := stream.read(1024**2):
            value.update(block)
            count += len(block)
        require(stable(opened, os.fstat(stream.fileno())) and stable(opened, plain(path)),
                "Input changed during reading.")
    require(count == before.st_size, "Input byte count changed.")
    return value.hexdigest()


def read(path, maximum=MAX_JSON):
    before = plain(path)
    require(0 < before.st_size <= maximum, "Metadata exceeds its bound.")
    with path.open("rb") as stream:
        raw = stream.read(maximum + 1)
        require(stable(before, os.fstat(stream.fileno())) and stable(before, plain(path)),
                "Metadata changed during reading.")
    require(len(raw) == before.st_size, "Metadata byte count changed.")
    return raw


def write(path, raw):
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def relative(value):
    require(type(value) is str and 0 < len(value) <= 240 and "\\" not in value and ":" not in value,
            "Unsafe package member.")
    parts = value.split("/")
    require(all(part not in ("", ".", "..") and re.fullmatch(r"[A-Za-z0-9_.+-]+", part)
                and not part.endswith(".") for part in parts), "Unsafe package member.")
    path = PurePosixPath(value)
    require(not path.is_absolute(), "Absolute package member.")
    return value


def row(path):
    return {"bytes": plain(path).st_size, "sha256": digest(path)}


def check_row(path, expected):
    require(type(expected["bytes"]) is int and expected["bytes"] > 0
            and re.fullmatch("[0-9a-f]{64}", expected["sha256"]), "Invalid asset pin.")
    require(plain(path).st_size == expected["bytes"] and digest(path) == expected["sha256"],
            "Asset differs from its admitted bytes.")


def copy_exact(source, destination, expected):
    check_row(source, expected)
    before = plain(source)
    value, count = hashlib.sha256(), 0
    with source.open("rb") as incoming, destination.open("xb") as output:
        require(stable(before, os.fstat(incoming.fileno())), "Input changed before copy.")
        while block := incoming.read(1024**2):
            count += len(block)
            require(count <= expected["bytes"], "Copied asset exceeds its exact size.")
            value.update(block)
            output.write(block)
        output.flush()
        os.fsync(output.fileno())
        require(stable(before, os.fstat(incoming.fileno())) and stable(before, plain(source)),
                "Input changed during copy.")
    require(count == expected["bytes"] and value.hexdigest() == expected["sha256"],
            "Copied asset differs from its admitted bytes.")
    check_row(destination, expected)


def inventory(root):
    plain(root, directory=True)
    result, seen = {}, set()
    for parent, directories, files in os.walk(root, followlinks=False):
        for name in directories:
            plain(Path(parent) / name, directory=True)
        for name in files:
            path = Path(parent) / name
            key = relative(path.relative_to(root).as_posix())
            require(key.casefold() not in seen, "Case-colliding package files.")
            seen.add(key.casefold())
            result[key] = row(path)
            require(len(result) <= 64 and sum(item["bytes"] for item in result.values()) <= MAX_KIT,
                    "Owner kit inventory exceeds its finite bound.")
    return result


def source_files(root, commit):
    root = Path(root).absolute()
    plain(root, directory=True)
    repository = root.parent
    require(root.name == "carr-library" and re.fullmatch("[0-9a-f]{40}", commit),
            "Use the exact qualification carr-library source.")
    def git(*args):
        return subprocess.check_output(["git", "--no-replace-objects", "-C", str(repository), *args],
                                       timeout=30).decode("utf-8").strip()
    require(git("rev-parse", "HEAD") == commit, "Qualification checkout differs.")
    result = {}
    for name, pin in SOURCE_PINS.items():
        path = root / name
        raw = read(path)
        require(hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() == pin
                and git("rev-parse", "HEAD:carr-library/" + name) == pin,
                "Exact owner-kit source changed.")
        result[name] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(), "git_blob": pin}
    own = Path(__file__).absolute()
    require(own == root / "packaging/build_qwen3_owner_kit.py"
            and hashlib.sha1(b"blob " + str(plain(own).st_size).encode() + b"\0" + read(own)).hexdigest()
                == git("rev-parse", "HEAD:carr-library/packaging/build_qwen3_owner_kit.py"),
            "The actual packaging entry point is not the committed helper.")
    return result


def admitted_conversion(root, expected_sha, metadata):
    plain(root, directory=True)
    path = root / "qwen3-converted-inputs.json"
    require(re.fullmatch("[0-9a-f]{64}", expected_sha) and digest(path) == expected_sha,
            "Converted private input provenance differs from its independently pinned receipt.")
    value = decode(read(path))
    require(value["schema"] == "resonance-qwen3-converted-owner-inputs/1"
            and value["status"] == "CONVERTED_INPUTS_PENDING_NATIVE_QUALIFICATION"
            and value["application_commit"] == DONOR_APP and value["application_tree"] == DONOR_TREE
            and re.fullmatch("[0-9a-f]{40}", value["qualification_commit"]),
            "Wrong converted-input scope or donor identity.")
    model, conversion = value["model"], value["conversion"]
    require((model["repository"], model["revision"], model["alias"], model["license"], model["format"])
            == (MODEL, REVISION, ALIAS, "Apache-2.0", "GGUF Q8_0"), "Wrong converted model identity.")
    require(conversion["revision"] == UPSTREAM and conversion["metadata_sha256"] == METADATA_SHA
            and conversion["original_model_assets"] == metadata["model"]["assets"]
            and conversion["conversion_wheels"] == metadata["conversion"]["files"]
            and conversion["original_model_inputs_unchanged"] is True
            and conversion["owned_cleanup"] is True
            and conversion["source_inventory"]["commit"] == UPSTREAM
            and len(conversion["source_inventory"]["files"]) == 1358,
            "Converted stock-source/input provenance differs.")
    preflight = conversion["framework_preflight"]
    require(preflight["torch"] == "2.2.1+cpu" and preflight["numpy"] == "1.26.4"
            and preflight["tensor_numpy_from_numpy_bf16_float32"] == "PASS"
            and preflight["stock_q8_round_trip"] == "PASS", "Stock conversion ABI was not proven.")
    denials = conversion["native_network_denials"]["native_external_connects"]
    require(len(denials) == 2 and all(item["blocked"] is True for item in denials),
            "Original converter offline observation is incomplete.")
    rows = model["files"]
    require(3 <= len(rows) <= 8 and len({item["file"] for item in rows}) == len(rows),
            "Incomplete converted shard set.")
    files = {}
    for index, item in enumerate(rows, 1):
        name = relative(item["file"])
        expected = ALIAS + "-" + str(index).zfill(5) + "-of-" + str(len(rows)).zfill(5) + ".gguf"
        require(name == expected and item["split_index"] == index - 1 and item["split_count"] == len(rows)
                and 0 < item["bytes"] <= 1900000000, "Changed native split identity.")
        check_row(root / name, item)
        files[name] = {key: item[key] for key in ("bytes", "sha256")}
    require(model["entry"] == rows[0]["file"]
            and 4_000_000_000 < sum(item["bytes"] for item in files.values()) < 6 * 1024**3,
            "Changed model entry or complete Q8 size.")
    for original, provided in (("LICENSE", "QWEN3_LICENSE.txt"), ("README.md", "QWEN3_MODEL_CARD.md")):
        expected = next(item for item in metadata["model"]["assets"] if item["path"] == original)
        check_row(root / provided, expected)
    require({item.name for item in root.iterdir()} ==
            set(files) | {"QWEN3_LICENSE.txt", "QWEN3_MODEL_CARD.md", path.name},
            "Unexpected supplied converted input file.")
    return value, files


def check_archive(archive, expected):
    require(len(expected) <= 64 and len({name.casefold() for name in expected}) == len(expected),
            "Unsafe expected archive inventory.")
    entries = archive.infolist()
    require(len(entries) == len(expected) and {item.filename for item in entries} == set(expected),
            "Archive member inventory differs.")
    require(sum(item.file_size for item in entries) <= MAX_KIT, "Archive expanded bytes exceed the owner-kit bound.")
    for item in entries:
        name = relative(item.filename)
        mode = stat.S_IFMT(item.external_attr >> 16)
        require(not item.is_dir() and mode in (0, stat.S_IFREG)
                and not item.flag_bits & 1 and item.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                and item.file_size == expected[name]["bytes"], "Unsafe or changed ordinary archive member.")
        count, value = 0, hashlib.sha256()
        with archive.open(item) as stream:
            while block := stream.read(1024**2):
                count += len(block)
                require(count <= expected[name]["bytes"], "Archive member exceeded its admitted size.")
                value.update(block)
        require(count == expected[name]["bytes"] and value.hexdigest() == expected[name]["sha256"],
                "Archive member bytes differ from the admitted inventory.")


def render_setup(template, lock_sha, entry):
    require(re.fullmatch("[0-9a-f]{64}", lock_sha) and "/" not in relative(entry)
            and entry.endswith(".gguf"), "Invalid generated setup binding.")
    replacements = {"__QWEN3_SOURCE_LOCK_SHA256__": lock_sha, "__QWEN3_FIRST_GGUF_FILENAME__": entry}
    output = template
    for before, after in replacements.items():
        require(output.count(before) == 1, "Setup template placeholder is missing or duplicated.")
        output = output.replace(before, after)
    require("__QWEN3_" not in output, "Unfilled setup placeholder.")
    compile(output, "setup_qwen3_translation.py", "exec")
    return output.encode("utf-8")


def verify_kit(root):
    raw = read(root / KIT_MANIFEST)
    value = decode(raw)
    require(value["schema"] == "resonance-qwen3-owner-kit/1"
            and value["model"] == ALIAS and value["endpoint"] == "http://127.0.0.1:18090",
            "Wrong finite owner-kit identity.")
    expected = dict(value["files"])
    expected[KIT_MANIFEST] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    require(inventory(root) == expected, "Complete owner-kit bytes differ.")
    return value, expected


def extract_kit(archive_path, expected, output):
    plain(output.parent, directory=True)
    require(not os.path.lexists(output), "Extracted kit must use a new directory.")
    before = row(archive_path)
    with zipfile.ZipFile(archive_path) as archive:
        check_archive(archive, expected)
        output.mkdir()
        for item in archive.infolist():
            target = output / relative(item.filename)
            target.parent.mkdir(parents=True, exist_ok=True)
            value, count = hashlib.sha256(), 0
            with archive.open(item) as incoming, target.open("xb") as out:
                while block := incoming.read(1024**2):
                    count += len(block)
                    require(count <= expected[item.filename]["bytes"], "Extracted member exceeds its admitted size.")
                    value.update(block)
                    out.write(block)
                out.flush()
                os.fsync(out.fileno())
            require(count == expected[item.filename]["bytes"]
                    and value.hexdigest() == expected[item.filename]["sha256"], "Extracted owner-kit member changed.")
    require(row(archive_path) == before and inventory(output) == expected, "Archive or extracted kit changed.")
    verify_kit(output)
    return before


def build(args):
    source = args.qualification_source.absolute()
    before_source = source_files(source, args.qualification_commit)
    metadata_raw = read(source / "scripts/qualification/res09/qwen3-input-metadata.json")
    require(hashlib.sha256(metadata_raw).hexdigest() == METADATA_SHA, "Official input metadata changed.")
    metadata = decode(metadata_raw)
    old_lock = decode(read(source / "packaging/qwen-setup/source-lock.json"))
    runtime = old_lock["runtime"]
    require(runtime["revision"] == UPSTREAM and runtime["release"] == "b6000"
            and runtime["platform"] == "Windows-x64-CPU" and len(runtime["files"]) == 36,
            "Unreviewed native runtime source.")
    check_row(args.runtime_archive, runtime["archive"])
    with zipfile.ZipFile(args.runtime_archive) as archive:
        check_archive(archive, runtime["files"])
    provenance, model_files = admitted_conversion(args.converted_inputs, args.conversion_provenance_sha256, metadata)
    require(re.fullmatch("[0-9a-f]{40}", args.application_commit)
            and re.fullmatch("[0-9a-f]{40}", args.application_tree), "Missing consumer application identity.")
    plain(args.output.parent, directory=True)
    require(not os.path.lexists(args.output), "Owner-kit output must be new.")
    require(shutil.disk_usage(args.output.parent).free >= 512 * 1024**2, "Insufficient finite kit packaging space.")
    args.output.mkdir()
    kit = args.output / "kit"
    support = kit / "tools/qwen3-translation-setup"
    support.mkdir(parents=True)
    notice_sources = {
        "LLAMA_LICENSE.txt": source / "packaging/qwen-setup/LLAMA_LICENSE.txt",
        "LLVM_LICENSE.txt": source / "packaging/qwen-setup/LLVM_LICENSE.txt",
        "QWEN3_LICENSE.txt": args.converted_inputs / "QWEN3_LICENSE.txt",
        "QWEN3_MODEL_CARD.md": args.converted_inputs / "QWEN3_MODEL_CARD.md",
    }
    notices = {name: row(path) for name, path in notice_sources.items()}
    lock = {"schema": "resonance-qwen3-translation-source/1",
        "model": {"repository": MODEL, "revision": REVISION, "alias": ALIAS, "license": "Apache-2.0",
                  "entry": provenance["model"]["entry"], "files": model_files, "format": "GGUF Q8_0"},
        "runtime": runtime, "notices": notices,
        "conversion": {"upstream_revision": UPSTREAM,
            "official_metadata_sha256": METADATA_SHA, "provenance_sha256": args.conversion_provenance_sha256,
            "qualification_commit": provenance["qualification_commit"], "native_acceptance": "PENDING"}}
    lock_raw = encoded(lock)
    lock_sha = hashlib.sha256(lock_raw).hexdigest()
    write(support / "source-lock.json", lock_raw)
    template = read(source / "packaging/qwen3-translation-setup/setup_qwen3_translation.py.in").decode("utf-8")
    setup_raw = render_setup(template, lock_sha, provenance["model"]["entry"])
    write(support / "setup_qwen3_translation.py", setup_raw)
    for name in ("qwen3-owner.ps1", "SetupQwen3Translation.cmd", "StartQwen3Translation.cmd", "QWEN3_OWNER_SETUP.txt"):
        original = source / "packaging/qwen3-translation-setup" / name
        copy_exact(original, kit / name, row(original))
    for name, original in notice_sources.items():
        copy_exact(original, support / name, notices[name])
    copy_exact(args.runtime_archive, support / runtime["archive"]["name"], runtime["archive"])
    original_provenance = args.converted_inputs / "qwen3-converted-inputs.json"
    copy_exact(original_provenance, kit / "QWEN3_CONVERSION.json", row(original_provenance))
    files = inventory(kit)
    require(len(files) == 12 and not any(name.endswith(".gguf") for name in files),
            "Unexpected finite setup kit shape or copied model payload.")
    manifest = {"schema": "resonance-qwen3-owner-kit/1", "model": ALIAS,
        "endpoint": "http://127.0.0.1:18090", "source_lock_sha256": lock_sha,
        "application_commit": args.application_commit, "application_tree": args.application_tree,
        "conversion_donor_application": DONOR_APP, "conversion_provenance_sha256": args.conversion_provenance_sha256,
        "model_files_supplied_separately": model_files, "files": files,
        "windows_native64": "PENDING", "linguistic_quality": "NOT_REVIEWED",
        "private_owner_use": True, "qwen2_5_source_or_runtime_changed": False}
    write(kit / KIT_MANIFEST, encoded(manifest))
    _, expected = verify_kit(kit)
    archive_path = args.output / "Resonance-Qwen3-Translation-Kit.zip"
    with zipfile.ZipFile(archive_path, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for name in sorted(expected):
            archive.write(kit / name, name)
    with zipfile.ZipFile(archive_path) as archive:
        check_archive(archive, expected)
    archive_row = extract_kit(archive_path, expected, args.output / "extracted-kit")
    require(verify_kit(kit)[1] == expected and source_files(source, args.qualification_commit) == before_source,
            "Source or loose kit changed during packaging.")
    after, after_files = admitted_conversion(args.converted_inputs, args.conversion_provenance_sha256, metadata)
    require(after == provenance and after_files == model_files, "Converted source inputs changed during packaging.")
    check_row(args.runtime_archive, runtime["archive"])
    return {"status": "KIT_READY_FOR_INSTALLED_QUALIFICATION",
        "application": {"commit": args.application_commit, "tree": args.application_tree},
        "qualification_commit": args.qualification_commit, "source_before": before_source, "source_after": before_source,
        "archive": {"path": str(archive_path), **archive_row, "members": expected, "member_count": 13,
                    "all_member_bytes_rechecked": True},
        "extracted": {"root": str(args.output / "extracted-kit"), "files": expected, "all_member_bytes_rechecked": True},
        "source_lock_sha256": lock_sha, "setup_sha256": hashlib.sha256(setup_raw).hexdigest(),
        "model_files": model_files, "model_entry": provenance["model"]["entry"],
        "converted_provenance_sha256": args.conversion_provenance_sha256,
        "model_shards_copied_into_kit": False, "original_inputs_unchanged": True,
        "native_setup_start_and_quality": "NOT_RUN"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qualification-source", type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    parser.add_argument("--application-commit", required=True)
    parser.add_argument("--application-tree", required=True)
    parser.add_argument("--converted-inputs", type=Path, required=True)
    parser.add_argument("--conversion-provenance-sha256", required=True)
    parser.add_argument("--runtime-archive", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    require(not os.path.lexists(args.receipt), "Packaging receipt must be new.")
    result = {"schema": "resonance-qwen3-owner-kit-build/1", "status": "FAIL"}
    started = time.monotonic()
    try:
        result.update(build(args))
    except BaseException as error:
        result["status"] = "FAIL"
        result["error_type"] = type(error).__name__
        result["error"] = str(error) if type(error) is RuntimeError else "Finite owner-kit packaging failed."
        raise
    finally:
        result["elapsed_seconds"] = time.monotonic() - started
        write(args.receipt, encoded(result))


if __name__ == "__main__":
    main()
