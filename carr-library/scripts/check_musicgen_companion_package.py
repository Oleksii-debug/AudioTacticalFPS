"""Source/filesystem contracts only; synthetic receipts are never native evidence."""
from __future__ import annotations

from contextlib import ExitStack
import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("_companion_under_test",
    ROOT / "packaging/package_musicgen_companion.py")
package = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(package)


def json_line(value):
    return (json.dumps(value, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


class CompanionContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="musicgen-envelope-contract-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.commit, self.tree = "1" * 40, "2" * 40
        self.source_hashes = {p: package._hash(p.encode()) for p in package.FIRST_PARTY}

    def fixture(self, *, acquisitions=False):
        """A tiny explicit parser fixture, never executable or transferable."""
        profile = package._json({"schema": "resonance.audiocraft-inference-profile/1",
            "source_revision": package.REVISION, "source_package_tree": package.PACKAGE_TREE,
            "distribution": {"name": "carr-audiocraft-inference", "version": package.VERSION},
            "omitted_requirements": ["pesq"], "package_source_modified": False})
        sdk = package._json({"builder": {"source_commit": self.commit, "source_tree": self.tree}})
        provenance = package._json({"schema": "carr-musicgen-windows-runtime/1",
            "source_commit": self.commit, "upstream_source": package.REVISION,
            "sdk": {"profile": "source-msvc", "source_commit": self.commit, "manifest_sha256": package._hash(sdk)}})
        code_payload = {
            "runtime/python.exe": b"NONEXECUTABLE SOURCE TEST FIXTURE",
            package.PROFILE: profile, "windows-runtime-provenance.json": provenance,
            "notices/ffmpeg6-sdk/ffmpeg6-msvc-sdk.json": sdk,
            "runtime/Lib/site-packages/example-1.0.dist-info/METADATA":
                b"Metadata-Version: 2.1\nName: example\nVersion: 1.0\nLicense: MIT\n",
            "runtime/Lib/site-packages/example-1.0.dist-info/LICENSE": b"Synthetic notice for parser testing.\n",
        }
        installed_versions = {"example": "1.0"}
        acquisition_raw = None
        if acquisitions:
            distributions = []
            base = "runtime/Lib/site-packages/"
            for name, member in (
                ("soundfile", "_soundfile_data/libsndfile_x64.dll"),
                ("lameenc", "lameenc.cp311-win_amd64.pyd"),
                ("soxr", "soxr/soxr_ext.cp311-win_amd64.pyd"),
            ):
                # Explicit non-executable parser fixtures, never actual wheel pins.
                version = "1.0"
                metadata = base + name + "-" + version + ".dist-info/METADATA"
                code_payload[metadata] = ("Metadata-Version: 2.1\nName: " + name +
                                          "\nVersion: " + version + "\nLicense: synthetic\n").encode()
                code_payload[metadata[:-len("METADATA")] + "LICENSE"] = b"Synthetic retained notice.\n"
                native_bytes = ("NONEXECUTABLE SYNTHETIC NATIVE " + name).encode()
                code_payload[base + member] = native_bytes
                installed_versions[name] = version
                tag = "py2.py3-none-win_amd64" if name == "soundfile" else "cp311-cp311-win_amd64"
                filename = name + "-1.0-" + tag + ".whl"
                distributions.append({"name": name, "version": version, "metadata": metadata,
                    "wheel": {"filename": filename,
                        "url": "https://files.pythonhosted.org/packages/synthetic/" + filename,
                        "bytes": 1024, "sha256": package._hash(("synthetic " + filename).encode())},
                    "members": [{"member": member, "destination": base + member,
                                 **package._row(native_bytes)}]})
            acquisition_raw = package._json({
                "schema": "resonance.musicgen-native-acquisitions/1",
                "platform": "win_amd64", "python": "3.11.18",
                "distributions": distributions})
        files = {p: package._row(raw) for p, raw in code_payload.items()}
        code = {"schema": "resonance.musicgen-code/1", "source_commit": self.commit,
            "audiocraft_revision": package.REVISION, "platform": "win_amd64", "python": "3.11.18", "files": files}
        raw_code = package._json(code)
        total = sum(row["bytes"] for row in files.values())
        lock = {"assets": [{"destination": "state_dict.bin", **package._row(b"not included")}]} 
        lock_raw = package._json(lock)
        original_files = {p: row["sha256"] for p, row in files.items()}
        original_files.update({r["destination"]: r["sha256"] for r in lock["assets"]})
        original_files.update({"hf-cache/hub/models--t5-base/refs/main": package._hash(package.T5.encode()),
                               "hf-cache/hub/version.txt": package._hash(b"1")})
        original = package._json({"engine": "musicgen", "revision": package.MODEL, "files": original_files})
        native = {"status": "PASS", "actual_musicgen_inference": "PASS", "windows_inference": "PASS",
            "duration_seconds": 2, "frames": 96000, "sample_rate": 48000, "device": "cpu",
            "source_revision": package.REVISION, "model_revision": package.MODEL,
            "text_encoder_revision": package.T5, "code_sha256": self.source_hashes,
            "peak_pcm16": 19, "integrated_lufs": -31.2, "true_peak_dbfs": -12.0,
            "loudness_range_lu": 0.0, "audio_sha256": "a" * 64,
            "inventory": {"manifest_sha256": package._hash(original), "files": len(original_files),
                          "bytes": total + len(b"not included") + len(package.T5) + 1},
            "installed_versions": installed_versions}
        before = {"status": "CODE_CAPTURED_BEFORE_ASSETS", "files": len(files), "bytes": total,
            "receipt_sha256": package._hash(raw_code), "actual_musicgen_inference": "NOT_RUN"}
        after = {"status": "CODE_UNCHANGED", "source_commit": self.commit,
            "checked_code_files": len(files), "checked_code_bytes": total,
            "receipt_sha256": package._hash(raw_code), "native_acceptance": "SEPARATE_RECEIPT_REQUIRED"}
        verified = {"status": "INFERENCE_PROFILE_VERIFIED", "source_revision": package.REVISION,
            "source_package_tree": package.PACKAGE_TREE, "verified_original_package_files": 135,
            "distribution": {"name": "carr-audiocraft-inference", "version": package.VERSION},
            "omitted_upstream_requirements": ["pesq"], "pesq_distribution": "ABSENT", "pesq_import_spec": "ABSENT"}
        imports = {"stage": "audited_real_framework_imports", "python": "3.11.18", "attention_backend": "torch",
            "versions": {"torch": "2.1.0+cpu", "torchaudio": "2.1.0+cpu", "torchvision": "0.16.0+cpu",
                        "xformers": "0.0.22.post7", "av": "11.0.0", "numpy": "1.26.4", "transformers": "4.33.3"}}
        profiles = [{"Name": n, "Enabled": "True"} for n in ("Domain", "Private", "Public")]
        programs = ("python.exe", "pythonw.exe", "ffmpeg.exe", "ffprobe.exe", "ffplay.exe")
        rules = [{"name": "owned-" + str(i), "program": "C:\\synthetic\\" + n, "enabled": True}
                 for i, n in enumerate(programs)]
        evidence = {
            "tested-commit.txt": (self.commit + "\n").encode(), "tested-tree.txt": (self.tree + "\n").encode(),
            "runtime-code.json": raw_code, "code-before-assets.txt": json_line(before),
            "code-after-render.txt": json_line(after), "inference-profile.txt": json_line(verified),
            "real-worker-import.txt": json_line(imports) + json_line({"stage": "runtime_inventory_preflight"}),
            "actual-windows-inference.json": package._json(native),
            "runtime-provenance.json": provenance, "source-sdk.json": sdk,
            "firewall-before.json": package._json({"profiles": profiles}),
            "firewall-active.json": package._json({"status": "ACTIVE", "profiles_enabled": True, "rules": rules}),
            "firewall-cleanup.json": package._json({"status": "PASS", "failures": [], "observed_after": rules,
                                                   "restored": profiles}),
        }
        for name, count in package.SOURCE_CONTRACTS.items():
            evidence[name] = ("Ran %d tests in 0.1s\n\nOK\n" % count).encode()
        return {"code": code_payload, "code_record": code, "evidence": evidence, "original": original,
                "lock": lock_raw, "native": native, "acquisition_lock": acquisition_raw}

    def admit(self, evidence):
        return package.validate_receipts(evidence, source_commit=self.commit, source_tree=self.tree,
                                         source_hashes=self.source_hashes)

    def test_complete_receipt_contract_accepts_only_the_explicit_synthetic_shape(self):
        result = self.admit(self.fixture()["evidence"])
        self.assertEqual(result["code"]["source_commit"], self.commit)
        self.assertEqual(result["source_contract_tests"], package.SOURCE_CONTRACTS)

    def test_native_not_run_is_never_promoted_by_source_pass(self):
        fixture = self.fixture()
        for field, value in (("status", "FAIL"), ("windows_inference", "NOT_RUN"),
                             ("actual_musicgen_inference", "NOT_RUN"), ("frames", 95999)):
            with self.subTest(field=field):
                evidence = copy.deepcopy(fixture["evidence"])
                report = dict(fixture["native"])
                report[field] = value
                evidence["actual-windows-inference.json"] = package._json(report)
                with self.assertRaisesRegex(ValueError, "Actual Windows"):
                    self.admit(evidence)

    def test_wrong_source_and_changed_after_render_receipt_are_refused(self):
        fixture = self.fixture()
        for name, replacement in (
            ("tested-tree.txt", b"3" * 40),
            ("code-after-render.txt", json_line({"status": "CODE_UNCHANGED", "receipt_sha256": "f" * 64})),
        ):
            with self.subTest(name=name):
                evidence = dict(fixture["evidence"], **{name: replacement})
                with self.assertRaises(ValueError):
                    self.admit(evidence)

    def test_duplicate_and_nonfinite_json_are_not_admitted(self):
        for raw in (b'{"status":"FAIL","status":"PASS"}', b'{"peak":NaN}', b'{"peak":Infinity}'):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    package._decode(raw)

    def test_policy_cleanup_and_required_source_gates_cannot_be_omitted(self):
        fixture = self.fixture()
        cases = [
            ("firewall-cleanup.json", package._json({"status": "FAIL", "failures": ["owned rule remains"]})),
            ("controller-contracts.txt", b"Ran 15 tests in 1s\n\nOK (skipped=1)\n"),
            ("source-sdk-contracts.txt", b"Ran 12 tests in 1s\n\nFAILED (errors=1)\n"),
            ("preparer-contracts.txt", b"Ran 20 tests in 1s\n\nOK\n"),
        ]
        for name, raw in cases:
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    self.admit(dict(fixture["evidence"], **{name: raw}))

    def test_path_aliases_and_parent_traversal_are_refused(self):
        for names in (["../outside"], ["runtime/A", "Runtime/a"], ["x", "x/file"],
                      ["file:stream"], ["trailing."]):
            with self.subTest(names=names):
                with self.assertRaises(ValueError):
                    package._rows({p: package._row(b"x") for p in names})

    def test_complete_traversal_keeps_former_sentinel_and_refuses_unreadability(self):
        runtime = self.root / "runtime"
        runtime.mkdir()
        (runtime / ".musicgen-envelope-sentinel").write_bytes(b"must not disappear")
        self.assertEqual(package._inventory(runtime, lambda: False), {".musicgen-envelope-sentinel"})
        real = os.scandir
        def denied(path):
            if Path(path) == runtime:
                raise PermissionError("owned test denial")
            return real(path)
        with mock.patch.object(package.model_manifest.os, "scandir", side_effect=denied):
            with self.assertRaisesRegex(ValueError, "unreadable or incomplete"):
                package._inventory(runtime, lambda: False)

    def test_verified_copy_preserves_bytes_and_refuses_same_size_change(self):
        source, target = self.root / "input", self.root / "copy"
        original = b"qualified code"
        source.write_bytes(original)
        package._copy(source, target, package._row(original), lambda: False)
        self.assertEqual(target.read_bytes(), original)
        source.write_bytes(b"untrusted code")
        with self.assertRaisesRegex(ValueError, "qualified bytes"):
            package._copy(source, self.root / "bad-copy", package._row(original), lambda: False)

    def test_hardlinked_input_and_cancellation_are_refused(self):
        source = self.root / "input"
        source.write_bytes(b"x")
        os.link(source, self.root / "second-link")
        with self.assertRaisesRegex(ValueError, r"Installation paths must be plain, unlinked local files and directories\."):
            package._copy(source, self.root / "copy", package._row(b"x"), lambda: False)
        with self.assertRaises(InterruptedError):
            package._copy(source, self.root / "cancelled", package._row(b"x"), lambda: True)
        self.assertFalse((self.root / "copy").exists())
        self.assertFalse((self.root / "cancelled").exists())

    def test_existing_or_overlapping_output_is_never_replaced(self):
        output = self.root / "MusicGen-CPU"
        output.mkdir()
        (output / "keep.txt").write_bytes(b"original")
        with self.assertRaises(FileExistsError):
            package._output(output, ())
        self.assertEqual((output / "keep.txt").read_bytes(), b"original")
        (self.root / "inside").mkdir()
        with self.assertRaisesRegex(ValueError, "separate"):
            package._output(self.root / "inside" / "MusicGen-CPU", (self.root,))

    def test_real_git_archive_reads_committed_bytes_not_mutable_worktree(self):
        repo = self.root / "repo"
        repo.mkdir()
        executable = shutil.which("git")
        self.assertIsNotNone(executable)
        env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        def run(*args):
            return subprocess.check_output([executable, "-C", str(repo), *args],
                env=env, stderr=subprocess.STDOUT, timeout=15)
        run("init")
        (repo / "build.py").write_bytes(b"original committed build\n")
        run("add", "build.py")
        run("-c", "user.name=Source Fixture", "-c", "user.email=fixture@example.invalid",
            "commit", "-m", "owned source fixture")
        commit = run("rev-parse", "HEAD").decode().strip()
        (repo / "build.py").write_bytes(b"uncommitted replacement\n")
        source = package.GitSource(repo)
        files = source.files(commit)
        archive = self.root / "source.tar"
        result = source.archive(commit, archive, files)
        self.assertEqual(result["files"], 1)
        with tarfile.open(archive, "r:") as tar:
            self.assertEqual(tar.extractfile("Resonance-source/build.py").read(), b"original committed build\n")

    def test_source_archive_link_extra_and_changed_blob_are_refused(self):
        listing = {"build.py": {"mode": "100644", "git_blob": git_blob(b"original")}}
        for mode in ("changed", "extra", "link"):
            with self.subTest(mode=mode):
                path = self.root / (mode + ".tar")
                with tarfile.open(path, "w", format=tarfile.PAX_FORMAT,
                                  pax_headers={"comment": self.commit}) as archive:
                    member = tarfile.TarInfo("Resonance-source/build.py")
                    data = b"changed!" if mode == "changed" else b"original"
                    if mode == "link":
                        member.type, member.linkname = tarfile.SYMTYPE, "../../outside"
                        archive.addfile(member)
                    else:
                        member.size = len(data)
                        archive.addfile(member, io.BytesIO(data))
                    if mode == "extra":
                        added = tarfile.TarInfo("Resonance-source/unlisted")
                        added.size = 1
                        archive.addfile(added, io.BytesIO(b"x"))
                with self.assertRaises(ValueError):
                    package.verify_source_archive(path, listing, self.commit)

    def envelope(self):
        fixture = self.fixture(acquisitions=True)
        acquisition = package._native_plan(fixture["acquisition_lock"], fixture["code_record"]["files"])
        root = self.root / "envelope"
        root.mkdir()
        setup = {"setup_musicgen_models.py": b"# never executed synthetic setup\n",
                 "SetupMusicGenModels.cmd": b"rem synthetic fixture\r\n",
                 "musicgen-setup/START_UK.txt": b"Fixture guide\n",
                 "musicgen-setup/source-lock.json": fixture["lock"],
                 "musicgen-setup/native-acquisitions.json": fixture["acquisition_lock"]}
        patched_blobs = {p: git_blob(raw) for p, raw in setup.items()}
        patches = ExitStack()
        self.addCleanup(patches.close)
        patches.enter_context(mock.patch.object(package, "SETUP_BLOBS", patched_blobs))
        patches.enter_context(mock.patch.object(package, "LOCK_HASH", package._hash(fixture["lock"])))
        payload = {"code/" + p: raw for p, raw in fixture["code"].items()
                   if p not in acquisition["deferred"]}
        payload.update({("tools/" + p if not p.endswith(".cmd") else p): raw for p, raw in setup.items()})
        payload["START_UK.txt"] = setup["musicgen-setup/START_UK.txt"]
        payload["runtime-code.json"] = fixture["evidence"]["runtime-code.json"]
        payload["native-acquisitions.json"] = fixture["acquisition_lock"]
        payload.update({"qualification/" + p: raw for p, raw in fixture["evidence"].items()})
        payload["qualification/qualified-local-model.json"] = fixture["original"]
        archive = "source-build/Resonance-source-" + self.commit + ".tar"
        # Source-TAR cryptographic admission is exercised separately above.
        payload[archive] = b"synthetic sealed source object"
        payload["source-build/package_musicgen_companion.py"] = b"# synthetic assembler identity\n"
        payload["source-build/assembly-inputs.json"] = package._json({"source_commit": self.commit})
        for name, raw in payload.items():
            package._write(root / name, raw)
        notices = package.distribution_notices(root / "code", fixture["code_record"]["files"],
                                              fixture["native"]["installed_versions"])
        payload["qualification/distribution-notices.json"] = package._json(notices)
        package._write(root / "qualification/distribution-notices.json", payload["qualification/distribution-notices.json"])
        files = {p: package._row(raw) for p, raw in payload.items()}
        report = {"schema": package.SCHEMA, "source_commit": self.commit, "source_tree": self.tree,
            "setup_commit": "3" * 40, "setup_tree": "4" * 40, "source_hashes": self.source_hashes,
            "code_receipt_sha256": package._hash(fixture["evidence"]["runtime-code.json"]),
            "native_receipt_sha256": package._hash(fixture["evidence"]["actual-windows-inference.json"]),
            "source_archive": {"path": archive, **files[archive], "files": 1, "source_bytes": 1},
            "assembler": {"path": "source-build/package_musicgen_companion.py",
                          "sha256": files["source-build/package_musicgen_companion.py"]["sha256"]},
            "source_contract_tests": dict(package.SOURCE_CONTRACTS),
            "native_acquisitions": acquisition["receipt"],
            "boundaries": dict(package.BOUNDARIES), "files": files}
        package._write(root / package.MANIFEST, package._json(report))
        return root, report

    def test_complete_read_only_envelope_verifier_returns_exact_inventory(self):
        root, report = self.envelope()
        expected = package._hash((root / package.MANIFEST).read_bytes())
        admitted, actual = package.verify_companion(root, expected_manifest_sha256=expected)
        self.assertEqual(admitted, root)
        self.assertEqual(actual, report)
        self.assertEqual(actual["boundaries"]["redistribution_rights"], "SEPARATE_REVIEW_REQUIRED")

    def test_resealed_extra_root_does_not_become_a_code_only_companion(self):
        root, report = self.envelope()
        (root / "weights.bin").write_bytes(b"not permitted")
        report["files"]["weights.bin"] = package._row(b"not permitted")
        (root / package.MANIFEST).write_bytes(package._json(report))
        with self.assertRaisesRegex(ValueError, "unsupported payload"):
            package.verify_companion(root)

    def test_missing_changed_or_hardlinked_payload_is_refused(self):
        root, report = self.envelope()
        path = root / "code/runtime/python.exe"
        original = path.read_bytes()
        path.write_bytes(b"x" * len(original))
        with self.assertRaisesRegex(ValueError, "payload changed"):
            package.verify_companion(root)
        path.unlink()
        with self.assertRaisesRegex(ValueError, "missing or unlisted"):
            package.verify_companion(root)
        path.write_bytes(original)
        os.link(path, self.root / "linked-outside-envelope")
        with self.assertRaises(ValueError):
            package.verify_companion(root)

    def test_wrong_expected_outer_seal_is_refused_before_payload(self):
        root, _ = self.envelope()
        with mock.patch.object(package.model_manifest, "_digest_snapshot") as read_payload:
            with self.assertRaisesRegex(ValueError, "seal differs"):
                package.verify_companion(root, expected_manifest_sha256="0" * 64)
        read_payload.assert_not_called()

    def test_notice_index_matches_real_metadata_and_exposes_missing_notice(self):
        fixture = self.fixture()
        code = self.root / "code"
        code.mkdir()
        for name, raw in fixture["code"].items():
            package._write(code / name, raw)
        files = dict(fixture["code_record"]["files"])
        index = package.distribution_notices(code, files, {"example": "1.0"})
        self.assertEqual(index["distributions"][0]["notice_coverage"], "RETAINED")
        removed = "runtime/Lib/site-packages/example-1.0.dist-info/LICENSE"
        files.pop(removed)
        index = package.distribution_notices(code, files, {"example": "1.0"})
        self.assertEqual(index["distributions"][0]["notice_coverage"], "REVIEW_REQUIRED")
        self.assertEqual(index["rights_review"], "SEPARATE_REVIEW_REQUIRED")
        with self.assertRaisesRegex(ValueError, "actual native interpreter"):
            package.distribution_notices(code, files, {"example": "2.0"})

    def test_utf8_notice_fields_roundtrip_without_losing_original_metadata(self):
        fixture = self.fixture()
        metadata = "runtime/Lib/site-packages/example-1.0.dist-info/METADATA"
        raw = ("Metadata-Version: 2.1\nName: example\nVersion: 1.0\n"
               "License: Copyright \u00a9 2026 R\u00e9sonance\n"
               "        Authors: \u0406\u0432\u0430\u043d\n"
               "License: BSD-3-Clause\n"
               "License-Expression: MIT OR Apache-2.0\n"
               "License-Expression: BSD-3-Clause\n"
               "License-File: LICENSE\n"
               "License-File: licences/\u041b\u0456\u0446\u0435\u043d\u0437\u0456\u044f.txt\n").encode("utf-8")
        fixture["code"][metadata] = raw
        code = self.root / "code"
        code.mkdir()
        for name, content in fixture["code"].items():
            package._write(code / name, content)
        files = {name: package._row(content) for name, content in fixture["code"].items()}
        index = package.distribution_notices(code, files, {"example": "1.0"})
        row = index["distributions"][0]
        self.assertEqual(row["license_fields"], [
            "Copyright \u00a9 2026 R\u00e9sonance\n        Authors: \u0406\u0432\u0430\u043d",
            "BSD-3-Clause"])
        self.assertEqual(row["license_expressions"], ["MIT OR Apache-2.0", "BSD-3-Clause"])
        self.assertEqual(row["declared_license_files"],
            ["LICENSE", "licences/\u041b\u0456\u0446\u0435\u043d\u0437\u0456\u044f.txt"])
        self.assertEqual(package._decode(package._json(index)), index)
        self.assertEqual((code / metadata).read_bytes(), raw)
        self.assertEqual(package._row((code / metadata).read_bytes()), files[metadata])

    def test_invalid_utf8_notice_metadata_is_refused_without_lossy_replacement(self):
        code = self.root / "code"
        metadata = "runtime/Lib/site-packages/example-1.0.dist-info/METADATA"
        raw = b"Metadata-Version: 2.1\nName: example\nVersion: 1.0\nLicense: bad \xff\n"
        package._write(code / metadata, raw)
        with self.assertRaises(UnicodeDecodeError):
            package.distribution_notices(code, {metadata: package._row(raw)}, {"example": "1.0"})
        self.assertEqual((code / metadata).read_bytes(), raw)

    def test_nested_vendor_metadata_is_preserved_but_is_not_a_top_level_distribution(self):
        fixture = self.fixture()
        code = self.root / "code"
        code.mkdir()
        for name, raw in fixture["code"].items():
            package._write(code / name, raw)
        nested = "runtime/Lib/site-packages/example/_vendor/vendor-2.0.dist-info/METADATA"
        raw = b"Metadata-Version: 2.1\nName: vendor\nVersion: 2.0\n"
        package._write(code / nested, raw)
        files = dict(fixture["code_record"]["files"], **{nested: package._row(raw)})
        index = package.distribution_notices(code, files, {"example": "1.0"})
        self.assertEqual([row["name"] for row in index["distributions"]], ["example"])
        self.assertEqual((code / nested).read_bytes(), raw)

    def test_pending_git_cleanup_keeps_owner_settlement_and_interrupt(self):
        repo = self.root / "repo"
        repo.mkdir()
        with mock.patch.object(package.GitSource, "run", return_value=b""):
            owner = package.GitSource(repo)
        error = package.AudioCleanupPending("synthetic pending cleanup", cleanup_owner=object())
        with mock.patch.object(package, "run_process", side_effect=error), \
             mock.patch.object(package, "wait_for_cleanup") as settle:
            with self.assertRaises(package.AudioCleanupPending):
                owner.run("status")
        settle.assert_called_once_with(error)


    def test_explicit_native_plan_matches_every_original_row_and_retains_metadata(self):
        fixture = self.fixture(acquisitions=True)
        plan = package._native_plan(fixture["acquisition_lock"], fixture["code_record"]["files"])
        self.assertEqual(plan["receipt"]["deferred_files"], 3)
        self.assertEqual(set(plan["deferred"]), {
            row["destination"] for distribution in plan["lock"]["distributions"]
            for row in distribution["members"]})
        code = self.root / "qualified-code"
        code.mkdir()
        for name, raw in fixture["code"].items():
            package._write(code / name, raw)
        package._native_metadata(code, fixture["code_record"]["files"], plan)
        package._verify_deferred_originals(code, plan, lambda: False)
        for name, row in plan["deferred"].items():
            self.assertEqual(row, fixture["code_record"]["files"][name])
            self.assertEqual((code / name).read_bytes(), fixture["code"][name])

    def test_native_profile_refuses_code_drift_relocation_metadata_and_other_origins(self):
        fixture = self.fixture(acquisitions=True)
        original = package._decode(fixture["acquisition_lock"])
        changes = [
            ("sha256", lambda lock: lock["distributions"][0]["members"][0].update(sha256="f" * 64)),
            ("source", lambda lock: lock["distributions"][0]["members"][0].update(
                member="extra.py", destination="runtime/Lib/site-packages/extra.py")),
            ("metadata", lambda lock: lock["distributions"][0].update(
                metadata="runtime/Lib/site-packages/soundfile-9.0.dist-info/METADATA")),
            ("relocation", lambda lock: lock["distributions"][0]["members"][0].update(
                member="elsewhere/libsndfile_x64.dll")),
            ("origin", lambda lock: lock["distributions"][0]["wheel"].update(
                url="https://files.pythonhosted.org.example.invalid/package.whl")),
            ("abi", lambda lock: lock["distributions"][0]["wheel"].update(
                filename="soundfile-1.0-py2.py3-none-win32.whl")),
            ("size", lambda lock: lock["distributions"][0]["wheel"].update(bytes=64 * package.MIB + 1)),
            ("duplicate", lambda lock: lock["distributions"].__setitem__(1, copy.deepcopy(lock["distributions"][0]))),
        ]
        for label, change in changes:
            with self.subTest(change=label):
                lock = copy.deepcopy(original)
                change(lock)
                with self.assertRaises(ValueError):
                    package._native_plan(package._json(lock), fixture["code_record"]["files"])

    def test_omitted_native_sources_are_still_hashed_and_require_independent_files(self):
        fixture = self.fixture(acquisitions=True)
        plan = package._native_plan(fixture["acquisition_lock"], fixture["code_record"]["files"])
        code = self.root / "qualified-code"
        code.mkdir()
        for name, raw in fixture["code"].items():
            package._write(code / name, raw)
        name = sorted(plan["deferred"])[0]
        path = code / name
        original = path.read_bytes()
        path.write_bytes(b"x" * len(original))
        with self.assertRaisesRegex(ValueError, "qualified bytes"):
            package._verify_deferred_originals(code, plan, lambda: False)
        path.write_bytes(original)
        os.link(path, self.root / "unreviewed-second-link")
        with self.assertRaises(ValueError):
            package._verify_deferred_originals(code, plan, lambda: False)
        with self.assertRaises(InterruptedError):
            package._verify_deferred_originals(code, plan, lambda: True)

    def test_partial_envelope_keeps_original_full_receipt_and_explicit_native_marker(self):
        root, report = self.envelope()
        raw = (root / "runtime-code.json").read_bytes()
        self.assertEqual(raw, (root / "qualification/runtime-code.json").read_bytes())
        code = package._decode(raw)["files"]
        plan = package._native_plan((root / "native-acquisitions.json").read_bytes(), code)
        self.assertEqual(package._inventory(root / "code", lambda: False), set(code) - set(plan["deferred"]))
        self.assertEqual(report["native_acquisitions"], plan["receipt"])
        for distribution in plan["lock"]["distributions"]:
            self.assertTrue((root / "code" / distribution["metadata"]).is_file())
        for name in plan["deferred"]:
            self.assertFalse((root / "code" / name).exists())
        package.verify_companion(root)

    def test_missing_marker_or_an_undeclared_code_omission_cannot_infer_a_profile(self):
        root, report = self.envelope()
        marker = (root / "native-acquisitions.json").read_bytes()
        (root / "native-acquisitions.json").unlink()
        report["files"].pop("native-acquisitions.json")
        (root / package.MANIFEST).write_bytes(package._json(report))
        with self.assertRaises((OSError, ValueError)):
            package.verify_companion(root)
        (root / "native-acquisitions.json").write_bytes(marker)
        report["files"]["native-acquisitions.json"] = package._row(marker)
        (root / "code/runtime/python.exe").unlink()
        report["files"].pop("code/runtime/python.exe")
        (root / package.MANIFEST).write_bytes(package._json(report))
        with self.assertRaisesRegex(ValueError, "unsupported payload"):
            package.verify_companion(root)

    def test_resealed_deferred_dll_cannot_reenter_the_delivered_code(self):
        root, report = self.envelope()
        fixture = self.fixture(acquisitions=True)
        plan = package._native_plan(fixture["acquisition_lock"], fixture["code_record"]["files"])
        name = sorted(plan["deferred"])[0]
        package._write(root / "code" / name, fixture["code"][name])
        report["files"]["code/" + name] = package._row(fixture["code"][name])
        (root / package.MANIFEST).write_bytes(package._json(report))
        with self.assertRaisesRegex(ValueError, "unsupported payload"):
            package.verify_companion(root)

    def test_resealed_acquisition_url_must_still_equal_the_selected_setup_blob(self):
        root, report = self.envelope()
        code = package._decode((root / "runtime-code.json").read_bytes())["files"]
        lock = package._decode((root / "native-acquisitions.json").read_bytes())
        lock["distributions"][0]["wheel"]["url"] = lock["distributions"][0]["wheel"]["url"].replace(
            "/packages/synthetic/", "/packages/changed/")
        raw = package._json(lock)
        for name in ("native-acquisitions.json", "tools/musicgen-setup/native-acquisitions.json"):
            (root / name).write_bytes(raw)
            report["files"][name] = package._row(raw)
        report["native_acquisitions"] = package._native_plan(raw, code)["receipt"]
        (root / package.MANIFEST).write_bytes(package._json(report))
        with self.assertRaisesRegex(ValueError, "reviewed Git blob"):
            package.verify_companion(root)


if __name__ == "__main__":
    unittest.main()
