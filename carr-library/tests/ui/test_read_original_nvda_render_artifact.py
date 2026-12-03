"""Inert fixed-render archive, full-byte and original-failure boundaries."""
import base64
from copy import deepcopy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import zipfile

SOURCE = Path(__file__).resolve().parents[2] / "scripts/read_original_nvda_render_artifact.py"
SPEC = importlib.util.spec_from_file_location("_render_original_collector_contract", SOURCE)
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
        count = COLLECTOR.MAX_DIFFS + 6
        many = COLLECTOR.pair_differences(list(range(count)), list(range(1000, 1000 + count)))
        self.assertEqual((many["changed_operands"], many["printed_operands"],
                          many["omitted_operands"]), (count, COLLECTOR.MAX_DIFFS, 6))
        typed = COLLECTOR.pair_differences({"nested": [{"value": 1}]}, {"nested": [{"value": True}]})
        self.assertFalse(typed["equal"])
        self.assertEqual(typed["changes"][0]["path"], ["nested", 0, "value"])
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


    def test_original_run_attempt_and_job_outcomes_cannot_be_rebound(self):
        run = dict(id=COLLECTOR.RUN, head_sha=COLLECTOR.SOURCE, head_branch=COLLECTOR.BRANCH,
            run_attempt=1, status="completed", conclusion="failure", event="push",
            path=COLLECTOR.WORKFLOW, pull_requests=[])
        steps = [
            ("Require complete receipt source origin and owned command refusal tests", "success"),
            ("Retain paired refusal and observe original owned render during real NVDA speech", "failure"),
            ("Remove only the temporary audio endpoint owned by this runner attempt", "failure"),
            ("Preserve exact outcomes and require completed observation with owned cleanup", "failure"),
            ("Retain original paired native observations and ordinary prerequisite evidence", "success"),
        ]
        job = dict(id=COLLECTOR.JOB, run_id=COLLECTOR.RUN, head_sha=COLLECTOR.SOURCE,
            status="completed", conclusion="failure", name="observe-owned-pair",
            steps=[dict(name=name, status="completed", conclusion=conclusion)
                   for name, conclusion in steps])
        COLLECTOR.validate_run(run)
        self.assertNotIn("run_attempt", job)
        COLLECTOR.validate_attempt_jobs(dict(total_count=1, jobs=[job]))
        for key, value in (("run_attempt", 2), ("run_attempt", True),
                           ("head_sha", "0" * 40), ("path", "other.yml"),
                           ("conclusion", "success"), ("status", "in_progress")):
            with self.subTest(field=key), self.assertRaises(ValueError):
                COLLECTOR.validate_run(dict(run, **{key: value}))
        for changed in (dict(job, id=COLLECTOR.JOB + 1), dict(job, run_id=COLLECTOR.RUN + 1),
                        dict(job, head_sha="0" * 40), dict(job, conclusion="success")):
            with self.assertRaises(ValueError):
                COLLECTOR.validate_attempt_jobs(dict(total_count=1, jobs=[changed]))
        changed = deepcopy(job)
        changed["steps"][1]["conclusion"] = "success"
        with self.assertRaises(ValueError):
            COLLECTOR.validate_job(changed)
        with self.assertRaises(ValueError):
            COLLECTOR.validate_attempt_jobs(dict(total_count=2, jobs=[job, job]))

    def test_unselected_binary_crc_is_checked_without_extracting_its_bytes(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_STORED) as archive:
            archive.writestr("selected.json", b'{"synthetic":true}')
            archive.writestr("not-selected.wav", b"UNSELECTED_PAYLOAD")
        raw = buffer.getvalue()
        with patch.multiple(COLLECTOR, ARCHIVE_BYTES=len(raw),
                ARCHIVE_SHA256=hashlib.sha256(raw).hexdigest(), MEMBERS={"selected.json": 128}):
            selected, inventory = COLLECTOR.read_archive(raw)
            self.assertEqual(set(selected), {"selected.json"})
            self.assertEqual(len(inventory), 2)
            self.assertTrue(all(row["crc_verified"] for row in inventory))
            row = next(row for row in inventory if row["path"] == "not-selected.wav")
            self.assertEqual(row["sha256"], hashlib.sha256(b"UNSELECTED_PAYLOAD").hexdigest())
        changed = raw.replace(b"UNSELECTED_PAYLOAD", b"CORRUPTED__PAYLOAD")
        self.assertEqual(len(changed), len(raw))
        self.assertNotEqual(raw, changed)
        # Bind this inert hostile ZIP deliberately so the test reaches the CRC boundary.
        with patch.multiple(COLLECTOR, ARCHIVE_BYTES=len(changed),
                ARCHIVE_SHA256=hashlib.sha256(changed).hexdigest(), MEMBERS={"selected.json": 128}):
            with self.assertRaises(zipfile.BadZipFile):
                COLLECTOR.read_archive(changed)

    def test_original_profiles_focus_queue_and_zero_failure_stay_bound(self):
        def encode(value):
            return json.dumps(value, ensure_ascii=True).encode("utf-8")
        before, after = b"[audio]\r\noutputDevice = OPAQUE\r\n", b"[audio]\r\noutputDevice = OPAQUE\r\n[synth]\r\n"
        profiles = {"paired/profile-before.ini": before, "paired/profile-after.ini": after}
        pins = {name: (len(raw), hashlib.sha256(raw).hexdigest()) for name, raw in profiles.items()}
        event = dict(sequence=4, kind="speech", nvda_pid=5076,
                     command_types=["FocusLossCancellableSpeechCommand"], text=["Synthetic focus announcement"])
        events = encode(event) + b"\r\n"
        request_name = "vbcable-prerequisites/vbcable-remove-device.log.request.json"
        response_name = "vbcable-prerequisites/vbcable-remove-device.log.process.json"
        request = dict(source_commit=COLLECTOR.SOURCE, arguments=["/remove-device", "ROOT\\MEDIA\\0000"],
                       executable="C:\\Windows\\System32\\pnputil.exe")
        request_raw = encode(request)
        response = dict(source_commit=COLLECTOR.SOURCE, status="COMPLETE", owned_family_cleanup="SETTLED",
                        request_sha256=hashlib.sha256(request_raw).hexdigest(), exit_code=1)
        response_raw = encode(response)
        selected = dict(profiles)
        selected.update({"paired/nvda-events.ndjson": events, "paired/nvda.log": b"Complete inert NVDA log\r\n",
            request_name: request_raw, response_name: response_raw,
            "vbcable-prerequisites/vbcable-remove-device.log": b"actual inert removal failure\r\n",
            "vbcable-prerequisites/vbcable-remove-device.log.stderr": b""})
        def member(name):
            raw = selected[name]
            return dict(path="C:\\owned\\" + name.rsplit("/", 1)[-1],
                        bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
        audio = dict(source_commit=COLLECTOR.SOURCE, run_id=str(COLLECTOR.RUN),
                     run_attempt="1", cleanup="FAIL", ownership={"device_id": "ROOT\\MEDIA\\0000"},
                     device_removal=dict(exit_code=1,
                         stdout=member("vbcable-prerequisites/vbcable-remove-device.log"),
                         stderr=member("vbcable-prerequisites/vbcable-remove-device.log.stderr"),
                         owner=dict(owned_family_cleanup="SETTLED", request=member(request_name),
                                    receipt=member(response_name))))
        runtime = {"synthetic_fixture": True}
        core = dict(status="FAIL", data_flow="eRender", endpoint_id="OPAQUE", nonzero_samples=0,
                    signal_requirement_met=False, native_cleanup_complete=True, wav_finalized_and_closed=True)
        report = dict(status="FAIL", source_commit=COLLECTOR.SOURCE,
            product_nvda_acceptance="NOT_RUN", audio_acceptance="NOT_QUALIFIED_BY_DIAGNOSTIC",
            runtime_receipt=runtime, error="IAudioClient.Initialize(shared eCapture) failed: HRESULT 0x80070005",
            render_followup_requested=True, profile_sha256=pins["paired/profile-before.ini"][1],
            owned_nvda_pid=5076, queued_speech=event,
            transcript=dict(bytes=len(events), sha256=hashlib.sha256(events).hexdigest()), transcript_records=1,
            render_followup=dict(status="RENDER_READY_FOR_OBSERVATION", paired_capture="FAIL_ACCESS_DENIED",
                capture_retries=0, native_capture_closed=True, privacy_changes="NONE",
                audio_acceptance="NOT_QUALIFIED_BY_DIAGNOSTIC", render_endpoint_id="OPAQUE",
                interval=dict(status="OBSERVED_RENDER_INTERVAL", signal_observation="ZERO_SAMPLES",
                    strict_capture_status="FAIL", paired_audio_acceptance="FAIL",
                    audio_acceptance="NOT_QUALIFIED_BY_DIAGNOSTIC")),
            streams={"render_loopback": dict(observation="COMPLETE", signal_observation="ZERO_SAMPLES",
                strict_capture_status="FAIL", endpoint_id="OPAQUE", native_worker_settled=True,
                target_finally_observed=True, capture=core)})
        for phase in ("before", "after"):
            size, digest = pins["paired/profile-" + phase + ".ini"]
            report["profile_" + phase] = dict(file="profile-" + phase + ".ini", bytes=size, sha256=digest)
        selected.update({"nvda-audio.json": encode(audio), "nvda-runtime.json": encode(runtime),
                         "outcomes.json": encode({"source_commit": COLLECTOR.SOURCE})})
        def admit(candidate, original=selected):
            current = dict(original, **{"paired/report.json": encode(candidate)})
            with patch.multiple(COLLECTOR, REPORT_BYTES=len(current["paired/report.json"]),
                    REPORT_SHA256=hashlib.sha256(current["paired/report.json"]).hexdigest(),
                    PROFILE_PINS=pins):
                return COLLECTOR.validate_originals(current)
        self.assertEqual(admit(report)[0], report)
        for alter in (
            lambda row: row.update(status="PASS"),
            lambda row: row["render_followup"].update(capture_retries=1),
            lambda row: row["render_followup"]["interval"].update(signal_observation="NONZERO_SAMPLES"),
            lambda row: row["streams"]["render_loopback"]["capture"].update(nonzero_samples=1),
            lambda row: row["profile_after"].update(sha256="0" * 64),
            lambda row: row["queued_speech"].update(sequence=99),
            lambda row: row.update(transcript_records=2),
        ):
            candidate = deepcopy(report)
            alter(candidate)
            with self.subTest(alter=repr(alter)), self.assertRaises(ValueError):
                admit(candidate)
        changed = dict(selected, **{"paired/profile-after.ini": after + b" "})
        with self.assertRaises(ValueError):
            admit(report, changed)
        changed = dict(selected)
        changed[request_name] = request_raw + b" "
        with self.assertRaises(ValueError):
            admit(report, changed)

    def test_full_byte_frames_preserve_bom_crlf_empty_and_multi_chunk_log(self):
        for raw in (b"", b"\xef\xbb\xbf[audio]\r\nliteral = opaque\r\n",
                    ("complete synthetic log \u0416\r\n" * 2000).encode("utf-8")):
            frames = []
            with patch.object(COLLECTOR, "emit", side_effect=lambda kind, row: frames.append((kind, row))):
                COLLECTOR.emit_original_member("paired/nvda.log", raw)
            self.assertTrue(frames)
            self.assertTrue(all(kind == "ORIGINAL_RENDER_MEMBER_BYTES" for kind, _ in frames))
            self.assertEqual(b"".join(base64.b64decode(row["base64"], validate=True)
                                     for _, row in frames), raw)
            self.assertEqual([row["offset"] for _, row in frames], list(range(0, max(1, len(raw)), 16384)))
            self.assertEqual(sum(row["final"] for _, row in frames), 1)
            for _, row in frames:
                self.assertEqual(row["bytes"], len(raw))
                self.assertEqual(row["sha256"], hashlib.sha256(raw).hexdigest())
                self.assertLessEqual(row["chunk_bytes"], 16384)

    def test_complete_packets_preserve_original_order_fields_and_distinct_clocks(self):
        original = dict(frames=1, flags=1, device_position=2**63 + 7,
                        qpc_100ns=2**63 + 11, nonzero_samples=0,
                        peak_normalized=0.0, payload_sha256="a" * 64)
        second = dict(original, frames=2, flags=0, device_position=2**63 + 8,
                      qpc_100ns=2**63 + 12, nonzero_samples=2, peak_normalized=0.25)
        def core(rows):
            return dict(packets=rows, frames=sum(row["frames"] for row in rows),
                nonzero_samples=sum(row["nonzero_samples"] for row in rows),
                silent_packets=0, discontinuities=int(bool(rows)), timestamp_errors=0,
                peak_normalized=0.25 if rows else 0)
        report = dict(gesture_started_at=4000.125, queued_speech_observed_at=4000.5,
            keyboard_event={"command": "say_all"},
            nvda_startup={"monotonic_ns": 11}, queued_speech={"monotonic_ns": 13},
            streams={
                "render_loopback": dict(endpoint_id="OPAQUE-RENDER", data_flow=0,
                    ready_at=4000.0, finished_at=4001.0, capture=core([original, second])),
                "paired_capture": dict(endpoint_id="OPAQUE-CAPTURE", data_flow=1,
                    ready_at=None, finished_at=4000.0, capture=core([]))})
        snapshot, emitted = deepcopy(report), []
        with patch.object(COLLECTOR, "emit", side_effect=lambda kind, row: emitted.append((kind, row))):
            result = COLLECTOR.emit_original_packets(report)
        self.assertEqual(report, snapshot)
        packets = [row for kind, row in emitted if kind == "ORIGINAL_RENDER_PACKET"]
        self.assertEqual(packets, [
            dict(stream="render_loopback", index=0, original=original),
            dict(stream="render_loopback", index=1, original=second)])
        clocks = [row for kind, row in emitted if kind == "ORIGINAL_RENDER_PACKET_CLOCKS"]
        self.assertEqual(len(clocks), 1)
        self.assertEqual(clocks[0]["original_fields"]["queued_speech"]["monotonic_ns"], 13)
        self.assertEqual(clocks[0]["original_fields"]["gesture_started_at"], 4000.125)
        self.assertEqual(clocks[0]["absent_fields"], ["nvda_shutdown"])
        self.assertEqual(clocks[0]["clock_alignment"], "NOT_ESTABLISHED")
        self.assertEqual(result["counts"], {"render_loopback": 2, "paired_capture": 0})
        self.assertEqual(result["original_native_status"], "FAIL")
        self.assertEqual(emitted[-1], ("ORIGINAL_RENDER_PACKET_SUMMARY", result))

    def test_packet_bounds_and_complete_aggregate_refuse_before_any_emission(self):
        packet = dict(frames=1, flags=0, device_position=0, qpc_100ns=1,
                      nonzero_samples=0, peak_normalized=0.0, payload_sha256="0" * 64)
        core = dict(packets=[packet], frames=1, nonzero_samples=0, silent_packets=0,
                    discontinuities=0, timestamp_errors=0, peak_normalized=0.0)
        empty = dict(core, packets=[], frames=0)
        report = {"streams": {"render_loopback": {"capture": core},
                              "paired_capture": {"capture": empty}}}
        changes = (
            lambda row: row["streams"].pop("paired_capture"),
            lambda row: row["streams"]["render_loopback"]["capture"].update(packets=[packet] * 513),
            lambda row: row["streams"]["render_loopback"]["capture"]["packets"][0].pop("flags"),
            lambda row: row["streams"]["render_loopback"]["capture"]["packets"][0].update(extra=1),
            lambda row: row["streams"]["render_loopback"]["capture"]["packets"][0].update(frames=True),
            lambda row: row["streams"]["render_loopback"]["capture"]["packets"][0].update(flags=8),
            lambda row: row["streams"]["render_loopback"]["capture"]["packets"][0].update(device_position=-1),
            lambda row: row["streams"]["render_loopback"]["capture"]["packets"][0].update(qpc_100ns=2**64),
            lambda row: row["streams"]["render_loopback"]["capture"]["packets"][0].update(nonzero_samples=-1),
            lambda row: row["streams"]["render_loopback"]["capture"]["packets"][0].update(peak_normalized=float("inf")),
            lambda row: row["streams"]["render_loopback"]["capture"]["packets"][0].update(payload_sha256="X" * 64),
            lambda row: row["streams"]["render_loopback"]["capture"].update(frames=2),
            lambda row: row["streams"]["paired_capture"]["capture"].update(nonzero_samples=1),
        )
        for change in changes:
            candidate = deepcopy(report)
            change(candidate)
            with self.subTest(change=repr(change)), patch.object(COLLECTOR, "emit") as emitted:
                with self.assertRaises(ValueError):
                    COLLECTOR.emit_original_packets(candidate)
                emitted.assert_not_called()

    def test_original_retention_preserves_write_error_and_refuses_short_write(self):
        class Stream:
            def __init__(self, write_error=None, close_error=None, short=False):
                self.write_error, self.close_error, self.short = write_error, close_error, short
                self.closed = 0
            def write(self, raw):
                if self.write_error is not None:
                    raise self.write_error
                return len(raw) - 1 if self.short else len(raw)
            def flush(self):
                pass
            def close(self):
                self.closed += 1
                if self.close_error is not None:
                    raise self.close_error
        first, later = OSError("first write"), OSError("later close")
        stream = Stream(first, later)
        with patch.object(Path, "open", return_value=stream), self.assertRaises(OSError) as caught:
            COLLECTOR.write_raw(Path("unused"), b"original")
        self.assertIs(caught.exception, first)
        self.assertEqual(stream.closed, 1)
        self.assertTrue(any("close" in note for note in first.__notes__))
        stream = Stream(close_error=later, short=True)
        with patch.object(Path, "open", return_value=stream), self.assertRaisesRegex(ValueError, "short"):
            COLLECTOR.write_raw(Path("unused"), b"original")
        self.assertEqual(stream.closed, 1)
        stream = Stream(close_error=later)
        with patch.object(Path, "open", return_value=stream), self.assertRaises(OSError) as caught:
            COLLECTOR.write_raw(Path("unused"), b"original")
        self.assertIs(caught.exception, later)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(OriginalArtifactContracts)
    if suite.countTestCases() != 12:
        raise SystemExit("Unexpected original-collector contract inventory.")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() and not result.skipped
                     and not result.expectedFailures and not result.unexpectedSuccesses else 1)
