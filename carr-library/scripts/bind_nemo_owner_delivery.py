"""Seal the actual installed NeMo companion result for private owner handoff."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess

APP = "52d8e377992ac68c86cf598cdc3f69d15e66c726"
TREE = "c9abece6d9dd8a49a3280aff2ab9ad623427b492"
CONSUMER = "carr-library/scripts/qualify_nemo_owner_pack.py"
CONSUMER_BLOB = "ffd2a372b08f777071409a0e1d8d69401e6fe457"
GUIDE = "carr-library/packaging/NEMO_OWNER_SETUP.txt"
GUIDE_BLOB = "cfff5c740c3157b4581843c634941b3b5b27bfe0"
HERE = "carr-library/scripts/bind_nemo_owner_delivery.py"


def require(value, message):
    if not value:
        raise ValueError(message)


def committed(root, commit, relative, expected=None):
    path = root / relative
    raw = path.read_bytes()
    executable = shutil.which("git")
    require(executable and Path(executable).is_absolute(), "Use absolute Git.")
    require(raw == subprocess.check_output([executable, "--no-replace-objects", "-C", str(root),
            "show", commit + ":" + relative], timeout=20), "Committed delivery source changed.")
    blob = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    require(expected is None or blob == expected, "The reviewed delivery source pin differs.")
    return raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("qualification-root", "evidence", "core-evidence", "pack-root", "pack-receipt", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    args = parser.parse_args()
    args.qualification_root = args.qualification_root.resolve(strict=True)
    require(Path(__file__).resolve(strict=True) == args.qualification_root / HERE,
            "Use the exact committed delivery binder.")
    committed(args.qualification_root, args.qualification_commit, HERE)
    committed(args.qualification_root, args.qualification_commit, CONSUMER, CONSUMER_BLOB)
    guide = committed(args.qualification_root, args.qualification_commit, GUIDE, GUIDE_BLOB)
    helper = runpy.run_path(str(args.qualification_root / CONSUMER), run_name="nemo_delivery_data_only")
    local, digest, read_json, save = (helper[name] for name in ("local", "digest", "read_json", "save"))
    for name in ("evidence", "core_evidence", "pack_root", "pack_receipt"):
        setattr(args, name, local(getattr(args, name)).resolve(strict=True))
    args.output = local(args.output, exists=False)
    require(not os.path.lexists(args.output) and args.output.parent.is_dir(),
            "Use a new handoff directory with an ordinary existing parent.")
    for root in (args.qualification_root, args.evidence, args.core_evidence, args.pack_root):
        require(not args.output.is_relative_to(root) and not root.is_relative_to(args.output),
                "Keep handoff separate from every input and evidence root.")
    owner, owner_sha = read_json(args.evidence / "installed/owner.json")
    child, child_sha = read_json(args.evidence / "installed/consumer.json")
    pack, pack_sha = read_json(args.pack_receipt)
    native, native_sha = read_json(args.evidence / "native/report.json")
    before, before_sha = read_json(args.evidence / "firewall.json")
    after, after_sha = read_json(args.evidence / "firewall-after.json")
    cleanup, cleanup_sha = read_json(args.evidence / "firewall-cleanup.json")
    source_before = args.core_evidence / "source-wheel-before.json"
    source_after = args.core_evidence / "source-wheel-after.json"
    require(source_before.read_bytes() == source_after.read_bytes(), "The full source-wheel proof changed.")
    proof, proof_sha = read_json(source_after)
    require(proof["status"] == "PASS" and proof["source_commit"] == APP and proof["source_tree"] == TREE
            and proof["required_runtime_files"] == 474, "The actual source-wheel proof differs.")
    require(owner["status"] == "PASS" and owner["returncode"] == 0 and owner["owned_family_settled"] is True
            and owner["application_commit"] == APP and owner["application_tree"] == TREE
            and owner["consumer_sha256"] == child_sha
            and owner["stdout_sha256"] == digest(args.evidence / "installed/stdout.log")
            and owner["stderr_sha256"] == digest(args.evidence / "installed/stderr.log"),
            "The original owned installed result is incomplete.")
    require(child["status"] == "PASS" and child["application_commit"] == APP and child["application_tree"] == TREE
            and child["actual_moved_companion_inference"] == "PASS"
            and child["native_inference"] == "ACTUAL_NATIVE_MODEL"
            and child["synthetic_timed_text"] is True and child["asr_inference"] == "NOT_RUN"
            and child["quality_gate"] == "NOT_DEFINED" and child["general_acceptance"] == "NOT_CERTIFIED",
            "The actual installed companion scope differs.")
    installed = owner["installed_before"]
    require(installed == owner["installed_after"] == child["installed_before"] == child["installed_after"]
            and installed["installed_python_files"] == 474 and installed["installed_wheel_members"] == 562
            and installed["wheel_archive_members"] == 563 and installed["source_proof_sha256"] == proof_sha,
            "The complete installed/current source inventory changed.")
    require(len(child["core_egress"]) == 2 and all(row["blocked"] is True for row in child["core_egress"]),
            "Both actual CORE egress checks must fail closed.")
    require(before["status"] == "APPLIED" and after["status"] == "VERIFIED_AFTER"
            and before["programs"] == after["programs"] and len(before["programs"]) == 6
            and before["directions"] == after["directions"] == ["Inbound", "Outbound"]
            and set(before["profiles_enabled"]) == set(after["profiles_enabled"]) == {"Domain", "Private", "Public"}
            and before["active_rule_count"] == after["active_rule_count"] == 12
            and child["firewall"]["sha256"] == before_sha and cleanup["status"] == "PASS"
            and cleanup["removed_rules"] == 12 and cleanup["profiles_restored"] is True and cleanup["errors"] == [],
            "The original complete firewall boundary or cleanup did not pass.")
    require(native["status"] == "PASS" and native["source_commit"] == APP
            and native["inference"] == "NATIVE_PIPELINE_RETURNED"
            and native["child_exit_code"] == 0 and native["os_network_isolation"] is True
            and native["duration_ms"] == 30000 and native["media_sha256"] == helper["MEDIA_SHA"]
            and native["quality_gate"] == "NOT_DEFINED", "The fixed current native reference did not pass.")
    require(pack["status"] == "PACK_READY_FOR_INSTALLED_QUALIFICATION"
            and pack["application"] == {"commit": APP, "tree": TREE}
            and pack["archive"]["all_member_bytes_rechecked"] is True
            and pack["qa"]["inventory_unchanged"] is True
            and pack["original_prepared_and_extracted_paths_absent"] is True
            and child["pack_before"] == child["pack_after"]
            and child["pack_after"]["receipt_sha256"] == pack_sha
            and child["pack_after"]["manifest_sha256"] == pack["moved"]["manifest_sha256"]
            and child["pack_after"]["files"] == pack["files"],
            "The moved full companion or original QA identity differs.")
    require([row["name"] for row in child["cases"]] == ["ami-public", "silence-control"]
            and all(row["status"] == "PASS" and row["functional_execution"] == "PASS"
                    and row["save_reopen_export"] == "PASS" and row["export_files"] == 6
                    and row["input_project_unchanged"] is True and row["media_unchanged"] is True
                    for row in child["cases"])
            and child["cases"][1]["silence_no_intervals"] is True
            and child["cases"][1]["intervals"] == 0, "The original two-case workload is incomplete.")
    outputs = []
    for case in ("ami-public", "silence-control"):
        root = args.evidence / "installed/cases" / case / "exports"
        require({path.name for path in root.iterdir()} == helper["EXPORT_NAMES"], "An export is missing or unlisted.")
        for path in sorted(root.iterdir()):
            outputs.append({"path": path.relative_to(args.evidence / "installed").as_posix(),
                            "bytes": path.stat().st_size, "sha256": digest(path)})
    require(len(outputs) == 12 and outputs == owner["exports"] == child["exports"],
            "An actual retained export changed after owned cleanup.")
    archive = args.pack_root / "companion.zip"
    require(Path(pack["archive"]["path"]) == archive
            and archive.stat().st_size == pack["archive"]["bytes"]
            and digest(archive) == pack["archive"]["sha256"], "The complete owner ZIP changed.")
    internal_guide = args.pack_root / "moved-companion/READ-ME.txt"
    require(digest(internal_guide) == pack["files"]["READ-ME.txt"]["sha256"],
            "The original Ukrainian setup guide changed.")
    qualification = {"schema": "resonance-nemo-ready-owner-qualification/1", "status": "PASS",
        "application_commit": APP, "application_tree": TREE, "qualification_commit": args.qualification_commit,
        "wheel_sha256": installed["wheel_sha256"], "installed_python_files": 474,
        "installed_wheel_members": 562, "wheel_archive_members": 563,
        "pack": pack, "owner": owner, "consumer": child, "native_reference": native,
        "evidence": {"pack_sha256": pack_sha, "owner_sha256": owner_sha, "consumer_sha256": child_sha,
                     "native_sha256": native_sha, "source_proof_sha256": proof_sha,
                     "firewall_before_sha256": before_sha, "firewall_after_sha256": after_sha,
                     "firewall_cleanup_sha256": cleanup_sha},
        "scope": "Actual moved Windows companion through installed CORE52; fixed English AMI and silence, synthetic timed text, full saved/reopened exports.",
        "asr_inference": "NOT_RUN", "ukrainian_quality": "NOT_RUN", "general_accuracy": "NOT_CERTIFIED",
        "distribution": "PRIVATE_OWNER_HANDOFF_ONLY"}
    args.output.mkdir()
    copied = args.output / "Resonance-Nemotron-Windows-52d8.zip"
    with archive.open("rb") as incoming, copied.open("xb") as outgoing:
        shutil.copyfileobj(incoming, outgoing, length=1024 * 1024)
        outgoing.flush()
        os.fsync(outgoing.fileno())
    require(digest(copied) == digest(archive) == pack["archive"]["sha256"]
            and copied.stat().st_size == pack["archive"]["bytes"], "The handoff ZIP copy changed.")
    (args.output / "NEMO_OWNER_SETUP.txt").write_bytes(guide)
    (args.output / "NEMO_READ_ME_UK.txt").write_bytes(internal_guide.read_bytes())
    save(args.output / "qualification.json", qualification)
    names = ("Resonance-Nemotron-Windows-52d8.zip", "NEMO_OWNER_SETUP.txt", "NEMO_READ_ME_UK.txt", "qualification.json")
    files = [{"file": name, "name": name, "bytes": (args.output / name).stat().st_size,
              "sha256": digest(args.output / name)} for name in names]
    require(all(0 < row["bytes"] <= 1900000000 for row in files), "An owner asset exceeds its limit.")
    save(args.output / "delivery-manifest.json", {"schema": 1, "application_commit": APP, "files": files})
    save(args.evidence / "ready-delivery.json", {"status": "PASS", "application_commit": APP,
         "application_tree": TREE, "files": files, "qualified_companion_sha256": pack["archive"]["sha256"],
         "private_publication": "NOT_RUN"})
    print(json.dumps({"status": "READY", "application_commit": APP, "files": files,
                      "private_publication": "NOT_RUN"}, sort_keys=True))


if __name__ == "__main__":
    main()
