"""Bind gh's successful verification receipt to the exact selected subject/run.

This checks receipt consistency, not signatures. Run gh attestation verify first.
"""
import argparse
import base64
import json
from hashlib import sha256
from pathlib import Path
import re

from verify_native_pdfium_release import (
    ARCHIVE_SHA256, ASSET_NAME, ASSET_BYTES, BUILDER_SHA, RUN_ID, ATTEMPT,
    read_bytes, read_json, require,
)

REPO = "https://github.com/bblanchon/pdfium-binaries"
WORKFLOW = REPO + "/.github/workflows/build-all.yml@refs/heads/master"
INVOCATION = f"{REPO}/actions/runs/{RUN_ID}/attempts/{ATTEMPT}"


def verify_receipt(receipt):
    require(isinstance(receipt, list) and len(receipt) == 1, "ambiguous verification receipt")
    row = receipt[0]
    result = row["verificationResult"]
    certificate = result["signature"]["certificate"]
    for key, value in {
        "issuer": "https://token.actions.githubusercontent.com",
        "sourceRepositoryURI": REPO,
        "sourceRepositoryDigest": BUILDER_SHA,
        "buildSignerURI": WORKFLOW,
        "buildSignerDigest": BUILDER_SHA,
        "runnerEnvironment": "github-hosted",
        "runInvocationURI": INVOCATION,
    }.items():
        require(certificate.get(key) == value, "receipt certificate mismatch: " + key)
    envelope = row["attestation"]["bundle"]["dsseEnvelope"]
    require(envelope.get("payloadType") == "application/vnd.in-toto+json", "unexpected DSSE payload type")
    def strict_pairs(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "duplicate DSSE JSON key")
            result[key] = value
        return result
    def reject_constant(value):
        raise ValueError("non-finite DSSE JSON constant")
    statement = json.loads(base64.b64decode(envelope["payload"], validate=True),
                           object_pairs_hook=strict_pairs, parse_constant=reject_constant)
    require(statement == result["statement"], "DSSE and verified statement differ")
    require(statement.get("_type") == "https://in-toto.io/Statement/v1" and
            statement.get("predicateType") == "https://slsa.dev/provenance/v1", "unexpected statement type")
    predicate = statement["predicate"]
    require(predicate["runDetails"]["metadata"]["invocationId"] == INVOCATION and
            predicate["runDetails"]["builder"]["id"] == WORKFLOW, "statement run identity differs")
    dependencies = predicate["buildDefinition"]["resolvedDependencies"]
    require(isinstance(dependencies, list) and dependencies == [{
        "uri": "git+" + REPO + "@refs/heads/master", "digest": {"gitCommit": BUILDER_SHA},
    }], "unexpected builder dependency identity")
    subjects = statement["subject"]
    require(isinstance(subjects, list) and 0 < len(subjects) <= 256, "invalid subject inventory")
    inventory = {}
    for subject in subjects:
        name, digest = subject["name"], subject["digest"]["sha256"]
        require(isinstance(name, str) and name and name not in inventory, "duplicate/invalid subject name")
        require(isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest), "invalid subject digest")
        inventory[name] = digest
    require(inventory.get(ASSET_NAME) == ARCHIVE_SHA256, "selected signed subject differs")
    return inventory


def verify_negative(inventory, original, changed):
    require(len(original) == ASSET_BYTES and sha256(original).hexdigest() == ARCHIVE_SHA256,
            "original archive identity differs")
    require(changed == original + b"\0", "negative control is not the expected mutation")
    changed_digest = sha256(changed).hexdigest()
    require(changed_digest not in inventory.values(), "modified digest is a signed subject")
    return changed_digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--original", type=Path)
    parser.add_argument("--modified", type=Path)
    args = parser.parse_args()
    require((args.original is None) == (args.modified is None), "both controls are required")
    inventory = verify_receipt(read_json(args.receipt))
    report = {"receipt_consistency": "MATCH", "invocation": INVOCATION,
              "selected_subject": ASSET_NAME, "selected_sha256": ARCHIVE_SHA256,
              "signed_subject_count": len(inventory), "negative_digest": "NOT_RUN",
              "standalone_signature_verification": "NOT_RUN",
              "native_dependency_graph": "NOT_ESTABLISHED",
              "redistribution_clearance": "NOT_ESTABLISHED"}
    if args.original is not None:
        report["negative_digest"] = verify_negative(inventory, read_bytes(args.original, ASSET_BYTES),
                                                      read_bytes(args.modified, ASSET_BYTES + 1))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
