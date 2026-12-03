"""Public byte-preservation and refusal contracts for the original dev4 owner pack."""
import copy
import hashlib
import importlib.util
import os
from pathlib import Path
import tempfile
import time
import unittest
import zipfile

PATH = Path(__file__).resolve().parents[2] / "scripts/prepare_dev4_owner_pack.py"
spec = importlib.util.spec_from_file_location("dev4_pack_contract", PATH)
q = importlib.util.module_from_spec(spec)
spec.loader.exec_module(q)


class OwnerPackContracts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.source = self.root / "source"
        self.source.mkdir()
        (self.source / "runtime").mkdir()
        (self.source / "runtime/original.bin").write_bytes(bytes(range(256)) * 31)
        (self.source / "довідка.txt").write_bytes("Незмінені оригінальні байти.\r\n".encode("utf-8"))
        self.deadline = time.monotonic() + 30
        self.expected = q.inventory(self.source, self.deadline)

    def tearDown(self):
        self.tmp.cleanup()

    def archive(self, name="pack.zip", rows=None, compression=zipfile.ZIP_DEFLATED):
        target = self.root / name
        with zipfile.ZipFile(target, "x", compression=compression) as archive:
            for relative, raw in (rows or [(name, (self.source / name).read_bytes()) for name in self.expected]):
                archive.writestr(relative, raw)
        return target

    def review_inputs(self):
        original_files = {f"runtime/file-{index}.bin":{"bytes":1,"sha256":"a"*64}
                          for index in range(q.full.ADDON_MEMBERS)}
        candidate = {"engine":"dordiai-voices","license_accepted":True,"trusted_weights":False,
            "files":{name:pin["sha256"] for name,pin in original_files.items()},
            "settings":{"python":"runtime/file-0.bin","nested":{"route":"original"}},
            "personal_noncommercial":True}
        observed = {"candidate_manifest_sha256":hashlib.sha256(q.base.encoded(candidate)).hexdigest(),
            "candidate_required_files":q.full.ADDON_MEMBERS,"candidate_all_required_file_hashes_match":True,
            "candidate_settings":copy.deepcopy(candidate["settings"])}
        return candidate, observed, original_files

    def test_runtime_review_requires_explicit_existing_owner_authorization(self):
        candidate, observed, originals = self.review_inputs()
        for flag in (False,None,1,"true"):
            with self.subTest(flag=flag), self.assertRaises(q.Refused):
                q.reviewed_original_manifest(candidate,observed,originals,authorize_execution=flag)
        with self.assertRaises(q.Refused):
            q.reviewed_original_manifest(candidate,observed,originals)

    def test_review_changes_only_generated_trust_flag_and_never_originals(self):
        for omitted in (False,True):
            candidate, observed, originals = self.review_inputs()
            if omitted:
                candidate.pop("trusted_weights")
                observed["candidate_manifest_sha256"] = hashlib.sha256(q.base.encoded(candidate)).hexdigest()
            input_path = self.root / ("sidecar-missing.json" if omitted else "sidecar-false.json")
            original_bytes = (q.json.dumps(candidate,ensure_ascii=True,separators=(", ",": ")) + "\r\n").encode("utf-8")
            input_path.write_bytes(original_bytes)
            candidate = q.json.loads(input_path.read_bytes())
            before = copy.deepcopy((candidate,observed,originals))
            reviewed, receipt = q.reviewed_original_manifest(candidate,observed,originals,
                                                             authorize_execution=True)
            self.assertEqual((candidate,observed,originals),before)
            self.assertTrue(reviewed["trusted_weights"])
            generated = q.extend_manifest(reviewed,{"START_VOICES_UK.txt":"b"*64})
            output_path = self.root / ("generated-missing.json" if omitted else "generated-false.json")
            output_path.write_bytes(q.base.encoded(generated))
            self.assertEqual(input_path.read_bytes(),original_bytes)
            self.assertTrue(q.json.loads(output_path.read_bytes())["trusted_weights"])
            self.assertEqual({key:value for key,value in reviewed.items() if key != "trusted_weights"},
                             {key:value for key,value in candidate.items() if key != "trusted_weights"})
            self.assertEqual(receipt["original_addon_sha256"],q.full.ADDON_SHA)
            self.assertEqual(receipt["original_files"],10220)
            self.assertEqual(receipt["native_acceptance"],"PENDING")
            self.assertFalse(receipt["license_acceptance_changed"])

    def test_runtime_review_refuses_partial_mismatched_or_changed_originals(self):
        for field,value in (("candidate_manifest_sha256","0"*64),("candidate_required_files",10219),
                            ("candidate_all_required_file_hashes_match",False),
                            ("candidate_settings",{"python":"different.exe"})):
            candidate, observed, originals = self.review_inputs()
            observed[field] = value
            with self.subTest(field=field), self.assertRaises(q.Refused):
                q.reviewed_original_manifest(candidate,observed,originals,authorize_execution=True)
        candidate, observed, originals = self.review_inputs()
        originals["runtime/file-0.bin"]["sha256"] = "b"*64
        with self.assertRaises(q.Refused):
            q.reviewed_original_manifest(candidate,observed,originals,authorize_execution=True)

    def test_runtime_review_does_not_invent_license_acceptance_or_admit_nonboolean_trust(self):
        for field,value in (("license_accepted",False),("license_accepted",None),
                            ("trusted_weights",1),("trusted_weights","true")):
            candidate, observed, originals = self.review_inputs()
            candidate[field] = value
            observed["candidate_manifest_sha256"] = hashlib.sha256(q.base.encoded(candidate)).hexdigest()
            with self.subTest(field=field,value=value), self.assertRaises(q.Refused):
                q.reviewed_original_manifest(candidate,observed,originals,authorize_execution=True)

    def test_complete_seal_extract_move_preserves_every_original_byte(self):
        archive = self.root / "sealed.zip"
        result = q.write_archive(self.source, archive, self.expected, self.deadline)
        self.assertTrue(result["all_member_bytes_rechecked"])
        extracted = self.root / "extracted"
        q.extract_archive(archive, extracted, self.expected, self.deadline)
        moved = self.root / "moved"
        os.rename(extracted, moved)
        self.assertFalse(extracted.exists())
        self.assertEqual(q.inventory(moved, self.deadline), self.expected)
        self.assertEqual(q.inventory(self.source, self.deadline), self.expected)
        self.assertEqual(result["sha256"], hashlib.sha256(archive.read_bytes()).hexdigest())

    def test_tampered_same_size_member_is_refused(self):
        rows = [(name, (self.source / name).read_bytes()) for name in self.expected]
        name, raw = rows[0]
        rows[0] = name, bytes((raw[0] ^ 1,)) + raw[1:]
        with self.assertRaises(q.Refused):
            q.verify_archive(self.archive(rows=rows), self.expected, self.deadline)

    def test_duplicate_case_alias_is_refused(self):
        target = self.archive(rows=[("runtime/original.bin", b"x"), ("RUNTIME/original.bin", b"x")])
        pins = {key: {"bytes": 1, "sha256": hashlib.sha256(b"x").hexdigest()}
                for key in ("runtime/original.bin", "RUNTIME/original.bin")}
        with self.assertRaises(q.Refused):
            q.verify_archive(target, pins, self.deadline)

    def test_unlisted_member_is_refused(self):
        rows = [(name, (self.source / name).read_bytes()) for name in self.expected]
        rows.append(("extra.bin", b"unadmitted"))
        with self.assertRaises(q.Refused):
            q.verify_archive(self.archive(rows=rows), self.expected, self.deadline)

    def test_stored_member_cannot_replace_the_selected_archive_format(self):
        with self.assertRaises(q.Refused):
            q.verify_archive(self.archive(compression=zipfile.ZIP_STORED), self.expected, self.deadline)

    def test_manifest_extension_preserves_every_original_field_and_input_object(self):
        original = {"engine": "dordiai-voices", "files": {"runtime/original.bin": "a"*64},
                    "settings": {"python": "runtime/original.bin", "nested": {"mode": "original"}},
                    "private_origin": {"version": "synthetic"}}
        before = copy.deepcopy(original)
        after = q.extend_manifest(original, {"START_VOICES_UK.txt": "b"*64})
        self.assertEqual(original, before)
        self.assertEqual({key:value for key,value in after.items() if key != "files"},
                         {key:value for key,value in before.items() if key != "files"})
        self.assertEqual(after["files"], {**before["files"], "START_VOICES_UK.txt": "b"*64})

    def test_manifest_extension_refuses_original_or_case_alias_replacement(self):
        original = {"engine": "dordiai-voices", "files": {"runtime/original.bin": "a"*64}, "settings": {}}
        for name in ("runtime/original.bin", "RUNTIME/original.bin"):
            with self.subTest(name=name), self.assertRaises(q.Refused):
                q.extend_manifest(original, {name:"b"*64})

    def test_unsafe_archive_paths_are_refused(self):
        for name in ("../outside", "/absolute", "C:/absolute", "bad\\name", "a/../b", "a//b"):
            with self.subTest(name=name), self.assertRaises(q.Refused):
                q.checked_name(name)

    def test_invalid_manifest_digest_is_refused(self):
        for digest in ("", "a"*63, "G"*64, 1, None):
            with self.subTest(digest=digest), self.assertRaises(q.Refused):
                q.extend_manifest({"engine":"dordiai-voices","files":{}}, {"guide.txt":digest})

    def test_expired_deadline_refuses_before_archive_creation(self):
        target = self.root / "absent.zip"
        with self.assertRaises(q.Refused):
            q.write_archive(self.source, target, self.expected, time.monotonic()-1)
        self.assertFalse(target.exists())

    def test_extract_refuses_existing_destination_without_overwriting(self):
        destination = self.root / "existing"
        destination.mkdir()
        sentinel = destination / "sentinel"
        sentinel.write_bytes(b"retained")
        with self.assertRaises(q.Refused):
            q.extract_archive(self.archive(), destination, self.expected, self.deadline)
        self.assertEqual(sentinel.read_bytes(), b"retained")

    def test_archive_refuses_existing_output_without_overwriting(self):
        target = self.root / "existing.zip"
        target.write_bytes(b"retained")
        with self.assertRaises(q.Refused):
            q.write_archive(self.source, target, self.expected, self.deadline)
        self.assertEqual(target.read_bytes(), b"retained")

    def test_hardlinked_payload_is_refused(self):
        target = self.source / "runtime/original.bin"
        os.link(target, self.root / "outside-link.bin")
        with self.assertRaises(q.Refused):
            q.inventory(self.source, self.deadline)

    def test_modified_source_is_refused_before_sealing(self):
        (self.source / "довідка.txt").write_bytes(b"changed")
        target = self.root / "absent.zip"
        with self.assertRaises(q.Refused):
            q.write_archive(self.source, target, self.expected, self.deadline)
        self.assertFalse(target.exists())


if __name__ == "__main__":
    unittest.main()
