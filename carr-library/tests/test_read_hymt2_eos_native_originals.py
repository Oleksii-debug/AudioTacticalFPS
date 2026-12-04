"""Finite inert contracts for one fixed, already completed Hy-MT2 artifact."""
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

PROJECT = Path(__file__).resolve().parents[1]
SCRIPT = PROJECT / "scripts/read_hymt2_eos_native_originals.py"
spec = importlib.util.spec_from_file_location("hymt2_originals", SCRIPT)
subject = importlib.util.module_from_spec(spec)
spec.loader.exec_module(subject)

PROOF = PROJECT / "docs/evidence/hy-mt2-prospective-native-20261204/actual-6fb8/windows/originals"
METADATA = PROJECT / "packaging/hymt2-qualification/originals"
OPAQUE = "unselected/opaque.py"
BODY = "res09-hymt2-native/probe/fixture-original.txt"
EMPTY = "res09-hymt2-native/probe/fixture-empty.txt"
PAD = "res09-hymt2-native/probe/finite-padding-0000.json"


def originals(extra_body=b""):
    # The source/outer rows are the exact actual primary originals, not a
    # fabricated success receipt. Each read is checked against a compiled pin.
    members = {}
    for name, pin in subject.EXPECTED_SOURCE.items():
        raw = (PROOF / name.removeprefix("res09-hymt2-evidence/")).read_bytes()
        if subject.fingerprint(raw) != pin:
            raise AssertionError("The original proof fixture changed")
        members[name] = raw
    for name, pin in subject.FIXED_METADATA.items():
        raw = (METADATA / name.removeprefix("res09-hymt2-native/assets/originals/")).read_bytes()
        if subject.fingerprint(raw) != pin:
            raise AssertionError("The original fixed metadata fixture changed")
        members[name] = raw
    members[BODY] = b"\xef\xbb\xbf" + "Українська 😀\r\n".encode("utf-8") + extra_body
    members[EMPTY] = b""
    members[OPAQUE] = b"raise AssertionError('This archive member must never execute')\n"
    for index in range(subject.EXACT_FILES - len(members)):
        members["res09-hymt2-native/probe/finite-padding-%04d.json" % index] = b'{"inert":true}\r\n'
    if len(members) != 1029:
        raise AssertionError("The finite fixture must exercise the exact real file count")
    return members


def archive(members, compression=zipfile.ZIP_STORED):
    target = io.BytesIO()
    with zipfile.ZipFile(target, "w", compression=compression) as stream:
        for name, raw in members.items():
            stream.writestr(name, raw)
    raw = target.getvalue()
    return raw, {**subject.ARTIFACT, **subject.fingerprint(raw)}


def admitted(members=None, compression=zipfile.ZIP_STORED):
    members = originals() if members is None else members
    raw, pin = archive(members, compression)
    selected, inventory = subject.read_archive(raw, pin)
    return raw, pin, selected, inventory


def replace_padding(members, name, raw=b"x"):
    members = dict(members)
    del members[PAD]
    members[name] = raw
    return members


def binding():
    run = dict(id=subject.RUN, head_sha=subject.CONTROL, head_branch=subject.BRANCH,
        run_attempt=subject.ATTEMPT, status="completed", conclusion="failure", event="push",
        path=subject.WORKFLOW, pull_requests=[])
    jobs = [dict(id=identifier, run_id=subject.RUN, head_sha=subject.CONTROL,
                 head_branch=subject.BRANCH, run_attempt=subject.ATTEMPT,
                 name=name, status="completed", conclusion=conclusion)
            for identifier, (name, conclusion) in subject.JOBS.items()]
    artifact = dict(id=subject.ARTIFACT["id"], name=subject.ARTIFACT["name"],
        size_in_bytes=subject.ARTIFACT["bytes"], digest="sha256:" + subject.ARTIFACT["sha256"],
        expired=False, workflow_run=dict(id=subject.RUN, head_sha=subject.CONTROL,
                                         head_branch=subject.BRANCH))
    return run, dict(total_count=2, jobs=jobs), artifact


def rows(text, kind):
    return [json.loads(line[len(kind) + 1:]) for line in text.splitlines() if line.startswith(kind + " ")]


def metadata(text, name):
    frames = [row for row in rows(text, "HYMT2_ARCHIVE_META_CHUNK") if row["path"] == name]
    if not frames:
        raise AssertionError("Missing original metadata frames")
    if [row["index"] for row in frames] != list(range(frames[0]["chunks"])):
        raise AssertionError("Incomplete metadata frame sequence")
    raw = b"".join(base64.b64decode(row["data_base64"], validate=True) for row in frames)
    for row in frames:
        if subject.fingerprint(raw) != {"bytes": row["bytes"], "sha256": row["sha256"]}:
            raise AssertionError("Changed original metadata")
    return raw


