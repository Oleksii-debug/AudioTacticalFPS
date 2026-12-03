"""Audit an existing completed ASR owner handoff without rerunning inference."""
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
import tempfile
import time

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
APPLICATION = "52d8e377992ac68c86cf598cdc3f69d15e66c726"
TREE = "c9abece6d9dd8a49a3280aff2ab9ad623427b492"
INPUT_APPLICATION = "47616c6d0940060fe7286db22a475fbfc279778b"
QUALIFICATION = "0f3afbbccf2b97c115768036026987031a3a24f8"
RUN, JOB = 47172062144, 144487796569
READER = "267df4222b79fc6e9e975a62bb308dc1348e3445"
ADMITTED = {
    "release": {
        "id": 468170343,
        "tag": "resonance-owner-47172062144-1-50fcb640",
        "container_commit": "576c60ad86bae377cf5645908ad18e2c86aa72b8",
        "asset_count": 4
    },
    "files": {
        "qualification": {
            "id": 828477292,
            "name": "Owner-ASR-Qualification.json",
            "bytes": 60106,
            "sha256": "7f0b3d4465f60769d97a2c5ebb62a3c8307ecaaf0422650c6012d37998ba8a7e"
        },
        "archive": {
            "id": 828475379,
            "name": "Resonance-Whisper-Small-Windows.zip",
            "bytes": 560956804,
            "sha256": "e6a6afb7fa3d1ce450260185e095248eac76cee33b694b57d919e720e493ff6c"
        },
        "uk": {
            "id": 828476882,
            "name": "START_ASR_UK.txt",
            "bytes": 4750,
            "sha256": "1815adace19361a035ea87015b402dd13f4506d54fe2e428f5af02bd16388045"
        },
        "en": {
            "id": 828477082,
            "name": "START_ASR_EN.txt",
            "bytes": 2612,
            "sha256": "74d40b5e80347007a37fb383c5bde2e2d37d78b5b600df4598641eeda72a3bb5"
        }
    }
}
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
NATURAL_FILES = {
    "FLEURS-ATTRIBUTION.json": {
        "bytes": 1047,
        "sha256": "5c63ed957360b7ac2b7d16ac80713dd9e04c840f68eaa4be6a24c26a17b56feb"
    },
    "FLEURS-ATTRIBUTION.txt": {
        "bytes": 561,
        "sha256": "42ac33547e55c2a7a46640bb9a62d37f9997bc26e0105b1747642c7542e4cff4"
    },
    "fleurs-uk-cases.json": {
        "bytes": 1229,
        "sha256": "102adaaa36f9ec8496777cd20b5434662f5185d14017f9a2f82c949efe810935"
    },
    "fleurs-uk-row-000.wav": {
        "bytes": 472378,
        "sha256": "3fd525aa0804a05dbe27298c3ac15455a3ac6d16d4cdee572dd54b9a26c36535"
    },
    "fleurs-uk-row-001.wav": {
        "bytes": 453178,
        "sha256": "20febf9e924690474134ba20a99bb53c1d8e558b70ea685ab7a22c050f77831f"
    },
    "fleurs-uk-row-002.wav": {
        "bytes": 606778,
        "sha256": "7c4be286a4177c4ce2de4c28c4db375bc3dc4fd7912d9eb1711692249a99c88a"
    }
}
SOURCES = {
    "carr-library/scripts/materialize_supplied_asr_inputs.py": READER,
    "carr-library/scripts/publish_owner_draft.py": "7abbd74f15771e593894add35c5b6873ea5d23b0",
    "carr-library/scripts/materialize_original_asr_fixture.py": "0744efd09acc6c1f9430a33565e92a7b83e21085",
    "carr-library/scripts/prepare_supplied_asr_owner_pack.py": "a79f55191a5d2f6b99a3976e2168f7732f681359",
    "carr-library/scripts/bind_supplied_asr_owner_handoff.py": "c8df7eaf2bf127425214a1f8785fc1c54bce25d7",
    "carr-library/scripts/qualify_supplied_asr_owner_pack.py": "fa338377606113e1ddaaa521438950ccf3f446ea",
    "carr-library/scripts/qualify_supplied_asr_owner_pack.ps1": "3c2eafe6a81b7aca75b3562f1243ebc08d7870fe",
    "carr-library/packaging/SUPPLIED_ASR_OWNER_SETUP_UK.txt": "4962bf738dc53cc37c1b5ea54d6b64ad28b1bf49",
    "carr-library/packaging/SUPPLIED_ASR_OWNER_SETUP_EN.txt": "15c1805c019d821168eb1f2573906a7b9a7f097b",
}
PASSED_STEPS = (
    "Check exact tooling and complete private-input contracts before access",
    "Materialize only the two exact anonymously hidden owner inputs",
    "Acquire the exact previously inspected public natural fixture",
    "Build and install the exact sealed CORE18 through its ordinary offline route",
    "Prepare the original supplied companion and verify its complete moved ZIP copy",
    "Run manual Ukrainian and automatic recognition in the actual installed application",
    "Bind only the complete passed owner delivery",
)
FAILED_STEPS = (
    "Deliver the verified ready component only to a private owner draft",
    "Retain diagnostics only in a separately hidden owner draft",
)


