"""Finite inert contracts for collecting one already completed public artifact."""
import base64
import contextlib
import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import urllib.error
import zipfile

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/read_current_product_nvda_originals.py"
spec = importlib.util.spec_from_file_location("reader_originals", SCRIPT)
subject = importlib.util.module_from_spec(spec)
spec.loader.exec_module(subject)

def originals(extra_body=b""):
    selected = {name: (name + " original\r\n").encode("ascii") for name in subject.ORIGINALS}
    selected.pop("vbcable-prerequisites/vbcable-cleanup-pending.json")
    selected["native/profile-before.ini"] = b"\xef\xbb\xbf" + "Українська 😀\r\n".encode("utf-8")
    selected["native/owned-process.wav"] = b"\x00\xfffinite-opaque-binary" + extra_body
    selected["vbcable-prerequisites/vbcable-install.log.stderr"] = b""
    for mode in ("devnodes-before-removal", "devnodes-after-refusal",
                 "loaded-driver-before-removal", "loaded-driver-after-refusal"):
        selected["readonly-endpoint/" + mode + ".stdout.bin"] = b"\x00\xff\r\n" + mode.encode("ascii")
        selected["readonly-endpoint/" + mode + ".stderr.bin"] = b""
    return finish(selected)

def finish(selected):
    selected = {key: raw for key, raw in selected.items() if key != "final.json"}
    identity = copy.deepcopy(dict(product=subject.PRODUCT, helpers=subject.HELPERS,
                                  control=subject.CONTROL_IDENTITY))
    rows = [dict(path=name, status="PRESENT", **subject.fingerprint(selected[name]))
            if name in selected else dict(path=name, status="ABSENT")
            for name in subject.ORIGINALS]
    final = dict(schema="resonance-current-product-nvda-qualification/1",
        phase="final", status="FAIL", control=subject.CONTROL,
        run_id=str(subject.RUN), run_attempt=str(subject.ATTEMPT),
        product=copy.deepcopy(subject.PRODUCT), helpers=copy.deepcopy(subject.HELPERS),
        identity_before=identity, identity_after=copy.deepcopy(identity),
        original_evidence=rows, error="Original cleanup failure remains unchanged.",
        fixture="Українська 😀")
    selected["final.json"] = ("\ufeff" + json.dumps(final, ensure_ascii=False) + "\r\n").encode("utf-8")
    return selected

def archive(selected, extras=None, compression=zipfile.ZIP_STORED):
    target = io.BytesIO()
    with zipfile.ZipFile(target, "w", compression=compression) as stream:
        for name, raw in {**selected, **(extras or {})}.items():
            stream.writestr(name, raw)
    raw = target.getvalue()
    return raw, {**subject.ARTIFACT, **subject.fingerprint(raw)}

def binding():
    run = dict(id=subject.RUN, head_sha=subject.CONTROL, head_branch=subject.BRANCH,
        run_attempt=subject.ATTEMPT, status="completed", conclusion="failure", event="push",
        path=subject.WORKFLOW, pull_requests=[])
    job = dict(id=subject.JOB, run_id=subject.RUN, head_sha=subject.CONTROL,
        head_branch=subject.BRANCH, run_attempt=subject.ATTEMPT, name=subject.JOB_NAME,
        status="completed", conclusion="failure")
    artifact = dict(id=subject.ARTIFACT["id"], name=subject.ARTIFACT["name"],
        size_in_bytes=subject.ARTIFACT["bytes"], digest="sha256:" + subject.ARTIFACT["sha256"],
        expired=False, workflow_run=dict(id=subject.RUN, head_sha=subject.CONTROL,
                                         head_branch=subject.BRANCH))
    return run, dict(total_count=1, jobs=[job]), artifact

def rows(text, kind):
    return [json.loads(line[len(kind) + 1:]) for line in text.splitlines() if line.startswith(kind + " ")]

def metadata(text, name):
    frames = [row for row in rows(text, "RES02_ARCHIVE_META_CHUNK") if row["path"] == name]
    if not frames:
        raise AssertionError("Missing original metadata frames")
    if [row["index"] for row in frames] != list(range(frames[0]["chunks"])):
        raise AssertionError("Incomplete metadata frame sequence")
    raw = b"".join(base64.b64decode(row["data_base64"], validate=True) for row in frames)
    for row in frames:
        if subject.fingerprint(raw) != {"bytes": row["bytes"], "sha256": row["sha256"]}:
            raise AssertionError("Changed original metadata")
    return raw


class FiniteBinding(unittest.TestCase):
    """Explicit synthetic terminal metadata; never an actual native observation."""
    def setUp(self):
        super().setUp()
        run, attempt, job = 900000001, 1, 900000002
        expectation = copy.deepcopy(subject.SOURCE_GATES)
        expectation.update(run_id=str(run), run_attempt=str(attempt), control_commit=subject.CONTROL)
        fixed = mock.patch.multiple(subject, RUN=run, ATTEMPT=attempt, JOB=job,
            RUN_CONCLUSION="failure", JOB_CONCLUSION="failure",
            SOURCE_GATES=expectation,
            ARTIFACT=dict(id=900000003, name="current-product-nvda-native-" + str(run) + "-1",
                          bytes=64, sha256="a" * 64))
        fixed.start()
        self.addCleanup(fixed.stop)

