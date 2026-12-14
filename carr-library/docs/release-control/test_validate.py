"""Synthetic structural contracts; these do not attest product acceptance."""
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

ROOT=Path(__file__).parent
spec=importlib.util.spec_from_file_location("control_under_test",ROOT/"validate.py")
control=importlib.util.module_from_spec(spec)
spec.loader.exec_module(control)
SHA="a"*40
URL="https://example.invalid/synthetic-proof-not-product-evidence"


class OriginalPlanCompletion(unittest.TestCase):
    def setUp(self):
        temporary=TemporaryDirectory(prefix="original-plan-validator-")
        self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name)
        (self.root/"state").mkdir()
        self.write("GATES.json",json.loads((ROOT/"GATES.json").read_text(encoding="utf-8")))
        for n in range(1,19):
            self.write(f"state/D{n:02d}.json",{"direction":n,"states":[{
                "id":f"D{n:02d}-{c}","status":"DONE","candidate_sha":SHA,
                "evidence_urls":[URL],"verified_scope":"Synthetic validator fixture","blocker":None,
            } for c in "ABC"]})
        self.release={"candidate_sha":SHA,"candidate_evidence_urls":[URL],
            "accepted_directions":[self.accept(n) for n in (14,15)],
            "routes":{name:{"status":"OPEN"} for name in
                      ("script_to_restored_scene","document_to_restored_citation")},
            "release_status":"IN_PROGRESS","release_evidence_urls":[]}

    def write(self,name,value):
        (self.root/name).write_text(json.dumps(value),encoding="utf-8")

    def accept(self,n):
        return {"direction":n,"candidate_sha":SHA,"evidence_urls":[URL],
                "verified_scope":"Synthetic accepted-direction fixture"}

    def scope(self,status="DONE"):
        return {"status":status,"remaining":[] if status=="DONE" else ["Required original feature"],
            "source_urls":[URL],"candidate_sha":SHA,"evidence_urls":[URL],
            "verified_scope":"Synthetic original-scope fixture"}

    def validate(self):
        self.write("RELEASE.json",self.release)
        return control.validate(self.root)

    def plans(self):
        _,_,accepted,byplan,release,_,_=self.validate()
        return control.complete_plans(accepted,byplan,release)

    def test_existing_format_without_additional_original_scope_is_compatible(self):
        self.assertEqual(self.plans(),{7})

    def test_six_done_ceus_do_not_complete_recorded_original_requirements(self):
        self.release["original_plan_requirements"]={"7":self.scope("IN_PROGRESS")}
        counts,recorded,accepted,*_=self.validate()
        self.assertEqual(counts["DONE"],54)
        self.assertTrue({14,15}<=recorded)
        self.assertEqual(accepted,{14,15})
        self.assertEqual(self.plans(),set())

    def test_open_or_blocked_original_requirements_also_prevent_full_plan_done(self):
        for status in ("OPEN","BLOCKED"):
            with self.subTest(status=status):
                self.release["original_plan_requirements"]={"7":self.scope(status)}
                self.assertEqual(self.plans(),set())

    def test_exact_complete_original_scope_allows_full_plan_acceptance(self):
        self.release["original_plan_requirements"]={"7":self.scope()}
        self.assertEqual(self.plans(),{7})

    def test_done_requires_exact_candidate_evidence_scope_and_no_remaining_work(self):
        changes=({"candidate_sha":"b"*40},{"evidence_urls":[]},
                 {"remaining":["Required feature"]},{"verified_scope":""})
        for change in changes:
            with self.subTest(change=change):
                scope=self.scope();scope.update(change)
                self.release["original_plan_requirements"]={"7":scope}
                with self.assertRaisesRegex(ValueError,"DONE lacks original-scope"):
                    self.validate()

    def test_original_source_urls_cannot_substitute_for_implementation_evidence(self):
        scope=self.scope();del scope["evidence_urls"]
        self.release["original_plan_requirements"]={"7":scope}
        with self.assertRaisesRegex(ValueError,"DONE lacks original-scope"):
            self.validate()

    def test_invalid_original_requirement_shape_status_or_plan_is_rejected(self):
        for value in ([],{"9":self.scope()},{"7":[]},{"7":self.scope("UNKNOWN")}):
            with self.subTest(value=value):
                self.release["original_plan_requirements"]=value
                with self.assertRaises(ValueError):
                    self.validate()

    def test_original_requirements_require_sources_and_explicit_remaining_list(self):
        for change in ({"source_urls":[]},{"remaining":None},{"remaining":"Required"},{"remaining":[""]}):
            with self.subTest(change=change):
                scope=self.scope("IN_PROGRESS");scope.update(change)
                self.release["original_plan_requirements"]={"7":scope}
                with self.assertRaises(ValueError):
                    self.validate()

    def test_release_done_cannot_bypass_unfinished_original_plan(self):
        self.release["accepted_directions"]=[self.accept(n) for n in range(1,19)]
        self.release["routes"]={name:self.scope() for name in self.release["routes"]}
        self.release.update(release_status="DONE",release_evidence_urls=[URL],
            original_plan_requirements={"7":self.scope("IN_PROGRESS")})
        with self.assertRaisesRegex(ValueError,"unfinished original plan requirements"):
            self.validate()

    def test_exact_full_original_scope_preserves_all_other_plan_mappings(self):
        self.release["accepted_directions"]=[self.accept(n) for n in range(1,19)]
        self.release["original_plan_requirements"]={"7":self.scope()}
        self.assertEqual(self.plans(),set(range(1,9)))

    def test_done_ceu_requires_nonblank_text_scope(self):
        name="state/D14.json"
        document=json.loads((self.root/name).read_text(encoding="utf-8"))
        row=document["states"][0]
        for value in (None,""," \t\n ",True,1,["claimed"],{"scope":"claimed"}):
            with self.subTest(value=value):
                row["verified_scope"]=value
                self.write(name,document)
                with self.assertRaisesRegex(ValueError,"DONE without exact proof fields"):
                    self.validate()
        del row["verified_scope"]
        self.write(name,document)
        with self.assertRaisesRegex(ValueError,"DONE without exact proof fields"):
            self.validate()

    def test_done_original_plan_requires_nonblank_text_scope(self):
        row=self.scope()
        self.release["original_plan_requirements"]={"7":row}
        for value in (None,""," \t\n ",True,1,["claimed"],{"scope":"claimed"}):
            with self.subTest(value=value):
                row["verified_scope"]=value
                with self.assertRaisesRegex(ValueError,"DONE lacks original-scope"):
                    self.validate()
        del row["verified_scope"]
        with self.assertRaisesRegex(ValueError,"DONE lacks original-scope"):
            self.validate()

    def test_accepted_direction_requires_nonblank_text_scope(self):
        row=self.release["accepted_directions"][0]
        for value in (None,""," \t\n ",True,1,["claimed"],{"scope":"claimed"}):
            with self.subTest(value=value):
                row["verified_scope"]=value
                with self.assertRaisesRegex(ValueError,"unsupported common-candidate acceptance"):
                    self.validate()
        del row["verified_scope"]
        with self.assertRaisesRegex(ValueError,"unsupported common-candidate acceptance"):
            self.validate()

    def test_checked_out_control_snapshot_remains_structurally_valid(self):
        counts,recorded,accepted,byplan,release,states,_=control.validate(ROOT)
        self.assertEqual(sum(counts.values()),54)
        self.assertTrue(accepted<=recorded)
        complete=control.complete_plans(accepted,byplan,release)
        for plan,scope in release.get("original_plan_requirements",{}).items():
            if scope["status"]!="DONE":
                self.assertNotIn(int(plan),complete)


if __name__=="__main__":
    unittest.main()
