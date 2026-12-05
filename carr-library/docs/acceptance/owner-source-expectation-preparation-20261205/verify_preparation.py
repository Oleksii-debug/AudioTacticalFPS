"""Bounded utility checks only; synthetic bindings never leave a temporary dir.

No producer, workflow, application, package, native process or test suite is run.
This does not qualify any actual owner run. Real source evidence is read only.
"""
import ast
from copy import deepcopy
from datetime import datetime
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile


ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("consumer_binding_preparation", ROOT / "prepare_consumer_binding.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
TEMPLATE = Path("/workspace/scratch/40ce2d5a1198/nvda-installed-pcm-consumer/control")
WORKFLOW_SHA = "d67a5102644193b2101153ccc11d29e063657ea64b70f4f3408f8a08ddba9ac0"


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def main():
    checks = []
    originals, helper = module.templates(TEMPLATE, WORKFLOW_SHA)
    checks.append("actual_new_PCM_template_is_pinned_and_unbound")
    try:
        module.templates(TEMPLATE, "0" * 64)
    except ValueError:
        checks.append("wrong_workflow_pin_rejected")
    else:
        raise AssertionError("Wrong template pin accepted")

    # This fixture is deliberately synthetic. It checks the local renderer's
    # exact data transformation and re-admission failures, not actual provenance.
    profile = dict(helper["PROFILE"], source_commit="1" * 40, source_tree="2" * 40,
                   run_id=101, run_attempt=1, workflow_id=202, job_id=303)
    selected = list(helper["RETAINED_MODULES"])
    contracts = list(helper["MANDATORY_CONTRACT_MODULES"]) + list(helper["EXACT_SCRIPT_CONTRACT_MODULES"])
    gate = lambda name: {"step_name": name, "step_sha256": "a" * 64,
                         "command_sha256": "b" * 64, "selectors": contracts}
    expected = {
        "source_commit": profile["source_commit"], "source_tree": profile["source_tree"],
        "controller_blob": "3" * 40, "driver_blob": "4" * 40,
        "collection_sha256": "5" * 64, "nodeids_sha256": "6" * 64,
        "collected": len(selected), "production_files": 3, "production_python_files": 2,
        "runtime_python_files": 2, "wheel_payload_files": 3, "locked_dependencies": 1,
        "modules": {name: {"blob": "7" * 40, "case_count": 1, "nodeids_sha256": "8" * 64}
                    for name in selected},
        "subsets": {key: {"modules": [selected[0]], "case_count": 1, "nodeids_sha256": "9" * 64}
                    for key in helper["SUBSETS"]},
        "paired_contracts": {"workflow_blob": "a" * 40,
                             "module_blobs": {name: "b" * 40 for name in contracts},
                             "gates": {"source": gate("Synthetic source contracts"),
                                       "installed": gate("Synthetic installed contracts")}},
    }
    helper["SOURCE_EXPECTATIONS"] = expected
    helper["source_expectations"](profile)
    run = {"id": 101, "workflow_id": 202, "head_sha": profile["source_commit"],
           "head_branch": profile["branch"], "path": profile["workflow_path"],
           "event": "push", "run_attempt": 1, "status": "completed", "conclusion": "success"}
    jobs = {"total_count": 1, "jobs": [{
        "id": 303, "run_id": 101, "head_sha": profile["source_commit"], "name": profile["job_name"],
        "status": "completed", "conclusion": "success", "runner_id": 404,
        "completed_at": "2000-01-01T00:01:00Z",
        "steps": [{"name": name, "status": "completed", "conclusion": "success"}
                  for name in ("Synthetic source contracts", "Synthetic installed contracts")],
    }]}
    artifacts = {"total_count": 1, "artifacts": [{
        "id": 505, "name": "Resonance-owner-install-evidence-" + profile["source_commit"],
        "expired": False, "size_in_bytes": 1, "digest": "sha256:" + "c" * 64,
        "workflow_run": {"id": 101, "head_sha": profile["source_commit"]},
    }]}
    frozen = {
        "schema": module.FROZEN_SCHEMA, "status": "SOURCE_EXPECTATIONS_FROZEN_PRODUCER_IDS_UNBOUND",
        "frozen_at_utc": "2000-01-01T00:00:00+00:00",
        "owner_success_receipts_used": False,
        "run_id": None, "run_attempt": None, "workflow_id": None, "job_id": None,
        "owner": {"commit": profile["source_commit"], "tree": profile["source_tree"]},
        "template_files": {name: module.identity(raw) for name, raw in originals.items()},
        "expectations": expected, "expectations_sha256": helper["expectations_digest"](expected),
    }
    # A separately reviewed workflow-only template may evolve after the source
    # freeze without regenerating expectations from later success receipts.
    frozen["template_files"][module.WORKFLOW] = {
        "bytes": 1, "sha256": "d" * 64, "git_blob": "e" * 40}

    with tempfile.TemporaryDirectory(prefix="utility-check-", dir=ROOT) as folder:
        root = Path(folder)
        frozen_file, admission_file = root / "synthetic-frozen.json", root / "synthetic-admission.json"
        def inputs(frozen_value=None, run_value=None, jobs_value=None, artifacts_value=None):
            f = deepcopy(frozen if frozen_value is None else frozen_value)
            rows = [run if run_value is None else run_value, jobs if jobs_value is None else jobs_value,
                    artifacts if artifacts_value is None else artifacts_value]
            originals_meta = {}
            for name, row in zip(module.API_FILES, rows):
                raw = encoded(row)
                (root / name).write_bytes(raw)
                originals_meta[name] = helper["identity"](raw)
            admission = {
                "schema": 1, "status": "EXACT_SUCCESSFUL_OWNER_PRODUCER", "binding": profile,
                "owner_job": helper["admit_run"](run, jobs, profile),
                "artifact": helper["admit_artifact"](artifacts, profile),
                "original_api_metadata": originals_meta,
            }
            frozen_file.write_bytes(encoded(f))
            admission_file.write_bytes(encoded(admission))
            return module.sha(frozen_file.read_bytes())

        digest = inputs()
        rendered, report = module.render(frozen_file, digest, admission_file, root, originals, helper)
        assert set(rendered) == {module.HELPER, module.WORKFLOW}
        assert all(row["exact_inverse"] for row in report["files"])
        assert report["all_helper_functions_unchanged"]
        assert report["freeze_template_files"][module.WORKFLOW] != report["render_template_files"][module.WORKFLOW]
        assert module.value_of(rendered[module.HELPER], "PROFILE") == profile
        assert module.value_of(rendered[module.HELPER], "SOURCE_EXPECTATIONS") == expected
        assert report["expectations_sha256"] == helper["expectations_digest"](expected)
        checks.append("synthetic_data_render_exact_two_controls_inverse_and_unchanged_functions")
        checks.append("reviewed_workflow_only_update_keeps_original_source_freeze")
        checks.append("profile_and_expectations_do_not_take_counts_from_run_metadata")
        # The rendered bytes stay in memory and are never published or written.
        del rendered

        def rejected(name, change, wrong_hash=False):
            digest = inputs(**change)
            try:
                module.render(frozen_file, "0" * 64 if wrong_hash else digest,
                              admission_file, root, originals, helper)
            except (ValueError, KeyError, TypeError):
                checks.append(name)
            else:
                raise AssertionError("Unsafe synthetic input accepted: " + name)

        rejected("wrong_frozen_file_hash_rejected", {}, wrong_hash=True)
        altered = deepcopy(frozen)
        altered["expectations_sha256"] = "0" * 64
        rejected("changed_source_expectation_digest_rejected", {"frozen_value": altered})
        altered = deepcopy(frozen)
        altered["frozen_at_utc"] = "2000-01-01T00:02:00+00:00"
        rejected("post_success_freeze_rejected", {"frozen_value": altered})
        altered = deepcopy(run)
        altered["head_sha"] = "f" * 40
        rejected("different_producer_run_head_rejected", {"run_value": altered})
        altered = deepcopy(jobs)
        altered["jobs"][0]["steps"][1]["conclusion"] = "skipped"
        rejected("skipped_paired_owner_gate_rejected", {"jobs_value": altered})
        altered = deepcopy(artifacts)
        altered["artifacts"][0]["workflow_run"]["head_sha"] = "f" * 40
        rejected("different_artifact_head_rejected", {"artifacts_value": altered})
        altered = deepcopy(jobs)
        altered["jobs"][0]["id"] += 1
        rejected("different_actual_owner_job_rejected", {"jobs_value": altered})
        inputs()
        (root / module.API_FILES[0]).write_bytes(encoded(dict(run, run_attempt=2)))
        try:
            module.render(frozen_file, module.sha(frozen_file.read_bytes()), admission_file,
                          root, originals, helper)
        except ValueError:
            checks.append("changed_original_API_bytes_rejected")
        else:
            raise AssertionError("Changed original API bytes accepted")

    report = {
        "schema": "consumer-freezer-preparation-checks/1",
        "status": "PREPARATION_UTILITY_CHECKS_ONLY",
        "checks": checks, "check_count": len(checks),
        "utility_sha256": module.sha((ROOT / "prepare_consumer_binding.py").read_bytes()),
        "verifier_sha256": module.sha(Path(__file__).read_bytes()),
        "actual_owner_freeze": "NOT_RUN_NO_REVIEWED_O_YET",
        "synthetic_outputs": "IN_MEMORY_ONLY_TEMPORARY_INPUTS_REMOVED",
        "producer_bound": False, "application_execution": "NOT_RUN", "native_execution": "NOT_RUN",
        "remote_mutation": "NOT_RUN", "activation": "NOT_RUN",
    }
    (ROOT / "preparation-check-review.json").write_bytes(encoded(report))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