class NativeOriginalCollectionContracts(FiniteBinding):
    def test_exact126_inventory_retains_binary_empty_bom_unicode_and_all_member_crcs(self):
        expected = originals()
        opaque = b"raise AssertionError('This archive member must never execute')\n"
        raw, pin = archive(expected, {"outside/opaque.py": opaque}, zipfile.ZIP_DEFLATED)
        with mock.patch.object(zipfile.ZipFile, "extract", side_effect=AssertionError("No extraction")), \
                mock.patch.object(zipfile.ZipFile, "extractall", side_effect=AssertionError("No extraction")):
            selected, inventory = subject.read_archive(raw, pin)
        self.assertEqual(selected, expected)
        final = subject.validate_originals(selected)
        self.assertEqual(len(final["original_evidence"]), 126)
        self.assertEqual(final["status"], "FAIL")
        devnodes = [name for name in subject.ORIGINALS if "devnodes-" in name]
        self.assertEqual(len(devnodes), 12)
        for name in devnodes:
            self.assertEqual(selected[name], expected[name])
        for name in devnodes:
            absent = finish({key: value for key, value in expected.items() if key != name})
            admitted = subject.validate_originals(absent)
            row = next(row for row in admitted["original_evidence"] if row["path"] == name)
            self.assertEqual(row, dict(path=name, status="ABSENT"))
            absent[name] = expected[name]
            with self.assertRaisesRegex(ValueError, "silently introduced"):
                subject.validate_originals(absent)
        loaded = ["loaded-driver-before-removal.json", "loaded-driver-after-refusal.json"]
        for mode in ("loaded-driver-before-removal", "loaded-driver-after-refusal"):
            loaded.extend("readonly-endpoint/" + mode + suffix for suffix in (
                ".json", ".request.json", ".audio.json", ".stdout.bin", ".stderr.bin"))
        self.assertEqual([name for name in subject.ORIGINALS if "loaded-driver-" in name], loaded)
        self.assertEqual(list(subject.ORIGINALS)[101:113], loaded)
        for name in loaded:
            with self.subTest(loaded_original=name):
                maximum = 8 * 1024**2 if "/" not in name or name.endswith(".audio.json") else 65536
                self.assertEqual(subject.ORIGINALS[name], maximum)
                self.assertEqual(selected[name], expected[name])
                absent = finish({key: value for key, value in expected.items() if key != name})
                admitted = subject.validate_originals(absent)
                row = next(row for row in admitted["original_evidence"] if row["path"] == name)
                self.assertEqual(row, dict(path=name, status="ABSENT"))
                absent[name] = expected[name]
                with self.assertRaisesRegex(ValueError, "silently introduced"):
                    subject.validate_originals(absent)
        self.assertEqual(selected["vbcable-prerequisites/vbcable-install.log.stderr"], b"")
        self.assertTrue(all(item["crc_verified"] for item in inventory))
        outside = next(item for item in inventory if item["path"] == "outside/opaque.py")
        self.assertFalse(outside["selected"])
        self.assertEqual(outside["sha256"], hashlib.sha256(opaque).hexdigest())
        self.assertNotIn("outside/opaque.py", selected)

    def test_zip_digest_length_missing_or_empty_final_are_refused(self):
        raw, pin = archive(originals())
        for changed in ({**pin, "sha256": "0" * 64}, {**pin, "bytes": pin["bytes"] + 1}):
            with self.subTest(pin=changed), self.assertRaisesRegex(ValueError, "authenticated"):
                subject.read_archive(raw, changed)
        selected = originals()
        del selected["final.json"]
        raw, pin = archive(selected)
        with self.assertRaisesRegex(ValueError, "final receipt"):
            subject.read_archive(raw, pin)
        selected["final.json"] = b""
        raw, pin = archive(selected)
        with self.assertRaisesRegex(ValueError, "member bound"):
            subject.read_archive(raw, pin)

    def test_ambiguous_paths_case_collisions_nul_and_symlink_members_are_refused(self):
        for name in ("../foreign", "/foreign", "part\\foreign", "part//foreign",
                     "Native/report.json", "part:foreign"):
            with self.subTest(name=name):
                raw, pin = archive(originals(), {name: b"x"})
                with self.assertRaisesRegex(ValueError, "ambiguous"):
                    subject.read_archive(raw, pin)
        raw, pin = archive(originals(), {"badXname": b"x"})
        raw = raw.replace(b"badXname", b"bad\x00name")
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            subject.read_archive(raw, {**pin, **subject.fingerprint(raw)})
        target = io.BytesIO()
        with zipfile.ZipFile(target, "w") as stream:
            link = zipfile.ZipInfo("foreign-link")
            link.create_system = 3
            link.external_attr = (stat.S_IFLNK | 0o777) << 16
            stream.writestr(link, "../outside")
        raw = target.getvalue()
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            subject.read_archive(raw, subject.fingerprint(raw))

    def test_corrupt_unselected_member_crc_is_not_ignored(self):
        raw, pin = archive(originals(), {"opaque.bin": b"unique-opaque-payload"})
        raw = raw.replace(b"unique-opaque-payload", b"unique-Opaque-payload", 1)
        with self.assertRaises(zipfile.BadZipFile):
            subject.read_archive(raw, {**pin, **subject.fingerprint(raw)})

    def test_declared_member_and_archive_bounds_precede_selected_payload_reads(self):
        raw, pin = archive(originals())
        reduced = {**subject.ORIGINALS, "native/report.json": 1}
        with mock.patch.object(subject, "ORIGINALS", reduced), \
                mock.patch.object(zipfile.ZipFile, "open", side_effect=AssertionError("No payload read")) as opened:
            with self.assertRaisesRegex(ValueError, "member bound"):
                subject.read_archive(raw, pin)
            opened.assert_not_called()
        with mock.patch.object(subject, "MAX_ORIGINALS", 1), \
                mock.patch.object(zipfile.ZipFile, "open", side_effect=AssertionError("No payload read")) as opened:
            with self.assertRaisesRegex(ValueError, "declared complete original"):
                subject.read_archive(raw, pin)
            opened.assert_not_called()
        for key, limit in (("MAX_ENTRIES", 1), ("MAX_EXPANDED", 1), ("MAX_MEMBER", 1)):
            with self.subTest(bound=key), mock.patch.object(subject, key, limit):
                with self.assertRaises(ValueError):
                    subject.read_archive(raw, pin)
        selected, inventory = subject.read_archive(raw, pin)
        with mock.patch.object(subject, "MAX_META", 8):
            with self.assertRaisesRegex(ValueError, "manifest"):
                subject.build_manifest(selected, inventory, {"commit": "a" * 40})

    def test_exact_failed_run_attempt_job_and_artifact_metadata_are_required(self):
        subject.validate_binding(*binding())
        for conclusion in ("success", "failure", "cancelled", "timed_out"):
            with self.subTest(bound_terminal=conclusion), \
                    mock.patch.multiple(subject, RUN_CONCLUSION=conclusion, JOB_CONCLUSION=conclusion):
                run, jobs, artifact = binding()
                run["conclusion"] = jobs["jobs"][0]["conclusion"] = conclusion
                subject.validate_binding(run, jobs, artifact)
        for change in ("attempt", "bool_attempt", "head", "branch", "run_success",
                       "job_success", "job_attempt", "extra_job", "job_name",
                       "artifact_digest", "artifact_owner", "artifact_size", "expired"):
            with self.subTest(change=change):
                run, jobs, artifact = binding()
                if change == "attempt": run["run_attempt"] = 2
                elif change == "bool_attempt": run["run_attempt"] = True
                elif change == "head": run["head_sha"] = "0" * 40
                elif change == "branch": run["head_branch"] += "-foreign"
                elif change == "run_success": run["conclusion"] = "success"
                elif change == "job_success": jobs["jobs"][0]["conclusion"] = "success"
                elif change == "job_attempt": jobs["jobs"][0]["run_attempt"] = 2
                elif change == "extra_job": jobs["jobs"].append(copy.deepcopy(jobs["jobs"][0]))
                elif change == "job_name": jobs["jobs"][0]["name"] += " foreign"
                elif change == "artifact_digest": artifact["digest"] = "sha256:" + "0" * 64
                elif change == "artifact_owner": artifact["workflow_run"]["id"] += 1
                elif change == "artifact_size": artifact["size_in_bytes"] += 1
                elif change == "expired": artifact["expired"] = True
                with self.assertRaises(ValueError):
                    subject.validate_binding(run, jobs, artifact)

    def test_final_identity_failure_status_duplicate_json_and_nonfinite_values_are_preserved_strictly(self):
        for change in ("status", "attempt", "product", "helpers", "control_tree", "after"):
            with self.subTest(change=change):
                selected = originals()
                final = subject.decode(selected["final.json"])
                if change == "status": final["status"] = "PASS"
                elif change == "attempt": final["run_attempt"] = "2"
                elif change == "product": final["product"]["commit"] = "0" * 40
                elif change == "helpers": final["helpers"]["commit"] = "0" * 40
                elif change == "control_tree": final["identity_before"]["control"]["tree"] = "0" * 40
                elif change == "after": final["identity_after"]["product"]["tree"] = "0" * 40
                selected["final.json"] = subject.encoded(final)
                with self.assertRaises(ValueError):
                    subject.validate_originals(selected)
        for raw in (b'{"status":"FAIL","status":"PASS"}', b'{"value":NaN}'):
            with self.assertRaises(ValueError):
                subject.decode(raw)

    def test_every_present_absent_order_size_and_hash_inventory_boundary_is_enforced(self):
        for change in ("missing", "introduced", "body", "row_hash", "row_size", "bool_size",
                       "order", "extra_row", "extra_field", "extra_selected"):
            with self.subTest(change=change):
                selected = originals()
                final = subject.decode(selected["final.json"])
                first = final["original_evidence"][0]
                if change == "missing": del selected[first["path"]]
                elif change == "introduced":
                    selected["vbcable-prerequisites/vbcable-cleanup-pending.json"] = b"foreign"
                elif change == "body": selected[first["path"]] += b"foreign"
                elif change == "row_hash": first["sha256"] = "0" * 64
                elif change == "row_size": first["bytes"] += 1
                elif change == "bool_size": first["bytes"] = True
                elif change == "order": final["original_evidence"].reverse()
                elif change == "extra_row": final["original_evidence"].append(copy.deepcopy(first))
                elif change == "extra_field": first["native_acceptance"] = "PASS"
                elif change == "extra_selected": selected["unadmitted.bin"] = b"foreign"
                selected["final.json"] = subject.encoded(final)
                with self.assertRaises(ValueError):
                    subject.validate_originals(selected)

    def test_actual_multishard_frames_reconstruct_all_original_bytes_and_empty_members(self):
        selected = originals(b"\x00\xff" * (subject.CHUNK * subject.SHARD_CHUNKS // 2 + 7))
        raw, pin = archive(selected, {"outside.bin": b"not selected"}, zipfile.ZIP_DEFLATED)
        selected, inventory = subject.read_archive(raw, pin)
        manifest = subject.build_manifest(selected, inventory, dict(commit="a" * 40, tree="b" * 40, clean=True))
        self.assertGreater(manifest["shards"], 1)
        frames, global_ids = {}, []
        for shard in range(manifest["shards"]):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                subject.emit_shard(manifest, selected, shard)
            lines = output.getvalue().splitlines()
            self.assertTrue(all(len(line.encode("ascii")) + 1 <= subject.MAX_FRAME for line in lines))
            footer = rows(output.getvalue(), "RES02_ARCHIVE_COLLECTION")
            self.assertEqual(len(footer), 1)
            self.assertEqual(footer[0]["original_final_status"], "FAIL")
            self.assertEqual(footer[0]["native_acceptance"], "NOT_READMITTED_BY_COLLECTOR")
            self.assertLessEqual(footer[0]["chunks"], subject.SHARD_CHUNKS)
            self.assertLessEqual(footer[0]["raw_bytes"], subject.SHARD_CHUNKS * subject.CHUNK)
            for row in rows(output.getvalue(), "RES02_ARCHIVE_ORIGINAL_CHUNK"):
                self.assertEqual(row["shard"], shard)
                frames.setdefault(row["path"], []).append(row)
                global_ids.append(row["global_chunk"])
        self.assertEqual(global_ids, list(range(manifest["chunks"])))
        for file in manifest["files"]:
            parts = frames.get(file["path"], [])
            self.assertEqual([row["index"] for row in parts], list(range(file["chunks"])))
            original = b"".join(base64.b64decode(row["data_base64"], validate=True) for row in parts)
            self.assertEqual(original, selected[file["path"]])
            self.assertEqual(subject.fingerprint(original), {"bytes": file["bytes"], "sha256": file["sha256"]})
        self.assertEqual(manifest["archive_extraction"], "NOT_RUN")
        self.assertEqual(manifest["driver_or_cleanup_operations"], "NOT_RUN")

    def test_shard_range_boolean_and_changed_original_never_emit_a_complete_success(self):
        selected = originals()
        raw, pin = archive(selected)
        selected, inventory = subject.read_archive(raw, pin)
        manifest = subject.build_manifest(selected, inventory, {"commit": "a" * 40})
        for shard in (-1, True, manifest["shards"]):
            with self.subTest(shard=shard), contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaisesRegex(ValueError, "unadmitted"):
                    subject.emit_shard(manifest, selected, shard)
        selected["native/report.json"] += b"changed"
        output = io.StringIO()
        with contextlib.redirect_stdout(output), self.assertRaisesRegex(ValueError, "changed before"):
            subject.emit_shard(manifest, selected, 0)
        self.assertFalse(rows(output.getvalue(), "RES02_ARCHIVE_COLLECTION"))

    def test_metadata_frames_are_exact_and_short_or_oversized_output_is_refused(self):
        raw = ("\ufeffУкраїнська 😀\r\n" * 600).encode("utf-8")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            subject.emit_metadata("manifest.json", raw)
        self.assertEqual(metadata(output.getvalue(), "manifest.json"), raw)
        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(ValueError, "unadmitted"):
                subject.emit_metadata("foreign.json", b"{}")
            with self.assertRaisesRegex(ValueError, "bound"):
                subject.emit("RES02_ARCHIVE_SHARD", {"data": "x" * subject.MAX_FRAME})
        class Short(io.StringIO):
            def write(self, text):
                return super().write(text) - 1
        with contextlib.redirect_stdout(Short()), self.assertRaisesRegex(ValueError, "short"):
            subject.emit("RES02_ARCHIVE_COLLECTION", {"status": "fixture"})

    def test_bounded_read_uses_single_progress_reads_and_rejects_overflow_or_expiration(self):
        class FiniteBody:
            def __init__(self):
                self.raw, self.requests = io.BytesIO(b"123456"), []
            def read(self, size):
                raise AssertionError("A logical multi-read was requested")
            def read1(self, size):
                self.requests.append(size)
                return self.raw.read(min(size, 2))
        body = FiniteBody()
        self.assertEqual(subject.read_bounded(body, 6), b"123456")
        self.assertGreater(len(body.requests), 2)
        self.assertTrue(all(0 < size <= 7 for size in body.requests))
        with self.assertRaisesRegex(ValueError, "byte bound"):
            subject.read_bounded(io.BytesIO(b"12345"), 4)
        with mock.patch.object(subject.time, "monotonic", return_value=subject.DEADLINE + 1):
            with self.assertRaisesRegex(ValueError, "deadline"):
                subject.read_bounded(io.BytesIO(b"1"), 4)

    def test_only_four_exact_get_paths_are_admitted_before_any_network_open(self):
        for path, size in (("/foreign", 0), ("/actions/runs/1", 0),
                           ("/actions/artifacts/" + str(subject.ARTIFACT["id"]) + "/zip", 0),
                           ("/actions/runs/" + str(subject.RUN), subject.ARTIFACT["bytes"])):
            with self.subTest(path=path), mock.patch.object(subject.urllib.request, "build_opener") as build:
                with self.assertRaisesRegex(ValueError, "fixed API"):
                    subject.open_api(path, size)
                build.assert_not_called()

    def test_signed_archive_redirect_never_carries_the_repository_token(self):
        calls = []
        archive_path = "/actions/artifacts/" + str(subject.ARTIFACT["id"]) + "/zip"
        signed = "https://fixture.blob.core.windows.net/exact?sig=opaque"
        class Opener:
            def open(self, request, timeout):
                calls.append((request, timeout))
                if len(calls) == 1:
                    raise urllib.error.HTTPError(request.full_url, 302, "fixture",
                                                 {"Location": signed}, io.BytesIO())
                return io.BytesIO(b"finite archive")
        with mock.patch.dict(os.environ, {"GH_READ_TOKEN": "inert-fixture-token"}), \
                mock.patch.object(subject.urllib.request, "build_opener", return_value=Opener()) as build:
            self.assertEqual(subject.open_api(archive_path, subject.ARTIFACT["bytes"]), b"finite archive")
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][0].full_url, "https://api.github.com/repos/" + subject.REPOSITORY + archive_path)
        self.assertEqual(calls[0][0].get_header("Authorization"), "Bearer inert-fixture-token")
        self.assertEqual(calls[1][0].full_url, signed)
        self.assertIsNone(calls[1][0].get_header("Authorization"))
        self.assertTrue(all(timeout == 25 for _, timeout in calls))
        self.assertEqual(build.call_args.args[0].proxies, {})
        self.assertIs(build.call_args.args[1], subject.NoRedirect)

    def test_foreign_or_additional_redirect_and_ordinary_api_errors_are_not_followed(self):
        path = "/actions/artifacts/" + str(subject.ARTIFACT["id"]) + "/zip"
        locations = ("http://fixture.blob.core.windows.net/a",
            "https://fixture.blob.core.windows.net.evil/a", "https://foreign.invalid/a",
            "https://user:secret@fixture.blob.core.windows.net/a",
            "https://fixture.blob.core.windows.net:8443/a",
            "https://fixture.blob.core.windows.net/a#fragment")
        for location in locations:
            with self.subTest(location=location):
                opener = mock.Mock()
                opener.open.side_effect = urllib.error.HTTPError("https://api.github.com/", 302,
                    "fixture", {"Location": location}, io.BytesIO())
                with mock.patch.dict(os.environ, {"GH_READ_TOKEN": "inert"}), \
                        mock.patch.object(subject.urllib.request, "build_opener", return_value=opener):
                    with self.assertRaises(ValueError):
                        subject.open_api(path, subject.ARTIFACT["bytes"])
                self.assertEqual(opener.open.call_count, 1)
        # The real no-redirect hook returns no redirected Request, even to a
        # second otherwise admitted host. urllib raises that HTTPError.
        self.assertIsNone(subject.NoRedirect().redirect_request(None, None, 302, "", {}, "https://example"))
        opener = mock.Mock()
        opener.open.side_effect = urllib.error.HTTPError("https://api.github.com/", 302,
            "fixture", {"Location": "https://fixture.blob.core.windows.net/a"}, io.BytesIO())
        with mock.patch.dict(os.environ, {"GH_READ_TOKEN": "inert"}), \
                mock.patch.object(subject.urllib.request, "build_opener", return_value=opener):
            with self.assertRaises(urllib.error.HTTPError):
                subject.open_api("/actions/runs/" + str(subject.RUN))
        self.assertEqual(opener.open.call_count, 1)

    def test_actual_private_git_fixture_ignores_inherited_git_overrides_and_detects_source_change(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            path = root / "carr-library/scripts/fixture.py"
            path.parent.mkdir(parents=True)
            path.write_text("original = True\n", encoding="utf-8")
            env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
            env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                       GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1")
            def git(*args):
                return subprocess.check_output(["git", "-C", str(root), *args],
                                               env=env, timeout=20).decode("ascii").strip()
            git("init", "-q")
            git("config", "user.name", "Finite source fixture")
            git("config", "user.email", "fixture@example.invalid")
            hooks = root / "empty-hooks"
            hooks.mkdir()
            git("config", "core.hooksPath", str(hooks))
            git("add", "carr-library")
            git("commit", "-qm", "finite source")
            expected = git("rev-parse", "HEAD")
            bad = dict(GITHUB_SHA=expected, GIT_DIR=str(root / "absent"),
                GIT_WORK_TREE=str(root / "foreign"), GIT_INDEX_FILE=str(root / "foreign-index"),
                GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="core.bare", GIT_CONFIG_VALUE_0="true")
            with mock.patch.object(subject, "ROOT", root), mock.patch.dict(os.environ, bad):
                identity = subject.source_identity()
                self.assertEqual(identity["commit"], expected)
                self.assertEqual(identity["tree"], git("rev-parse", "HEAD^{tree}"))
                self.assertTrue(identity["clean"])
                path.write_text("changed = True\n", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "changed or extra"):
                    subject.source_identity()

    def test_fixed_github_output_plan_stays_in_real_runner_temp_and_has_only_bounded_integers(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            target = root / "output"
            target.write_bytes(b"")
            with mock.patch.dict(os.environ, {"RUNNER_TEMP": str(root), "GITHUB_OUTPUT": str(target)}):
                subject.write_plan(3, "a" * 64)
                self.assertEqual(target.read_bytes(), b"shards=[0,1,2]\nmanifest_sha256=" + b"a" * 64 + b"\n")
                for count in (0, True, subject.MAX_SHARDS + 1):
                    with self.subTest(count=count), self.assertRaises(ValueError):
                        subject.write_plan(count, "a" * 64)
                self.assertEqual(target.read_bytes(), b"shards=[0,1,2]\nmanifest_sha256=" + b"a" * 64 + b"\n")
            outside = root.parent / (root.name + "-outside")
            outside.write_bytes(b"untouched")
            try:
                with mock.patch.dict(os.environ, {"RUNNER_TEMP": str(root), "GITHUB_OUTPUT": str(outside)}):
                    with self.assertRaisesRegex(ValueError, "outside runner"):
                        subject.write_plan(1, "a" * 64)
                self.assertEqual(outside.read_bytes(), b"untouched")
            finally:
                outside.unlink()

    def test_actual_main_reads_one_fixed_archive_and_frames_complete_manifest_before_bounded_plan(self):
        selected = originals()
        raw, pin = archive(selected, {"outside.bin": b"opaque"})
        collector = dict(commit="a" * 40, tree="b" * 40, clean=True)
        calls = []
        def read(path, archive_bytes=0):
            calls.append((path, archive_bytes))
            if path.endswith("/zip"):
                self.assertEqual(archive_bytes, len(raw))
                return raw
            run, jobs, artifact = binding()
            value = jobs if "/attempts/" in path else artifact if "/artifacts/" in path else run
            return subject.encoded(value)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            target = root / "output"
            target.write_bytes(b"")
            output = io.StringIO()
            with mock.patch.object(subject, "ARTIFACT", pin), \
                    mock.patch.object(subject, "open_api", side_effect=read), \
                    mock.patch.object(subject, "source_identity", return_value=collector) as identity, \
                    mock.patch.dict(os.environ, {"RUNNER_TEMP": str(root), "GITHUB_OUTPUT": str(target)}), \
                    contextlib.redirect_stdout(output):
                self.assertEqual(subject.main(["--phase", "inspect"]), 0)
            manifest = subject.decode(metadata(output.getvalue(), "manifest.json"))
            self.assertEqual(manifest["original_inventory"], subject.decode(selected["final.json"])["original_evidence"])
            self.assertEqual(len(manifest["original_inventory"]), 126)
            self.assertEqual(manifest["source_gate_expectation"], subject.SOURCE_GATES)
            self.assertEqual(manifest["source_gate_expectation"]["required_methods"], 429)
            self.assertEqual(manifest["source_gate_readmission"], "NOT_RUN_BY_COLLECTOR")
            self.assertEqual(manifest["primary_job_log"], "NOT_REQUESTED_PRIOR_COMPARABLE_PRIMARY_OVERSIZED")
            self.assertEqual(manifest["original_final_status"], "FAIL")
            self.assertEqual(manifest["native_acceptance"], "NOT_READMITTED_BY_COLLECTOR")
            self.assertEqual(subject.decode(metadata(output.getvalue(), "binding-before.json"))["run"]["id"], subject.RUN)
            self.assertEqual(subject.decode(metadata(output.getvalue(), "binding-after.json"))["artifact"]["digest"],
                             "sha256:" + pin["sha256"])
            plan_values = dict(line.split("=", 1) for line in target.read_text("ascii").splitlines())
            self.assertEqual(json.loads(plan_values["shards"]), list(range(manifest["shards"])))
            self.assertEqual(plan_values["manifest_sha256"],
                             hashlib.sha256(metadata(output.getvalue(), "manifest.json")).hexdigest())
            self.assertEqual(identity.call_count, 2)
            self.assertEqual(len(calls), 7)
            self.assertEqual(sum(path.endswith("/zip") for path, _ in calls), 1)
            self.assertFalse(rows(output.getvalue(), "RES02_ARCHIVE_ORIGINAL_CHUNK"))

    def test_changed_after_binding_or_collector_identity_cannot_emit_an_admitted_inventory(self):
        raw, pin = archive(originals())
        collector = dict(commit="a" * 40, tree="b" * 40, clean=True)
        for change in ("after_run", "collector_source"):
            with self.subTest(change=change):
                calls = []
                def read(path, archive_bytes=0):
                    calls.append(path)
                    if path.endswith("/zip"):
                        return raw
                    run, jobs, artifact = binding()
                    if change == "after_run" and len(calls) > 4:
                        run["run_attempt"] = 2
                    return subject.encoded(jobs if "/attempts/" in path else
                                           artifact if "/artifacts/" in path else run)
                after = {**collector, "tree": "c" * 40} if change == "collector_source" else collector
                output = io.StringIO()
                with mock.patch.object(subject, "ARTIFACT", pin), \
                        mock.patch.object(subject, "open_api", side_effect=read), \
                        mock.patch.object(subject, "source_identity", side_effect=[collector, after]), \
                        mock.patch.object(subject, "write_plan") as plan, contextlib.redirect_stdout(output):
                    with self.assertRaises(ValueError):
                        subject.main(["--phase", "inspect"])
                self.assertEqual(output.getvalue(), "")
                plan.assert_not_called()

    def test_unadmitted_cli_shard_is_refused_before_git_or_network(self):
        for argv in (["--phase", "inspect", "--shard", "0"],
                     ["--phase", "shard"], ["--phase", "shard", "--shard", "-1"],
                     ["--phase", "shard", "--shard", str(subject.MAX_SHARDS)]):
            with self.subTest(argv=argv), mock.patch.object(subject, "source_identity") as identity, \
                    mock.patch.object(subject, "open_api") as network:
                with self.assertRaises(ValueError):
                    subject.main(argv)
                identity.assert_not_called()
                network.assert_not_called()


def missing_inventory_originals(extra_body=b""):
    selected = originals(extra_body)
    final = subject.decode(selected["final.json"])
    del final["original_evidence"]
    final["error"] = "RuntimeError: original cleanup fixture failure"
    final["secondary_notes"] = ["A separate producer retention fixture failed."]
    selected["final.json"] = ("\ufeff" + json.dumps(final, ensure_ascii=False) + "\r\n").encode("utf-8")
    return selected

def run_missing_inventory_main(phase, fault=None):
    selected = missing_inventory_originals()
    raw, pin = archive(selected, {"outside.bin": b"opaque"})
    collector = dict(commit="a" * 40, tree="b" * 40, clean=True)
    calls, artifact_reads = [], 0
    def read(path, archive_bytes=0):
        nonlocal artifact_reads
        calls.append((path, archive_bytes))
        if path.endswith("/zip"):
            if archive_bytes != len(raw):
                raise AssertionError("Changed whole archive bound")
            return raw
        run, jobs, artifact = binding()
        if "/artifacts/" in path:
            artifact_reads += 1
            if (fault == "artifact_before" and artifact_reads == 1
                    or fault == "artifact_after" and artifact_reads == 2):
                artifact["digest"] = "sha256:" + "0" * 64
        value = jobs if "/attempts/" in path else artifact if "/artifacts/" in path else run
        return subject.encoded(value)
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        target = root / "output"
        target.write_bytes(b"")
        output, caught, code = io.StringIO(), None, None
        identities = [collector, {**collector, "tree": "c" * 40} if fault == "source_after" else collector]
        with mock.patch.object(subject, "ARTIFACT", pin), \
                mock.patch.object(subject, "open_api", side_effect=read), \
                mock.patch.object(subject, "source_identity", side_effect=identities) as identity, \
                mock.patch.object(subject, "write_plan", wraps=subject.write_plan) as plan, \
                mock.patch.dict(os.environ, {"RUNNER_TEMP": str(root), "GITHUB_OUTPUT": str(target)}), \
                contextlib.redirect_stdout(output):
            try:
                code = subject.main(["--phase", phase])
            except (ValueError, KeyError) as error:
                caught = error
        return dict(selected=selected, output=output.getvalue(), calls=calls, error=caught, code=code,
                    source_reads=identity.call_count, plan_calls=plan.call_count,
                    plan_bytes=target.read_bytes(), artifact=pin)

class NativeOriginalMissingInventoryContracts(FiniteBinding):
    def test_authenticated_missing_inventory_preserves_final_bytes_and_all126_archive_presence_rows(self):
        expected = missing_inventory_originals()
        final_raw = expected["final.json"]
        raw, pin = archive(expected, {"outside/opaque.py": b"raise AssertionError('not executable')\n"},
                           zipfile.ZIP_DEFLATED)
        selected, inventory = subject.read_archive(raw, pin)
        manifest = subject.build_diagnostic_manifest(selected, inventory, {"commit": "a" * 40})
        self.assertEqual(selected, expected)
        self.assertEqual(selected["final.json"], final_raw)
        self.assertEqual(manifest["status"], subject.RECOVERY_STATUS)
        self.assertIs(manifest["native_readmission"], False)
        self.assertIs(manifest["source_readmission"], False)
        self.assertIs(manifest["diagnostic_only"], True)
        self.assertEqual(manifest["producer_original_inventory"], "MISSING")
        self.assertNotIn("original_inventory", manifest)
        observed = manifest["archive_presence_inventory"]
        self.assertEqual(len(observed), 126)
        self.assertEqual([row["path"] for row in observed], list(subject.ORIGINALS))
        for row in observed:
            name = row["path"]
            if name in selected:
                self.assertEqual(row, dict(path=name, archive_presence="PRESENT",
                                           **subject.fingerprint(selected[name])))
            else:
                self.assertEqual(row, dict(path=name, archive_presence="ABSENT"))
        empty = next(row for row in observed if row["path"].endswith("loaded-driver-after-refusal.stderr.bin"))
        self.assertEqual(empty["bytes"], 0)
        self.assertEqual(empty["sha256"], hashlib.sha256(b"").hexdigest())
        self.assertEqual(manifest["original_final_status"], "FAIL")
        self.assertEqual(manifest["archive_extraction"], "NOT_RUN")
        self.assertEqual(manifest["driver_or_cleanup_operations"], "NOT_RUN")
        with self.assertRaises(KeyError):
            subject.validate_originals(selected)
        self.assertTrue(all(row["crc_verified"] for row in inventory))

    def test_recovery_refuses_present_malformed_foreign_or_different_missing_final_fields(self):
        with self.assertRaisesRegex(ValueError, "canonical"):
            subject.recover_missing_inventory(originals())
        for change in ("null", "empty", "mapping", "missing_schema", "foreign_control",
                       "wrong_status", "changed_after_identity", "duplicate_key"):
            with self.subTest(change=change):
                selected = missing_inventory_originals()
                final = subject.decode(selected["final.json"])
                if change == "null": final["original_evidence"] = None
                elif change == "empty": final["original_evidence"] = []
                elif change == "mapping": final["original_evidence"] = {}
                elif change == "missing_schema": del final["schema"]
                elif change == "foreign_control": final["control"] = "0" * 40
                elif change == "wrong_status": final["status"] = "PASS"
                elif change == "changed_after_identity": final["identity_after"]["product"]["tree"] = "0" * 40
                selected["final.json"] = subject.encoded(final)
                if change == "duplicate_key":
                    selected["final.json"] = selected["final.json"].replace(
                        b'"phase": "final"', b'"phase": "final", "phase": "final"')
                with self.assertRaises(ValueError):
                    subject.recover_missing_inventory(selected)

    def test_recovery_refuses_selected_aliases_nonbytes_and_unchanged_member_or_total_caps(self):
        base = missing_inventory_originals()
        for selected in ({key: value for key, value in base.items() if key != "final.json"},
                         {**base, "outside.bin": b"foreign"},
                         {**base, "native/report.json": "not original bytes"},
                         {**base, "final.json": b""}):
            with self.subTest(keys=list(selected)), self.assertRaises(ValueError):
                subject.recover_missing_inventory(selected)
        for name, value in (("MAX_ORIGINALS", 1), ("MAX_JSON", 1),
                            ("ORIGINALS", {**subject.ORIGINALS, "native/report.json": 1})):
            with self.subTest(bound=name), mock.patch.object(subject, name, value):
                with self.assertRaises(ValueError):
                    subject.recover_missing_inventory(base)
        with mock.patch.object(subject, "MAX_META", 1):
            with self.assertRaisesRegex(ValueError, "diagnostic manifest"):
                subject.build_diagnostic_manifest(base, [], {"commit": "a" * 40})

    def test_explicit_recovery_main_rechecks_all_fixed_bindings_and_labels_manifest_without_producer_rows(self):
        result = run_missing_inventory_main("recover-inspect")
        self.assertIsNone(result["error"])
        self.assertEqual(result["code"], 0)
        manifest = subject.decode(metadata(result["output"], "manifest.json"))
        self.assertEqual(manifest["status"], subject.RECOVERY_STATUS)
        self.assertEqual(manifest["source_gate_expectation"], subject.SOURCE_GATES)
        self.assertEqual(manifest["source_gate_readmission"], "NOT_RUN_BY_COLLECTOR")
        self.assertEqual(manifest["producer_original_inventory"], "MISSING")
        self.assertIs(manifest["source_readmission"], False)
        self.assertIs(manifest["native_readmission"], False)
        self.assertNotIn("original_inventory", manifest)
        self.assertEqual(subject.decode(metadata(result["output"], "binding-before.json"))["run"]["id"], subject.RUN)
        self.assertEqual(subject.decode(metadata(result["output"], "binding-after.json"))["artifact"]["digest"],
                         "sha256:" + result["artifact"]["sha256"])
        completion = rows(result["output"], "RES02_ARCHIVE_COLLECTION")
        self.assertEqual(len(completion), 1)
        for key, value in subject.diagnostic_tags().items():
            self.assertEqual(completion[0][key], value)
            self.assertIs(type(completion[0][key]), type(value))
        self.assertEqual(completion[0]["original_final_status"], "FAIL")
        self.assertEqual(result["source_reads"], 2)
        self.assertEqual(result["plan_calls"], 1)
        self.assertEqual(len(result["calls"]), 7)
        self.assertEqual(sum(path.endswith("/zip") for path, _ in result["calls"]), 1)
        plan_values = dict(line.split("=", 1) for line in result["plan_bytes"].decode("ascii").splitlines())
        self.assertEqual(json.loads(plan_values["shards"]), list(range(manifest["shards"])))
        self.assertEqual(plan_values["manifest_sha256"],
                         hashlib.sha256(metadata(result["output"], "manifest.json")).hexdigest())
        self.assertFalse(rows(result["output"], "RES02_ARCHIVE_ORIGINAL_CHUNK"))
        final_entry = next(row for row in manifest["files"] if row["path"] == "final.json")
        self.assertEqual(final_entry["sha256"], hashlib.sha256(result["selected"]["final.json"]).hexdigest())

    def test_actual_diagnostic_shards_reconstruct_complete_final_binary_and_empty_originals_without_acceptance(self):
        expected = missing_inventory_originals(b"\x00\xff" * (subject.CHUNK * subject.SHARD_CHUNKS // 2 + 7))
        raw, pin = archive(expected, {"outside.bin": b"unselected"}, zipfile.ZIP_DEFLATED)
        selected, inventory = subject.read_archive(raw, pin)
        manifest = subject.build_diagnostic_manifest(selected, inventory, {"commit": "a" * 40})
        self.assertGreater(manifest["shards"], 1)
        parts, global_ids = {}, []
        for shard in range(manifest["shards"]):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                subject.emit_shard(manifest, selected, shard, diagnostic=True)
            headers = rows(output.getvalue(), "RES02_ARCHIVE_SHARD")
            completions = rows(output.getvalue(), "RES02_ARCHIVE_COLLECTION")
            self.assertEqual(len(headers), 1)
            self.assertEqual(len(completions), 1)
            for value in (headers[0], completions[0]):
                for key, expected_value in subject.diagnostic_tags().items():
                    self.assertEqual(value[key], expected_value)
                    self.assertIs(type(value[key]), type(expected_value))
            self.assertLessEqual(completions[0]["chunks"], subject.SHARD_CHUNKS)
            self.assertLessEqual(completions[0]["raw_bytes"], subject.SHARD_CHUNKS * subject.CHUNK)
            self.assertTrue(all(len(line.encode("ascii")) + 1 <= subject.MAX_FRAME
                                for line in output.getvalue().splitlines()))
            for frame in rows(output.getvalue(), "RES02_ARCHIVE_ORIGINAL_CHUNK"):
                parts.setdefault(frame["path"], []).append(frame)
                global_ids.append(frame["global_chunk"])
        self.assertEqual(global_ids, list(range(manifest["chunks"])))
        for entry in manifest["files"]:
            frames = parts.get(entry["path"], [])
            self.assertEqual([part["index"] for part in frames], list(range(entry["chunks"])))
            reconstructed = b"".join(base64.b64decode(part["data_base64"], validate=True) for part in frames)
            self.assertEqual(reconstructed, expected[entry["path"]])
            self.assertEqual(subject.fingerprint(reconstructed),
                             {"bytes": entry["bytes"], "sha256": entry["sha256"]})
        self.assertEqual(b"".join(base64.b64decode(part["data_base64"], validate=True)
                                 for part in parts["final.json"]), expected["final.json"])

    def test_mixed_modes_changed_originals_and_forged_recovery_tags_never_emit_diagnostic_success(self):
        selected = missing_inventory_originals()
        manifest = subject.build_diagnostic_manifest(selected, [], {"commit": "a" * 40})
        canonical = subject.build_manifest(originals(), [], {"commit": "a" * 40})
        changes = [(canonical, True), (manifest, False), (manifest, 1)]
        for key, value in (("status", "COLLECTED_EXACT_ARTIFACT_ORIGINALS"),
                           ("native_readmission", True), ("source_readmission", 0),
                           ("producer_original_inventory", "AVAILABLE"), ("original_inventory", [])):
            changes.append(({**manifest, key: value}, True))
        for changed, mode in changes:
            with self.subTest(mode=mode, keys=list(changed)), contextlib.redirect_stdout(io.StringIO()) as output:
                with self.assertRaisesRegex(ValueError, "cannot be mixed"):
                    subject.emit_shard(changed, selected, 0, diagnostic=mode)
                self.assertEqual(output.getvalue(), "")
        selected["final.json"] += b"changed"
        output = io.StringIO()
        with contextlib.redirect_stdout(output), self.assertRaisesRegex(ValueError, "changed before"):
            subject.emit_shard(manifest, selected, 0, diagnostic=True)
        self.assertFalse(rows(output.getvalue(), "RES02_ARCHIVE_COLLECTION"))

    def test_recovery_cli_bounds_and_canonical_missing_inventory_refusal_remain_explicit(self):
        for argv in (["--phase", "recover-inspect", "--shard", "0"],
                     ["--phase", "recover-shard"],
                     ["--phase", "recover-shard", "--shard", "-1"],
                     ["--phase", "recover-shard", "--shard", str(subject.MAX_SHARDS)]):
            with self.subTest(argv=argv), mock.patch.object(subject, "source_identity") as identity, \
                    mock.patch.object(subject, "open_api") as network:
                with self.assertRaises(ValueError):
                    subject.main(argv)
                identity.assert_not_called()
                network.assert_not_called()
        result = run_missing_inventory_main("inspect")
        self.assertIsInstance(result["error"], KeyError)
        self.assertEqual(result["error"].args, ("original_evidence",))
        self.assertEqual(result["output"], "")
        self.assertEqual(result["plan_calls"], 0)

    def test_recovery_foreign_before_after_binding_or_changed_checkout_emits_no_admitted_diagnostic(self):
        for fault in ("artifact_before", "artifact_after", "source_after"):
            with self.subTest(fault=fault):
                result = run_missing_inventory_main("recover-inspect", fault)
                self.assertIsInstance(result["error"], ValueError)
                self.assertIsNone(result["code"])
                self.assertEqual(result["output"], "")
                self.assertEqual(result["plan_calls"], 0)
                self.assertEqual(result["plan_bytes"], b"")


class OwnedServiceOriginalCollectionContracts(FiniteBinding):
    def test_unbound_or_invalid_terminal_pins_refuse_before_git_token_and_network(self):
        changes = [dict(RUN=None), dict(ATTEMPT=None), dict(JOB=None),
            dict(RUN=True), dict(ATTEMPT=True), dict(JOB=True),
            dict(RUN_CONCLUSION=None), dict(JOB_CONCLUSION=None),
            dict(RUN_CONCLUSION="in_progress"), dict(JOB_CONCLUSION="queued")]
        for name in ("id", "name", "bytes", "sha256"):
            changes.append(dict(ARTIFACT={**subject.ARTIFACT, name: None}))
        changes.extend((dict(ARTIFACT={**subject.ARTIFACT, "id": True}),
            dict(ARTIFACT={**subject.ARTIFACT, "bytes": True}),
            dict(ARTIFACT={**subject.ARTIFACT, "sha256": "G" * 64}),
            dict(ARTIFACT={**subject.ARTIFACT, "name": "old-unrelated-artifact"}),
            dict(SOURCE_GATES={**subject.SOURCE_GATES, "run_id": "1"})))
        for changed in changes:
            with self.subTest(changed=changed), mock.patch.multiple(subject, **changed), \
                    mock.patch.dict(os.environ, {}, clear=True), \
                    mock.patch.object(subject, "source_identity") as identity, \
                    mock.patch.object(subject.urllib.request, "build_opener") as network:
                with self.assertRaises(ValueError):
                    subject.main(["--phase", "inspect"])
                with self.assertRaises(ValueError):
                    subject.open_api("/actions/runs/" + str(subject.RUN))
                identity.assert_not_called()
                network.assert_not_called()

    def test_exact19_service_originals_keep_old107_order_caps_raw_failures_and_absence(self):
        service = {
            "owned-service-baseline.json": 8388608,
            "owned-service-finalize.json": 8388608,
            "owned-endpoint-cleanup.json": 8388608,
            "owned-service/baseline.audio.json": 8388608,
            "owned-service/baseline.request.json": 65536,
            "owned-service/baseline.json": 8388608,
            "owned-service/baseline.stdout.bin": 262144,
            "owned-service/baseline.stderr.bin": 262144,
            "owned-service/finalize.audio.json": 8388608,
            "owned-service/finalize.request.json": 65536,
            "owned-service/finalize.json": 8388608,
            "owned-service/finalize.stdout.bin": 262144,
            "owned-service/finalize.stderr.bin": 262144,
            "owned-service/cleanup.audio.json": 8388608,
            "owned-service/cleanup.request.json": 65536,
            "owned-service/cleanup.owner.json": 8388608,
            "owned-service/cleanup.final-audio.json": 8388608,
            "owned-service/cleanup.stderr.bin": 262144,
            "owned-service/finalize.handoff.json": 65536,
        }
        legacy = [[name, cap] for name, cap in subject.ORIGINALS.items() if name not in service]
        self.assertEqual(len(legacy), 107)
        self.assertEqual(hashlib.sha256(json.dumps(legacy, separators=(",", ":")).encode("ascii")).hexdigest(),
                         "32013fc224f0ae5a1ef5e1093a6b4d59a0297167a9dbef412bbc96e6113e0569")
        self.assertEqual(list(subject.ORIGINALS)[62:81], list(service))
        self.assertEqual({name: subject.ORIGINALS[name] for name in service}, service)
        expected = originals()
        first_raw = b'{"status":"FAIL","error":"original DeleteService failure","secondary_notes":["later close failure"]}\r\n'
        for name in service:
            expected[name] = (b"" if name.endswith(".stderr.bin") else
                              b"\x00\xffordinary original\r\n" if name.endswith(".stdout.bin") else first_raw)
        expected = finish(expected)
        raw, pin = archive(expected, compression=zipfile.ZIP_DEFLATED)
        selected, inventory = subject.read_archive(raw, pin)
        self.assertEqual(selected, expected)
        subject.validate_originals(selected)
        self.assertTrue(all(row["crc_verified"] for row in inventory))
        for name in service:
            with self.subTest(original=name):
                absent = finish({key: value for key, value in selected.items() if key != name})
                admitted = subject.validate_originals(absent)
                self.assertEqual(next(row for row in admitted["original_evidence"] if row["path"] == name),
                                 dict(path=name, status="ABSENT"))
                absent[name] = expected[name]
                with self.assertRaisesRegex(ValueError, "silently introduced"):
                    subject.validate_originals(absent)
                reduced = {**subject.ORIGINALS, name: 1}
                if len(expected[name]) > 1:
                    with mock.patch.object(subject, "ORIGINALS", reduced), self.assertRaisesRegex(ValueError, "member bound"):
                        subject.read_archive(raw, pin)
        final = subject.decode(selected["final.json"])
        final["status"] = "CURRENT_PRODUCT_READER_SCRIPT_SYNTH_PCM_OBSERVED_WITH_OWNED_CLEANUP"
        final["error"] = None
        selected["final.json"] = subject.encoded(final)
        raw, pin = archive(selected, compression=zipfile.ZIP_DEFLATED)
        selected, inventory = subject.read_archive(raw, pin)
        manifest = subject.build_manifest(selected, inventory, {"commit": "a" * 40})
        self.assertEqual(manifest["original_final_status"], final["status"])
        self.assertEqual(manifest["native_acceptance"], "NOT_READMITTED_BY_COLLECTOR")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            subject.emit_shard(manifest, selected, 0)
        self.assertEqual(rows(output.getvalue(), "RES02_ARCHIVE_COLLECTION")[0]["original_final_status"],
                         final["status"])
        self.assertEqual(selected["owned-service/baseline.json"], first_raw)

    def test_actual_inspect_manifest_hash_binds_canonical_and_diagnostic_shards_before_output(self):
        for diagnostic in (False, True):
            with self.subTest(diagnostic=diagnostic):
                selected = missing_inventory_originals() if diagnostic else originals()
                raw, pin = archive(selected, {"outside.bin": b"opaque"})
                collector = dict(commit="a" * 40, tree="b" * 40, clean=True)
                def read(path, archive_bytes=0):
                    if path.endswith("/zip"):
                        self.assertEqual(archive_bytes, len(raw))
                        return raw
                    run, jobs, artifact = binding()
                    return subject.encoded(jobs if "/attempts/" in path else
                                           artifact if "/artifacts/" in path else run)
                prefix = "recover-" if diagnostic else ""
                with tempfile.TemporaryDirectory() as directory:
                    root = Path(directory).resolve()
                    target = root / "output"
                    target.write_bytes(b"")
                    output = io.StringIO()
                    with mock.patch.object(subject, "ARTIFACT", pin), \
                            mock.patch.object(subject, "open_api", side_effect=read), \
                            mock.patch.object(subject, "source_identity", return_value=collector), \
                            mock.patch.dict(os.environ, {"RUNNER_TEMP": str(root), "GITHUB_OUTPUT": str(target)}):
                        with contextlib.redirect_stdout(output):
                            self.assertEqual(subject.main(["--phase", prefix + "inspect"]), 0)
                        manifest_raw = metadata(output.getvalue(), "manifest.json")
                        manifest = subject.decode(manifest_raw)
                        plan = dict(line.split("=", 1) for line in target.read_text("ascii").splitlines())
                        self.assertEqual(plan["manifest_sha256"], hashlib.sha256(manifest_raw).hexdigest())
                        self.assertEqual(json.loads(plan["shards"]), list(range(manifest["shards"])))
                        for wrong in ("0" * 64, "A" * 64, "", "g" * 64):
                            refused = io.StringIO()
                            with contextlib.redirect_stdout(refused), self.assertRaises(ValueError):
                                subject.main(["--phase", prefix + "shard", "--shard", "0",
                                              "--manifest-sha256", wrong])
                            self.assertEqual(refused.getvalue(), "")
                        opened = io.StringIO()
                        with contextlib.redirect_stdout(opened):
                            self.assertEqual(subject.main(["--phase", prefix + "shard", "--shard", "0",
                                                          "--manifest-sha256", plan["manifest_sha256"]]), 0)
                        self.assertEqual(rows(opened.getvalue(), "RES02_ARCHIVE_SHARD")[0]["manifest_sha256"],
                                         plan["manifest_sha256"])
                        entries = rows(opened.getvalue(), "RES02_ARCHIVE_ORIGINAL_CHUNK")
                        self.assertTrue(entries)
                        for entry in entries:
                            block = base64.b64decode(entry["data_base64"], validate=True)
                            self.assertEqual(block, selected[entry["path"]][
                                entry["index"] * subject.CHUNK:(entry["index"] + 1) * subject.CHUNK])
                        actual_reader = subject.read_archive
                        def changed_inventory(body, bound):
                            files, inventory = actual_reader(body, bound)
                            inventory[-1] = {**inventory[-1], "sha256": "f" * 64}
                            return files, inventory
                        refused = io.StringIO()
                        with mock.patch.object(subject, "read_archive", side_effect=changed_inventory), \
                                contextlib.redirect_stdout(refused), self.assertRaisesRegex(ValueError, "inspect plan"):
                            subject.main(["--phase", prefix + "shard", "--shard", "0",
                                          "--manifest-sha256", plan["manifest_sha256"]])
                        self.assertEqual(refused.getvalue(), "")

if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    def all_ids(node):
        if isinstance(node, unittest.TestSuite):
            return [name for child in node for name in all_ids(child)]
        return [node.id()]
    required = all_ids(suite)
    if len(required) != 31 or len(set(required)) != 31:
        raise RuntimeError("All31 complete collector contracts are required.")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print("RES02_ARCHIVE_SOURCE_CONTRACTS " + json.dumps(dict(
        methods=required, tests_run=result.testsRun, failures=len(result.failures),
        errors=len(result.errors), skipped=len(result.skipped)), separators=(",", ":")), flush=True)
    if not result.wasSuccessful() or result.testsRun != 31 or result.skipped:
        raise SystemExit(1)
