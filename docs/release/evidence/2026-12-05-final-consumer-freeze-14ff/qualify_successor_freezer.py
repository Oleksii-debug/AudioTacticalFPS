#!/usr/bin/env python3
"""Exercise the existing consumer freezer against genuine current-O inputs.

No producer is started, no source checkout is edited, and no synthetic positive
receipt is accepted. Negative JSON copies are explicitly named and retained.
"""
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

FREEZER_SHA256 = "518af1dfab307a0854321896facb9e45569a326e20aa6e8c4f267dde4f8a400b"
WORKFLOW_SHA256 = "443a133d973c4eec679bc2da18e938c487ce926b01c07307ef3a79c6d57b9fc6"


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def write_new(path, raw):
    with path.open("xb") as stream:
        stream.write(raw)


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode("ascii")


def different(value, length):
    candidate = "0" * length
    return "1" * length if value == candidate else candidate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("freezer", "template-root", "owner-checkout", "source-inventory",
                 "successor-binding", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("owner", "reviewed-source", "successor-binding-sha256"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--external-inventory", type=Path)
    args = parser.parse_args()
    freezer = args.freezer.resolve(strict=True)
    root = args.owner_checkout.resolve(strict=True)
    templates = args.template_root.resolve(strict=True)
    inventory = args.source_inventory.resolve(strict=True)
    binding = args.successor_binding.resolve(strict=True)
    output = args.output.resolve()
    if output.exists() or output.is_relative_to(root) or output.is_relative_to(templates):
        raise ValueError("A fresh qualification directory outside source/templates is required.")
    freezer_raw = freezer.read_bytes()
    if digest(freezer_raw) != FREEZER_SHA256:
        raise ValueError("The reviewed freezer implementation changed.")
    binding_raw = binding.read_bytes()
    if digest(binding_raw) != args.successor_binding_sha256:
        raise ValueError("The original successful binding hash differs.")
    proof = json.loads(binding_raw)
    if (proof.get("status") != "SOURCE_BOUND"
            or proof.get("producer_commit") != args.owner
            or proof.get("composed_parent") != args.reviewed_source):
        raise ValueError("The genuine successful proof is not bound to the supplied O/S.")
    inventory_raw = inventory.read_bytes()
    external = args.external_inventory.resolve(strict=True) if args.external_inventory else None
    external_raw = external.read_bytes() if external else None
    output.mkdir(parents=True)
    report = {
        "schema": "resonance.current-dag-freezer-qualification/1",
        "status": "RUNNING",
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "owner": args.owner, "source": args.reviewed_source,
        "freezer_sha256": digest(freezer_raw),
        "original_binding_sha256": digest(binding_raw),
        "original_source_inventory_sha256": digest(inventory_raw),
        "original_external_inventory_sha256": digest(external_raw) if external else None,
        "positive": None, "negatives": [],
        "native_execution": "NOT_RUN", "owner_activation": "NOT_RUN",
        "consumer_activation": "NOT_RUN",
    }

    def invoke(name, source, proof_path, proof_sha, rejection=None):
        target = output / (name + "-source-expectations.json")
        command = [
            sys.executable, "-I", "-B", str(freezer), "freeze",
            "--template-root", str(templates), "--workflow-sha256", WORKFLOW_SHA256,
            "--owner-checkout", str(root), "--owner", args.owner,
            "--source-inventory", str(inventory),
            "--reviewed-source", source,
            "--successor-binding", str(proof_path),
            "--successor-binding-sha256", proof_sha,
            "--output", str(target),
        ]
        if external:
            command.extend(("--external-inventory", str(external)))
        write_new(output / (name + "-command.json"), json_bytes(command))
        started = datetime.now(timezone.utc).isoformat()
        try:
            process = subprocess.run(command, cwd=root, capture_output=True, timeout=600, check=False)
            code, stdout, stderr = process.returncode, process.stdout, process.stderr
            timeout = False
        except subprocess.TimeoutExpired as exc:
            code, stdout, stderr = None, exc.stdout or b"", exc.stderr or b""
            timeout = True
        write_new(output / (name + "-stdout.log"), stdout)
        write_new(output / (name + "-stderr.log"), stderr)
        accepted = (code == 0 and target.is_file()) if rejection is None else (
            code == 1 and not target.exists() and rejection.encode("utf-8") in stderr
        )
        return {
            "name": name, "started_at_utc": started,
            "completed_at_utc": datetime.now(timezone.utc).isoformat(),
            "returncode": code, "timeout": timeout, "output_created": target.exists(),
            "stdout_sha256": digest(stdout), "stderr_sha256": digest(stderr),
            "expected_rejection": rejection, "accepted": accepted,
        }

    try:
        positive = invoke("positive", args.reviewed_source, binding, digest(binding_raw))
        report["positive"] = positive
        if not positive["accepted"]:
            raise ValueError("The genuine positive freeze did not pass; no negative result is accepted.")
        frozen_raw = (output / "positive-source-expectations.json").read_bytes()
        frozen = json.loads(frozen_raw)
        expected = frozen["expectations"]
        expected_digest = digest(json.dumps(
            expected, ensure_ascii=True, sort_keys=True, separators=(",", ":")
        ).encode("ascii"))
        if (frozen["owner"]["commit"] != args.owner
                or frozen["owner"]["sole_parent"] != args.reviewed_source
                or frozen["product"]["commit"] != args.reviewed_source
                or frozen["expectations_sha256"] != expected_digest
                or any(frozen.get(k) is not None for k in ("run_id", "run_attempt", "workflow_id", "job_id"))):
            raise ValueError("The genuine frozen identity/digest or unbound producer invariant differs.")
        report["positive_frozen_sha256"] = digest(frozen_raw)
        report["positive_expectations_sha256"] = expected_digest

        cases = [
            ("wrong-source", different(args.reviewed_source, 40), binding, digest(binding_raw),
             "The explicit reviewed successor source differs."),
            ("wrong-proof-hash", args.reviewed_source, binding, different(digest(binding_raw), 64),
             "The reviewed successor binding proof changed."),
        ]
        mutations = []
        changed = copy.deepcopy(proof)
        changed["producer_commit"] = different(args.owner, 40)
        mutations.append(("wrong-producer", changed,
                          "The primary source-binding proof belongs to another O/S or outcome."))
        changed = copy.deepcopy(proof)
        path = next(p for p in sorted(changed["source_pins"])
                    if p.startswith("carr-library/src/carr_library/") and p.endswith(".py"))
        changed["source_pins"][path] = different(changed["source_pins"][path], 40)
        mutations.append(("wrong-source-pin", changed,
                          "The successful successor proof has stale source or allocation pins."))
        changed = copy.deepcopy(proof)
        changed["current_ordinary_allocation"]["source"]["current_count"] += 1
        mutations.append(("wrong-ordinary-allocation", changed,
                          "The successful successor proof has stale source or allocation pins."))
        changed = copy.deepcopy(proof)
        chain = changed["finite_source_successor"]["source_chain"]
        chain[0]["tree"] = different(chain[0]["tree"], 40)
        mutations.append(("wrong-finite-chain", changed,
                          "The successful proof does not retain its exact historical binding."))
        for name, changed, rejection in mutations:
            raw = json_bytes(changed)
            path = output / (name + "-NEGATIVE-MUTATED-PROOF.json")
            write_new(path, raw)
            cases.append((name, args.reviewed_source, path, digest(raw), rejection))
        for case in cases:
            result = invoke(*case)
            report["negatives"].append(result)
            if not result["accepted"]:
                raise ValueError("A negative case was not rejected by its intended guard: " + result["name"])
        if (freezer.read_bytes() != freezer_raw or binding.read_bytes() != binding_raw
                or inventory.read_bytes() != inventory_raw
                or (external and external.read_bytes() != external_raw)):
            raise ValueError("An original input changed during qualification.")
        report["status"] = "GENUINE_FREEZE_AND_SIX_NEGATIVE_GUARDS_PASS"
        report["negative_cases"] = len(report["negatives"])
        report["original_inputs_unchanged"] = True
    except Exception as exc:
        report["status"] = "FAIL"
        report["error"] = str(exc)
    finally:
        report["completed_at_utc"] = datetime.now(timezone.utc).isoformat()
        write_new(output / "qualification.json", json_bytes(report))
    print(json.dumps(report, ensure_ascii=True, sort_keys=True, indent=2))
    return 0 if report["status"] == "GENUINE_FREEZE_AND_SIX_NEGATIVE_GUARDS_PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
