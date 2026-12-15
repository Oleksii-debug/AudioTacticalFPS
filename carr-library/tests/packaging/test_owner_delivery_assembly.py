"""The pinned Windows compiler is extracted without shell module resolution."""
from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest
from unittest import mock
import warnings
import zipfile


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "tested_owner_delivery_assembly", ROOT / "packaging/assemble_owner_delivery.py"
)
ASSEMBLY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ASSEMBLY)


class OwnerCompilerExtractionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.archive = self.root / "compiler.zip"
        self.target = self.root / "Компілятор з пробілами"

    def make_archive(self, entries):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with zipfile.ZipFile(self.archive, "w") as packed:
                for name, content in entries:
                    if isinstance(name, str):
                        # ZipInfo normalizes backslashes on Windows and
                        # truncates NULs. Write the requested raw hostile
                        # member in both ZIP headers, on every platform.
                        entry = zipfile.ZipInfo(name)
                        entry.filename = name
                        entry.orig_filename = name
                    else:
                        entry = name
                    packed.writestr(entry, content)
        raw = self.archive.read_bytes()
        return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}

    def test_complete_pinned_compiler_and_headers_are_extracted(self):
        files = {"zig-0.14.1/zig.exe": b"MZ\x00fixture",
                 "zig-0.14.1/lib/include/windows.h": b"header fixture\n"}
        lock = self.make_archive([("zig-0.14.1/", b""), *files.items()])
        ASSEMBLY.extract_toolchain(self.archive, self.target, lock)
        self.assertEqual({p.relative_to(self.target).as_posix(): p.read_bytes()
                          for p in self.target.rglob("*") if p.is_file()}, files)

    def test_wrong_size_creates_no_output(self):
        lock = self.make_archive([("zig/zig.exe", b"fixture")])
        lock["bytes"] += 1
        with self.assertRaisesRegex(ValueError, "pinned identity"):
            ASSEMBLY.extract_toolchain(self.archive, self.target, lock)
        self.assertFalse(self.target.exists())

    def test_wrong_digest_creates_no_output(self):
        lock = self.make_archive([("zig/zig.exe", b"fixture")])
        lock["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "pinned identity"):
            ASSEMBLY.extract_toolchain(self.archive, self.target, lock)
        self.assertFalse(self.target.exists())

    def test_existing_output_is_preserved(self):
        lock = self.make_archive([("zig/zig.exe", b"fixture")])
        self.target.mkdir()
        marker = self.target / "keep"
        marker.write_bytes(b"unchanged")
        with self.assertRaises(FileExistsError):
            ASSEMBLY.extract_toolchain(self.archive, self.target, lock)
        self.assertEqual(marker.read_bytes(), b"unchanged")
        self.assertEqual(list(self.target.iterdir()), [marker])

    def test_unsafe_names_are_rejected_before_any_file_is_written(self):
        for number, name in enumerate((
                "../outside", "/absolute", "C:/drive", "zig/../outside",
                "zig\\escape", "zig/\x00hidden", "zig//alias", "zig/./alias", "zig/trailing.")):
            with self.subTest(name=name):
                target = self.target.with_name(self.target.name + "-" + str(number))
                lock = self.make_archive([("zig/ordinary", b"first"), (name, b"rejected")])
                with zipfile.ZipFile(self.archive) as packed:
                    self.assertEqual(packed.infolist()[1].orig_filename, name)
                with self.assertRaisesRegex(ValueError, "unsafe or ambiguous"):
                    ASSEMBLY.extract_toolchain(self.archive, target, lock)
                self.assertFalse(target.exists())
        self.assertFalse((self.root / "outside").exists())

    def test_duplicate_and_windows_case_aliases_are_rejected(self):
        for number, second in enumerate(("zig/zig.exe", "ZIG/ZIG.EXE")):
            with self.subTest(second=second):
                target = self.target.with_name(self.target.name + "-" + str(number))
                lock = self.make_archive([("zig/zig.exe", b"first"), (second, b"second")])
                with self.assertRaisesRegex(ValueError, "unsafe or ambiguous"):
                    ASSEMBLY.extract_toolchain(self.archive, target, lock)
                self.assertFalse(target.exists())

    def test_archive_link_is_rejected(self):
        link = zipfile.ZipInfo("zig/link")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        lock = self.make_archive([(link, b"../../outside")])
        with self.assertRaisesRegex(ValueError, "unsafe or ambiguous"):
            ASSEMBLY.extract_toolchain(self.archive, self.target, lock)
        self.assertFalse(self.target.exists())


class OwnerLocalAdmissionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.raw = b'{"fixture":true}'
        (self.root / "bundle-manifest.json").write_bytes(self.raw)
        self.commit = "a" * 40
        self.manifest = {"files": {
            "wheelhouse/numpy-2.3.5-cp311-cp311-win_amd64.whl": "a" * 64}}
        self.delivery = ASSEMBLY.load("tested_owner_delivery_admission",
                                      ROOT / "packaging/create_delivery.py")

    def test_local_base_retains_payload_and_setup_verification(self):
        with mock.patch.object(ASSEMBLY, "load", return_value=self.delivery), \
                mock.patch.object(self.delivery, "_manifest", return_value=self.manifest) as manifest, \
                mock.patch.object(self.delivery, "_trusted_verify") as verify, \
                mock.patch.object(self.delivery, "_require_owner_local_setup") as setup:
            ASSEMBLY._admit_base(self.root, self.commit, local_only=True)
        manifest.assert_called_once_with(self.raw, self.commit)
        verify.assert_called_once_with(self.root, manifest_bytes=self.raw)
        setup.assert_called_once_with(self.manifest)

    def test_default_transfer_rejects_unreviewed_local_wheel(self):
        with mock.patch.object(ASSEMBLY, "load", return_value=self.delivery), \
                mock.patch.object(self.delivery, "_manifest", return_value=self.manifest), \
                mock.patch.object(self.delivery, "_trusted_verify") as verify, \
                mock.patch.object(self.delivery, "_require_owner_local_setup") as setup:
            with self.assertRaisesRegex(ValueError, "NumPy/PDFium wheel distribution clearance"):
                ASSEMBLY._admit_base(self.root, self.commit, local_only=False)
        verify.assert_not_called()
        setup.assert_not_called()

    def test_actual_locked_transfer_route_refuses_before_work_or_acquisition(self):
        target = self.root / "new"
        with (
            mock.patch.object(ASSEMBLY.sys, "platform", "win32"),
            mock.patch.object(ASSEMBLY, "load", wraps=ASSEMBLY.load) as load,
        ):
            with self.assertRaisesRegex(ValueError, "NumPy/PDFium wheel distribution clearance"):
                ASSEMBLY.assemble(target, self.commit)
        self.assertEqual([call.args[0] for call in load.call_args_list],
                         ["owner_delivery_lock", "owner_delivery_rights"])
        self.assertFalse(target.exists())

    def test_planned_project_policy_matches_archive_names_and_keeps_other_projects(self):
        self.delivery._require_transferable_wheel_projects(("pillow", "comtypes"))
        for project in ("numpy", "pypdfium2"):
            with self.subTest(project=project):
                with self.assertRaisesRegex(ValueError, "NumPy/PDFium wheel distribution clearance"):
                    self.delivery._require_transferable_wheel_projects((project,))
                with self.assertRaisesRegex(ValueError, "NumPy/PDFium wheel distribution clearance"):
                    self.delivery._require_transferable_runtime_inventory(
                        {"files": {f"wheelhouse/{project}-1-py3-none-any.whl": "a" * 64}})

    def test_local_mode_does_not_override_invalid_payload(self):
        with mock.patch.object(ASSEMBLY, "load", return_value=self.delivery), \
                mock.patch.object(self.delivery, "_manifest", return_value=self.manifest), \
                mock.patch.object(self.delivery, "_trusted_verify", side_effect=ValueError("invalid payload")), \
                mock.patch.object(self.delivery, "_require_owner_local_setup") as setup:
            with self.assertRaisesRegex(ValueError, "invalid payload"):
                ASSEMBLY._admit_base(self.root, self.commit, local_only=True)
        setup.assert_not_called()

    def test_local_mode_refuses_ci_before_acquisition(self):
        with mock.patch.dict(ASSEMBLY.os.environ, {"GITHUB_ACTIONS": "true"}, clear=True), \
                mock.patch.object(ASSEMBLY, "load") as load:
            with self.assertRaisesRegex(RuntimeError, "owner's PC, not CI"):
                ASSEMBLY.assemble(self.root / "new", self.commit, local_only=True)
        load.assert_not_called()
        self.assertFalse((self.root / "new").exists())

    def test_local_mode_requires_strict_boolean(self):
        with mock.patch.object(ASSEMBLY, "load") as load:
            with self.assertRaisesRegex(ValueError, "boolean"):
                ASSEMBLY.assemble(self.root / "new", self.commit, local_only="true")
        load.assert_not_called()

    def test_cli_local_mode_is_explicit(self):
        arguments = ["--work", str(self.root / "new"), "--source-commit", self.commit]
        with mock.patch.object(ASSEMBLY, "assemble", return_value={}) as assemble, \
                mock.patch("builtins.print"):
            ASSEMBLY.main(arguments)
            ASSEMBLY.main(arguments + ["--local-only"])
        self.assertEqual(assemble.call_args_list, [
            mock.call(self.root / "new", self.commit, local_only=False),
            mock.call(self.root / "new", self.commit, local_only=True)])


class OwnerLocalCheckoutTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.repo = self.root / "source"
        self.repo.mkdir()
        self.product = self.repo / "carr-library"
        self.product.mkdir()
        self.fixture = self.product / "packaging.py"
        self.fixture.write_text("original\n", encoding="utf-8")
        self.git("init", "-q")
        self.git("add", ".")
        self.git("-c", "user.name=Resonance Test", "-c",
                 "user.email=synthetic@example.invalid", "-c", "commit.gpgsign=false",
                 "commit", "-qm", "synthetic input")
        self.commit = self.git("rev-parse", "HEAD").decode("ascii").strip()
        patch = mock.patch.object(ASSEMBLY, "ROOT", self.product)
        patch.start()
        self.addCleanup(patch.stop)

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo)

    def test_exact_clean_checkout_outside_repository(self):
        target = self.root / "new"
        self.assertEqual(ASSEMBLY._local_preflight(target, self.commit), target.resolve())
        self.assertFalse(target.exists())

    def test_changed_tracked_input_rejected(self):
        self.fixture.write_text("changed\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "clean checkout"):
            ASSEMBLY._local_preflight(self.root / "new", self.commit)

    def test_staged_input_rejected(self):
        self.fixture.write_text("changed\n", encoding="utf-8")
        self.git("add", ".")
        with self.assertRaisesRegex(ValueError, "clean checkout"):
            ASSEMBLY._local_preflight(self.root / "new", self.commit)

    def test_untracked_packaging_input_rejected(self):
        (self.product / "unexpected.py").write_text("extra\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "clean checkout"):
            ASSEMBLY._local_preflight(self.root / "new", self.commit)

    def test_ignored_input_rejected(self):
        (self.repo / ".gitignore").write_text("*.pyc\n", encoding="utf-8")
        self.git("add", ".gitignore")
        self.git("-c", "user.name=Resonance Test", "-c",
                 "user.email=synthetic@example.invalid", "-c", "commit.gpgsign=false",
                 "commit", "-qm", "ignore synthetic caches")
        commit = self.git("rev-parse", "HEAD").decode("ascii").strip()
        (self.product / "stale.pyc").write_bytes(b"synthetic stale cache")
        with self.assertRaisesRegex(ValueError, "clean checkout"):
            ASSEMBLY._local_preflight(self.root / "new", commit)

    def test_mismatched_and_abbreviated_source_rejected(self):
        for commit in ("0" * 40, self.commit[:7], "HEAD"):
            with self.subTest(commit=commit):
                with self.assertRaisesRegex(ValueError, "source commit"):
                    ASSEMBLY._local_preflight(self.root / "new", commit)

    def test_work_inside_checkout_rejected_before_creation(self):
        for target in (self.repo, self.product / "new"):
            with self.subTest(target=target):
                with self.assertRaisesRegex(ValueError, "outside the checkout"):
                    ASSEMBLY._local_preflight(target, self.commit)
        self.assertFalse((self.product / "new").exists())

    def test_dirty_local_mode_never_loads_builder_or_creates_output(self):
        target = self.root / "new"
        self.fixture.write_text("changed\n", encoding="utf-8")
        with (
            mock.patch.dict(ASSEMBLY.os.environ, {"CI": "", "GITHUB_ACTIONS": ""}),
            mock.patch.object(ASSEMBLY.sys, "platform", "win32"),
            mock.patch.object(ASSEMBLY, "load") as load,
        ):
            with self.assertRaisesRegex(ValueError, "clean checkout"):
                ASSEMBLY.assemble(target, self.commit, local_only=True)
            load.assert_not_called()
        self.assertFalse(target.exists())


if __name__ == "__main__":
    unittest.main()