STAGE = "source"


class AuditRefusal(Exception):
    pass


def require(value, code):
    if not value:
        raise AuditRefusal(code)


def git(root, *arguments):
    executable = shutil.which("git")
    require(executable and Path(executable).is_absolute(), "absolute_git")
    return subprocess.check_output([str(Path(executable).resolve(strict=True)), "--no-replace-objects",
        "-C", str(root), *arguments], timeout=20, stderr=subprocess.DEVNULL)


def source(root, commit):
    require(re.fullmatch(r"[0-9a-f]{40}", commit), "commit")
    require(git(root, "rev-parse", "HEAD").decode().strip() == commit, "head")
    git(root, "diff", "--exit-code", "HEAD", "--")
    own = Path(__file__).resolve(strict=True)
    require(own.is_relative_to(root), "origin")
    expected = {own.relative_to(root).as_posix(): None, **SOURCES}
    result = {}
    for relative, wanted in expected.items():
        raw = (root / relative).read_bytes()
        require(raw == git(root, "show", commit + ":" + relative), "source_bytes")
        actual = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        require(wanted is None or actual == wanted, "source_blob")
        result[relative] = hashlib.sha256(raw).hexdigest()
    return result


def original_run(api):
    run = api.get("/actions/runs/" + str(RUN))
    job = api.get("/actions/jobs/" + str(JOB))
    require(run["id"] == RUN and run["head_sha"] == QUALIFICATION
            and run["status"] == "completed" and run["conclusion"] == "failure",
            "original_run_identity")
    require(job["id"] == JOB and job["run_id"] == RUN and job["name"] == "supplied-asr-windows"
            and job["status"] == "completed" and job["conclusion"] == "failure", "original_job_identity")
    for name, verdict in [(value, "success") for value in PASSED_STEPS] + [
            (value, "failure") for value in FAILED_STEPS]:
        selected = [row for row in job["steps"] if row["name"] == name]
        require(len(selected) == 1 and selected[0]["status"] == "completed"
                and selected[0]["conclusion"] == verdict, "original_step_verdict")
    return {"run_id": RUN, "job_id": JOB, "qualification_commit": QUALIFICATION,
            "job_conclusion": "failure", "accepted_native_and_binding_steps": list(PASSED_STEPS),
            "original_failed_publisher_steps": list(FAILED_STEPS)}


