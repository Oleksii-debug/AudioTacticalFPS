"""Bind the actual installed Marian owner run to a finite private delivery.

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

APP = "9bb3a812678d4b58001db98bd7d06fcdfa0ae983"
TREE = "6e1784170dfb0e4fb5fe466c847e44d818ec24fa"
DONOR = APP
DONOR_TREE = TREE
ALIAS = "opus-marian-pair-en-uk-634fdc4-uk-en-1b9a2a0-v1"
BUILDER = "83e68c681c7040f18ba9b3286fd47d540be40104"
CONTROLLER = "bf78a3e62d86dd3bec5687befd9aba2f96cc5e50"

def require(value, message):
    if not value:
        raise RuntimeError(message)

def source_args(args):
    return SimpleNamespace(qualification_source=args.qualification / "carr-library",
                           application_checkout=args.application,
                           qualification_commit=args.qualification_commit)

def load_builder(args):
    path = args.qualification / "carr-library/packaging/build_marian_owner_kit.py"
    raw = path.read_bytes()
    require(hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() == BUILDER,
            "The reviewed data-only kit verifier changed.")
    spec = importlib.util.spec_from_file_location("_marian_delivery_data_verifier", path)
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
                 "kit_receipt", "input_receipt", "materialization_receipt", "converted_inputs", "source_contracts"):
        setattr(args, name, getattr(args, name).absolute())
    require(re.fullmatch("[0-9a-f]{40}", args.qualification_commit), "Invalid qualification commit.")
    builder = load_builder(args)
    for name in ("qualification", "application", "core_evidence", "runtime_evidence", "converted_inputs"):
        builder.plain(getattr(args, name), directory=True)
    for root in (args.application, args.qualification):
        require(not args.output.absolute().is_relative_to(root)
                and not root.is_relative_to(args.output.absolute()), "Keep delivery outside both checkouts.")
    require(not os.path.lexists(args.output) and not os.path.lexists(args.receipt),
            "Delivery output and receipt must be new.")
    builder.plain(args.output.parent, directory=True)
    require(not args.output.absolute().is_relative_to(args.converted_inputs)
            and not args.converted_inputs.is_relative_to(args.output.absolute()),
            "Keep the final complete kit separate from original converted inputs.")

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
    inputs, input_sha, _ = document(args.input_receipt)
    materialized, materialized_sha, _ = document(args.materialization_receipt)
    contracts, contracts_sha, _ = document(args.source_contracts)
    before, before_sha, before_raw = document(args.core_evidence / "source-wheel-before.json")
    after, after_sha, after_raw = document(args.core_evidence / "source-wheel-after.json")
    require(before_raw == after_raw and before == after and before["status"] == "PASS"
            and before["source_commit"] == APP and before["source_tree"] == TREE
            and before["required_runtime_files"] == 475, "The complete current CORE source-wheel proof differs.")
    required_modules = {
        "carr-library/tests/qualification/test_marian_owner_setup.py": 23,
        "carr-library/tests/qualification/test_marian_owner_builder.py": 18,
        "carr-library/tests/qualification/test_marian_installed_probe.py": 8,
        "carr-library/tests/qualification/test_marian_owner.py": 8,
        "carr-library/tests/qualification/test_marian_exports.py": 14,
        "carr-library/tests/qualification/test_marian_conversion_materializer.py": 8,
        "carr-library/tests/qualification/test_marian_owner_delivery.py": 4,
        "carr-library/tests/packaging/test_marian_conversion_inputs.py": 13,
        "carr-library/tests/packaging/test_owner_draft_delivery.py": 13,
    }
    require({row["path"]: row["tests"] for row in contracts["modules"]} == required_modules
            and len(contracts["modules"]) == len(required_modules) and contracts["tests"] == 109,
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
            and native["converted_inputs_before"] == native["converted_inputs_after"],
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
            and native["translation_posts"] == len(native["raw_requests"]) == 80
            and len(native["application_probe"]["raw_wire"]) == 81
            and sum(row["method"] == "GET" for row in native["application_probe"]["raw_wire"]) == 1,
            "The frozen full80POST/64 workload is incomplete.")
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
            and start["temporary_symbols"] == ["input", "_announce", "_own_session", "_health"]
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
    require(inputs["schema"] == 2 and inputs["status"] == "PASS"
            and inputs["engine"] == "marian-conversion"
            and inputs["input_provenance_application"] == DONOR
            and inputs["input_provenance_tree"] == DONOR_TREE
            and inputs["consuming_application"] == APP and inputs["consuming_application_tree"] == TREE
            and inputs["qualification_commit"] == args.qualification_commit
            and inputs["anonymous_draft_asset_denial"] == "PASS", "The original private input provenance differs.")
    require(kit["status"] == "KIT_READY_FOR_INSTALLED_QUALIFICATION"
            and kit["application"] == {"commit": APP, "tree": TREE}
            and kit["qualification_commit"] == args.qualification_commit
            and kit["archive"]["member_count"] == 13
            and kit["archive"]["all_member_bytes_rechecked"] is True
            and kit["complete_model_runtime_included"] is True
            and kit["original_inputs_unchanged"] is True, "The original actual owner kit differs.")
    archive = Path(kit["archive"]["path"])
    builder.check_row(archive, kit["archive"])
    kit_root = Path(kit["extracted"]["root"])
    _, kit_files = builder.verify_kit(kit_root)
    require(kit_files == kit["extracted"]["files"] == kit["archive"]["members"],
            "The ZIP-extracted owner kit inventory differs.")
    admitted = builder.admitted_conversion(args.converted_inputs, kit["conversion_provenance_sha256"])
    require(admitted == kit["conversion_inputs"] == native["converted_inputs_before"],
            "The exact complete two-direction conversion inputs differ.")
    require(set(inputs["inputs"]) == {"archive", "conversion"},
            "The selected private conversion input set differs.")
    for row in inputs["inputs"].values():
        path = Path(row["path"]).absolute()
        builder.plain(path)
        require(path.name == row["name"], "A private original input path differs.")
        builder.check_row(path, row, empty=False)
    require(materialized["schema"] == "resonance-marian-conversion-materialization/1"
            and materialized["status"] == "PASS"
            and materialized["application_commit"] == APP and materialized["application_tree"] == TREE
            and materialized["qualification_commit"] == args.qualification_commit
            and materialized["input_reader_sha256"] == input_sha
            and materialized["input_assets"] == inputs["inputs"]
            and materialized["conversion_provenance_sha256"] == kit["conversion_provenance_sha256"]
            and materialized["admitted_conversion"] == admitted
            and materialized["original_assets_unchanged"] is True
            and materialized["archive_full_crc_hash_before_after"] is True
            and materialized["payload_execution"] == "NOT_RUN"
            and materialized["sources_before"] == materialized["sources_after"]
            and Path(materialized["output"]).resolve(strict=True) == args.converted_inputs.resolve(strict=True)
            and materialized["files"] == builder.inventory(args.converted_inputs),
            "The exact original private archive was not safely materialized unchanged.")
    require(native["runtime_versions"] == kit["site_after"]["versions"]
            and len(native["runtime_versions"]) == 25 and "torch" not in native["runtime_versions"]
            and native["runtime_versions"]["ctranslate2"] == "4.9.1"
            and native["model_pair"] == builder.MODEL_PAIR,
            "The actual separately owned Windows pair/runtime differs.")
    evidence = audit_files(builder, args.runtime_evidence, native["evidence"])
    review_path = args.runtime_evidence / "run/all64-review.json"
    reviews, review_sha, _ = document(review_path)
    require(reviews["linguistic_quality"] == "NOT_REVIEWED" and len(reviews["rows"]) == 64,
            "The original full64 review artifact differs.")
    require(not Path(native["relocation"]["old_root"]).exists(),
            "The pre-move optional runtime unexpectedly exists.")
    manifest = Path(native["relocation"]["new_root"]) / "marian-translation-runtime.json"
    require(builder.digest(manifest) == native["relocation"]["manifest_sha256"],
            "The relocated runtime manifest differs.")
    controller = args.qualification / "carr-library/scripts/qualification/marian_pair/qualify_marian_owner.py"
    controller_raw = builder.read(controller)
    require(hashlib.sha1(b"blob " + str(len(controller_raw)).encode() + b"\0" + controller_raw).hexdigest() == CONTROLLER,
            "The reviewed installed controller changed.")
    require(builder.source_files(source_args(args))
            == kit["source_after"], "Owner kit source changed after native qualification.")

    require(shutil.disk_usage(args.output.parent).free >= kit["archive"]["bytes"] + 128 * 1024**2,
            "Measured final delivery copy space is insufficient.")
    args.output.mkdir()
    files = []
    def copied(source, name):
        target = args.output / name
        row = builder.row(source)
        builder.copy_exact(source, target, row)
        files.append({"file": name, "name": name, **row})
    copied(archive, "Resonance-Marian-Translation-Kit.zip")
    copied(kit_root / "MARIAN_OWNER_SETUP.txt", "MARIAN_OWNER_SETUP.txt")
    require(len(files) == 2 and all(0 < row["bytes"] <= 1900000000 for row in files),
            "The finite complete private owner payload set differs.")
    report = {
        "schema": "resonance-marian-owner-delivery/1",
        "status": "NATIVE64_FUNCTIONAL_PASS_QUALITY_NOT_REVIEWED",
        "application": {"commit": APP, "tree": TREE},
        "qualification_commit": args.qualification_commit,
        "model": {"label": ALIAS, "protocol": "opus-marian-pair-ct2/1", "model_pair": native["model_pair"]},
        "runtime": {"versions": native["runtime_versions"], "python": "3.11.18",
                    "source_lock_sha256": kit["source_lock_sha256"], "no_torch": True},
        "conversion_donor_application": DONOR, "conversion_donor_tree": DONOR_TREE,
        "conversion_provenance_sha256": kit["conversion_provenance_sha256"],
        "source_contracts": {"sha256": contracts_sha, "tests": contracts["tests"], "modules": contracts["modules"]},
        "private_input_receipt": {"sha256": input_sha, "record": inputs},
        "private_materialization_receipt": {"sha256": materialized_sha, "record": materialized},
        "kit_build_receipt_sha256": kit_sha,
        "core_source_wheel_before_after_sha256": before_sha,
        "installed_native_receipt": {"sha256": native_sha, "record": native},
        "all64_review": {"sha256": review_sha, "rows": 64, "linguistic_quality": "NOT_REVIEWED"},
        "full_native_evidence_inventory": evidence,
        "assets": files, "complete_model_runtime_included": True, "original_conversion_inputs_retained": True,
        "end_user_core_admission": "Dynamic installed CORE3.11.18 lease and existing explicit local translation provider; no historical whole-application commit gate.",
        "default_promotion": "NOT_QUALIFIED", "application_or_other_model_runtime_modified": False,
    }
    delivered = args.output / "Marian-Translation-Qualification.json"
    builder.write(delivered, builder.encoded(report))
    files.append({"file": delivered.name, "name": delivered.name, **builder.row(delivered)})
    manifest = {"schema": 1, "application_commit": APP, "files": files}
    builder.write(args.output / "private-handoff-manifest.json", builder.encoded(manifest))
    receipt = {"schema": "resonance-marian-owner-ready-assets/1", "status": report["status"],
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
                 "input-receipt", "materialization-receipt", "converted-inputs", "source-contracts", "output", "receipt"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    result = bind(parser.parse_args())
    print(json.dumps({"status": result["status"], "assets": len(result["files"]),
                      "linguistic_quality": "NOT_REVIEWED"}, sort_keys=True))

if __name__ == "__main__":
    main()
