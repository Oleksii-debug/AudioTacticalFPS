"""Negative boundaries for the final managed-runtime evidence gate.

Synthetic metadata never qualifies actual model inference or NVDA.
"""
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/prebuild_managed_gate.py"
SPEC = importlib.util.spec_from_file_location("prebuild_managed_gate_contract", SCRIPT)
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)


def successful_run():
    repository = dict(full_name=gate.REPOSITORY, id=gate.REPOSITORY_ID)
    return dict(id=gate.RUN_ID, run_attempt=gate.RUN_ATTEMPT,
                workflow_id=gate.WORKFLOW_ID, head_sha=gate.QUALIFIED_COMMIT,
                head_branch=gate.QUALIFIED_BRANCH, path=gate.WORKFLOW_PATH, event="push",
                repository=repository, head_repository=deepcopy(repository),
                status="completed", conclusion="success")


def successful_jobs():
    return dict(total_count=1, jobs=[
        dict(id=17, run_id=gate.RUN_ID, run_attempt=gate.RUN_ATTEMPT,
             head_sha=gate.QUALIFIED_COMMIT, head_branch=gate.QUALIFIED_BRANCH,
             name="managed-windows", status="completed", conclusion="success",
             steps=[dict(name=name, status="completed", conclusion="success")
                    for name in gate.REQUIRED_STEPS])])


def successful_artifacts():
    identity = dict(id=gate.RUN_ID, head_sha=gate.QUALIFIED_COMMIT,
                    head_branch=gate.QUALIFIED_BRANCH, repository_id=gate.REPOSITORY_ID,
                    head_repository_id=gate.REPOSITORY_ID)
    return dict(total_count=2, artifacts=[
        dict(id=index, name=name, size_in_bytes=100, expired=False,
             digest="sha256:" + str(index) * 64, workflow_run=deepcopy(identity),
             created_at="2026-12-03T00:00:00Z", expires_at="2026-12-17T00:00:00Z")
        for index, name in enumerate(sorted(gate.ARTIFACT_NAMES), 1)])


