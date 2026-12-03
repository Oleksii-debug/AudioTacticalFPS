"""Bind only complete original-dev4 qualification; retain every failure privately."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import time
import zipfile

APP = "f07e394bbcdb731d62d7df84d6f918a5e4bef162"
TREE = "f00a52ed397723c3234d51fd11d5e1a6d393b731"
MAX_JSON = 16*1024**2
MAX_DIAGNOSTICS = 256*1024**2
MAX_FILES = 8192
EXECUTION_MODE = "ORIGINAL_DEV4_WITH_DLL_DIRECTORY_COMPANION"
COMPANION_BLOB = "6f0a54b709dd84ccd72f0f8ece5eb5b64cfa7bf4"
COMPANION_SHA256 = "03152340eec383912e6243637b4b3f44499e352bddf1b62a9a9cdf3093226598"
MAX_ASSET = 1_900_000_000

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
    for relative in ("carr-library/scripts/prepare_dev4_owner_pack.py",
                     "carr-library/scripts/inspect_dev4_owner_runtime.py",
                     "carr-library/scripts/qualify_dev4_owner_pack.py",
                     "carr-library/scripts/qualify_dev4_owner_pack.ps1",
                     "carr-library/packaging/dev4_dll_directory_companion.py",
                     "carr-library/packaging/START_VOICES_UK.txt",
                     "carr-library/packaging/START_VOICES_EN.txt"):
        require((root / relative).read_bytes() == git("show", args.qualification_commit + ":" + relative),
                "bound_source_changed")
    return root


def asset(path):
    info = ordinary(path).stat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= MAX_ASSET,
            "asset_size_or_type")
    return {"file": path.name, "name": path.name, "bytes": info.st_size, "sha256": digest(path)}



def admit(prepared, qualification, owner, consumer, proof, commit):
    compatibility = prepared.get("runtime_compatibility")
    require(type(compatibility) is dict
            and compatibility.get("execution_mode") == EXECUTION_MODE
            and compatibility.get("status") == "EXACT_ADDITIONAL_COMPANION_BOUND"
            and compatibility.get("source_git_blob") == COMPANION_BLOB
            and compatibility.get("source_sha256") == COMPANION_SHA256
            and compatibility.get("verification") == "GetDllDirectoryW_buffer_value"
            and compatibility.get("settings_changed") == ["worker"]
            and compatibility.get("original_file_bytes_unchanged") is True
            and compatibility.get("model_weights_changed") is False, "companion_provenance")
    for record in (prepared,qualification,owner,consumer):
        require(record.get("execution_mode") == EXECUTION_MODE
                and record.get("runtime_compatibility") == compatibility,
                "explicit_companion_attribution_required")
    require(prepared.get("status") == "PACK_READY_FOR_INSTALLED_QUALIFICATION"
            and prepared.get("application") == {"commit":APP,"tree":TREE}
            and prepared.get("qualification_commit") == commit
            and prepared.get("original_file_bytes_unchanged") is True
            and prepared.get("original_prepared_and_extracted_paths_absent") is True
            and prepared.get("model_overlay") == "NONE"
            and prepared.get("nvda_addon_launcher") == "NOT_RUN"
            and prepared.get("python_resource_version") == "3.14.5"
            and prepared["addon"]["original_files"] == 10220
            and prepared["moved"]["files"] == 10225, "original_preparation_incomplete")
    require(qualification.get("status") == "PASS"
            and qualification.get("application_commit") == APP
            and qualification.get("application_tree") == TREE
            and qualification.get("qualification_commit") == commit
            and qualification.get("core_python") == "3.11.18"
            and qualification.get("original_companion_python") == "3.14.5"
            and qualification.get("selected_archive_sha256") == prepared["archive"]["sha256"]
            and qualification.get("manifest_sha256") == prepared["moved"]["manifest_sha256"]
            and qualification.get("original_files") == 10220
            and qualification.get("ready_files") == 10225
            and qualification.get("completed_cases") == 10
            and qualification.get("model_overlay") == "NONE"
            and qualification.get("nvda_addon_launcher") == "NOT_RUN", "qualified_delivery_identity")
    for key in ("moved_before_registration","registered_profile_reopened","cancellation_after_pcm",
                "recovery","owned_processes_settled","firewall_cleanup","dev4_compatibility_execution"):
        require(qualification.get(key) == "PASS","qualification_milestone")
    require(owner.get("status") == "PASS" and owner.get("actual_dev4_compatibility_execution") == "PASS"
            and owner.get("completed_cases") == 10, "owner_incomplete")
    require(consumer.get("status") == "PASS" and consumer.get("actual_dev4_compatibility_execution") == "PASS"
            and consumer.get("completed_cases") == 10 and consumer.get("selected_profiles") == 3
            and consumer.get("original_dev4_assets_only") is True
            and consumer.get("model_overlay") == "NONE"
            and consumer.get("nvda_addon_launcher") == "NOT_RUN", "native_matrix_incomplete")
    for key in ("registered_profile_reopened","outbound_negative_control","cancellation_after_pcm",
                "cancelled_output_absent","recovery","complete_runtime_identity","owned_processes_settled"):
        require(consumer.get(key) is True,"consumer_milestone")
    for stage in ("installed_before","installed_after"):
        installed = consumer[stage]
        require(installed.get("commit") == APP and installed.get("tree") == TREE
                and installed.get("installed_python_files") == 475
                and installed.get("installed_wheel_members") == 563
                and installed.get("wheel_archive_members") == 564,"current_installed_identity")
    require(consumer["installed_before"] == consumer["installed_after"]
            and consumer["delivery_before"] == consumer["delivery_after"],"after_identity_changed")
    require(proof.get("status") == "PASS" and proof.get("source_commit") == APP
            and proof.get("source_tree") == TREE,"final_source_proof")
    return True


def ready(args, root):
    prepared, prepared_sha = read(args.work/"prepared.json")
    qualification, qualification_sha = read(args.evidence/"qualification.json")
    owner, owner_sha = read(args.evidence/"consumer/owner.json")
    consumer, consumer_sha = read(args.evidence/"consumer/consumer.json")
    proof, proof_sha = read(args.core_evidence/"source-wheel-after.json")
    cleanup, cleanup_sha = read(args.evidence/"owner-firewall-cleanup.json")
    require(qualification.get("firewall_cleanup_sha256") == cleanup_sha and cleanup.get("status") == "PASS"
            and cleanup.get("created_rules") == consumer["firewall"]["active_rule_count"]
            and cleanup.get("remaining_rules") == 0
            and cleanup.get("original_profiles_restored") is True and cleanup.get("errors") == [],
            "native_firewall_cleanup_incomplete")
    admit(prepared,qualification,owner,consumer,proof,args.qualification_commit)
    require(qualification["owner_receipt_sha256"] == owner_sha
            and qualification["consumer_receipt_sha256"] == consumer_sha
            and owner["consumer_sha256"] == consumer_sha
            and qualification["source_proof_after_sha256"] == proof_sha
            and consumer["delivery_before"]["prepared_sha256"] == prepared_sha,"same_run_receipt_hash")
    archive = args.work/"Resonance-Dordiai-Dev4-Windows.zip"
    require(Path(prepared["archive"]["path"]).resolve(strict=True) == archive.resolve(strict=True)
            and archive.stat().st_size == prepared["archive"]["bytes"]
            and digest(archive) == prepared["archive"]["sha256"],"complete_archive_changed")
    pack = args.work/"moved-companion"
    require(Path(prepared["moved"]["root"]).resolve(strict=True) == pack.resolve(strict=True)
            and digest(pack/"local-model.json") == prepared["moved"]["manifest_sha256"],"moved_manifest_changed")
    require(not os.path.lexists(args.handoff),"ready_output_exists")
    args.handoff.mkdir()
    selected = args.handoff/archive.name
    os.rename(archive,selected)
    require(not archive.exists() and digest(selected) == prepared["archive"]["sha256"]
            and selected.stat().st_size == prepared["archive"]["bytes"],"handoff_archive_changed")
    files = [asset(selected)]
    for name in ("START_VOICES_UK.txt","START_VOICES_EN.txt"):
        raw = (root/"carr-library/packaging"/name).read_bytes()
        require((pack/name).read_bytes() == raw
                and hashlib.sha256(raw).hexdigest() == prepared["files"][name]["sha256"],
                "guide_bytes_changed")
        target = args.handoff/name
        with target.open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        files.append(asset(target))
    receipt = {"schema":"resonance-original-dev4-private-delivery/1","status":"PASS",
        "application":{"commit":APP,"tree":TREE},"qualification_commit":args.qualification_commit,
        "archive":files[0],"guides":files[1:],"prepared_sha256":prepared_sha,
        "qualification_sha256":qualification_sha,"owner_sha256":owner_sha,
        "consumer_sha256":consumer_sha,"source_proof_after_sha256":proof_sha,"firewall_cleanup_sha256":cleanup_sha,
        "input_provenance":prepared["input_provenance"],"original_addon":prepared["addon"],
        "original_files":10220,"ready_files":10225,"original_file_bytes_unchanged":True,
        "moved_before_registration":True,"model_overlay":"NONE","nvda_addon_launcher":"NOT_RUN",
        "execution_mode":EXECUTION_MODE,"runtime_compatibility":prepared["runtime_compatibility"],
        "qualification":qualification,"owner":owner,"consumer":consumer,
        "human_listening":"NOT_RUN","full_catalogue_quality":"NOT_CLAIMED"}
    save(args.handoff/"qualification.json",receipt)
    files.append(asset(args.handoff/"qualification.json"))
    require(len(files) == 4,"ready_asset_count")
    source(args)
    save(args.control/"ready-draft-manifest.json",{"schema":1,"application_commit":APP,"files":files})
    print(json.dumps({"status":"ORIGINAL_DEV4_READY_BOUND","files":4,"original_files":10220,
                      "native_completed_cases":10,"model_overlay":"NONE","execution_mode":EXECUTION_MODE}))


def diagnostics(args, root):
    require(not os.path.lexists(args.handoff), "diagnostic_output_exists")
    selected, total = [], 0
    roots = {"control": args.control, "evidence": args.evidence, "core": args.core_evidence,
             "saved-library": args.work / "saved-library",
             "metadata": args.work / "diagnostic-metadata"}
    if args.work.exists():
        metadata = args.work / "diagnostic-metadata"
        require(not os.path.lexists(metadata), "diagnostic_metadata_exists")
        metadata.mkdir()
        for name in ("prepared.json", "original-metadata.json"):
            path = args.work / name
            if path.exists():
                ordinary(path)
                require(path.stat().st_size <= MAX_JSON, "diagnostic_metadata_size")
                shutil.copyfile(path, metadata / name)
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
    archive_path = args.handoff / "Dev4-Private-Run-Diagnostics.zip"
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
    print(json.dumps({"status": "PRIVATE_DEV4_DIAGNOSTICS_BOUND", "files": len(inventory),
                      "bytes": archive_path.stat().st_size, "sha256": digest(archive_path),
                      "product_acceptance": "NOT_INFERRED"}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage",choices=("ready","diagnostics"),required=True)
    for name in ("qualification-root","work","evidence","core-evidence","control","handoff"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--qualification-commit",required=True)
    args = parser.parse_args()
    for name in ("qualification_root","work","evidence","core_evidence","control","handoff"):
        setattr(args,name,ordinary(getattr(args,name),exists=name in {"qualification_root","control"}))
    root = source(args)
    require(args.handoff != args.control and all(not args.handoff.is_relative_to(path)
        and not path.is_relative_to(args.handoff) for path in
        (root,args.work,args.evidence,args.core_evidence,args.control)),"separate_handoff")
    if args.stage == "ready":
        ready(args,root)
    else:
        diagnostics(args,root)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print('{"status":"DEV4_HANDOFF_FAILED","code":"bounded_handoff_error"}',file=sys.stderr)
        raise SystemExit(1) from None
