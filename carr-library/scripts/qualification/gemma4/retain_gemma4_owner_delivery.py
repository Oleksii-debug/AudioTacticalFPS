"""Bind the actual installed Gemma 4 owner run to a finite private delivery.

This packaging process reads already produced receipts and ordinary local files.
It never launches a model or changes the application's quality verdict.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from types import SimpleNamespace

APP = "48f08eea2b57d42e83d45493fda24c9df9db3898"
TREE = "9cc9e4fdd5bf4fc45bc0c988042891531b76edeb"
ALIAS = "gemma4-12b-qat-q4_0-29d0977-translation-v1"
BUILDER = "2ab39f4f634c748f6d88f21f995307aef22c102a"
CONTROLLER = "4678e6b0ac759ed087e8f41882e9314421da7bfb"

def require(value, message):
    if not value:
        raise RuntimeError(message)

def source_args(args):
    return SimpleNamespace(qualification_source=args.qualification / "carr-library",
                           application_checkout=args.application,
                           qualification_commit=args.qualification_commit)

def load_builder(args):
    path = args.qualification / "carr-library/packaging/build_gemma4_owner_kit.py"
    raw = path.read_bytes()
    require(hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() == BUILDER,
            "The reviewed data-only kit verifier changed.")
    spec = importlib.util.spec_from_file_location("_gemma4_delivery_data_verifier", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.source_files(source_args(args))
    return module

def audit_files(builder, root, rows):
    require(isinstance(rows, dict) and 0 < len(rows) <= 4096, "Invalid finite evidence inventory.")
    observed = {}
    total = 0
    for name, row in rows.items():
        builder.relative(name)
        path = root.joinpath(*name.split("/"))
        require(type(row) is dict and set(row) == {"bytes", "sha256"}
                and type(row["bytes"]) is int and 0 <= row["bytes"] <= 64 * 1024**2
                and type(row["sha256"]) is str and re.fullmatch("[0-9a-f]{64}", row["sha256"]),
                "Invalid bounded native evidence row.")
        require(builder.plain(path).st_size == row["bytes"] and builder.digest(path) == row["sha256"],
                "Native evidence bytes differ.")
        total += row["bytes"]
        require(total <= 64 * 1024**2, "Public native evidence exceeds its original bound.")
        observed[name] = builder.row(path)
    actual = {}
    for path in root.rglob("*"):
        if path.is_dir():
            builder.plain(path, directory=True)
        else:
            builder.plain(path)
            actual[path.relative_to(root).as_posix()] = path
    require(set(actual) == set(rows) | {"qualification.json"}, "The full native evidence set changed.")
    return observed

def bind(args):
    require(sys.platform == "win32" and sys.flags.isolated and sys.dont_write_bytecode,
            "Use the isolated Windows data-only binder.")
    for name in ("qualification", "application", "core_evidence", "runtime_evidence",
                 "kit_receipt", "native_archive", "source_contracts"):
        setattr(args, name, getattr(args, name).absolute())
    require(re.fullmatch("[0-9a-f]{40}", args.qualification_commit), "Invalid qualification commit.")
    builder = load_builder(args)
    for name in ("qualification", "application", "core_evidence", "runtime_evidence"):
        builder.plain(getattr(args, name), directory=True)
    for root in (args.application, args.qualification):
        require(not args.output.absolute().is_relative_to(root)
                and not root.is_relative_to(args.output.absolute()), "Keep delivery outside both checkouts.")
    require(not os.path.lexists(args.output) and not os.path.lexists(args.receipt),
            "Delivery output and receipt must be new.")
    builder.plain(args.output.parent, directory=True)
    require(not args.native_archive.is_relative_to(args.output.absolute()),
            "Keep the original native archive outside the final small delivery.")

    git_executable = shutil.which("git")
    require(git_executable is not None and Path(git_executable).is_absolute(), "Use absolute Git.")
    def git(root, *arguments):
        raw = subprocess.check_output([git_executable, "--no-replace-objects", "-C", str(root), *arguments], timeout=30)
        require(len(raw) <= 8 * 1024**2, "Git source reply exceeds its bound.")
        return raw
    require(git(args.application, "rev-parse", "HEAD").decode().strip() == APP
            and git(args.application, "rev-parse", "HEAD^{tree}").decode().strip() == TREE
            and git(args.qualification, "rev-parse", "HEAD").decode().strip() == args.qualification_commit,
            "The current application or qualification checkout differs.")
    for root in (args.application, args.qualification):
        git(root, "diff", "--exit-code", "HEAD", "--")

    def document(path):
        raw = builder.read(path)
        return builder.decode(raw), hashlib.sha256(raw).hexdigest(), raw

    native, native_sha, native_raw = document(args.runtime_evidence / "qualification.json")
    kit, kit_sha, _ = document(args.kit_receipt)
    contracts, contracts_sha, _ = document(args.source_contracts)
    before, before_sha, before_raw = document(args.core_evidence / "source-wheel-before.json")
    after, after_sha, after_raw = document(args.core_evidence / "source-wheel-after.json")
    require(before_raw == after_raw and before == after and before["status"] == "PASS"
            and before["source_commit"] == APP and before["source_tree"] == TREE
            and before["required_runtime_files"] == 475, "The complete current CORE source-wheel proof differs.")
    required_modules = {
        "carr-library/tests/qualification/test_gemma4_inputs.py": 22,
        "carr-library/tests/qualification/test_gemma4_owner_setup.py": 35,
        "carr-library/tests/qualification/test_gemma4_owner_launcher.py": 17,
        "carr-library/tests/qualification/test_gemma4_protocol.py": 33,
        "carr-library/tests/qualification/test_gemma4_worker.py": 34,
        "carr-library/tests/qualification/test_gemma4_owner_builder.py": 21,
        "carr-library/tests/qualification/test_gemma4_installed_probe.py": 8,
        "carr-library/tests/qualification/test_gemma4_owner_controller.py": 8,
        "carr-library/tests/qualification/test_gemma4_exports.py": 14,
        "carr-library/tests/qualification/test_gemma4_session.py": 18,
        "carr-library/tests/qualification/test_gemma4_native_pe.py": 18,
        "carr-library/tests/qualification/test_gemma4_owner_delivery.py": 4,
        "carr-library/tests/packaging/test_owner_draft_delivery.py": 13,
        "carr-library/tests/packaging/test_owner_publisher_observation.py": 6,
        "carr-library/tests/packaging/test_owner_publisher_rate_wait.py": 24,
    }
    require({row["path"]: row["tests"] for row in contracts["modules"]} == required_modules
            and len(contracts["modules"]) == len(required_modules) and contracts["tests"] == 275,
            "Every complete required source module must run before payload acquisition.")
    require(contracts["status"] == "PASS" and contracts["application_commit"] == APP
            and contracts["application_tree"] == TREE
            and contracts["source_commit"] == args.qualification_commit
            and contracts["source_before"] == contracts["source_after"]
            and sum(row["tests"] for row in contracts["modules"]) == contracts["tests"]
            and all(row["status"] == "PASS" and row["skipped"] == 0 for row in contracts["modules"]),
            "The complete finite source gates did not pass.")
    for name, row in contracts["source_before"].items():
        builder.relative(name)
        path = args.qualification / name
        raw = builder.read(path)
        require(len(raw) == row["bytes"] and hashlib.sha256(raw).hexdigest() == row["sha256"]
                and hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() == row["git_blob"]
                and raw == git(args.qualification, "show", args.qualification_commit + ":" + name),
                "A tested qualification source changed.")
    require(native["status"] == "PASS" and native["application_commit"] == APP
            and native["application_tree"] == TREE and native["qualification_commit"] == args.qualification_commit
            and native["execution"] == "INSTALLED_APPLICATION_AND_DELIVERED_OWNER_CLI"
            and native["source_before"] == native["source_after"]
            and native["installed_before"] == native["installed_after"]
            and native["kit_before"] == native["kit_after"] == kit
            and native["acquisition_inputs_before"] == native["acquisition_inputs_after"],
            "The actual installed owner workload did not retain its complete source identities.")
    installed = native["installed_before"]
    require(installed["installed_python_files"] == 475 and installed["installed_wheel_members"] == 563
            and installed["wheel_archive_members"] == 564 and len(installed["core_versions"]) == 18
            and installed["source_proof_sha256"] == before_sha
            and installed["wheel_sha256"] == before["wheel_sha256"],
            "The actual complete installed CORE inventory differs.")
    require(native["linguistic_quality"] == "NOT_REVIEWED" and native["default_promotion"] == "NOT_QUALIFIED"
            and native["application_or_other_model_runtime_modified"] is False
            and native["gui_or_nvda"] == "NOT_RUN_BY_THIS_ROUTE", "The native scope was relabelled.")
    require(native["quality_rows"] == 64 and native["export_payloads"] == 12
            and native["provenance_manifests"] == 2 and len(native["exports"]) == 14
            and native["translation_posts"] == len(native["raw_requests"]) == 93
            and len(native["application_probe"]["raw_wire"]) == 94
            and sum(row["method"] == "GET" for row in native["application_probe"]["raw_wire"]) == 1,
            "The source-derived complete93POST/64 workload is incomplete.")
    require(native["setup_cli"]["status"] == "PASS" and native["setup_cli"]["explicit_license_acceptance"] is True
            and native["relocation"]["old_root_absent"] is True
            and native["relocation"]["manifest_bytes_unchanged"] is True
            and native["relocation"]["all_files_verified_before_after"] is True
            and native["setup_cli"]["files"] == native["relocation"]["files"] == native["unchanged_asset_inventory"],
            "The actual Setup and whole-runtime move did not verify every file.")
    require(native["owned_family_stopped"] is True and native["endpoint_released"] is True
            and native["occupied_endpoint"] == "REFUSED_WITH_EXISTING_OWNER_ALIVE"
            and native["start_cli_exit"] == 0 and len(native["session_observations"]) == 1,
            "The actual owned Start lifetime did not settle.")
    start = native["start_cli_observation"]
    require(start["restoration"] == "PASS"
            and start["original_callable_sources"] == start["restored_callable_sources"]
            and start["production_adapter_or_wire_override"] is False
            and len(start["confirmation_prompts"]) == 1
            and start["confirmation_prompts"][0]["answer"] == "YES"
            and start["temporary_symbols"] == ["input", "_announce", "_own_session", "_health", "start_owned_process"]
            and len(start["stock_health_observations"]) == 1
            and start["stock_health_observations"][0] == native["same_owned_health_after_second_start"],
            "Start observation did not restore or same-owner health changed.")
    session = native["session_observations"][0]
    require(session["stock_owner_returned"] is True
            and [row["action"] for row in session["boundary_calls"]] == ["Apply", "Check", "Cleanup"]
            and all(row["receipt"]["status"] == "PASS" for row in session["boundary_calls"])
            and session["firewall_cleanup"]["errors"] == []
            and len(session["controller_egress"]) == 2
            and all(row["connected"] is False for row in session["controller_egress"]),
            "The native boundary or cleanup failed.")
    require(native["stock_owned_launch"]["launch_count"] == 1
            and native["stock_owned_launch"]["creation_time_private_job"] is True
            and native["stock_owned_launch"]["pid"] == native["owned_server"]["pid"]
            and session["model_copied_into_temporary_runtime"] is False,
            "The actual shipped Start did not retain its one direct owned worker.")
    settlement = session["parent_job_settlement"]
    require(settlement["exact_native_handle_signaled"] is True
            and settlement["stock_family_quiescent"] is True
            and settlement["job_handle_closed"] is True
            and settlement["captured_member_handles_empty"] is True,
            "The exact native descendant and complete owned Job did not settle.")
    require(kit["status"] == "KIT_READY_FOR_INSTALLED_QUALIFICATION"
            and kit["application"] == {"commit": APP, "tree": TREE}
            and kit["qualification_commit"] == args.qualification_commit
            and kit["archive"]["member_count"] == 13
            and kit["archive"]["all_member_bytes_rechecked"] is True
            and kit["model_payload_included"] is False
            and kit["original_inputs_unchanged"] is True, "The original small owner kit differs.")
    archive = Path(kit["archive"]["path"])
    builder.check_row(archive, kit["archive"])
    kit_root = Path(kit["extracted"]["root"])
    kit_manifest, kit_files = builder.verify_kit(kit_root)
    require(kit_files == kit["extracted"]["files"] == kit["archive"]["members"],
            "The ZIP-extracted owner kit inventory differs.")
    lock_path = kit_root / "tools/gemma4-setup/source-lock.json"
    lock, lock_sha, _ = document(lock_path)
    require(lock_sha == kit["source_lock_sha256"] == kit_manifest["source_lock_sha256"]
            and native["model"] == lock["model"] == kit_manifest["model"]
            and native["native"] == lock["native"] == kit_manifest["native"]
            and native["recipe"] == lock["recipe"] == builder.RECIPE
            and lock["protocol"] == "gemma4-12b-translation/1" and lock["revision"] == ALIAS,
            "The fixed full model, native build or source lock changed.")
    core_path = args.qualification / "carr-library/scripts/qualification/gemma4/gemma4_core.py"
    core = builder.pinned_module(core_path,
        builder.SOURCE_PINS["scripts/qualification/gemma4/gemma4_core.py"], "_gemma4_delivery_protocol")
    require(native["model"] == core.MODEL and native["native"] == core.NATIVE,
            "The held model or native binary does not match the fixed protocol.")
    acquisition = native["acquisition_inputs_before"]
    original_archive = {"bytes": core.NATIVE["archive_bytes"], "sha256": core.NATIVE["archive_sha256"]}
    inspection = args.qualification / "carr-library/scripts/qualification/gemma4/input-inspection.json"
    builder.check_row(args.native_archive, original_archive, empty=False)
    require(acquisition == {"original_native_archive": original_archive, "inspection": builder.row(inspection)}
            and kit["original_input_inspection"] == acquisition["inspection"],
            "The original complete native ZIP or data-only model header differs.")
    dependency = kit["native_dependency_closure"]
    require(dependency["status"] == "PASS_SHIPPED_SYMBOLS"
            and dependency["host_visual_studio"] == "NOT_USED"
            and dependency["native_execution"] == "NOT_RUN"
            and dependency["checked_shipped_symbols"] > 0,
            "The actual shipped CRT/native symbol closure was not established.")
    wire = native["native_wire_binding"]
    require(wire["schema"] == "resonance-gemma4-native-wire-binding/1" and wire["status"] == "PASS"
            and (wire["generic_wire_records"], wire["translation_posts"], wire["native_calls"],
                 wire["native_completions"], wire["native_admission_calls"]) == (94, 93, 285, 93, 6)
            and wire["source_geometry_blob"] == "87c51b0af5e7844f04bd6a0d5db1714125b2b763"
            and wire["source_geometry_sha256"] == "5c2ec4dc58b32badf31847969f356f09bd65febc6eb73ef38281db52b2e77e56"
            and wire["sampling_recipe"] == core.RECIPE
            and wire["raw_output_rewriting"] is False and wire["extra_inference_or_retry"] is False
            and len(wire["all_bindings"]) == 93,
            "The exact original-source native transcript was not fully admitted.")
    for before_name in ("native_modules_before", "native_modules_after"):
        modules = native[before_name]
        require(modules["pid"] == settlement["native_pid"]
                and modules["same_private_job"] is True
                and modules["host_visual_studio_dependency"] is False
                and modules["module_count"] == len(modules["modules"]) > 0
                and all(row["scope"] in {"EXACT_SHIPPED_RUNTIME", "WINDOWS_SYSTEM32"}
                        for row in modules["modules"]),
                "The actual loaded modules used an unadmitted native dependency.")
    require(native["native_live_after"]["native_pid"] == settlement["native_pid"],
            "Live native evidence belongs to a different process.")
    actual_setup = native["setup_cli"]["actual_preparation"]
    require(actual_setup["status"] == "PREPARED"
            and actual_setup["model_header"] == lock["gguf_header"]
            and actual_setup["model_download"]["scope"] == "complete_pinned_asset"
            and actual_setup["model_download"]["complete_model_verified"] is True
            and actual_setup["model_download"]["bytes"] == core.MODEL["bytes"]
            and actual_setup["model_download"]["sha256"] == core.MODEL["sha256"],
            "The actual delivered Setup did not verify the complete original model.")
    evidence = audit_files(builder, args.runtime_evidence, native["evidence"])
    review_path = args.runtime_evidence / "run/all64-review.json"
    reviews, review_sha, _ = document(review_path)
    require(reviews["linguistic_quality"] == "NOT_REVIEWED" and len(reviews["rows"]) == 64,
            "The original full64 review artifact differs.")
    require(not Path(native["relocation"]["old_root"]).exists(),
            "The pre-move optional runtime unexpectedly exists.")
    manifest = Path(native["relocation"]["new_root"]) / "gemma4-translation-runtime.json"
    require(builder.digest(manifest) == native["relocation"]["manifest_sha256"],
            "The relocated runtime manifest differs.")
    controller = args.qualification / "carr-library/scripts/qualification/gemma4/qualify_gemma4_owner.py"
    controller_raw = builder.read(controller)
    require(hashlib.sha1(b"blob " + str(len(controller_raw)).encode() + b"\0" + controller_raw).hexdigest() == CONTROLLER,
            "The reviewed installed controller changed.")
    require(builder.source_files(source_args(args))
            == kit["source_after"], "Owner kit source changed after native qualification.")
    require(not args.output.absolute().is_relative_to(manifest.parent)
            and not manifest.parent.is_relative_to(args.output.absolute()),
            "Keep the small final delivery separate from the held model folder.")
    moved = builder.decode(builder.read(manifest))
    require(moved["files"] == native["unchanged_asset_inventory"]
            and moved["source_lock_sha256"] == lock_sha,
            "The fully verified moved model/runtime manifest changed.")
    model_path = manifest.parent / "models" / core.MODEL["file"]
    require(builder.plain(model_path).st_size == core.MODEL["bytes"]
            and builder.digest(model_path) == core.MODEL["sha256"],
            "The complete held external model changed after native qualification.")
    require(kit_manifest["model_payload_included"] is False
            and kit_manifest["owner_setup_downloads_fixed_model"] is True,
            "The small user kit must retain the same one-download Setup route.")

    require(shutil.disk_usage(args.output.parent).free >= kit["archive"]["bytes"] + 128 * 1024**2,
            "Measured final delivery copy space is insufficient.")
    args.output.mkdir()
    files = []
    def copied(source, name):
        target = args.output / name
        row = builder.row(source)
        builder.copy_exact(source, target, row)
        files.append({"file": name, "name": name, **row})
    copied(archive, "Resonance-Gemma4-Translation-Kit.zip")
    copied(kit_root / "START_UK_EN.txt", "Gemma4-Translation-START_UK_EN.txt")
    require(len(files) == 2 and all(0 < row["bytes"] <= 1900000000 for row in files),
            "The finite complete private owner payload set differs.")
    report = {
        "schema": "resonance-gemma4-owner-delivery/1",
        "status": "NATIVE64_FUNCTIONAL_PASS_QUALITY_NOT_REVIEWED",
        "application": {"commit": APP, "tree": TREE},
        "qualification_commit": args.qualification_commit,
        "model": {"label": ALIAS, "protocol": core.PROTOCOL, "original": core.MODEL,
                  "actual_setup_complete_sha_verified": True},
        "runtime": {"native": core.NATIVE, "python": "3.11.18",
                    "source_lock_sha256": kit["source_lock_sha256"], "no_torch": True,
                    "native_dependency_closure": dependency},
        "source_contracts": {"sha256": contracts_sha, "tests": contracts["tests"], "modules": contracts["modules"]},
        "original_native_inputs": acquisition,
        "actual_native_wire_binding": wire,
        "kit_build_receipt_sha256": kit_sha,
        "core_source_wheel_before_after_sha256": before_sha,
        "installed_native_receipt": {"sha256": native_sha, "record": native},
        "all64_review": {"sha256": review_sha, "rows": 64, "linguistic_quality": "NOT_REVIEWED"},
        "full_native_evidence_inventory": evidence,
        "assets": files, "model_payload_included": False, "owner_setup_downloads_fixed_model": True,
        "model_download_bytes": core.MODEL["bytes"], "actual_model_after_audit": "PASS",
        "end_user_core_admission": "Dynamic installed CORE3.11.18 lease plus exact Gemma4 v1 alias/lossless1000 profile capability and explicit local translation provider; no historical whole-application commit gate.",
        "default_promotion": "NOT_QUALIFIED", "application_or_other_model_runtime_modified": False,
    }
    delivered = args.output / "Gemma4-Translation-Qualification.json"
    builder.write(delivered, builder.encoded(report))
    files.append({"file": delivered.name, "name": delivered.name, **builder.row(delivered)})
    manifest = {"schema": 1, "application_commit": APP, "files": files}
    builder.write(args.output / "private-handoff-manifest.json", builder.encoded(manifest))
    receipt = {"schema": "resonance-gemma4-owner-ready-assets/1", "status": report["status"],
               "application_commit": APP, "application_tree": TREE,
               "qualification_commit": args.qualification_commit, "files": files,
               "delivery_qualification_sha256": files[-1]["sha256"],
               "private_handoff_manifest_sha256": builder.digest(args.output / "private-handoff-manifest.json"),
               "linguistic_quality": "NOT_REVIEWED", "default_promotion": "NOT_QUALIFIED"}
    builder.write(args.receipt, builder.encoded(receipt))
    return receipt

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("qualification", "application", "core-evidence", "runtime-evidence", "kit-receipt",
                 "native-archive", "source-contracts", "output", "receipt"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    result = bind(parser.parse_args())
    print(json.dumps({"status": result["status"], "assets": len(result["files"]),
                      "linguistic_quality": "NOT_REVIEWED"}, sort_keys=True))

if __name__ == "__main__":
    main()
