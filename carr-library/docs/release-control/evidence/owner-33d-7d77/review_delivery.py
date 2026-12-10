"""Independently admit the existing Windows delivery's original artifact bytes.

Uses the already reviewed original-handoff ZIP reader and the committed product
admission/wheel verifier. This does not install, execute CMD, or run models.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import zipfile


APP = "33d3f8d62dc22b079b6f6fa43b8267791d51d94e"
CONTROLLER = "c2bdb06c13df32c47a40069d0a41684456df6760"
NATIVE_RUN = 48498095821
OWNER_RUN = 48498659710
BASE = "59d92dd721e6c7c7152bad87e57087c3a350e45f"


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def git(repo, *args):
    return subprocess.check_output(
        ["git", "--no-replace-objects", "-C", str(repo), *args], timeout=30
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repository", type=Path, required=True)
    parser.add_argument("--inputs", type=Path, required=True)
    args = parser.parse_args()
    root = args.inputs.resolve(strict=True)
    audit = load_module(Path(__file__).with_name("original_handoff_verifier.py"), "original_audit")
    expected_audit = git(args.repository, "show", "d8af36d5c06378eb1a1186c1d0e425daf51ead88:carr-library/scripts/audit_current_owner_handoff.py")
    assert Path(audit.__file__).read_bytes() == expected_audit
    admitted = {}
    originals = {}
    for kind, run_id, head, branch, workflow, job_id, mandatory_steps in (
        ("native", NATIVE_RUN, APP, "resonance/complete-product-20261210-440c", ".github/workflows/res14-owner-local-package.yml", 148985301447, range(1, 14)),
        ("owner", OWNER_RUN, CONTROLLER, "resonance/res14-owner-bootstrap-qualified-current-8780-440c-20261210", ".github/workflows/res14-owner-bootstrap.yml", 148987188298, range(1, 18)),
    ):
        run = json.loads((root / (kind + "-run.json")).read_bytes())
        jobs = json.loads((root / (kind + "-jobs.json")).read_bytes())["jobs"]
        artifact = json.loads((root / (kind + "-artifact.json")).read_bytes())
        assert run["id"] == run_id and run["head_sha"] == head
        assert run["head_branch"] == branch and run["path"] == workflow
        assert run["event"] == "push" and run["run_attempt"] == 1
        assert run["status"] == "completed" and run["conclusion"] == "success"
        assert run["repository"]["id"] == run["head_repository"]["id"] == 1341777614
        job = next(item for item in jobs if item["id"] == job_id)
        assert job["run_id"] == run_id and job["conclusion"] == "success"
        steps = {item["number"]: item for item in job["steps"]}
        assert all(steps[n]["status"] == "completed" and steps[n]["conclusion"] == "success" for n in mandatory_steps)
        assert artifact["workflow_run"]["id"] == run_id and artifact["workflow_run"]["head_sha"] == head
        assert artifact["expired"] is False
        raw = (root / (kind + "-original.zip")).read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        assert len(raw) == artifact["size_in_bytes"] and artifact["digest"] == "sha256:" + digest
        originals[kind] = audit.read_zip(raw)
        admitted[kind] = dict(run=run_id, job=job_id, source=head, artifact=artifact["id"], bytes=len(raw), sha256=digest, files=len(originals[kind]), all_member_crc="PASS")
    assert git(args.repository, "diff", "--name-only", BASE, APP).decode().splitlines() == [".github/workflows/res14-owner-local-package.yml"]
    owner = originals["owner"]
    proof_name = "bootstrap-results/bootstrap-qualification.json"
    proof = audit.decode(owner[proof_name])
    assert proof["status"] == "PASS" and proof["application_source_commit"] == APP
    assert proof["bootstrap_source_commit"] == CONTROLLER and proof["qualification_run"] == NATIVE_RUN
    inventory = proof["handoff_files"]
    assert len(inventory) == 12
    assert set(owner) == {"owner-package/" + name for name in inventory} | {proof_name}
    package = root / "verified-package"
    package.mkdir()
    for name, row in inventory.items():
        raw = owner["owner-package/" + name]
        assert len(raw) == row["bytes"] and hashlib.sha256(raw).hexdigest() == row["sha256"]
        if name in audit.SOURCE_FILES:
            assert raw == git(args.repository, "show", CONTROLLER + ":carr-library/packaging/" + name)
        with (package / name).open("xb") as stream:
            stream.write(raw)
    helper = load_module(package / "setup_owner.py", "committed_owner_admission")
    _, recipe, _, captured = helper._admit(package)
    assert recipe["source_commit"] == APP and recipe["bootstrap_source_commit"] == CONTROLLER
    assert recipe["third_party_payloads"] == "OWNER_LOCAL_DOWNLOAD_ONLY"
    assert recipe["signed_release"] == "NOT_CLAIMED"
    wheel = recipe["application_wheel"]
    for name in (*audit.PROOFS, wheel):
        assert captured[name] == audit.unique_basename(originals["native"], name)
    verifier_path = args.repository / "carr-library/packaging/source_wheel.py"
    assert verifier_path.read_bytes() == git(args.repository, "show", APP + ":carr-library/packaging/source_wheel.py")
    verifier = load_module(verifier_path, "committed_wheel_verifier")
    wheel_review = verifier.verify_application_wheel(package / wheel, args.repository, APP)
    assert wheel_review["source_tree"] == recipe["source_tree"]
    assert wheel_review["wheel_sha256"] == inventory[wheel]["sha256"]
    flat = root / "Resonance_Windows_20261210_app_33d3f8d6.zip"
    with zipfile.ZipFile(flat, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(inventory):
            archive.write(package / name, name)
    copied = audit.read_zip(flat.read_bytes())
    assert set(copied) == set(inventory)
    assert all(copied[name] == owner["owner-package/" + name] for name in inventory)
    report = dict(schema=1, status="PASS", source=APP, controller=CONTROLLER, receiver=BASE,
        original_artifacts=admitted, exact_original_owner_inventory="PASS", exact_12_file_flat_copy="PASS",
        original_helpers_match_git="PASS", actual_product_admission="PASS", canonical_wheel_source=wheel_review,
        identical_native_prerequisite_proofs="PASS", qualification=proof,
        flat_archive=dict(name=flat.name, bytes=flat.stat().st_size, sha256=hashlib.sha256(flat.read_bytes()).hexdigest()),
        rebuilt_application=False, repeated_installation=False, third_party_handoff="NONE",
        physical_listening="NOT_RUN", manual_nvda="NOT_RUN", signed_release="NOT_CLAIMED", whole_plan_closure="NOT_CLAIMED")
    (root / "independent-delivery-review.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("status", "source", "controller", "flat_archive")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
