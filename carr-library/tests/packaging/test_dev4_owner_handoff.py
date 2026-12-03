"""Refuse incomplete or misattributed private original-dev4 handoffs."""
import copy
import importlib.util
from pathlib import Path
import unittest

path = Path(__file__).resolve().parents[2]/"scripts/bind_dev4_owner_handoff.py"
spec = importlib.util.spec_from_file_location("dev4_handoff_contract",path)
q = importlib.util.module_from_spec(spec)
spec.loader.exec_module(q)
COMMIT = "1"*40


def records():
    prepared = {"status":"PACK_READY_FOR_INSTALLED_QUALIFICATION",
        "application":{"commit":q.APP,"tree":q.TREE},"qualification_commit":COMMIT,
        "original_file_bytes_unchanged":True,"original_prepared_and_extracted_paths_absent":True,
        "model_overlay":"NONE","nvda_addon_launcher":"NOT_RUN","python_resource_version":"3.14.5",
        "addon":{"original_files":10220},"moved":{"files":10224,"manifest_sha256":"b"*64},
        "archive":{"sha256":"a"*64}}
    qualification = {"status":"PASS","application_commit":q.APP,"application_tree":q.TREE,
        "qualification_commit":COMMIT,"core_python":"3.11.18","original_companion_python":"3.14.5",
        "selected_archive_sha256":"a"*64,"manifest_sha256":"b"*64,
        "original_files":10220,"ready_files":10224,"completed_cases":10,
        "model_overlay":"NONE","nvda_addon_launcher":"NOT_RUN"}
    for key in ("moved_before_registration","registered_profile_reopened","cancellation_after_pcm",
                "recovery","owned_processes_settled","firewall_cleanup","original_dev4_execution"):
        qualification[key] = "PASS"
    owner = {"status":"PASS","actual_original_dev4_execution":"PASS","completed_cases":10}
    installed = {"commit":q.APP,"tree":q.TREE,"installed_python_files":474,
                 "installed_wheel_members":562,"wheel_archive_members":563}
    consumer = {"status":"PASS","actual_original_dev4_execution":"PASS","completed_cases":10,
        "selected_profiles":3,"original_dev4_only":True,"model_overlay":"NONE","nvda_addon_launcher":"NOT_RUN",
        "installed_before":copy.deepcopy(installed),"installed_after":copy.deepcopy(installed),
        "delivery_before":{"sha256":"a"*64},"delivery_after":{"sha256":"a"*64}}
    for key in ("registered_profile_reopened","outbound_negative_control","cancellation_after_pcm",
                "cancelled_output_absent","recovery","complete_runtime_identity","owned_processes_settled"):
        consumer[key] = True
    proof = {"status":"PASS","source_commit":q.APP,"source_tree":q.TREE}
    return [prepared,qualification,owner,consumer,proof]


class OriginalHandoffContracts(unittest.TestCase):
    def test_complete_same_candidate_matrix_is_admitted(self):
        self.assertTrue(q.admit(*records(),COMMIT))

    def test_incomplete_or_excess_native_case_matrix_is_refused(self):
        for index in (1,2,3):
            for count in (0,9,11,"10",True):
                values = records()
                values[index]["completed_cases"] = count
                with self.subTest(index=index,count=count), self.assertRaises(ValueError):
                    q.admit(*values,COMMIT)

    def test_every_observed_consumer_milestone_is_required(self):
        for key in ("registered_profile_reopened","outbound_negative_control","cancellation_after_pcm",
                    "cancelled_output_absent","recovery","complete_runtime_identity","owned_processes_settled"):
            values = records()
            values[3][key] = False
            with self.subTest(key=key), self.assertRaises(ValueError):
                q.admit(*values,COMMIT)

    def test_every_outer_qualification_milestone_is_required(self):
        for key in ("moved_before_registration","registered_profile_reopened","cancellation_after_pcm",
                    "recovery","owned_processes_settled","firewall_cleanup","original_dev4_execution"):
            values = records()
            values[1][key] = "NOT_RUN"
            with self.subTest(key=key), self.assertRaises(ValueError):
                q.admit(*values,COMMIT)

    def test_original_candidate_and_archive_identity_cannot_be_substituted(self):
        mutations = [(0,"qualification_commit","0"*40),(0,"python_resource_version","3.11.18"),
            (0,"model_overlay","changed"),(0,"original_file_bytes_unchanged",False),
            (1,"application_commit","0"*40),(1,"application_tree","0"*40),
            (1,"selected_archive_sha256","c"*64),(1,"manifest_sha256","c"*64),
            (1,"core_python","3.11.9"),(3,"original_dev4_only",False)]
        for index,key,value in mutations:
            values = records()
            values[index][key] = value
            with self.subTest(index=index,key=key), self.assertRaises(ValueError):
                q.admit(*values,COMMIT)

    def test_exact_installed_archive_member_geometry_is_required(self):
        for field,value in (("installed_python_files",473),("installed_wheel_members",563),
                            ("wheel_archive_members",562),("commit","0"*40),("tree","0"*40)):
            values = records()
            for stage in ("installed_before","installed_after"):
                values[3][stage][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                q.admit(*values,COMMIT)

    def test_changed_runtime_after_native_workload_is_refused(self):
        for key in ("installed_after","delivery_after"):
            values = records()
            values[3][key]["unexpected"] = "changed"
            with self.subTest(key=key), self.assertRaises(ValueError):
                q.admit(*values,COMMIT)

    def test_missing_false_or_failed_firewall_cleanup_cannot_deliver(self):
        for value in (None,False,"FAIL"):
            values = records()
            if value is None:
                values[1].pop("firewall_cleanup")
            else:
                values[1]["firewall_cleanup"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                q.admit(*values,COMMIT)

    def test_failed_owner_cleanup_or_final_proof_cannot_deliver_child_pass(self):
        for index in (1,2,3,4):
            values = records()
            values[index]["status"] = "FAIL"
            with self.subTest(index=index), self.assertRaises(ValueError):
                q.admit(*values,COMMIT)


if __name__ == "__main__":
    unittest.main()