class HyMT2OriginalCollectionContracts(unittest.TestCase):
    def test_exact1029_crc_inventory_keeps_original_bytes_and_never_executes_opaque_member(self):
        expected = originals()
        raw, pin = archive(expected, zipfile.ZIP_DEFLATED)
        with mock.patch.object(zipfile.ZipFile, "extract", side_effect=AssertionError("No extraction")), \
                mock.patch.object(zipfile.ZipFile, "extractall", side_effect=AssertionError("No extraction")):
            selected, inventory = subject.read_archive(raw, pin)
        self.assertEqual(len(inventory), 1029)
        self.assertEqual(selected, {**{name: body for name, body in expected.items()
                                     if name != OPAQUE}, subject.ARCHIVE_PATH: raw})
        final = subject.validate_originals(selected)
        self.assertEqual(final["status"], "FAIL")
        self.assertEqual(final["error"]["message"], "Owned process log exceeded its byte allowance.")
        self.assertEqual(selected[EMPTY], b"")
        self.assertEqual(selected[BODY], expected[BODY])
        self.assertTrue(all(item["crc_verified"] for item in inventory))
        outside = next(item for item in inventory if item["path"] == OPAQUE)
        self.assertFalse(outside["selected"])
        self.assertEqual(outside["sha256"], hashlib.sha256(expected[OPAQUE]).hexdigest())
        self.assertNotIn(OPAQUE, selected)

    def test_exact_entry_count_whole_zip_digest_and_original_outer_presence_are_required(self):
        members = originals()
        raw, pin = archive(members)
        for changed in ({**pin, "sha256": "0" * 64}, {**pin, "bytes": pin["bytes"] + 1}):
            with self.subTest(pin=changed), self.assertRaisesRegex(ValueError, "authenticated"):
                subject.read_archive(raw, changed)
        for count in (1028, 1030):
            altered = dict(members)
            if count == 1028:
                del altered[PAD]
            else:
                altered["additional.json"] = b"{}"
            body, changed = archive(altered)
            with self.subTest(count=count), self.assertRaisesRegex(ValueError, "exact1029"):
                subject.read_archive(body, changed)
        missing = dict(members)
        missing["unselected/absent.json"] = missing.pop(subject.OUTER_PATH)
        body, changed = archive(missing)
        with self.assertRaisesRegex(ValueError, "outer receipt is absent"):
            subject.read_archive(body, changed)
        members[subject.OUTER_PATH] = b""
        _, _, selected, _ = admitted(members)
        with self.assertRaisesRegex(ValueError, "actual primary"):
            subject.validate_originals(selected)

    def test_ambiguous_paths_case_collisions_nul_directories_and_links_refuse_before_payload_read(self):
        members = originals()
        for name in ("../foreign", "/foreign", "part\\foreign", "part//foreign",
                     "RES09-hymt2-evidence/native.json", "part:foreign", "directory/"):
            with self.subTest(name=name):
                raw, pin = archive(replace_padding(members, name))
                with mock.patch.object(zipfile.ZipFile, "open", side_effect=AssertionError("No payload")) as opened:
                    with self.assertRaisesRegex(ValueError, "ambiguous"):
                        subject.read_archive(raw, pin)
                    opened.assert_not_called()
        raw, pin = archive(replace_padding(members, "badXname"))
        raw = raw.replace(b"badXname", b"bad\x00name")
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            subject.read_archive(raw, {**pin, **subject.fingerprint(raw)})
        target = io.BytesIO()
        with zipfile.ZipFile(target, "w") as stream:
            for name, body in members.items():
                if name == PAD:
                    link = zipfile.ZipInfo("foreign-link")
                    link.create_system = 3
                    link.external_attr = (stat.S_IFLNK | 0o777) << 16
                    stream.writestr(link, "../outside")
                else:
                    stream.writestr(name, body)
        raw = target.getvalue()
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            subject.read_archive(raw, subject.fingerprint(raw))

    def test_corrupt_unselected_member_crc_is_not_ignored(self):
        members = originals()
        raw, pin = archive(members)
        original = members[OPAQUE]
        raw = raw.replace(original, original.replace(b"raise", b"Raise"), 1)
        with self.assertRaises(zipfile.BadZipFile):
            subject.read_archive(raw, {**pin, **subject.fingerprint(raw)})

    def test_unchanged_expanded_member_selected_and_metadata_bounds_remain_enforced(self):
        raw, pin = archive(originals())
        for key, limit in (("MAX_EXPANDED", 1), ("MAX_MEMBER", 1), ("MAX_ORIGINALS", len(raw))):
            with self.subTest(bound=key), mock.patch.object(subject, key, limit), \
                    mock.patch.object(zipfile.ZipFile, "open", side_effect=AssertionError("No payload")) as opened:
                with self.assertRaisesRegex(ValueError, "bound"):
                    subject.read_archive(raw, pin)
                opened.assert_not_called()
        _, pin, selected, inventory = admitted()
        with mock.patch.object(subject, "ARTIFACT", pin), mock.patch.object(subject, "MAX_META", 8):
            with self.assertRaisesRegex(ValueError, "manifest"):
                subject.build_manifest(selected, inventory, {"commit": "a" * 40})
        self.assertEqual(subject.MAX_EXPANDED, 128 * 1024**2)
        self.assertEqual(subject.MAX_MEMBER, 32 * 1024**2)
        self.assertEqual(subject.MAX_ORIGINALS, 64 * 1024**2)

    def test_exact_both_job_conclusions_attempts_and_artifact_owner_are_required(self):
        subject.validate_binding(*binding())
        for change in ("attempt", "bool_attempt", "head", "branch", "run_success",
                       "job_success", "linux_failed", "job_attempt", "extra_job", "missing_job",
                       "duplicate_job", "job_name", "artifact_digest", "artifact_owner", "artifact_size", "expired"):
            with self.subTest(change=change):
                run, jobs, artifact = binding()
                if change == "attempt": run["run_attempt"] = 2
                elif change == "bool_attempt": run["run_attempt"] = True
                elif change == "head": run["head_sha"] = "0" * 40
                elif change == "branch": run["head_branch"] += "-foreign"
                elif change == "run_success": run["conclusion"] = "success"
                elif change == "job_success": jobs["jobs"][0]["conclusion"] = "success"
                elif change == "linux_failed": jobs["jobs"][1]["conclusion"] = "failure"
                elif change == "job_attempt": jobs["jobs"][0]["run_attempt"] = 2
                elif change == "extra_job": jobs["jobs"].append(copy.deepcopy(jobs["jobs"][0]))
                elif change == "missing_job": jobs["jobs"].pop()
                elif change == "duplicate_job": jobs["jobs"][1] = copy.deepcopy(jobs["jobs"][0])
                elif change == "job_name": jobs["jobs"][0]["name"] += " foreign"
                elif change == "artifact_digest": artifact["digest"] = "sha256:" + "0" * 64
                elif change == "artifact_owner": artifact["workflow_run"]["id"] += 1
                elif change == "artifact_size": artifact["size_in_bytes"] += 1
                elif change == "expired": artifact["expired"] = True
                with self.assertRaises(ValueError):
                    subject.validate_binding(run, jobs, artifact)

    def test_original_failed_outer_identity_is_required_without_any_inner_quality_promotion(self):
        _, pin, selected, inventory = admitted()
        for change in ("status", "quality", "product", "control", "control_tree", "after"):
            with self.subTest(change=change):
                altered = dict(selected)
                final = subject.decode(altered[subject.OUTER_PATH])
                if change == "status": final["status"] = "PASS"
                elif change == "quality": final["quality_acceptance"] = "PASS"
                elif change == "product": final["identity_before"]["product"]["commit"] = "0" * 40
                elif change == "control": final["identity_before"]["control_commit"] = "0" * 40
                elif change == "control_tree": final["identity_before"]["control_tree"] = "0" * 40
                elif change == "after": final["identity_after"]["product"]["tree"] = "0" * 40
                altered[subject.OUTER_PATH] = subject.encoded(final)
                with self.assertRaisesRegex(ValueError, "actual primary"):
                    subject.validate_originals(altered)
                # Exercise the independent semantic guard after an inert
                # test-only repin; actual production always requires the fixed hash.
                repinned = {**subject.EXPECTED_SOURCE,
                            subject.OUTER_PATH: subject.fingerprint(altered[subject.OUTER_PATH])}
                with mock.patch.object(subject, "EXPECTED_SOURCE", repinned), self.assertRaises(ValueError):
                    subject.validate_originals(altered)
        for raw in (b'{"status":"FAIL","status":"PASS"}', b'{"value":NaN}'):
            with self.assertRaises(ValueError):
                subject.decode(raw)
        with mock.patch.object(subject, "ARTIFACT", pin):
            manifest = subject.build_manifest(selected, inventory, {"commit": "a" * 40})
        self.assertEqual(manifest["original_final_status"], "FAIL")
        self.assertEqual(manifest["native_acceptance"], "NOT_READMITTED_BY_COLLECTOR")
        self.assertEqual(manifest["quality_acceptance"], "NOT_ACCEPTED")

    def test_missing_changed_foreign_or_falsely_indexed_originals_never_form_a_complete_manifest(self):
        _, pin, selected, inventory = admitted()
        source = next(iter(subject.EXPECTED_SOURCE))
        notice = next(iter(subject.FIXED_METADATA))
        for change in ("missing", "body", "notice", "foreign_selected", "archive_body", "inventory_hash",
                       "missing_inventory", "duplicate_inventory", "selected_flag"):
            with self.subTest(change=change):
                altered, index = dict(selected), copy.deepcopy(inventory)
                if change == "missing": del altered[source]
                elif change == "body": altered[source] += b"foreign"
                elif change == "notice": altered[notice] += b"foreign"
                elif change == "foreign_selected": altered["unadmitted.bin"] = b"foreign"
                elif change == "archive_body": altered[subject.ARCHIVE_PATH] += b"foreign"
                elif change == "inventory_hash":
                    next(row for row in index if row["path"] == source)["sha256"] = "0" * 64
                elif change == "missing_inventory": index.pop()
                elif change == "duplicate_inventory": index[-1] = copy.deepcopy(index[0])
                elif change == "selected_flag":
                    next(row for row in index if row["path"] == source)["selected"] = False
                with mock.patch.object(subject, "ARTIFACT", pin), self.assertRaises(ValueError):
                    subject.build_manifest(altered, index, {"commit": "a" * 40})
        # An absent optional original is recorded explicitly, never synthesized.
        members = originals()
        members["unselected/absent-notice.txt"] = members.pop(notice)
        _, absent_pin, absent, index = admitted(members)
        with mock.patch.object(subject, "ARTIFACT", absent_pin):
            manifest = subject.build_manifest(absent, index, {"commit": "a" * 40})
        self.assertEqual(manifest["fixed_metadata_originals"][notice]["status"], "ABSENT")

    def test_actual_multishard_frames_reconstruct_whole_zip_all_selected_bytes_and_empty_files(self):
        members = originals(b"\x00\xff" * (subject.CHUNK * subject.SHARD_CHUNKS // 2 + 7))
        raw, pin, selected, inventory = admitted(members, zipfile.ZIP_DEFLATED)
        with mock.patch.object(subject, "ARTIFACT", pin):
            manifest = subject.build_manifest(selected, inventory, dict(commit="a" * 40, tree="b" * 40, clean=True))
        self.assertGreater(manifest["shards"], 1)
        self.assertLessEqual(len(subject.encoded(manifest)), subject.MAX_META)
        frames, global_ids = {}, []
        for shard in range(manifest["shards"]):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                subject.emit_shard(manifest, selected, shard)
            self.assertTrue(all(len(line.encode("ascii")) + 1 <= subject.MAX_FRAME
                                for line in output.getvalue().splitlines()))
            footer = rows(output.getvalue(), "HYMT2_ARCHIVE_COLLECTION")
            self.assertEqual(len(footer), 1)
            self.assertEqual(footer[0]["original_final_status"], "FAIL")
            self.assertEqual(footer[0]["native_acceptance"], "NOT_READMITTED_BY_COLLECTOR")
            self.assertLessEqual(footer[0]["chunks"], subject.SHARD_CHUNKS)
            self.assertLessEqual(footer[0]["raw_bytes"], subject.SHARD_CHUNKS * subject.CHUNK)
            for row in rows(output.getvalue(), "HYMT2_ARCHIVE_ORIGINAL_CHUNK"):
                self.assertEqual(row["shard"], shard)
                frames.setdefault(row["path"], []).append(row)
                global_ids.append(row["global_chunk"])
        self.assertEqual(global_ids, list(range(manifest["chunks"])))
        for file in subject.transfer_rows(manifest):
            parts = frames.get(file["path"], [])
            self.assertEqual([row["index"] for row in parts], list(range(file["chunks"])))
            original = b"".join(base64.b64decode(row["data_base64"], validate=True) for row in parts)
            self.assertEqual(original, selected[file["path"]])
            self.assertEqual(subject.fingerprint(original), {"bytes": file["bytes"], "sha256": file["sha256"]})
        self.assertEqual(selected[subject.ARCHIVE_PATH], raw)
        self.assertEqual(manifest["archive_extraction"], "NOT_RUN")
        self.assertEqual(manifest["model_runtime_or_native_operations"], "NOT_RUN")

    def test_shard_range_boolean_and_changed_original_never_emit_a_complete_success(self):
        _, pin, selected, inventory = admitted()
        with mock.patch.object(subject, "ARTIFACT", pin):
            manifest = subject.build_manifest(selected, inventory, {"commit": "a" * 40})
        for shard in (-1, True, manifest["shards"]):
            with self.subTest(shard=shard), contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaisesRegex(ValueError, "unadmitted"):
                    subject.emit_shard(manifest, selected, shard)
        selected[subject.ARCHIVE_PATH] += b"changed"
        output = io.StringIO()
        with contextlib.redirect_stdout(output), self.assertRaisesRegex(ValueError, "changed before"):
            subject.emit_shard(manifest, selected, 0)
        self.assertFalse(rows(output.getvalue(), "HYMT2_ARCHIVE_COLLECTION"))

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
                subject.emit("HYMT2_ARCHIVE_SHARD", {"data": "x" * subject.MAX_FRAME})
        class Short(io.StringIO):
            def write(self, text):
                return super().write(text) - 1
        with contextlib.redirect_stdout(Short()), self.assertRaisesRegex(ValueError, "short"):
            subject.emit("HYMT2_ARCHIVE_COLLECTION", {"status": "fixture"})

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
                subject.write_plan(3)
                self.assertEqual(target.read_bytes(), b"shards=[0,1,2]\n")
                for count in (0, True, subject.MAX_SHARDS + 1):
                    with self.subTest(count=count), self.assertRaises(ValueError):
                        subject.write_plan(count)
                self.assertEqual(target.read_bytes(), b"shards=[0,1,2]\n")
            outside = root.parent / (root.name + "-outside")
            outside.write_bytes(b"untouched")
            try:
                with mock.patch.dict(os.environ, {"RUNNER_TEMP": str(root), "GITHUB_OUTPUT": str(outside)}):
                    with self.assertRaisesRegex(ValueError, "outside runner"):
                        subject.write_plan(1)
                self.assertEqual(outside.read_bytes(), b"untouched")
            finally:
                outside.unlink()

    def test_actual_main_reads_one_fixed_archive_and_frames_complete_manifest_before_bounded_plan(self):
        selected = originals()
        raw, pin = archive(selected)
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
            self.assertEqual(manifest["original_source_hashes"], subject.EXPECTED_SOURCE)
            self.assertEqual(len(manifest["archive_inventory"]), 1029)
            self.assertEqual(manifest["whole_archive"]["sha256"], pin["sha256"])
            self.assertEqual(manifest["original_final_status"], "FAIL")
            self.assertEqual(manifest["native_acceptance"], "NOT_READMITTED_BY_COLLECTOR")
            self.assertEqual(subject.decode(metadata(output.getvalue(), "binding-before.json"))["run"]["id"], subject.RUN)
            self.assertEqual(subject.decode(metadata(output.getvalue(), "binding-after.json"))["artifact"]["digest"],
                             "sha256:" + pin["sha256"])
            self.assertEqual(json.loads(target.read_text("ascii").split("=", 1)[1]),
                             list(range(manifest["shards"])))
            self.assertEqual(identity.call_count, 2)
            self.assertEqual(len(calls), 7)
            self.assertEqual(sum(path.endswith("/zip") for path, _ in calls), 1)
            self.assertFalse(rows(output.getvalue(), "HYMT2_ARCHIVE_ORIGINAL_CHUNK"))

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

if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    def all_ids(node):
        if isinstance(node, unittest.TestSuite):
            return [name for child in node for name in all_ids(child)]
        return [node.id()]
    required = all_ids(suite)
    if len(required) != 20 or len(set(required)) != 20:
        raise RuntimeError("All20 complete collector contracts are required.")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print("HYMT2_ARCHIVE_SOURCE_CONTRACTS " + json.dumps(dict(
        methods=required, tests_run=result.testsRun, failures=len(result.failures),
        errors=len(result.errors), skipped=len(result.skipped)), separators=(",", ":")), flush=True)
    if not result.wasSuccessful() or result.testsRun != 20 or result.skipped:
        raise SystemExit(1)