def inspect_receipt(path, root):
    require(path.stat().st_size == ADMITTED["files"]["qualification"]["bytes"], "receipt_size")
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == ADMITTED["files"]["qualification"]["sha256"], "receipt_bytes")
    value = json.loads(raw)
    require(value["schema"] == 1 and value["status"] == "PASS"
            and value["application_commit"] == APPLICATION and value["application_tree"] == TREE
            and value["qualification_commit"] == QUALIFICATION, "owner_receipt_identity")
    qualification, owner, consumer = value["qualification"], value["owner"], value["consumer"]
    prepared, proof = value["prepared"], value["source_wheel"]
    require(qualification["status"] == owner["status"] == consumer["status"] == "PASS"
            and owner["returncode"] == 0, "original_actual_pass")
    require(qualification["application_commit"] == prepared["application_commit"] == APPLICATION
            and qualification["application_tree"] == prepared["application_tree"] == TREE
            and prepared["qualification_commit"] == QUALIFICATION, "application_binding")
    require(proof["status"] == "PASS" and proof["source_commit"] == APPLICATION
            and proof["source_tree"] == TREE and proof["required_runtime_files"] == 474, "wheel_proof")
    installed = consumer["installed_after"]
    require(owner["installed_before"] == owner["installed_after"] == consumer["installed_before"] == installed
            and installed["commit"] == APPLICATION and installed["tree"] == TREE
            and installed["installed_python_files"] == 474
            and installed["installed_wheel_members"] == 562 and installed["wheel_archive_members"] == 563,
            "installed_inventory")
    require(qualification["actual_supplied_worker_execution"] == owner["actual_supplied_worker_execution"]
            == consumer["actual_supplied_worker_execution"] == "PASS"
            and qualification["modes"] == ["uk", "auto"]
            and qualification["input_count"] == consumer["input_count"] == 3
            and qualification["inference_count"] == consumer["inference_count"] == 6
            and qualification["exported_files"] == owner["exported_files"] == consumer["exported_files"] == 24,
            "native_workload")
    require(consumer["firewall"]["active_rule_count"] == 24
            and consumer["network_probes"]["core"]["blocked"] is True
            and consumer["network_probes"]["companion"]["blocked"] is True, "native_egress")
    require(consumer["delivery_before"] == consumer["delivery_after"]
            and prepared["status"] == "PREPARED" and prepared["move_before_registration"] == "PASS"
            and qualification["registration_reopen"] == qualification["moved_before_registration"] == "PASS",
            "move_and_registration")
    archive = ADMITTED["files"]["archive"]
    require(prepared["archive"] == consumer["delivery_after"]["archive"]
            and prepared["archive"]["all_member_bytes_rechecked"] is True
            and prepared["archive"]["sha256"] == qualification["selected_archive_sha256"] == archive["sha256"]
            and prepared["archive"]["bytes"] == archive["bytes"], "uploaded_archive_binding")
    require(value["input_provenance"]["application_commit"] == INPUT_APPLICATION
            and value["input_provenance"]["repository"] == REPOSITORY
            and value["input_provenance"]["release"]["id"] == 468084801
            and value["input_provenance"]["input_contract_sha256"] ==
            "e427df60857636c7cc320118eb199dfd798325aebba4e41a32741bf3bc1182de", "private_input_provenance")
    fixture = value["natural_fixture_provenance"]
    natural = prepared["natural_fixture"]
    require(fixture["status"] == "PASS" and fixture["application_commit"] == APPLICATION
            and fixture["application_tree"] == TREE and fixture["qualification_commit"] == QUALIFICATION
            and fixture["artifact"] == NATURAL_ARTIFACT and fixture["archive_members"] == 30
            and fixture["all_member_bytes_rechecked"] is True and fixture["archive_code_executed"] is False
            and fixture["private_checkpoint_replaced"] is False
            and fixture["files"] == natural["files"] == NATURAL_FILES
            and natural["checkpoint_sha256"] == natural["original_artifact_sha256"] == NATURAL_ARTIFACT["sha256"]
            and natural["checkpoint_bytes"] == NATURAL_ARTIFACT["bytes"]
            and fixture["helper_sha256"] == hashlib.sha256((root /
                "carr-library/scripts/materialize_original_asr_fixture.py").read_bytes()).hexdigest(),
            "actual_natural_artifact_binding")
    require([row["mode"] for row in consumer["modes"]] == ["uk", "auto"], "mode_order")
    exports, identities = [], set()
    for row in consumer["modes"]:
        require(row["status"] == "PASS" and len(row["outputs"]) == 12
                and row["runtime_manifest_sha256"] == prepared["runtime_manifest_sha256"], "mode_pass")
        formats = {name: 0 for name in ("txt", "srt", "vtt", "json")}
        for output in row["outputs"]:
            require(output["format"] in formats and type(output["bytes"]) is int and output["bytes"] >= 0
                    and re.fullmatch(r"[0-9a-f]{64}", output["sha256"]), "export_identity")
            key = (row["mode"], output["path"])
            require(key not in identities, "duplicate_export")
            identities.add(key)
            formats[output["format"]] += 1
            exports.append({"mode": row["mode"], **output})
        require(formats == {"txt": 3, "srt": 3, "vtt": 3, "json": 3}, "all_formats")
    require(exports == value["exports_rechecked"] and len(exports) == 24, "export_receipt_binding")
    require(value["private_owner_delivery"] is True and value["human_listening"] == "NOT_RUN"
            and value["full_corpus_quality"] == "NOT_CLAIMED", "scope")
    return {"inferences": 6, "natural_inputs": 3, "accepted_export_hashes": 24,
            "formats_per_mode": {"txt": 3, "srt": 3, "vtt": 3, "json": 3},
            "installed_python_files": 474, "installed_non_record_members": 562,
            "wheel_archive_members": 563, "archive_members": prepared["archive"]["files"],
            "archive_sha256": archive["sha256"], "runtime_manifest_sha256": prepared["runtime_manifest_sha256"],
            "native_egress_rules": 24, "original_qualification_bytes": len(raw),
            "original_qualification_sha256": hashlib.sha256(raw).hexdigest(),
            "archive_member_bytes_recheck": "ACCEPTED_ORIGINAL_PREPARER_AND_CONSUMER",
            "archive_upload_byte_integrity": "EXACT_GITHUB_SHA256_MATCHES_PASSED_ARCHIVE",
            "archive_redownload": "NOT_RUN", "raw_exports_redownload": "NOT_RUN",
            "human_listening": "NOT_RUN", "full_corpus_quality": "NOT_CLAIMED"}