class ManagedPrebuildGateTests(unittest.TestCase):
    def test_exact_success_and_nonterminal_states_are_distinct(self):
        self.assertTrue(gate.validate_run(successful_run()))
        for status in ("queued", "in_progress", "waiting", "pending", "requested"):
            with self.subTest(status=status):
                self.assertFalse(gate.validate_run(
                    {**successful_run(), "status": status, "conclusion": None}))
        for conclusion in ("failure", "cancelled", "timed_out", "neutral", "skipped", None):
            with self.subTest(conclusion=conclusion), self.assertRaises(ValueError):
                gate.validate_run({**successful_run(), "conclusion": conclusion})

    def test_success_from_another_commit_run_attempt_workflow_or_repository_is_rejected(self):
        for key, value in dict(id=gate.RUN_ID + 1, run_attempt=2,
                               workflow_id=gate.WORKFLOW_ID + 1,
                               head_sha="0" * 40, head_branch="other", event="pull_request",
                               path="different.yml").items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                gate.validate_run({**successful_run(), key: value})
        for key in ("repository", "head_repository"):
            candidate = successful_run()
            candidate[key]["id"] += 1
            with self.subTest(key=key), self.assertRaises(ValueError):
                gate.validate_run(candidate)
        with self.assertRaises(ValueError):
            gate.validate_run({**successful_run(), "run_attempt": True})

    def test_every_real_step_including_the_64_row_audit_must_succeed_once(self):
        accepted = gate.validate_jobs(successful_jobs())
        self.assertEqual(accepted["required_steps"], list(gate.REQUIRED_STEPS))
        for index in range(len(gate.REQUIRED_STEPS)):
            for failure in ("failure", "skipped", "cancelled"):
                changed = successful_jobs()
                changed["jobs"][0]["steps"][index]["conclusion"] = failure
                with self.subTest(step=index, failure=failure), self.assertRaises(ValueError):
                    gate.validate_jobs(changed)
        for change in ("missing", "duplicate", "different_run", "different_attempt"):
            candidate = successful_jobs()
            if change == "missing":
                candidate["jobs"][0]["steps"].pop()
            elif change == "duplicate":
                candidate["jobs"][0]["steps"].append(deepcopy(candidate["jobs"][0]["steps"][0]))
            elif change == "different_run":
                candidate["jobs"][0]["run_id"] += 1
            else:
                candidate["jobs"][0]["run_attempt"] += 1
            with self.subTest(change=change), self.assertRaises(ValueError):
                gate.validate_jobs(candidate)

    def test_both_unexpired_hash_bound_original_artifacts_are_required(self):
        self.assertEqual(len(gate.validate_artifacts(successful_artifacts())), 2)
        for change in ("expired", "no_digest", "bad_digest", "wrong_source", "wrong_run",
                       "wrong_repository", "missing", "duplicate", "empty"):
            payload = successful_artifacts()
            item = payload["artifacts"][0]
            if change == "expired":
                item["expired"] = True
            elif change == "no_digest":
                item.pop("digest")
            elif change == "bad_digest":
                item["digest"] = "sha256:not-a-hash"
            elif change == "wrong_source":
                item["workflow_run"]["head_sha"] = "0" * 40
            elif change == "wrong_run":
                item["workflow_run"]["id"] += 1
            elif change == "wrong_repository":
                item["workflow_run"]["head_repository_id"] += 1
            elif change == "missing":
                payload["artifacts"].pop()
            elif change == "duplicate":
                payload["artifacts"][1] = deepcopy(item)
            else:
                item["size_in_bytes"] = 0
            with self.subTest(change=change), self.assertRaises(ValueError):
                gate.validate_artifacts(payload)

    def test_actual_bytes_and_paths_are_required_even_for_the_same_declared_commit(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            payload = b"exact source\n"
            expected = hashlib.sha1(b"blob " + str(len(payload)).encode() + b"\0" + payload,
                                    usedforsecurity=False).hexdigest()
            (root / "input.py").write_bytes(payload)
            self.assertEqual(gate.verify_file(root, "input.py", expected)["git_blob"], expected)
            (root / "input.py").write_bytes(payload.replace(b"exact", b"other"))
            with self.assertRaises(ValueError):
                gate.verify_file(root, "input.py", expected)
            for path in ("../outside.py", "/absolute.py", "C:/input.py", "folder\\input.py"):
                with self.subTest(path=path), self.assertRaises(ValueError):
                    gate.verify_file(root, path, expected)

    def test_source_tree_mismatch_fails_before_any_remote_request(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            source = "a" * 40
            with patch.object(gate, "git", side_effect=[source.encode() + b"\n", b"0" * 40 + b"\n"]), \
                    patch.object(gate, "api_json") as remote:
                with self.assertRaises(ValueError):
                    gate.run_gate(root, source, root / "receipt.json", "synthetic-token")
                remote.assert_not_called()
                self.assertFalse((root / "receipt.json").exists())

    def test_bounded_wait_and_failed_qualification_never_write_a_pass_receipt(self):
        queued = {**successful_run(), "status": "queued", "conclusion": None}
        failed = {**successful_run(), "conclusion": "failure"}
        for response, clock in ((queued, [0, gate.MAX_WAIT_SECONDS + 1]), (failed, [0])):
            with self.subTest(status=response["status"]), TemporaryDirectory() as temporary:
                output = Path(temporary) / "receipt.json"
                with patch.object(gate, "verify_checkout", return_value={"inventory": "exact"}), \
                        patch.object(gate, "api_json", return_value=response), \
                        patch.object(gate.time, "monotonic", side_effect=clock), \
                        patch.object(gate.time, "sleep") as sleep:
                    with self.assertRaises(ValueError):
                        gate.run_gate(Path(temporary), "a" * 40, output, "synthetic-token")
                    sleep.assert_not_called()
                    self.assertFalse(output.exists())

    def test_terminal_receipt_retains_exact_binding_and_quality_limitations(self):
        responses = [successful_run(), successful_jobs(), successful_artifacts(), successful_run()]
        with TemporaryDirectory() as temporary:
            output = Path(temporary) / "receipt.json"
            with patch.object(gate, "verify_checkout", return_value={"inventory": "exact"}) as verify, \
                    patch.object(gate, "api_json", side_effect=responses):
                report = gate.run_gate(Path(temporary), "a" * 40, output, "synthetic-token")
            self.assertEqual(verify.call_count, 2)
            self.assertEqual(json.loads(output.read_text()), report)
            self.assertEqual(report["qualification_run"], gate.RUN_ID)
            self.assertEqual(report["qualification_attempt"], 1)
            self.assertEqual(report["known_professional_quality"], "FAIL")
            self.assertEqual(report["human_nvda_acceptance"], "NOT_RUN")
            self.assertEqual(report["application_build"], "NOT_RUN_BY_THIS_GATE")

    def test_source_change_during_the_wait_rejects_the_terminal_result(self):
        responses = [successful_run(), successful_jobs(), successful_artifacts(), successful_run()]
        with TemporaryDirectory() as temporary:
            output = Path(temporary) / "receipt.json"
            with patch.object(gate, "verify_checkout", side_effect=[{"inventory": "before"}, {"inventory": "after"}]), \
                    patch.object(gate, "api_json", side_effect=responses):
                with self.assertRaises(ValueError):
                    gate.run_gate(Path(temporary), "a" * 40, output, "synthetic-token")
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
