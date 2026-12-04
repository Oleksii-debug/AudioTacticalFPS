"""Real-file and transport contracts for fixed Marian input and wheel admission."""
import base64
import csv
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(os.environ["MARIAN_PREPARATION_ROOT"]).resolve(strict=True)
spec = importlib.util.spec_from_file_location("_marian_input_contracts", ROOT / "prepare_marian_inputs.py")
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)


class InputContracts(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve(strict=True)

    def wheel(self, name="fixture.whl", *, changed=False, missing=False, extra=None, duplicate=False):
        values = {
            "fixture/__init__.py": b"",
            "fixture/engine.py": b"VALUE = 1\n",
            "fixture-1.0.dist-info/METADATA": b"Metadata-Version: 2.1\nName: fixture\nVersion: 1.0\nRequires-Python: >=3.10\n\n",
            "fixture-1.0.dist-info/WHEEL": b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n\n",
        }
        if extra:
            values.update(extra)
        lines = []
        for path, raw in values.items():
            if missing and path == "fixture/engine.py":
                continue
            digest = base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).decode().rstrip("=")
            lines.append((path, "sha256=" + digest, str(len(raw))))
        record = "fixture-1.0.dist-info/RECORD"
        lines.append((record, "", ""))
        stream = io.StringIO(newline="")
        csv.writer(stream, lineterminator="\n").writerows(lines)
        values[record] = stream.getvalue().encode()
        if changed:
            values["fixture/engine.py"] = b"VALUE = 2\n"
        path = self.root / name
        with zipfile.ZipFile(path, "x") as archive:
            for relative, raw in values.items():
                archive.writestr(relative, raw)
            if duplicate:
                archive.writestr("FIXTURE/engine.py", b"case collision")
        raw = path.read_bytes()
        row = {"filename": name, "name": "fixture", "version": "1.0",
               "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
        return path, row, values

    def audit(self, path, row):
        return helper.audit_archive(path, row, {"members": 0, "expanded": 0})

    def target(self, path, row, output, *, install):
        wheels = self.root / "wheels"
        if not wheels.exists():
            wheels.mkdir()
            shutil.move(str(path), str(wheels / path.name))
        args = SimpleNamespace(wheels=wheels, output=output, phase="runtime")
        with patch.object(helper, "dependency_closure", return_value={"status": "test-parser-seam"}):
            return helper.target_site(args, [row], install=install)

    def test_complete_actual_metadata_binds_only_sixteen_selected_models_and_two_locks(self):
        value, assets, closures, locks = helper.records(
            ROOT / "marian-input-metadata.json", helper.METADATA_SHA256)
        self.assertEqual(len(assets), 16)
        self.assertEqual({row["direction"] for row in assets}, {"en-uk", "uk-en"})
        self.assertFalse(any(row["path"] in (".gitattributes", "tf_model.h5") for row in assets))
        self.assertEqual({name: len(rows) for name, rows in closures.items()},
                         {"conversion": 30, "runtime": 25})
        self.assertEqual(value["input_contract"]["status"], "PINNED")
        for target, lock in locks.items():
            self.assertEqual(hashlib.sha256(lock.encode()).hexdigest(), helper.LOCKS[target][0])

    def test_changed_metadata_and_hardlink_are_refused_before_any_transport(self):
        path = self.root / "metadata.json"
        path.write_bytes((ROOT / "marian-input-metadata.json").read_bytes())
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaises(RuntimeError):
            helper.records(path, helper.METADATA_SHA256)
        path.write_bytes((ROOT / "marian-input-metadata.json").read_bytes())
        os.link(path, self.root / "second.json")
        with self.assertRaises(RuntimeError):
            helper.records(path, helper.METADATA_SHA256)

    def test_redirect_authorities_reject_credentials_fragment_and_non_https(self):
        for url in ("http://huggingface.co/a", "https://example.invalid/a",
                    "https://secret@huggingface.co/a", "https://huggingface.co/a#fragment"):
            with self.subTest(url=url), self.assertRaises(RuntimeError):
                helper.allowed(url)
        self.assertEqual(helper.allowed("https://cas-bridge.xethub.hf.co/a?temporary=signature"),
                         "https://cas-bridge.xethub.hf.co/a?temporary=signature")

    def test_signed_transport_text_is_suppressed(self):
        with patch.object(helper, "_fetch", side_effect=OSError("https://host/a?secret=do-not-disclose")):
            with self.assertRaisesRegex(RuntimeError, r"^Fixed input transport failed \(OSError\)\.$") as caught:
                helper.fetch({}, self.root / "unused", 1)
        self.assertNotIn("secret", str(caught.exception))
        self.assertFalse((self.root / "unused").exists())

    def fake_fetch(self, data, *, size=3, digest=None):
        class Response:
            status = 200
            headers = {}
            def __init__(self):
                self.stream = io.BytesIO(data)
            def read1(self, maximum):
                return self.stream.read(maximum)
            def __enter__(self):
                return self
            def __exit__(self, *args):
                self.stream.close()
        class Opener:
            def open(self, request, timeout):
                self_outer.assertNotIn("Authorization", request.headers)
                self_outer.assertNotIn("Cookie", request.headers)
                return Response()
        self_outer = self
        path = self.root / ("payload-" + str(len(list(self.root.iterdir()))))
        row = {"url": "https://files.pythonhosted.org/fixed.whl", "bytes": size,
               "sha256": digest or hashlib.sha256(b"abc").hexdigest()}
        with patch.object(helper, "build_opener", return_value=Opener()):
            result = helper.fetch(row, path, helper.time.monotonic() + 10)
        return path, result

    def test_download_preserves_exact_hash_size_and_fixed_host_without_auth(self):
        path, result = self.fake_fetch(b"abc")
        self.assertEqual(path.read_bytes(), b"abc")
        self.assertEqual(result["bytes"], 3)
        self.assertEqual(result["sha256"], hashlib.sha256(b"abc").hexdigest())
        self.assertEqual(result["final_host"], "files.pythonhosted.org")

    def test_download_size_short_long_and_wrong_hash_are_refused(self):
        for data, size, digest in ((b"ab", 3, None), (b"abcd", 3, None), (b"abc", 3, "0" * 64)):
            with self.subTest(data=data, size=size), self.assertRaises(RuntimeError):
                self.fake_fetch(data, size=size, digest=digest)

    def test_complete_wheel_crc_record_and_empty_initializer_are_audited(self):
        path, row, values = self.wheel()
        report = self.audit(path, row)
        self.assertEqual(set(report["files"]), set(values))
        self.assertEqual(report["files"]["fixture/__init__.py"],
                         {"bytes": 0, "sha256": hashlib.sha256(b"").hexdigest()})
        self.assertEqual(report["wheel_tags"], ["py3-none-any"])
        self.assertEqual(report["requires_python"], ">=3.10")

    def test_changed_recorded_payload_is_refused_even_with_new_outer_zip_hash(self):
        path, row, _ = self.wheel(changed=True)
        with self.assertRaisesRegex(RuntimeError, "RECORD does not match"):
            self.audit(path, row)

    def test_missing_record_row_is_refused(self):
        path, row, _ = self.wheel(missing=True)
        with self.assertRaisesRegex(RuntimeError, "Unrecorded or extra"):
            self.audit(path, row)

    def test_wheel_path_traversal_and_case_collision_are_refused(self):
        path, row, _ = self.wheel("traversal.whl", extra={"../outside.py": b"x"})
        with self.assertRaises(RuntimeError):
            self.audit(path, row)
        path, row, _ = self.wheel("collision.whl", duplicate=True)
        with self.assertRaises(RuntimeError):
            self.audit(path, row)
        self.assertFalse((self.root.parent / "outside.py").exists())

    def test_wheel_symlink_mode_is_refused(self):
        path = self.root / "link.whl"
        with zipfile.ZipFile(path, "x") as archive:
            info = zipfile.ZipInfo("link")
            info.create_system = 3
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(info, "destination")
        raw = path.read_bytes()
        row = {"filename": path.name, "name": "fixture", "version": "1.0",
               "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
        with self.assertRaisesRegex(RuntimeError, "Unsafe wheel member type"):
            self.audit(path, row)

    def test_target_install_preserves_all_original_bytes_without_generated_launchers(self):
        path, row, values = self.wheel()
        output = self.root / "site"
        result = self.target(path, row, output, install=True)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["schema"], "resonance-marian-target-site/1")
        self.assertEqual(result["versions"], {"fixture": "1.0"})
        self.assertEqual(set(result["files"]), set(values))
        self.assertEqual(result["generated_console_entrypoints"], "NONE_REQUIRED_OR_CREATED")
        for name, raw in values.items():
            self.assertEqual((output / name).read_bytes(), raw)
        self.assertEqual(self.target(path, row, output, install=False)["files"], result["files"])

    def test_target_standard_purelib_relocation_is_explicit_and_byte_exact(self):
        original = "fixture-1.0.data/purelib/relocated/extra.py"
        path, row, _ = self.wheel(extra={original: b"EXTRA = 1\n"})
        output = self.root / "site"
        result = self.target(path, row, output, install=True)
        self.assertEqual((output / "relocated/extra.py").read_bytes(), b"EXTRA = 1\n")
        self.assertEqual(result["original_members"]["relocated/extra.py"]["member"], original)
        self.assertFalse((output / original).exists())

    def test_target_rejects_unreviewed_scripts_scheme_before_creating_site(self):
        path, row, _ = self.wheel(extra={"fixture-1.0.data/scripts/start.py": b"do not run"})
        output = self.root / "site"
        with self.assertRaisesRegex(RuntimeError, "unreviewed wheel data/scripts"):
            self.target(path, row, output, install=True)
        self.assertFalse(output.exists())

    def test_target_changed_extra_missing_and_hardlinked_files_are_refused(self):
        path, row, _ = self.wheel()
        output = self.root / "site"
        result = self.target(path, row, output, install=True)
        expected = result["files"]
        selected = output / "fixture/engine.py"
        original = selected.read_bytes()
        selected.write_bytes(b"changed")
        with self.assertRaises(RuntimeError):
            helper.audit_target_tree(output, expected)
        selected.write_bytes(original)
        extra = output / "extra.py"
        extra.write_bytes(b"unexpected")
        with self.assertRaises(RuntimeError):
            helper.audit_target_tree(output, expected)
        extra.unlink()
        selected.unlink()
        with self.assertRaises(RuntimeError):
            helper.audit_target_tree(output, expected)
        selected.write_bytes(original)
        os.link(selected, self.root / "hardlink.py")
        with self.assertRaises(RuntimeError):
            helper.audit_target_tree(output, expected)

    def test_existing_target_site_is_never_overwritten(self):
        path, row, _ = self.wheel()
        output = self.root / "site"
        output.mkdir()
        sentinel = output / "keep"
        sentinel.write_bytes(b"previous")
        with self.assertRaisesRegex(RuntimeError, "Runtime site must be new"):
            self.target(path, row, output, install=True)
        self.assertEqual(sentinel.read_bytes(), b"previous")

    def _rewrite_wheel(self, name, values, *, package="fixture", version="1.0"):
        path = self.root / name
        with zipfile.ZipFile(path, "x") as archive:
            for relative, raw in values.items():
                archive.writestr(relative, raw)
        raw = path.read_bytes()
        return path, {"filename": name, "name": package, "version": version,
                      "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}

    def _nested_metadata(self):
        base = "fixture/_vendor/vendor-9.0.dist-info/"
        return {
            base + "METADATA": b"Name: vendor\nVersion: 9.0\n\n",
            base + "WHEEL": b"Wheel-Version: 1.0\nTag: py3-none-any\n\n",
            base + "RECORD": b"vendored,original bytes remain immutable\n",
        }

    def test_nested_distribution_metadata_is_complete_ordinary_archive_payload(self):
        nested = self._nested_metadata()
        path, row, values = self.wheel(extra=nested)
        report = self.audit(path, row)
        self.assertEqual(("fixture", "1.0"), (report["name"], report["version"]))
        self.assertEqual(set(values), set(report["files"]))
        for name, raw in nested.items():
            self.assertEqual({"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()},
                             report["files"][name])

    def test_nested_record_tampering_is_refused_even_after_resealing_outer_archive(self):
        nested = self._nested_metadata()
        _, _, values = self.wheel(extra=nested)
        selected = "fixture/_vendor/vendor-9.0.dist-info/RECORD"
        values[selected] = b"V" + values[selected][1:]
        path, row = self._rewrite_wheel("changed-nested.whl", values)
        with self.assertRaisesRegex(RuntimeError, "RECORD does not match"):
            self.audit(path, row)

    def test_top_level_owner_metadata_cannot_be_replaced_by_nested_or_foreign_metadata(self):
        _, _, original = self.wheel(extra=self._nested_metadata())
        counter = 0
        for suffix in ("METADATA", "WHEEL", "RECORD"):
            for shape in ("missing", "foreign-name", "foreign-version"):
                with self.subTest(suffix=suffix, shape=shape):
                    values = dict(original)
                    raw = values.pop("fixture-1.0.dist-info/" + suffix)
                    if shape != "missing":
                        folder = "alien-1.0" if shape == "foreign-name" else "fixture-2.0"
                        values[folder + ".dist-info/" + suffix] = raw
                    path, row = self._rewrite_wheel("owner-" + str(counter) + ".whl", values)
                    counter += 1
                    expected = "metadata is missing" if shape == "missing" else "foreign top-level"
                    with self.assertRaisesRegex(RuntimeError, expected):
                        self.audit(path, row)

    def test_target_site_preserves_and_reaudits_nested_record_bytes(self):
        nested = self._nested_metadata()
        path, row, _ = self.wheel(extra=nested)
        target = self.root / "nested-site"
        result = self.target(path, row, target, install=True)
        for name, raw in nested.items():
            self.assertEqual(raw, (target / name).read_bytes())
            self.assertEqual({"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()},
                             result["files"][name])
        self.assertEqual(result["files"], self.target(path, row, target, install=False)["files"])
        record = target / "fixture/_vendor/vendor-9.0.dist-info/RECORD"
        record.write_bytes(b"V" + record.read_bytes()[1:])
        with self.assertRaisesRegex(RuntimeError, "Runtime target bytes differ"):
            self.target(path, row, target, install=False)

    def _installed_fixture(self, shape="normal"):
        wheels = self.root / ("installed-wheels-" + shape)
        prefix = self.root / ("installed-prefix-" + shape)
        site = prefix / "lib/python3.12/site-packages"
        wheels.mkdir()
        site.mkdir(parents=True)
        rows, distributions = [], []
        nested = "pkg00/_vendor/vendor-9.0.dist-info/RECORD"
        for index in range(30):
            name, version = "pkg" + str(index).zfill(2), "1.0"
            record = name + "-1.0.dist-info/RECORD"
            members = {
                name + "/__init__.py": b"ordinary module\n",
                name + "-1.0.dist-info/METADATA": ("Name: " + name + "\nVersion: 1.0\n\n").encode(),
                name + "-1.0.dist-info/WHEEL": b"Wheel-Version: 1.0\nTag: py3-none-any\n\n",
                record: b"only the owning installation RECORD may be regenerated\n",
            }
            if index == 0:
                for suffix, raw in (("METADATA", b"Name: vendor\nVersion: 9.0\n\n"),
                                    ("WHEEL", b"Wheel-Version: 1.0\nTag: py3-none-any\n\n"),
                                    ("RECORD", b"vendored,original bytes remain immutable\n")):
                    members["pkg00/_vendor/vendor-9.0.dist-info/" + suffix] = raw
                if shape == "missing":
                    del members[record]
                elif shape == "foreign-name":
                    members["alien-1.0.dist-info/RECORD"] = b"foreign distribution\n"
                elif shape == "foreign-version":
                    members["pkg00-2.0.dist-info/RECORD"] = b"foreign version\n"
            wheel = wheels / (name + "-1.0-py3-none-any.whl")
            with zipfile.ZipFile(wheel, "x") as archive:
                for relative, raw in members.items():
                    archive.writestr(relative, raw)
                    target = site / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(b"regenerated owning RECORD\n" if relative == record else raw)
            rows.append({"name": name, "version": version, "filename": wheel.name,
                         "bytes": wheel.stat().st_size, "sha256": hashlib.sha256(wheel.read_bytes()).hexdigest()})
            distributions.append(SimpleNamespace(metadata={"Name": name}, version=version))
        return SimpleNamespace(wheels=wheels), rows, distributions, prefix, site, nested

    def _installed_audit(self, args, rows, distributions, prefix, site):
        interpreter = SimpleNamespace(flags=SimpleNamespace(isolated=1), dont_write_bytecode=True,
                                      version_info=(3, 12, 16), platform="linux", prefix=str(prefix))
        with patch.object(helper, "sys", interpreter), patch.object(helper.distributions, "distributions", return_value=distributions):
            with patch.object(helper.sysconfig, "get_path", return_value=str(site)):
                return helper.audit_installed(args, rows)

    def test_complete30_installed_audit_counts_only_owning_records_and_checks_nested_bytes(self):
        args, rows, distributions, prefix, site, nested = self._installed_fixture()
        result = self._installed_audit(args, rows, distributions, prefix, site)
        self.assertEqual(30, result["wheel_count"])
        self.assertEqual(30, result["original_record_members"])
        matched = [row for row in result["installed_files"] if row["path"].replace("\\", "/").endswith(nested)]
        self.assertEqual(1, len(matched))
        self.assertEqual(hashlib.sha256((site / nested).read_bytes()).hexdigest(), matched[0]["sha256"])
        self.assertEqual(len(result["installed_files"]), 30 * 3 + 3)

    def test_complete30_installed_audit_refuses_tampered_nested_record(self):
        args, rows, distributions, prefix, site, nested = self._installed_fixture()
        selected = site / nested
        selected.write_bytes(b"V" + selected.read_bytes()[1:])
        with self.assertRaisesRegex(RuntimeError, "Installed bytes differ"):
            self._installed_audit(args, rows, distributions, prefix, site)

    def test_complete30_installed_audit_requires_one_owning_record_per_wheel(self):
        for shape in ("missing", "foreign-name", "foreign-version"):
            with self.subTest(shape=shape):
                args, rows, distributions, prefix, site, _ = self._installed_fixture(shape)
                with self.assertRaisesRegex(RuntimeError, "top-level"):
                    self._installed_audit(args, rows, distributions, prefix, site)


if __name__ == "__main__":
    unittest.main()
