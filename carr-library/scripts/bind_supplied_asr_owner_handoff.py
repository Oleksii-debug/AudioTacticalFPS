"""Bind a passed supplied-ASR owner ZIP and retain diagnostics only for private drafts."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess
import sys
import time
import zipfile

APP = "52d8e377992ac68c86cf598cdc3f69d15e66c726"
TREE = "c9abece6d9dd8a49a3280aff2ab9ad623427b492"
INPUT_APPLICATION = "47616c6d0940060fe7286db22a475fbfc279778b"
MAX_JSON = 16 * 1024**2
MAX_DIAGNOSTICS = 256 * 1024**2
MAX_FILES = 8192
MAX_ASSET = 1_900_000_000
NATURAL_ARTIFACT = {
    "repository": "Oleksii-debug/AudioTacticalFPS",
    "artifact_id": 15683647247,
    "artifact_name": "res07-public-windows-runtime-b4fbcca9cd4ce9db6a9f7cf1588afe5316d18a6a",
    "run_id": 47018967680,
    "source_commit": "b4fbcca9cd4ce9db6a9f7cf1588afe5316d18a6a",
    "repository_id": 1341777614,
    "bytes": 1753330,
    "sha256": "1695f6c757f7af854b8886a4db65d8adcf56a90f07aed2970a83e391c8379a9d",
    "source_inspection_receipt": "37b3329ee7e9d0d6b64e827e3abc1c69b061f373"
}


def require(value, code):
    if not value:
        raise ValueError(code)


def ordinary(path, exists=True):
    path = Path(path).absolute()
    require(not str(path).startswith(("\\\\", "//")) and ".." not in path.parts, "local_path")
    for item in (path, *path.parents):
        try:
            value = item.lstat()
        except FileNotFoundError:
            continue
        require(not stat.S_ISLNK(value.st_mode)
                and not getattr(value, "st_file_attributes", 0) & 0x400, "linked_path")
    require(not exists or path.exists(), "missing_path")
    return path


def identity(value):
    return value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns, value.st_ctime_ns


def digest(path):
    path = ordinary(path)
    before = path.stat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1, "ordinary_file")
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        require(identity(opened)[:4] == identity(before)[:4], "opened_identity")
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
        require(identity(opened) == identity(os.fstat(stream.fileno())), "descriptor_changed")
    require(identity(path.stat()) == identity(before), "path_changed")
    return checksum


def read(path):
    info = ordinary(path).stat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and 0 < info.st_size <= MAX_JSON, "json_size")
    checksum = digest(path)
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == checksum and identity(info) == identity(path.stat()),
            "json_changed")
    return json.loads(raw), checksum


def save(path, value):
    raw = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def source(args):
    root = ordinary(args.qualification_root).resolve(strict=True)
    executable = shutil.which("git")
    require(executable and Path(executable).is_absolute(), "git_required")
    def git(*values):
        return subprocess.check_output([str(Path(executable).resolve(strict=True)),
            "--no-replace-objects", "-C", str(root), *values], timeout=20)
    require(git("rev-parse", "HEAD").decode().strip() == args.qualification_commit, "qualification_head")
    git("diff", "--exit-code", "HEAD", "--")
    own = Path(__file__).resolve(strict=True)
    require(own.is_relative_to(root) and own.read_bytes() == git("show",
        args.qualification_commit + ":" + own.relative_to(root).as_posix()), "binder_source")
    for relative in ("carr-library/scripts/prepare_supplied_asr_owner_pack.py",
                     "carr-library/scripts/materialize_original_asr_fixture.py",
                     "carr-library/scripts/qualify_supplied_asr_owner_pack.py",
                     "carr-library/scripts/qualify_supplied_asr_owner_pack.ps1",
                     "carr-library/packaging/SUPPLIED_ASR_OWNER_SETUP_UK.txt",
                     "carr-library/packaging/SUPPLIED_ASR_OWNER_SETUP_EN.txt"):
        require((root / relative).read_bytes() == git("show", args.qualification_commit + ":" + relative),
                "bound_source_changed")
    return root


def asset(path):
    info = ordinary(path).stat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= MAX_ASSET,
            "asset_size_or_type")
    return {"file": path.name, "name": path.name, "bytes": info.st_size, "sha256": digest(path)}


def ready(args, root):
    require(args.evidence.is_dir() and args.core_evidence.is_dir()
            and not os.path.lexists(args.handoff), "ready_roots")
    qualification, qualification_sha = read(args.evidence / "qualification.json")
    owner, owner_sha = read(args.evidence / "consumer/owner.json")
    consumer, consumer_sha = read(args.evidence / "consumer/consumer.json")
    prepared, prepared_sha = read(args.evidence / "prepared.json")
    before, before_sha = read(args.core_evidence / "source-wheel-before.json")
    after, after_sha = read(args.core_evidence / "source-wheel-after.json")
    inputs, inputs_sha = read(args.control / "input-receipt.json")
    fixture, fixture_sha = read(args.control / "natural-artifact-receipt.json")
    require(qualification["status"] == owner["status"] == consumer["status"] == "PASS", "consumer_verdict")
    require(qualification["application_commit"] == APP and qualification["application_tree"] == TREE
            and prepared["application_commit"] == APP and prepared["application_tree"] == TREE
            and prepared["qualification_commit"] == args.qualification_commit, "application_binding")
    require(inputs["status"] == "PASS" and inputs["application_commit"] == INPUT_APPLICATION
            and inputs["qualification_commit"] == args.qualification_commit, "private_input_binding")
    require(fixture["status"] == "PASS" and fixture["application_commit"] == APP
            and fixture["application_tree"] == TREE
            and fixture["qualification_commit"] == args.qualification_commit
            and fixture["artifact"] == NATURAL_ARTIFACT
            and fixture["helper_sha256"] == digest(root / "carr-library/scripts/materialize_original_asr_fixture.py")
            and fixture["archive_members"] == 30 and fixture["all_member_bytes_rechecked"] is True
            and fixture["private_checkpoint_replaced"] is False
            and fixture["archive_code_executed"] is False, "natural_artifact_binding")
    natural = prepared["natural_fixture"]
    require(natural["status"] == "EXACT_PREVIOUSLY_INSPECTED_NATURAL_INPUTS"
            and natural["checkpoint_sha256"] == natural["original_artifact_sha256"] == NATURAL_ARTIFACT["sha256"]
            and natural["checkpoint_bytes"] == NATURAL_ARTIFACT["bytes"]
            and natural["source_inspection_receipt"] == NATURAL_ARTIFACT["source_inspection_receipt"]
            and natural["files"] == fixture["files"] and len(natural["files"]) == 6
            and natural["rows"] == [0, 1, 2] and natural["case_count"] == 3
            and natural["reference_words"] == 43, "consumed_natural_artifact")
    require(owner["returncode"] == 0 and owner["consumer_sha256"] == consumer_sha
            and qualification["owner_receipt_sha256"] == owner_sha, "accepted_owner_receipt")
    require(before == after and before_sha == after_sha == qualification["source_proof_after_sha256"]
            and after["status"] == "PASS" and after["source_commit"] == APP
            and after["source_tree"] == TREE, "source_wheel_binding")
    require(owner["installed_before"] == owner["installed_after"] == consumer["installed_before"]
            == consumer["installed_after"], "installed_before_after")
    installed = consumer["installed_after"]
    require(installed["commit"] == APP and installed["tree"] == TREE
            and installed["installed_python_files"] == 474
            and installed["installed_wheel_members"] == 562
            and installed["wheel_archive_members"] == 563, "installed_complete_inventory")
    require(qualification["actual_supplied_worker_execution"] == owner["actual_supplied_worker_execution"]
            == consumer["actual_supplied_worker_execution"] == "PASS"
            and qualification["modes"] == ["uk", "auto"]
            and qualification["input_count"] == consumer["input_count"] == 3
            and qualification["inference_count"] == consumer["inference_count"] == 6
            and qualification["exported_files"] == owner["exported_files"] == consumer["exported_files"] == 24,
            "complete_native_workload")
    require(consumer["delivery_before"] == consumer["delivery_after"]
            and consumer["delivery_after"]["prepared_sha256"] == prepared_sha
            and prepared["status"] == "PREPARED" and prepared["move_before_registration"] == "PASS"
            and qualification["registration_reopen"] == qualification["moved_before_registration"] == "PASS",
            "delivered_runtime_binding")
    require(consumer["firewall"]["active_rule_count"] == 24
            and consumer["network_probes"]["core"]["blocked"] is True
            and consumer["network_probes"]["companion"]["blocked"] is True, "offline_native_binding")
    require([row["mode"] for row in consumer["modes"]] == ["uk", "auto"], "mode_order")
    exports = []
    for row in consumer["modes"]:
        require(row["status"] == "PASS" and len(row["outputs"]) == 12
                and row["runtime_manifest_sha256"] == prepared["runtime_manifest_sha256"], "accepted_mode")
        export_root = args.evidence / "consumer" / ("exports-" + row["mode"])
        record, record_sha = read(export_root / "transcription-export.json")
        require(record_sha == row["export_receipt_sha256"]
                and record["outputs"] == row["outputs"]
                and record["completion_sha256"] == row["completion_sha256"], "export_receipt")
        formats = {name: 0 for name in ("txt", "srt", "vtt", "json")}
        for output in row["outputs"]:
            relative = PurePosixPath(output["path"])
            require(not relative.is_absolute() and all(part not in ("", ".", "..") for part in relative.parts)
                    and "\\" not in output["path"] and ":" not in output["path"], "export_path")
            path = ordinary(export_root.joinpath("files", *relative.parts))
            require(path.stat().st_size == output["bytes"] and digest(path) == output["sha256"],
                    "export_member")
            formats[output["format"]] += 1
            exports.append({"mode": row["mode"], **output})
        require(formats == {"txt": 3, "srt": 3, "vtt": 3, "json": 3}, "all_four_formats")
    require(len(exports) == 24, "export_count")
    archive = ordinary(args.work / "Resonance-Whisper-Small-Windows.zip")
    require(Path(prepared["archive"]["path"]).resolve(strict=True) == archive.resolve(strict=True)
            and prepared["archive"] == consumer["delivery_after"]["archive"]
            and prepared["archive"]["all_member_bytes_rechecked"] is True
            and digest(archive) == prepared["archive"]["sha256"] == qualification["selected_archive_sha256"]
            and archive.stat().st_size == prepared["archive"]["bytes"], "sealed_zip")
    pack = ordinary(args.work / "selected-pack")
    pack_record, pack_sha = read(pack / "asr-owner-pack.json")
    require(pack_sha == prepared["archive"]["pack_manifest_sha256"]
            and pack_record["runtime_manifest_sha256"] == prepared["runtime_manifest_sha256"]
            == qualification["runtime_manifest_sha256"], "pack_manifest")
    guides = []
    for language in ("UK", "EN"):
        path = ordinary(pack / ("START_" + language + ".txt"))
        pin = pack_record["files"][path.name]
        original = root / ("carr-library/packaging/SUPPLIED_ASR_OWNER_SETUP_" + language + ".txt")
        require(path.stat().st_size == pin["bytes"] and digest(path) == pin["sha256"]
                and path.read_bytes() == original.read_bytes(), "guide_binding")
        guides.append((path, "START_ASR_" + language + ".txt"))
    args.handoff.mkdir()
    target_archive = args.handoff / archive.name
    archive.rename(target_archive)
    require(digest(target_archive) == prepared["archive"]["sha256"], "handoff_archive")
    files = [asset(target_archive)]
    for path, name in guides:
        target = args.handoff / name
        with target.open("xb") as stream:
            stream.write(path.read_bytes())
        files.append(asset(target))
    report = {"schema": 1, "status": "PASS", "application_commit": APP, "application_tree": TREE,
              "qualification_commit": args.qualification_commit, "qualification": qualification,
              "owner": owner, "consumer": consumer, "prepared": prepared, "source_wheel": after,
              "input_receipt_sha256": inputs_sha, "exports_rechecked": exports,
              "input_provenance": {"application_commit": inputs["application_commit"],
                  "repository": inputs["repository"], "release": inputs["release"],
                  "input_contract_sha256": inputs["input_contract_sha256"]},
              "natural_fixture_receipt_sha256": fixture_sha,
              "natural_fixture_provenance": fixture,
              "receipt_sha256": {"qualification": qualification_sha, "owner": owner_sha,
                  "consumer": consumer_sha, "prepared": prepared_sha, "source_wheel": after_sha},
              "private_owner_delivery": True, "human_listening": "NOT_RUN",
              "full_corpus_quality": "NOT_CLAIMED",
              "archive_move": {"from": str(archive), "to": str(target_archive),
                               "sha256": prepared["archive"]["sha256"]}}
    target = args.handoff / "Owner-ASR-Qualification.json"
    save(target, report)
    files.append(asset(target))
    source(args)
    save(args.control / "ready-draft-manifest.json", {"schema": 1, "application_commit": APP, "files": files})
    print(json.dumps({"status": "ASR_OWNER_HANDOFF_BOUND", "files": len(files),
                      "inferences": 6, "verified_exports": 24, "archive_sha256": files[0]["sha256"]}))


def diagnostics(args, root):
    require(not os.path.lexists(args.handoff), "diagnostic_output_exists")
    selected, total = [], 0
    roots = {"control": args.control, "evidence": args.evidence, "core": args.core_evidence,
             "saved-library": args.work / "saved-library"}
    for prefix, folder in roots.items():
        if not folder.exists():
            continue
        ordinary(folder)
        for current, directories, names in os.walk(folder, followlinks=False):
            for name in directories:
                ordinary(Path(current) / name)
            for name in sorted(names):
                path = ordinary(Path(current) / name)
                info = path.stat()
                require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                        and 0 <= info.st_size <= 64 * 1024**2, "diagnostic_file")
                total += info.st_size
                require(total <= MAX_DIAGNOSTICS and len(selected) < MAX_FILES, "diagnostic_bound")
                selected.append((path, prefix + "/" + path.relative_to(folder).as_posix(), identity(info)))
    require(selected, "no_private_diagnostics")
    args.handoff.mkdir()
    archive_path = args.handoff / "ASR-Private-Run-Diagnostics.zip"
    inventory, deadline = {}, time.monotonic() + 300
    with zipfile.ZipFile(archive_path, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for path, name, before in selected:
            require(time.monotonic() < deadline and identity(path.stat()) == before, "diagnostic_changed")
            checksum = digest(path)
            archive.write(path, name)
            require(identity(path.stat()) == before and digest(path) == checksum, "diagnostic_changed")
            inventory[name] = {"bytes": before[2], "sha256": checksum}
        archive.writestr("diagnostic-inventory.json",
            json.dumps({"schema": 1, "application_commit": APP,
                        "qualification_commit": args.qualification_commit, "files": inventory},
                       ensure_ascii=True, sort_keys=True).encode("ascii"))
    with zipfile.ZipFile(archive_path) as archive:
        require(set(archive.namelist()) == set(inventory) | {"diagnostic-inventory.json"}
                and len(archive.infolist()) == len(inventory) + 1, "diagnostic_inventory")
        for name, pin in inventory.items():
            require(time.monotonic() < deadline, "diagnostic_deadline")
            with archive.open(name) as stream:
                require(hashlib.file_digest(stream, "sha256").hexdigest() == pin["sha256"]
                        and archive.getinfo(name).file_size == pin["bytes"], "diagnostic_member")
    source(args)
    save(args.control / "diagnostic-draft-manifest.json",
         {"schema": 1, "application_commit": APP, "files": [asset(archive_path)]})
    print(json.dumps({"status": "PRIVATE_ASR_DIAGNOSTICS_BOUND", "files": len(inventory),
                      "bytes": archive_path.stat().st_size, "sha256": digest(archive_path),
                      "product_acceptance": "NOT_INFERRED"}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("ready", "diagnostics"), required=True)
    for name in ("qualification-root", "work", "evidence", "core-evidence", "control", "handoff"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    args = parser.parse_args()
    require(sys.platform == "win32" and sys.flags.isolated and sys.dont_write_bytecode, "native_isolated_binder")
    for name in ("qualification_root", "work", "evidence", "core_evidence", "control", "handoff"):
        setattr(args, name, ordinary(getattr(args, name), name in {"qualification_root", "control"}))
    roots = (args.work, args.evidence, args.core_evidence, args.control, args.handoff)
    require(all(left != right and not left.is_relative_to(right) and not right.is_relative_to(left)
                for index, left in enumerate(roots) for right in roots[index + 1:]), "separate_output_roots")
    root = source(args)
    if args.stage == "ready":
        ready(args, root)
    else:
        diagnostics(args, root)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print('{"status":"PRIVATE_ASR_BINDING_FAILED"}', file=sys.stderr)
        raise SystemExit(1)
