"""Portable boundary tests for the native MusicGen builder; no model/network work."""
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import subprocess
from types import SimpleNamespace
import tarfile
import tempfile
import unittest
import zipfile
from unittest.mock import Mock, patch

SCRIPT = Path(__file__).with_name("prepare_musicgen_windows_runtime.py")
spec = importlib.util.spec_from_file_location("musicgen_windows_builder_fixture", SCRIPT)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class WindowsRuntimeBuilderTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name).resolve()

    def archive(self, rows):
        path = self.base / "input.tar.gz"
        with tarfile.open(path, "w:gz") as archive:
            for name, payload, kind in rows:
                item = tarfile.TarInfo(name)
                item.type = kind
                if kind == tarfile.REGTYPE:
                    item.size = len(payload)
                    archive.addfile(item, io.BytesIO(payload))
                else:
                    if kind in (tarfile.LNKTYPE, tarfile.SYMTYPE):
                        item.linkname = "outside"
                    archive.addfile(item)
        return path

    def rejects_archive(self, rows, **kwargs):
        archive = self.archive(rows)
        target = self.base / "unpublished"
        with self.assertRaises(ValueError):
            builder.extract(archive, target, **kwargs)
        self.assertFalse(target.exists())
        archive.unlink()

    def test_complete_regular_archive_is_extracted_without_changing_bytes(self):
        original = {"python/python.exe": b"MZ-fixture",
                    "python/Lib/site-packages/av/data.dat": bytes(range(256)),
                    "python/LICENSE.txt": "Оригінальний текст\n".encode()}
        rows = [("python", b"", tarfile.DIRTYPE)]
        rows.extend((name, data, tarfile.REGTYPE) for name, data in original.items())
        target = self.base / "runtime"
        builder.extract(self.archive(rows), target, prefix="python")
        actual = {str(p.relative_to(target)).replace("\\", "/"): p.read_bytes()
                  for p in target.rglob("*") if p.is_file()}
        self.assertEqual(actual, original)

    def test_traversal_drive_and_windows_aliases_fail_before_any_extraction(self):
        for unsafe in ("../escape", "/absolute", "C:/outside", "folder\\escape",
                       "folder/../escape", "./relative", "folder//file",
                       "folder/NUL.txt", "folder/COM1", "folder/trailing. ",
                       "folder/file:stream", "folder/\ncontrol", "folder/file/"):
            with self.subTest(name=unsafe):
                self.rejects_archive([("safe.txt", b"keep", tarfile.REGTYPE),
                                      (unsafe, b"bad", tarfile.REGTYPE)])

    def test_case_collisions_and_file_directory_aliases_fail_before_extraction(self):
        for rows in (
            [("File.txt", b"1", tarfile.REGTYPE), ("file.txt", b"2", tarfile.REGTYPE)],
            [("folder/child", b"1", tarfile.REGTYPE), ("folder", b"2", tarfile.REGTYPE)],
            [("same", b"1", tarfile.REGTYPE), ("same", b"", tarfile.DIRTYPE)],
        ):
            with self.subTest(rows=rows):
                self.rejects_archive(rows)

    def test_links_and_special_members_are_not_materialized(self):
        for kind in (tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.FIFOTYPE, tarfile.CHRTYPE):
            with self.subTest(kind=kind):
                self.rejects_archive([("safe.txt", b"keep", tarfile.REGTYPE), ("link", b"", kind)])

    def test_member_and_expansion_budgets_are_checked_before_writes(self):
        with patch.object(builder, "MAX_MEMBERS", 1):
            self.rejects_archive([("one", b"1", tarfile.REGTYPE), ("two", b"2", tarfile.REGTYPE)])
        with patch.object(builder, "MAX_EXPANDED_BYTES", 3):
            self.rejects_archive([("one", b"four", tarfile.REGTYPE)])

    def test_wrong_archive_root_cannot_enter_the_runtime(self):
        self.rejects_archive([("other/python.exe", b"MZ", tarfile.REGTYPE)], prefix="python")

    def test_existing_extraction_directory_and_files_remain_unchanged(self):
        target = self.base / "existing"
        target.mkdir()
        keep = target / "keep"
        keep.write_bytes(b"original")
        archive = self.archive([("keep", b"replacement", tarfile.REGTYPE)])
        with self.assertRaises(FileExistsError):
            builder.extract(archive, target)
        self.assertEqual(keep.read_bytes(), b"original")
        self.assertEqual(list(target.iterdir()), [keep])

    def test_stages_must_be_fresh_and_disjoint_from_each_other_and_source(self):
        source = self.base / "source"
        source.mkdir()
        root, work = self.base / "runtime", self.base / "build"
        self.assertEqual(builder.paths(source, root, work), (source, root, work))
        for bad_root, bad_work in ((source / "runtime", work), (root, root),
                                   (root, root / "build"), (source, work)):
            with self.subTest(root=bad_root, work=bad_work), self.assertRaises(ValueError):
                builder.paths(source, bad_root, bad_work)
        self.assertFalse(root.exists())
        self.assertFalse(work.exists())

    def response(self, data):
        opener = Mock()
        opener.open.return_value = io.BytesIO(data)
        return patch.object(builder.urllib.request, "build_opener", return_value=opener)

    def test_downloader_checks_real_bytes_and_refuses_overwrite(self):
        payload = b"exact-public-native-fixture"
        row = {"url": "https://files.pythonhosted.org/packages/example.whl",
               "size": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}
        target = self.base / "asset.whl"
        with self.response(payload):
            report = builder.download(row, target)
        self.assertEqual(target.read_bytes(), payload)
        self.assertEqual(report["bytes"], len(payload))
        self.assertEqual(report["sha256"], row["sha256"])
        with self.response(b"changed"), self.assertRaises(FileExistsError):
            builder.download(row, target)
        self.assertEqual(target.read_bytes(), payload)

    def test_changed_and_oversized_downloads_cannot_get_a_verified_receipt(self):
        row = {"url": "https://files.pythonhosted.org/packages/example.whl",
               "size": 4, "sha256": hashlib.sha256(b"good").hexdigest()}
        for index, content in enumerate((b"evil", b"oversized")):
            with self.subTest(content=content), self.response(content), self.assertRaises(ValueError):
                builder.download(row, self.base / f"bad-{index}.whl")

    def test_remote_redirect_credentials_and_http_are_rejected_before_io(self):
        for url in ("http://github.com/asset", "https://evil.example/asset",
                    "https://user:password@github.com/asset",
                    "https://github.com:444/asset", "https://github.com/asset#fragment"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                builder.checked_url(url)
        with self.assertRaises(ValueError):
            builder.Redirects().redirect_request(None, None, 302, "", {}, "https://evil.example/payload")

    def test_wrong_platform_cannot_start_download_or_create_paths(self):
        args = SimpleNamespace(source_root=self.base / "source", root=self.base / "runtime",
                               work=self.base / "build", source_commit="0" * 40)
        with patch.object(builder.sys, "platform", "linux"), \
                patch.object(builder, "download", side_effect=AssertionError("download attempted")), \
                self.assertRaisesRegex(ValueError, "Windows x64"):
            builder.prepare(args)
        self.assertEqual(list(self.base.iterdir()), [])

    def test_package_inventory_rebuilds_the_same_real_git_tree(self):
        source = self.base / "git-source"
        source.mkdir()
        content = {"audiocraft/foo/part.py": b"value = 1\n",
                   "audiocraft/foo.py": b"value = 2\n",
                   "audiocraft/typed": b"",
                   "audiocraft/uk.txt": "Український текст\n".encode("utf-8")}
        for name, raw in content.items():
            path = source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        def git(*args):
            return subprocess.check_output(["git", "-C", str(source), *args],
                env=env, stderr=subprocess.PIPE, timeout=10).decode("utf-8").strip()
        git("init", "-q")
        git("-c", "core.autocrlf=false", "add", "--all")
        tree = git("write-tree")
        expected = git("rev-parse", tree + ":audiocraft")
        blobs = {name: builder.git_blob(raw) for name, raw in content.items()}
        self.assertEqual(builder.package_tree(blobs), expected)
        changed = dict(blobs, **{"audiocraft/foo.py": builder.git_blob(b"changed\n")})
        self.assertNotEqual(builder.package_tree(changed), expected)



    def test_extra_root_wheel_member_is_rejected_before_metadata_or_install(self):
        wheel = self.base / builder.INFERENCE_WHEEL
        prefix = f"carr_audiocraft_inference-{builder.INFERENCE_VERSION}.dist-info/"
        with zipfile.ZipFile(wheel, "w") as archive:
            for number in range(135):
                archive.writestr(f"audiocraft/source{number}.py", b"")
            for name in ("METADATA", "RECORD", "top_level.txt", "carr-inference-profile.json",
                         "original-requirements.txt", "licenses/LICENSE"):
                archive.writestr(prefix + name, b"{}")
            # Preserve the expected count while replacing WHEEL with an
            # executable startup hook outside the immutable source package.
            archive.writestr("unexpected.pth", b"import unwanted_module\n")
        with patch.object(builder.json, "loads", side_effect=AssertionError("metadata parsed first")), \
                self.assertRaisesRegex(ValueError, "wheel inventory"):
            builder.verify_inference_files(wheel)


    def code_fixture(self):
        source = SCRIPT.parent.parent
        shared = builder.load_qualification(source)
        manifest_module, _ = shared.source_modules(SimpleNamespace(source_root=source))
        root = self.base / "code"
        (root / "runtime").mkdir(parents=True)
        (root / "runtime/python.exe").write_bytes(b"finite interpreter fixture")
        (root / "windows-runtime-provenance.json").write_bytes(b"{}")
        files = builder.code_inventory(root, manifest_module)
        payload = builder.code_payload(root, files, "a" * 40, shared)
        return root, shared, manifest_module, payload

    def add_model_fixture(self, root, shared):
        for relative in builder.model_additions(root, shared):
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"finite model-addition fixture, no inference")

    def test_complete_code_snapshot_survives_only_the_known_model_additions(self):
        root, shared, manifest_module, payload = self.code_fixture()
        self.add_model_fixture(root, shared)
        result = builder.verify_code_payload(root, payload, "a" * 40, shared, manifest_module)
        self.assertEqual(result["status"], "CODE_UNCHANGED")
        self.assertEqual(result["checked_code_files"], 2)
        self.assertEqual(result["native_acceptance"], "SEPARATE_RECEIPT_REQUIRED")

    def test_changed_added_or_removed_code_cannot_reuse_the_pre_assets_receipt(self):
        root, shared, manifest_module, payload = self.code_fixture()
        self.add_model_fixture(root, shared)
        python = root / "runtime/python.exe"
        original = python.read_bytes()
        python.write_bytes(b"changed interpreter")
        with self.assertRaisesRegex(ValueError, "code changed"):
            builder.verify_code_payload(root, payload, "a" * 40, shared, manifest_module)
        python.write_bytes(original)
        extra = root / "runtime/unlisted.pth"
        extra.write_bytes(b"unexpected code")
        with self.assertRaisesRegex(ValueError, "code changed"):
            builder.verify_code_payload(root, payload, "a" * 40, shared, manifest_module)
        extra.unlink()
        python.unlink()
        with self.assertRaisesRegex(ValueError, "code changed"):
            builder.verify_code_payload(root, payload, "a" * 40, shared, manifest_module)

    def test_model_bytes_cannot_enter_the_code_only_snapshot(self):
        root, shared, manifest_module, _ = self.code_fixture()
        (root / "state_dict.bin").write_bytes(b"not code")
        with self.assertRaisesRegex(ValueError, "before acquiring model"):
            builder.code_payload(root, builder.code_inventory(root, manifest_module), "a" * 40, shared)

    def test_code_readback_requires_all_expected_models_without_hashing_them_as_code(self):
        root, shared, manifest_module, payload = self.code_fixture()
        self.add_model_fixture(root, shared)
        (root / "state_dict.bin").unlink()
        with self.assertRaisesRegex(ValueError, "addition set is missing"):
            builder.verify_code_payload(root, payload, "a" * 40, shared, manifest_module)

    def test_code_snapshot_uses_real_unlinked_file_and_entry_budget_guards(self):
        root, _, manifest_module, _ = self.code_fixture()
        os.link(root / "runtime/python.exe", self.base / "outside-link")
        with self.assertRaisesRegex(ValueError, "hard links"):
            builder.code_inventory(root, manifest_module)
        (self.base / "outside-link").unlink()
        with patch.object(manifest_module, "MAX_MODEL_DIRECTORY_ENTRIES", 1), \
                self.assertRaisesRegex(ValueError, "entry budget"):
            builder.code_inventory(root, manifest_module)

    def test_unreadable_code_subtree_cannot_disappear_from_the_complete_snapshot(self):
        root, _, manifest_module, _ = self.code_fixture()
        real_scandir = os.scandir
        def unreadable(path):
            if Path(path) == root / "runtime":
                raise PermissionError("finite denied-subtree fixture")
            return real_scandir(path)
        with patch.object(manifest_module.os, "scandir", side_effect=unreadable), \
                self.assertRaisesRegex(ValueError, "unreadable or incomplete"):
            builder.code_inventory(root, manifest_module)

    def test_source_sdk_must_bind_the_actual_pinned_child_and_current_product(self):
        source = self.base / "source"
        work = self.base / "work"
        (work / "ffmpeg6-sdk").mkdir(parents=True)
        (work / "ffmpeg6-sdk/ffmpeg6-msvc-sdk.json").write_bytes(b"selected receipt")
        sdk = SimpleNamespace(source_lock=lambda: {"fixed": "source"}, MANIFEST="ffmpeg6-msvc-sdk.json",
            verify_sdk=Mock(return_value=(work / "ffmpeg6-sdk", {"builder": {"source_commit": "b" * 40}})))
        python = self.base / "complete/runtime/python.exe"
        with patch.object(builder, "load_source_sdk", return_value=sdk), \
                patch.object(builder, "download", return_value={"sha256": "c" * 64}), \
                patch.object(builder, "run") as command, \
                self.assertRaisesRegex(ValueError, "different product checkout"):
            builder.prepare_source_sdk(source, work, python, {}, "a" * 40, self.base / "msys2")
        argv = command.call_args.args[0]
        self.assertEqual(argv[:5], [python, "-I", "-B", "-X", "utf8"])
        self.assertEqual(argv[argv.index("--source-commit") + 1], "a" * 40)
        self.assertEqual(command.call_args.kwargs["timeout"], 1860)
        sdk.verify_sdk.assert_called_once_with(work / "ffmpeg6-sdk",
            expected_manifest_sha256=hashlib.sha256(b"selected receipt").hexdigest())

if __name__ == "__main__":
    unittest.main()

