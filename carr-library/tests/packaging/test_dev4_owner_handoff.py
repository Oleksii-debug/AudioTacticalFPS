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
        "addon":{"original_files":10220},"moved":{"files":10225,"manifest_sha256":"b"*64},
        "archive":{"sha256":"a"*64}}
    qualification = {"status":"PASS","application_commit":q.APP,"application_tree":q.TREE,
        "qualification_commit":COMMIT,"core_python":"3.11.18","original_companion_python":"3.14.5",
        "selected_archive_sha256":"a"*64,"manifest_sha256":"b"*64,
        "original_files":10220,"ready_files":10225,"completed_cases":10,
        "model_overlay":"NONE","nvda_addon_launcher":"NOT_RUN"}
    for key in ("moved_before_registration","registered_profile_reopened","cancellation_after_pcm",
                "recovery","owned_processes_settled","firewall_cleanup","dev4_compatibility_execution"):
        qualification[key] = "PASS"
    owner = {"status":"PASS","actual_dev4_compatibility_execution":"PASS","completed_cases":10}
    installed = {"commit":q.APP,"tree":q.TREE,"installed_python_files":475,
                 "installed_wheel_members":563,"wheel_archive_members":564}
    consumer = {"status":"PASS","actual_dev4_compatibility_execution":"PASS","completed_cases":10,
        "selected_profiles":3,"original_dev4_assets_only":True,"model_overlay":"NONE","nvda_addon_launcher":"NOT_RUN",
        "installed_before":copy.deepcopy(installed),"installed_after":copy.deepcopy(installed),
        "delivery_before":{"sha256":"a"*64},"delivery_after":{"sha256":"a"*64}}
    for key in ("registered_profile_reopened","outbound_negative_control","cancellation_after_pcm",
                "cancelled_output_absent","recovery","complete_runtime_identity","owned_processes_settled"):
        consumer[key] = True
    proof = {"status":"PASS","source_commit":q.APP,"source_tree":q.TREE}
    compatibility = {"execution_mode":q.EXECUTION_MODE,
        "status":"EXACT_ADDITIONAL_COMPANION_BOUND","source_git_blob":q.COMPANION_BLOB,
        "source_sha256":q.COMPANION_SHA256,"verification":"GetDllDirectoryW_buffer_value",
        "settings_changed":["worker"],"original_file_bytes_unchanged":True,"model_weights_changed":False}
    for record in (prepared,qualification,owner,consumer):
        record["execution_mode"] = q.EXECUTION_MODE
        record["runtime_compatibility"] = copy.deepcopy(compatibility)
    return [prepared,qualification,owner,consumer,proof]


class OriginalHandoffContracts(unittest.TestCase):
    def test_complete_same_candidate_matrix_is_admitted(self):
        self.assertTrue(q.admit(*records(),COMMIT))

    def test_each_stage_requires_explicit_changed_execution_attribution(self):
        for index in (0,1,2,3):
            for value in (None,"ORIGINAL_UNCHANGED",""):
                values = records()
                if value is None:
                    values[index].pop("execution_mode")
                else:
                    values[index]["execution_mode"] = value
                with self.subTest(index=index,value=value), self.assertRaises(ValueError):
                    q.admit(*values,COMMIT)

    def test_companion_identity_cannot_be_changed_in_all_receipts_together(self):
        for field,value in (("source_git_blob","0"*40),("source_sha256","0"*64),
                            ("verification","capacity_only"),("settings_changed",[]),
                            ("original_file_bytes_unchanged",False),("model_weights_changed",True)):
            values = records()
            for record in values[:4]:
                record["runtime_compatibility"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                q.admit(*values,COMMIT)

    def test_missing_or_divergent_companion_receipt_is_refused(self):
        for index in (0,1,2,3):
            for missing in (True,False):
                values = records()
                if missing:
                    values[index].pop("runtime_compatibility")
                else:
                    values[index]["runtime_compatibility"]["unexpected"] = "changed"
                with self.subTest(index=index,missing=missing), self.assertRaises(ValueError):
                    q.admit(*values,COMMIT)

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
                    "recovery","owned_processes_settled","firewall_cleanup","dev4_compatibility_execution"):
            values = records()
            values[1][key] = "NOT_RUN"
            with self.subTest(key=key), self.assertRaises(ValueError):
                q.admit(*values,COMMIT)

    def test_original_candidate_and_archive_identity_cannot_be_substituted(self):
        mutations = [(0,"qualification_commit","0"*40),(0,"python_resource_version","3.11.18"),
            (0,"model_overlay","changed"),(0,"original_file_bytes_unchanged",False),
            (1,"application_commit","0"*40),(1,"application_tree","0"*40),
            (1,"selected_archive_sha256","c"*64),(1,"manifest_sha256","c"*64),
            (1,"core_python","3.11.9"),(3,"original_dev4_assets_only",False)]
        for index,key,value in mutations:
            values = records()
            values[index][key] = value
            with self.subTest(index=index,key=key), self.assertRaises(ValueError):
                q.admit(*values,COMMIT)

    def test_exact_installed_archive_member_geometry_is_required(self):
        for field,value in (("installed_python_files",474),("installed_wheel_members",564),
                            ("wheel_archive_members",563),("commit","0"*40),("tree","0"*40)):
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
