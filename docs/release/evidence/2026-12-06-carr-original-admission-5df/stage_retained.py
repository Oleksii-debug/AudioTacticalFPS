"""Stage the same retained originals for the unchanged e8 admission; no network or product execution."""
from __future__ import annotations
import argparse
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import sys
import traceback
import zipfile

PROGRAM = {"bytes": 35095, "sha256": "cafab27cd1822879c74f0e528c97d3bbbd79d61f66c4b432b2d3763760fd899b",
           "git_blob": "e8a59726df54973ad6be292f0b03843b123a5285"}
RELAY = {"bytes": 330345, "sha256": "52cd419171f73fd84b6277fd487246e1d639ce586aa5893f62f2922b212f2ea0"}
OLD_BINDING = {"bytes": 1839, "sha256": "a7a196369a1d02d2d111b5055a4d8a737c3ab7305d582157b516d39b152f9095",
               "git_blob": "1d1981676f1f12bfe4d081637ec797750f7ec512"}
NEW_BINDING = {"bytes": 1839, "sha256": "9bc6069c53aba28b5a54d66af08c9a94341e794cdc7c3a62ca982a72144a3b63",
               "git_blob": "5bfef5fcf69320ce2500366b0fb08cfdd88007ab"}
OLD_LINUX = {"bytes": 39483, "sha256": "07f04f87261a60e0c1ad094a4bc5e8ce7fb0e0304064a61724c85a300a933c3e",
             "git_blob": "78de3bfa52238cefa2716362cd66066d07e4fab0"}
NEW_LINUX = {"bytes": 39483, "sha256": "a47a6e8c41c40c9bd30df46950ff8ad2547ba12549fbb51406596b5e861371e2",
             "git_blob": "d1b7cea11d0b11eff48427f78fd7aa5c74eb6928"}
NATIVE = {"bytes": 6761, "sha256": "2828f1d9fad78afb52690361ec946821246e9380ec9667503c051513dd35824a",
          "git_blob": "8a83d9baf5cc30e2b613f949a9aab1e7652c58e7"}
JUNIT = {"bytes": 5394, "sha256": "58aebea9824039994d69a2892942e233976c28ada143a629faf9c295d4248e9b",
         "git_blob": "9149f1ea4542011f6c88b9afdc6773b20f81279b"}
MIB = 1024 * 1024

def require(value, message):
    if not value:
        raise ValueError(message)

def identity(raw):
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
            "git_blob": hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()}