def main():
    global STAGE
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qualification-root", type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    args = parser.parse_args()
    require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 9)
            and sys.flags.isolated and sys.dont_write_bytecode, "isolated_host")
    require(os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("GITHUB_REPOSITORY") == REPOSITORY, "repository_scope")
    token = os.environ.pop("GH_TOKEN", None) or os.environ.pop("GITHUB_TOKEN", None)
    os.environ.pop("GH_TOKEN", None)
    os.environ.pop("GITHUB_TOKEN", None)
    os.environ.pop("SSLKEYLOGFILE", None)
    require(type(token) is str and len(token) >= 20, "token")
    root = args.qualification_root.resolve(strict=True)
    before = source(root, args.qualification_commit)
    spec = importlib.util.spec_from_file_location("reviewed_existing_asr_delivery_reader",
        root / "carr-library/scripts/materialize_supplied_asr_inputs.py")
    reader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reader)
    publisher = reader.tools(root, args.qualification_commit)
    api = publisher.GitHub(REPOSITORY, token)
    STAGE = "original_run"
    execution = original_run(api)
    with tempfile.TemporaryDirectory(prefix="resonance-existing-asr-audit-") as directory:
        work = Path(directory)
        STAGE = "private_visibility_and_download"
        reader.guard(api, publisher, ADMITTED)
        downloaded = {}
        deadline = time.monotonic() + 180
        for key in ("qualification", "uk", "en"):
            row = ADMITTED["files"][key]
            reader.guard(api, publisher, ADMITTED)
            downloaded[key] = reader.download(api, publisher, row, work, deadline)
            api.hidden_download(ADMITTED["release"]["tag"], row["name"])
            reader.guard(api, publisher, ADMITTED)
        archive = ADMITTED["files"]["archive"]
        suffix = "/releases/assets/" + str(archive["id"])
        publisher.verify_asset(api.get(suffix), archive)
        api.hidden(suffix)
        api.hidden(suffix, binary=True)
        api.hidden_download(ADMITTED["release"]["tag"], archive["name"])
        STAGE = "original_receipt_binding"
        observed = inspect_receipt(Path(downloaded["qualification"]["path"]), root)
        STAGE = "original_guide_binding"
        for key in ("uk", "en"):
            actual = Path(downloaded[key]["path"]).read_bytes()
            original = (root / ("carr-library/packaging/SUPPLIED_ASR_OWNER_SETUP_" + key.upper() + ".txt")).read_bytes()
            require(actual == original, "owner_guide_source")
        reader.guard(api, publisher, ADMITTED)
    require(source(root, args.qualification_commit) == before, "source_changed")
    report = {"schema": 1, "status": "EXACT_EXISTING_PRIVATE_ASR_DELIVERY_VERIFIED",
              "application_commit": APPLICATION, "application_tree": TREE,
              "original_execution": execution, "original_publication_step": "FAIL_PRESERVED",
              "original_publication_failure_cause": "UNOBSERVED",
              "current_private_visibility": "PASS_ANONYMOUS_API_JSON_BINARY_AND_DIRECT_DOWNLOAD_404",
              "release": ADMITTED["release"], "assets": ADMITTED["files"],
              "report_and_guide_bytes_rechecked": True, "archive_replacement": False,
              "new_model_inference": "NOT_RUN", "remote_mutation": False, **observed}
    print("ASR_EXISTING_DELIVERY_SAFE_JSON " + json.dumps(report, sort_keys=True, ensure_ascii=True))


if __name__ == "__main__":
    try:
        main()
    except AuditRefusal as error:
        print(json.dumps({"status": "EXISTING_ASR_DELIVERY_AUDIT_FAILED",
                          "stage": STAGE, "code": str(error)}), file=sys.stderr)
        raise SystemExit(1) from None
    except Exception as error:
        code = "bounded_audit_failure"
        if type(error).__name__ == "DeliveryError" and re.fullmatch(
                r"http_[1-5][0-9]{2}|draft_identity_changed|remote_asset_identity", str(error)):
            code = str(error)
        print(json.dumps({"status": "EXISTING_ASR_DELIVERY_AUDIT_FAILED",
                          "stage": STAGE, "code": code, "exception_type": type(error).__name__}),
              file=sys.stderr)
        raise SystemExit(1) from None
