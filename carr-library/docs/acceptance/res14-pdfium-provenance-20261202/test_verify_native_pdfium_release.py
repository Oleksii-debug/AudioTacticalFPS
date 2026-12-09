from copy import deepcopy
from hashlib import sha1
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import verify_native_pdfium_release as v


class ReleaseIdentityTests(unittest.TestCase):
    def setUp(self):
        self.release = dict(id=v.RELEASE_ID, tag_name=v.TAG, target_commitish=v.BUILDER_SHA, draft=False,
                            assets=[dict(id=v.ASSET_ID, name=v.ASSET_NAME, size=v.ASSET_BYTES,
                                         digest="sha256:" + v.ARCHIVE_SHA256, state="uploaded")])
        self.run = dict(id=v.RUN_ID, head_sha=v.BUILDER_SHA, run_attempt=v.ATTEMPT, status="completed", conclusion="success")
        self.jobs = dict(total_count=len(v.JOBS), jobs=[dict(id=job_id, run_id=v.RUN_ID, run_attempt=v.ATTEMPT,
                         head_sha=v.BUILDER_SHA, name=name, status="completed", conclusion="success",
                         steps=[dict(name=step, status="completed", conclusion="success", number=i+1)
                                for i, step in enumerate(steps)]) for job_id, (name, steps) in v.JOBS.items()])
        self.collector = b"synthetic collector fixture\n"
        blob = sha1(b"blob " + str(len(self.collector)).encode("ascii") + b"\0" + self.collector).hexdigest()
        p = patch.object(v, "COLLECTOR_BLOB", blob)
        p.start()
        self.addCleanup(p.stop)

    def check(self):
        return v.verify(self.release, self.run, self.jobs, self.collector)

    def test_exact_metadata_is_not_clearance(self):
        report = self.check()
        self.assertEqual(report["release_metadata"], "MATCH")
        self.assertEqual(report["native_dependency_graph"], "NOT_ESTABLISHED")
        self.assertEqual(report["signed_attestation"], "NOT_RUN")
        self.assertEqual(report["redistribution_clearance"], "NOT_ESTABLISHED")

    def test_release_revision(self):
        self.release["target_commitish"] = "0" * 40
        with self.assertRaises(ValueError): self.check()

    def test_release_draft(self):
        self.release["draft"] = True
        with self.assertRaises(ValueError): self.check()

    def test_asset_hash(self):
        self.release["assets"][0]["digest"] = "sha256:" + "0" * 64
        with self.assertRaises(ValueError): self.check()

    def test_asset_size(self):
        self.release["assets"][0]["size"] += 1
        with self.assertRaises(ValueError): self.check()

    def test_duplicate_asset(self):
        self.release["assets"].append(deepcopy(self.release["assets"][0]))
        with self.assertRaises(ValueError): self.check()

    def test_run_attempt(self):
        self.run["run_attempt"] = 1
        with self.assertRaises(ValueError): self.check()

    def test_incomplete_jobs(self):
        self.jobs["total_count"] += 1
        with self.assertRaises(ValueError): self.check()

    def test_v8_job_substitution(self):
        self.jobs["jobs"][0]["name"] = "Windows x64 V8 / Build"
        with self.assertRaises(ValueError): self.check()

    def test_failed_license_step(self):
        next(s for s in self.jobs["jobs"][0]["steps"] if s["name"] == "Collect licenses")["conclusion"] = "failure"
        with self.assertRaises(ValueError): self.check()

    def test_duplicate_step(self):
        self.jobs["jobs"][0]["steps"].append(deepcopy(self.jobs["jobs"][0]["steps"][0]))
        with self.assertRaises(ValueError): self.check()

    def test_step_order(self):
        self.jobs["jobs"][0]["steps"][0]["number"] = 99
        with self.assertRaises(ValueError): self.check()

    def test_collector_substitution(self):
        self.collector += b"changed"
        with self.assertRaises(ValueError): self.check()

    def test_duplicate_json_key(self):
        with TemporaryDirectory() as d:
            p = Path(d) / "input.json"
            p.write_bytes(b'{"id":1,"id":2}')
            with self.assertRaises(ValueError): v.read_json(p)


if __name__ == "__main__":
    unittest.main()
