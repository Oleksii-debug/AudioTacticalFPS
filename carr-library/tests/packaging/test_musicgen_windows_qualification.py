"""Strict source gates for the Windows dependency qualification boundary."""
from __future__ import annotations

import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest import mock
import zipfile

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


builder = load("res05_windows_test_builder", "prepare_musicgen_windows_runtime.py")
qualification = load("res05_windows_test_qualification", "musicgen_qualification.py")


class WindowsMusicGenQualification(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def report(self, name="numpy", version="1.26.4", sha="a" * 64):
        return {"version": "1", "install": [{
            "metadata": {"name": name, "version": version},
            "download_info": {"url": "https://files.pythonhosted.org/pkg/test.whl",
                              "archive_info": {"hashes": {"sha256": sha}}},
        }]}

    def tar(self, entries):
        path = self.root / "source.tar.gz"
        with tarfile.open(path, "w:gz") as archive:
            for name, payload, kind in entries:
                item = tarfile.TarInfo(name)
                item.type = kind
                if kind in (tarfile.SYMTYPE, tarfile.LNKTYPE):
                    item.linkname = "outside"
                elif kind == tarfile.REGTYPE:
                    item.size = len(payload)
                archive.addfile(item, io.BytesIO(payload) if item.isfile() else None)
        return path

    def wheel(self, name="numpy", version="1.26.4"):
        wheel = self.root / (name + "-" + version + "-cp311-cp311-win_amd64.whl")
        with zipfile.ZipFile(wheel, "x") as archive:
            archive.writestr(name + "-" + version + ".dist-info/METADATA",
                             "Metadata-Version: 2.1\nName: " + name + "\nVersion: " + version + "\n")
        return wheel

    def test_committed_complete_candidate_preserves_exact_framework_versions(self):
        spec = builder.source_spec(SCRIPTS / "musicgen-windows-build-candidate.json")
        self.assertEqual(143, len(spec["versions"]))
        self.assertEqual("896ec7c47f5e5d1e5aa1e4b260c4405328bf009d", spec["audiocraft"]["revision"])
        self.assertIsNone(spec["ffmpeg_development"]["reviewed_sha256"])
        self.assertEqual("UNQUALIFIED_WINDOWS_CANDIDATE", spec["status"])

    def test_wrong_python_and_framework_versions_are_rejected(self):
        original = json.loads((SCRIPTS / "musicgen-windows-build-candidate.json").read_text(encoding="utf-8"))
        for key in ("python", "framework"):
            with self.subTest(key=key):
                spec = json.loads(json.dumps(original))
                if key == "python":
                    spec["python"] = "3.12.0"
                else:
                    spec["versions"]["torch"] = "2.1.0"
                path = self.root / (key + ".json")
                path.write_text(json.dumps(spec), encoding="utf-8")
                with self.assertRaises(ValueError):
                    builder.source_spec(path)

    def test_windows_runtime_path_and_manifest_use_the_same_complete_prefix(self):
        with mock.patch.object(qualification.sys, "platform", "win32"):
            self.assertEqual(self.root / "runtime" / "python.exe", qualification.runtime_python(self.root))
            self.assertEqual("runtime/python.exe", qualification.manifest_payload({})["settings"]["python"])
        with mock.patch.object(qualification.sys, "platform", "linux"):
            self.assertEqual(self.root / "runtime" / "bin" / "python3.11",
                             qualification.runtime_python(self.root))
            self.assertEqual("runtime/bin/python3.11", qualification.manifest_payload({})["settings"]["python"])

    def test_existing_model_identity_and_noncommercial_guards_are_retained(self):
        payload = qualification.manifest_payload({})
        self.assertEqual("CC-BY-NC-4.0", payload["license"])
        self.assertIs(payload["personal_noncommercial"], True)
        self.assertIs(payload["trusted_weights"], True)
        self.assertEqual("4c8334b02c6ec4e8664a91979669a501ec497792", payload["revision"])
        self.assertEqual(1970674405, sum(item[4] for item in qualification.ASSETS))
        with self.assertRaises(ValueError):
            qualification.make_manifest(type("Args", (), {"accept_personal_noncommercial": False})())

    def test_child_environment_is_private_to_child_and_removes_ambient_python_and_keylog(self):
        with mock.patch.dict(os.environ, {"SSLKEYLOGFILE": "do-not-create", "PYTHONPATH": "untrusted",
                                          "PIP_INDEX_URL": "https://invalid", "HTTPS_PROXY": "untrusted"}):
            before = dict(os.environ)
            env = builder.child_environment(self.root)
            self.assertEqual(before, dict(os.environ))
            for key in ("SSLKEYLOGFILE", "PYTHONPATH", "PIP_INDEX_URL", "HTTPS_PROXY"):
                self.assertNotIn(key, env)
            self.assertEqual(str(self.root), env["TEMP"])

    def test_native_startup_retains_handle_and_fails_closed_before_any_framework_import(self):
        directory = self.root / "ffmpeg" / "bin"
        directory.mkdir(parents=True)
        handle = object()
        namespace = {}
        with mock.patch.object(sys, "executable", str(self.root / "python.exe")):
            with mock.patch.object(os, "add_dll_directory", return_value=handle, create=True) as activate:
                exec(compile(builder.NATIVE_STARTUP, "owned-native-startup", "exec"), namespace)
                activate.assert_called_once_with(str(directory))
                self.assertIs(handle, namespace["NATIVE_HANDLES"][0])
            with mock.patch.object(os, "add_dll_directory", return_value=None, create=True):
                with self.assertRaises(SystemExit):
                    exec(compile(builder.NATIVE_STARTUP, "owned-native-startup", "exec"), {})
            with mock.patch.object(os, "add_dll_directory", side_effect=OSError("unavailable"), create=True):
                with self.assertRaises(SystemExit):
                    exec(compile(builder.NATIVE_STARTUP, "owned-native-startup", "exec"), {})

    def test_exact_report_is_admitted_with_hash_and_version(self):
        records = builder.report_inputs(self.report(), {"numpy": "1.26.4"})
        self.assertEqual("a" * 64, records[0]["sha256"])
        self.assertEqual("1.26.4", records[0]["version"])

    def test_missing_dependency_is_rejected(self):
        with self.assertRaises(ValueError):
            builder.report_inputs(self.report(), {"numpy": "1.26.4", "colorama": "0.4.6"})

    def test_extra_dependency_is_rejected(self):
        with self.assertRaises(ValueError):
            builder.report_inputs(self.report(), {"colorama": "0.4.6"})

    def test_duplicate_dependency_is_rejected(self):
        report = self.report()
        report["install"] *= 2
        with self.assertRaises(ValueError):
            builder.report_inputs(report, {"numpy": "1.26.4"})

    def test_changed_dependency_version_is_rejected(self):
        with self.assertRaises(ValueError):
            builder.report_inputs(self.report(version="2.0.0"), {"numpy": "1.26.4"})

    def test_hashless_dependency_is_rejected(self):
        with self.assertRaises(ValueError):
            builder.report_inputs(self.report(sha=None), {"numpy": "1.26.4"})

    def test_dependency_hosts_credentials_and_insecure_redirects_are_rejected(self):
        for url in ("http://files.pythonhosted.org/test.whl", "https://example.org/test.whl",
                    "https://user@files.pythonhosted.org/test.whl",
                    "https://files.pythonhosted.org:444/test.whl",
                    "https://files.pythonhosted.org/test.whl#x"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                builder.checked_url(url, builder.INDEX_HOSTS)

    def test_pyav_source_substitution_is_rejected(self):
        with self.assertRaises(ValueError):
            builder.report_inputs(self.report(name="av", version="11.0.0"), {"av": "11.0.0"})
        records = builder.report_inputs(self.report(name="av", version="11.0.0",
                                                   sha=builder.PYAV_SOURCE_SHA256), {"av": "11.0.0"})
        self.assertEqual(builder.PYAV_SOURCE_SHA256, records[0]["sha256"])

    def test_actual_vendor_archive_extracts_only_complete_ordinary_layout(self):
        source = self.tar([("bin/sample.dll", b"fixed dll", tarfile.REGTYPE),
                           ("include/sample.h", b"fixed header", tarfile.REGTYPE),
                           ("lib/sample.lib", b"fixed import library", tarfile.REGTYPE)])
        destination = self.root / "vendor"
        builder.extract_vendor(source, destination)
        self.assertEqual(b"fixed dll", (destination / "bin" / "sample.dll").read_bytes())
        self.assertEqual(3, len([p for p in destination.rglob("*") if p.is_file()]))

    def test_traversal_is_rejected_before_any_payload_write(self):
        source = self.tar([("bin/safe.dll", b"safe", tarfile.REGTYPE),
                           ("../outside.dll", b"escape", tarfile.REGTYPE)])
        destination = self.root / "vendor"
        with self.assertRaises(ValueError):
            builder.extract_vendor(source, destination)
        self.assertEqual([], list(destination.rglob("*")))
        self.assertFalse((self.root / "outside.dll").exists())

    def test_linked_archive_members_are_rejected_before_any_payload_write(self):
        for kind in (tarfile.SYMTYPE, tarfile.LNKTYPE):
            with self.subTest(kind=kind):
                source = self.tar([("bin/linked.dll", b"", kind)])
                with tarfile.open(source, "r:gz") as archive, self.assertRaises(ValueError):
                    builder.vendor_members(archive)
                source.unlink()

    def test_windows_alias_and_ambiguous_paths_are_rejected(self):
        for name in ("BIN/safe.dll", "a//b", "a/./b", "CON.txt", "bin/evil.dll ", "C:evil.dll"):
            with self.subTest(name=name):
                source = self.tar([("bin/safe.dll", b"safe", tarfile.REGTYPE),
                                   (name, b"duplicate or unsafe", tarfile.REGTYPE)])
                with tarfile.open(source, "r:gz") as archive, self.assertRaises(ValueError):
                    builder.vendor_members(archive)
                source.unlink()

    def test_archive_payload_budget_is_enforced_before_writes(self):
        source = self.tar([("bin/large.dll", b"0123456789", tarfile.REGTYPE)])
        with mock.patch.object(builder, "MAX_VENDOR_BYTES", 9):
            with tarfile.open(source, "r:gz") as archive, self.assertRaises(ValueError):
                builder.vendor_members(archive)

    def test_real_wheel_metadata_must_match_the_complete_version_inventory(self):
        wheel = self.wheel()
        records = builder.wheel_records(self.root, {"numpy": "1.26.4"})
        self.assertEqual(builder.digest(wheel), records[0]["sha256"])
        with self.assertRaises(ValueError):
            builder.wheel_records(self.root, {"numpy": "1.26.3"})
        with self.assertRaises(ValueError):
            builder.wheel_records(self.root, {"numpy": "1.26.4", "colorama": "0.4.6"})

    def test_only_root_distribution_metadata_controls_wheel_admission(self):
        wheel = self.wheel()
        with zipfile.ZipFile(wheel, "a") as archive:
            archive.writestr("numpy/vendor/unrelated-9.dist-info/METADATA",
                             "Metadata-Version: 2.1\nName: unrelated\nVersion: 9\n")
        records = builder.wheel_records(self.root, {"numpy": "1.26.4"})
        self.assertEqual("numpy", records[0]["name"])
        wheel.unlink()
        with zipfile.ZipFile(wheel, "x") as archive:
            archive.writestr("numpy/vendor/numpy-1.26.4.dist-info/METADATA",
                             "Metadata-Version: 2.1\nName: numpy\nVersion: 1.26.4\n")
        with self.assertRaises(ValueError):
            builder.wheel_records(self.root, {"numpy": "1.26.4"})

    def test_actual_installed_distribution_closure_rejects_extra_missing_duplicate_and_changed(self):
        exact = [{"name": "numpy", "version": "1.26.4"}]
        expected = {"numpy": "1.26.4"}
        self.assertEqual(expected, builder.admitted_installed_versions(exact, expected))
        for records in ([], exact + exact, exact + [{"name": "ambient", "version": "1"}],
                        [{"name": "numpy", "version": "2.0.0"}]):
            with self.subTest(records=records), self.assertRaises(ValueError):
                builder.admitted_installed_versions(records, expected)

    def test_changed_wheel_bytes_are_refused_before_offline_install_lock(self):
        wheel = self.wheel()
        records = builder.wheel_records(self.root, {"numpy": "1.26.4"})
        lock = self.root / "locked.txt"
        builder.write_hash_lock(lock, self.root, records)
        self.assertIn("--hash=sha256:" + records[0]["sha256"], lock.read_text())
        wheel.write_bytes(wheel.read_bytes() + b"changed")
        with self.assertRaises(ValueError):
            builder.write_hash_lock(self.root / "new-lock.txt", self.root, records)
        self.assertFalse((self.root / "new-lock.txt").exists())


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(WindowsMusicGenQualification)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if (result.testsRun != 23 or not result.wasSuccessful() or result.skipped or
            result.expectedFailures or result.unexpectedSuccesses):
        raise SystemExit(1)