def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--relay-dir", required=True, type=Path)
    parser.add_argument("--program", required=True, type=Path)
    parser.add_argument("--bindings", required=True, type=Path)
    parser.add_argument("--work", required=True, type=Path)
    args = parser.parse_args()
    require(sys.version_info[:3] == (3, 11, 18) and sys.flags.isolated and sys.flags.dont_write_bytecode
            and not sys.flags.optimize, "exact isolated no-bytecode Python required")
    os.umask(0o077)
    require(identity(args.program.read_bytes()) == PROGRAM, "reviewed e8 program pin differs")
    H = runpy.run_path(str(args.program), run_name="_read_only_reviewed_e8")
    require(H["identity"](H["read"](args.program, MIB)) == PROGRAM, "e8 program changed during import")
    work = args.work.resolve(strict=True)
    relay_dir = args.relay_dir.resolve(strict=True)
    private = work / "private"
    require(private.is_dir() and not work.is_relative_to(relay_dir) and not relay_dir.is_relative_to(work)
            and not work.is_relative_to(H["checkout_root"](args.program.resolve())),
            "prepared receiving work and relay/control must be disjoint")
    try:
        require(not any((private / name).exists() for name in ("api", "incoming", "prior-receiving",
                                                               "archive-manifests", "admission.json")),
                "staging or admission already exists")
        prepare = H["decoded"](H["read"](private / "prepare.json", MIB))
        require(canonical(prepare) == canonical({"status": "PINNED_READERS_AND_EXPECTATIONS_STAGED",
                "product_executions": 0, "new_original_selection": False}), "unchanged e8 prepare is required")
        for name, pin in (("admit_archives.py", PROGRAM), ("native-expected.json", NATIVE),
                          ("linux-expected.json", NEW_LINUX), ("res15_check_junit.py", JUNIT)):
            require(H["identity"](H["read"](private / "control" / name, MIB)) == pin,
                    "prepared control bytes differ")
        entries = list(relay_dir.iterdir())
        require(len(entries) == 1, "exactly one original retained relay is required")
        raw = H["read"](entries[0], RELAY["bytes"])
        require(len(raw) == RELAY["bytes"] and H["sha"](raw) == RELAY["sha256"], "retained relay bytes differ")
        prior = private / "prior-receiving"
        relay_copy = prior / "relay.zip"
        H["write"](relay_copy, raw)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            names = [entry.filename for entry in z.infolist() if not entry.is_dir()]
        outer, payloads = H["admit_zip"](relay_copy, RELAY["bytes"], RELAY["sha256"],
                  {"members": 256, "member_bytes": 8*MIB, "total_bytes": 16*MIB}, names)
        H["save"](prior / "byte-crc-manifest.json", outer)
        require(outer["file_count"] == 19 and outer["directory_count"] == 0,
                "retained packet member population differs")
        retained = H["decoded"](payloads["retention-manifest.json"])
        require(retained.get("schema") == "carr.same-original-retention/1"
                and retained.get("source") == H["SOURCE"] and retained.get("original_run_id") == H["RUN_ID"],
                "retained manifest source differs")
        members = retained.get("members")
        require(type(members) is dict and set(members) == set(payloads)-{"retention-manifest.json"}
                and all(members[name] == H["identity"](payloads[name]) for name in members)
                and retained.get("total_bytes") == sum(len(payloads[name]) for name in members),
                "retained membership or byte identity differs")
        old_controls = (("admit_archives.py", PROGRAM), ("bindings.json", OLD_BINDING),
                        ("linux-expected.json", OLD_LINUX), ("native-expected.json", NATIVE),
                        ("res15_check_junit.py", JUNIT))
        for name, pin in old_controls:
            require(H["identity"](payloads["control/" + name]) == pin, "original control bytes differ")
        old_cfg = H["decoded"](payloads["control/bindings.json"])
        expected_cfg = copy.deepcopy(old_cfg)
        expected_cfg["expectations"]["linux"].update(NEW_LINUX)
        new_binding_raw = H["read"](private / "control/bindings.json", MIB)
        require(H["identity"](new_binding_raw) == NEW_BINDING, "corrected binding byte identity differs")
        supplied_binding_raw = H["read"](args.bindings, MIB)
        require(supplied_binding_raw == new_binding_raw and H["identity"](supplied_binding_raw) == NEW_BINDING,
                "supplied binding differs from prepared control")
        new_cfg = H["decoded"](new_binding_raw)
        require(canonical(new_cfg) == canonical(expected_cfg), "new binding differs beyond corrected Linux pins")
        old_spec = H["decoded"](payloads["control/linux-expected.json"])
        new_spec = H["decoded"](H["read"](private / "control/linux-expected.json", MIB))
        changed = [(old, new) for old, new in zip(old_spec["modules"], new_spec["modules"]) if old != new]
        require(len(old_spec["modules"]) == len(new_spec["modules"]) == 245 and len(changed) == 2
                and all(old[:2] == new[:2] for old, new in changed), "Linux correction changed counts or module order")
        restored = copy.deepcopy(new_spec)
        restored["modules"] = old_spec["modules"]
        require(canonical(restored) == canonical(old_spec), "Linux correction changed nonmodule metadata")
        failure = H["decoded"](payloads["failure-admit.json"])
        require(failure.get("phase") == "admit" and failure.get("error_type") == "ValueError"
                and failure.get("error") == "whole-module case identity differs", "original failure differs")
        for name in ("failure-admit.json", "retention-manifest.json", "archive-admission.json"):
            H["write"](prior / name, payloads[name])
        H["write"](prior / "bindings-original.json", payloads["control/bindings.json"])
        staged = {}
        for key in ("native", "linux"):
            for suffix in ("-request.json", ".json", "-verified.json"):
                name = "api/" + key + suffix
                require(name in payloads, "original API record is absent")
                staged[name] = payloads[name]
            name = "incoming/" + key + "/" + old_cfg["artifacts"][key]["name"] + ".zip"
            require(name in payloads and len(payloads[name]) == old_cfg["artifacts"][key]["bytes"]
                    and H["sha"](payloads[name]) == old_cfg["artifacts"][key]["sha256"], "original nested ZIP pin differs")
            staged[name] = payloads[name]
        for name, data in staged.items():
            H["write"](private / name, data)
        receipt = {"schema": "carr.same-original-retained-staging/1",
            "status": "STAGED_FOR_UNCHANGED_E8_ADMISSION_NOT_YET_ACCEPTED",
            "relay_artifact_id": 15986615782, "relay_original_run_id": 47646256447, "relay_attempt": 1,
            "relay": outer["archive"], "original_retention_manifest": H["identity"](payloads["retention-manifest.json"]),
            "original_binding": OLD_BINDING, "prepared_binding": H["identity"](new_binding_raw),
            "corrected_linux": NEW_LINUX, "unchanged_program": PROGRAM,
            "staged_members": {name: H["identity"](data) for name, data in staged.items()},
            "original_failure": "PRESERVED", "current_stage_api_requests": 0,
            "current_continuation_relay_download_action_invocations": 1,
            "current_stage_source_original_provider_downloads": 0, "current_stage_product_executions": 0,
            "acquisition_scope": {"original_native_action_invocations": 1, "original_linux_action_invocations": 1,
                "original_acquisition_run_id": 47646256447,
                "unchanged_e8_acquisition_counts_describe": "the retained first acquisition; no additional native/Linux action invocation in this continuation"},
            "admit_invoked": False, "source_or_owner_activation": "NOT_RUN"}
        H["save"](private / "stage-retained.json", receipt)
        print(json.dumps({"event": "CARR_RETAINED_STAGE_V1", "status": receipt["status"],
            "relay_artifact_id": 15986615782, "original_api_jsons_staged": 6, "original_raw_zips_staged": 2,
            "source_original_provider_downloads": 0, "api_requests": 0, "product_executions": 0,
            "stage_receipt": H["file_identity"](private / "stage-retained.json", MIB)}, sort_keys=True), flush=True)
        return 0
    except Exception as exc:
        target = private / "stage-retained-failure.json"
        if not target.exists():
            H["save"](target, {"error_type": type(exc).__name__, "error": str(exc),
                              "traceback": traceback.format_exc(), "product_executions": 0})
        print(json.dumps({"event": "CARR_RETAINED_STAGE_V1", "status": "REFUSED",
                          "error_type": type(exc).__name__, "product_executions": 0}), flush=True)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
