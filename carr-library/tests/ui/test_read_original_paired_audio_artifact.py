"""Inert original-archive authority and operand-difference boundaries."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import zipfile

SOURCE = Path(__file__).resolve().parents[2] / "scripts/read_original_paired_audio_artifact.py"
SPEC = importlib.util.spec_from_file_location("_paired_original_collector_contract", SOURCE)
COLLECTOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(COLLECTOR)


def archive_bytes(name, payload=b"original retained bytes"):
    target = io.BytesIO()
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_STORED) as archive:
        info = zipfile.ZipInfo("placeholder")
        # Both central directory and local header must contain the hostile spelling.
        info.filename = info.orig_filename = name
        archive.writestr(info, payload)
    return target.getvalue()


class OriginalArtifactContracts(unittest.TestCase):
    def test_authenticated_bytes_and_raw_names_are_admitted_before_member_use(self):
        name, payload = "retained/report.json", b"original retained bytes"
        raw = archive_bytes(name, payload)
        with patch.multiple(COLLECTOR, ARCHIVE_BYTES=len(raw),
                            ARCHIVE_SHA256=hashlib.sha256(raw).hexdigest(), MEMBERS={name: 128}):
            selected, inventory = COLLECTOR.read_archive(raw)
            self.assertEqual(selected, {name: payload})
            self.assertEqual(inventory[0]["bytes"], len(payload))
            changed = raw.replace(payload, b"altered  retained bytes")
            self.assertEqual(len(raw), len(changed))
            with self.assertRaisesRegex(ValueError, "independent authenticated digest"):
                COLLECTOR.read_archive(changed)
        for hostile in ("retained\\report.json", "retained/report.json\x00tail",
                        "../retained/report.json", "retained//report.json"):
            with self.subTest(raw_name=repr(hostile)):
                raw = archive_bytes(hostile)
                self.assertEqual(raw.count(hostile.encode("utf-8")), 2)
                with patch.multiple(COLLECTOR, ARCHIVE_BYTES=len(raw),
                                    ARCHIVE_SHA256=hashlib.sha256(raw).hexdigest(),
                                    MEMBERS={"retained/report.json": 128}):
                    with self.assertRaisesRegex(ValueError, "member identity"):
                        COLLECTOR.read_archive(raw)

    def test_selected_member_bound_precedes_decompression_or_return(self):
        name = "retained/report.json"
        raw = archive_bytes(name, b"12345")
        with patch.multiple(COLLECTOR, ARCHIVE_BYTES=len(raw),
                            ARCHIVE_SHA256=hashlib.sha256(raw).hexdigest(), MEMBERS={name: 4}):
            with patch.object(zipfile.ZipFile, "open", side_effect=AssertionError("member opened")):
                with self.assertRaisesRegex(ValueError, "selected-member bound"):
                    COLLECTOR.read_archive(raw)

    def test_exact_authenticated_metadata_cannot_select_another_archive(self):
        admitted = dict(id=COLLECTOR.ARTIFACT, name=COLLECTOR.ARTIFACT_NAME,
            size_in_bytes=COLLECTOR.ARCHIVE_BYTES, digest="sha256:" + COLLECTOR.ARCHIVE_SHA256,
            expired=False, workflow_run=dict(id=COLLECTOR.RUN, head_sha=COLLECTOR.SOURCE,
                                            head_branch=COLLECTOR.BRANCH))
        COLLECTOR.validate_metadata(admitted)
        changes = (
            ("id", COLLECTOR.ARTIFACT + 1), ("name", "another-original"),
            ("size_in_bytes", COLLECTOR.ARCHIVE_BYTES + 1), ("digest", "sha256:" + "0" * 64),
            ("expired", True), ("workflow_run.id", COLLECTOR.RUN + 1),
            ("workflow_run.head_sha", "0" * 40), ("workflow_run.head_branch", "another-branch"),
        )
        for key, value in changes:
            with self.subTest(field=key):
                changed = json.loads(json.dumps(admitted))
                target = changed
                parts = key.split(".")
                for part in parts[:-1]:
                    target = target[part]
                target[parts[-1]] = value
                with self.assertRaisesRegex(ValueError, "exact original"):
                    COLLECTOR.validate_metadata(changed)

    def test_actual_typed_differences_remain_literal_and_bounded(self):
        before = dict(properties=[dict(vt=19, value=1)], endpoint_id="OPAQUE & id",
                      absent=None, same="unchanged")
        after = dict(properties=[dict(vt=31, value="1")], endpoint_id="OPAQUE & id",
                     added=None, same="unchanged")
        observed = COLLECTOR.pair_differences(before, after)
        self.assertFalse(observed["equal"])
        self.assertEqual(observed["changed_operands"], 4)
        changes = {tuple(row["path"]): row for row in observed["changes"]}
        self.assertEqual(changes[("properties", 0, "value")]["before"], 1)
        self.assertEqual(changes[("properties", 0, "value")]["after"], "1")
        self.assertFalse(changes[("absent",)]["after_present"])
        self.assertFalse(changes[("added",)]["before_present"])
        self.assertNotIn(("endpoint_id",), changes)
        many = COLLECTOR.pair_differences(list(range(70)), list(range(100, 170)))
        self.assertEqual((many["changed_operands"], many["printed_operands"],
                          many["omitted_operands"]), (70, 64, 6))
        self.assertEqual(COLLECTOR.pair_differences(before, before)["changes"], [])


    def test_literal_property_keys_separate_added_values_from_shifted_positions(self):
        def prop(pid, value):
            return dict(key=dict(fmtid="12345678-1234-1234-1234-123456789abc", pid=pid),
                        status="OBSERVED", vartype=19, value=value)
        def pair(properties):
            rows = [dict(endpoint=dict(endpoint_id="OPAQUE & owned endpoint", data_flow="eCapture"),
                         connected_connector_id="OPAQUE connector", properties=properties)]
            return dict(status="OBSERVED", pair_policy="same-original-policy",
                        property_observations=[rows, rows])
        before = pair([prop(2, 20), prop(3, 30)])
        after = pair([prop(1, 10), prop(2, 20), prop(3, 31)])
        observed = COLLECTOR.pair_differences(COLLECTOR.keyed_pair_observation(before),
                                              COLLECTOR.keyed_pair_observation(after))
        self.assertEqual(observed["changed_operands"], 2)
        paths = {tuple(row["path"]): row for row in observed["changes"]}
        base = ("property_observations_by_endpoint", "OPAQUE & owned endpoint", "properties")
        self.assertFalse(paths[base + ("12345678-1234-1234-1234-123456789abc/1",)]["before_present"])
        self.assertEqual(paths[base + ("12345678-1234-1234-1234-123456789abc/3", "value")]["before"], 30)
        self.assertEqual(paths[base + ("12345678-1234-1234-1234-123456789abc/3", "value")]["after"], 31)
        self.assertFalse(any("pair" == row["path"][0] for row in observed["changes"]))
        # Property order itself is preserved in the raw authenticated report;
        # the second view only explains values by their actual literal keys.
        reordered = pair([prop(3, 30), prop(2, 20)])
        self.assertNotEqual(before, reordered)
        self.assertEqual(COLLECTOR.keyed_pair_observation(before),
                         COLLECTOR.keyed_pair_observation(reordered))
        with self.assertRaisesRegex(ValueError, "property key is duplicated"):
            COLLECTOR.keyed_pair_observation(pair([prop(2, 20), prop(2, 20)]))
        changed_pass = json.loads(json.dumps(before))
        changed_pass["property_observations"][1][0]["properties"][0]["value"] = 21
        with self.assertRaisesRegex(ValueError, "two equal complete property passes"):
            COLLECTOR.keyed_pair_observation(changed_pass)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(OriginalArtifactContracts)
    if suite.countTestCases() != 5:
        raise SystemExit("Unexpected original-collector contract inventory.")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() and not result.skipped
                     and not result.expectedFailures and not result.unexpectedSuccesses else 1)
