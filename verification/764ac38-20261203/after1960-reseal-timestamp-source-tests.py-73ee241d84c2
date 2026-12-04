"""Real Git/wheel/file controls for the two-module application payload reseal.

Synthetic payloads use the original path/inventory admission, with native
component execution omitted. Production calls still use the full unchanged
maintenance.bundle verifier before and after the copy.
"""
from contextlib import contextmanager
import base64
import copy
import csv
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile

PROJECT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


subject = load("successor_payload_subject",
               PROJECT / "scripts/qualification/reseal_application_payload.py")
source_wheel = load("successor_real_source_wheel", PROJECT / "packaging/source_wheel.py")
original_maintenance = load("successor_original_maintenance",
    PROJECT / "packaging/windows_installer/maintenance.py")
publication = load("successor_original_publication",
    PROJECT / "src/carr_library/file_publication.py")
DIST = "universal_research_library-0.2.0.dev3.dist-info/"
WHEEL_NAME = "universal_research_library-0.2.0.dev3-py3-none-any.whl"


def git(repository, *args):
    environment = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
        GIT_AUTHOR_NAME="Synthetic Test", GIT_AUTHOR_EMAIL="test@example.invalid",
        GIT_COMMITTER_NAME="Synthetic Test", GIT_COMMITTER_EMAIL="test@example.invalid")
    return subprocess.check_output(["git", "--no-replace-objects", "-C", str(repository), *args],
        env=environment, stderr=subprocess.PIPE, timeout=20).decode("utf-8").strip()


def write_wheel(path, contents):
    rows = [[name, "sha256=" + base64.urlsafe_b64encode(
        hashlib.sha256(data).digest()).decode("ascii").rstrip("="), str(len(data))]
        for name, data in sorted(contents.items())]
    rows.append([DIST + "RECORD", "", ""])
    record = io.StringIO(newline="")
    csv.writer(record, lineterminator="\n").writerows(rows)
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for name, data in sorted(contents.items()):
            archive.writestr(name, data)
        archive.writestr(DIST + "RECORD", record.getvalue().encode("utf-8"))


class FiniteMaintenance:
    plain = staticmethod(original_maintenance.plain)
    relative = staticmethod(original_maintenance.relative)
    sha = staticmethod(original_maintenance.sha)

    @staticmethod
    def bundle(root, expected):
        raw = (root / "bundle-manifest.json").read_bytes()
        subject.require(subject.digest(raw) == expected, "Finite original seal differs.")
        value = original_maintenance.verifier._manifest(root, raw)
        actual, _ = original_maintenance.inventory(root)
        subject.require(actual == dict(value["files"], **{"bundle-manifest.json": expected}),
                        "Finite exact payload inventory differs.")
        return value


@contextmanager
def fixture(*, third_source=False, changed_metadata=False):
    with TemporaryDirectory() as temporary:
        root = Path(temporary)
        repository = root / "source"; repository.mkdir()
        git(repository, "init", "-q")
        project = repository / "carr-library"
        package = project / "src/carr_library"
        assistant = package / "assistant"; assistant.mkdir(parents=True)
        (project / "pyproject.toml").write_text("""[project]
name = "universal-research-library"
version = "0.2.0.dev3"
[tool.setuptools]
packages = ["carr_library", "carr_library.assistant"]
package-dir = {"" = "src"}
""", encoding="utf-8")
        for path, data in {
            package / "__init__.py": b"",
            package / "__main__.py": b"def main():\n    return 0\n",
            assistant / "__init__.py": b"",
            assistant / "translation.py": b"VALUE = 'original service'\n",
            assistant / "translation_state.py": b"VALUE = 'original state'\n",
        }.items():
            path.write_bytes(data)
        git(repository, "add", "."); git(repository, "commit", "-qm", "Original finite package")
        old_commit, old_tree = git(repository, "rev-parse", "HEAD"), git(repository, "rev-parse", "HEAD^{tree}")
        old_contents = {path.relative_to(project / "src").as_posix(): path.read_bytes()
                        for path in package.rglob("*.py")}
        old_contents.update({
            DIST + "METADATA": b"Metadata-Version: 2.4\nName: universal-research-library\nVersion: 0.2.0.dev3\n",
            DIST + "WHEEL": b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        })
        (assistant / "translation.py").write_bytes(b"VALUE = 'reviewed successor service'\n")
        (assistant / "translation_state.py").write_bytes(b"VALUE = 'reviewed successor state'\n")
        if third_source:
            (package / "__main__.py").write_bytes(b"def main():\n    return 3\n")
        git(repository, "add", "."); git(repository, "commit", "-qm", "Finite successor package")
        new_commit, new_tree = git(repository, "rev-parse", "HEAD"), git(repository, "rev-parse", "HEAD^{tree}")
        new_contents = dict(old_contents)
        for path in package.rglob("*.py"):
            new_contents[path.relative_to(project / "src").as_posix()] = path.read_bytes()
        if changed_metadata:
            new_contents[DIST + "METADATA"] += b"Summary: An unrelated metadata change\n"

        payload = root / "original"; (payload / "wheelhouse").mkdir(parents=True)
        old_wheel = payload / "wheelhouse" / WHEEL_NAME
        candidate_dir = root / "qualified"; candidate_dir.mkdir()
        new_wheel = candidate_dir / WHEEL_NAME
        write_wheel(old_wheel, old_contents); write_wheel(new_wheel, new_contents)
        old_proof = source_wheel.verify_application_wheel(old_wheel, repository, old_commit)
        new_proof = source_wheel.verify_application_wheel(new_wheel, repository, new_commit)
        (payload / "application-source.json").write_bytes(subject.encoded(old_proof))
        (payload / "install.lock").write_bytes((
            "finite-dependency==1.0 --hash=sha256:" + "f" * 64 + "\n"
            "universal-research-library==0.2.0.dev3 --hash=sha256:"
            + old_proof["wheel_sha256"] + "\n").encode("ascii"))
        (payload / "unchanged-runtime.bin").write_bytes(b"Exact finite accepted native bytes\n")
        manifest = {"schema": 1, "target": "Windows x64 / CPython 3.11",
            "source_commit": old_commit, "source_tree": old_tree,
            "bundled_python": True, "bundled_launcher": True,
            "files": {path.relative_to(payload).as_posix(): subject.digest(path.read_bytes())
                      for path in payload.rglob("*") if path.is_file()}}
        raw = subject.encoded(manifest); (payload / "bundle-manifest.json").write_bytes(raw)
        with patch.multiple(subject, ORIGINAL_APP=old_commit, ORIGINAL_TREE=old_tree,
                ORIGINAL_MANIFEST_SHA256=subject.digest(raw),
                ORIGINAL_WHEEL_SHA256=old_proof["wheel_sha256"]):
            yield SimpleNamespace(root=root, repository=repository, payload=payload,
                old_wheel=old_wheel, wheel=new_wheel, new_commit=new_commit, new_tree=new_tree,
                old_proof=old_proof, new_proof=new_proof, manifest=manifest,
                output=root / "successor", old_contents=old_contents, new_contents=new_contents)


def reseal(f, **changes):
    arguments = dict(payload=f.payload, wheel=f.wheel, repository=f.repository,
        successor_commit=f.new_commit, successor_tree=f.new_tree,
        qualified_wheel_sha256=f.new_proof["wheel_sha256"], output=f.output,
        maintenance=FiniteMaintenance, source_wheel=source_wheel,
        publish=publication.publish_directory_no_replace)
    arguments.update(changes)
    return subject.reseal(**arguments)


class ApplicationPayloadResealContracts(unittest.TestCase):
    def test_actual_git_wheels_and_all_original_bytes_bind_only_reviewed_successor(self):
        with fixture() as f:
            unchanged = f.payload / "unchanged-runtime.bin"
            os.utime(unchanged, ns=(1600000000000000000, 1600000000000000000))
            original_mtime = unchanged.stat().st_mtime_ns
            before = original_maintenance.inventory(f.payload)[0]
            result = reseal(f)
            self.assertEqual(original_maintenance.inventory(f.payload)[0], before)
            self.assertEqual(result["status"], "RESEALED_NOT_INSTALLED")
            self.assertEqual(result["source_wheel"], f.new_proof)
            self.assertEqual(result["wheel_delta"]["changed"],
                sorted([*subject.APPLICATION_FILES, DIST + "RECORD"]))
            self.assertEqual(result["changed_payload_files"],
                sorted(["wheelhouse/" + WHEEL_NAME, "application-source.json", "install.lock"]))
            self.assertEqual(result["unchanged_payload_files"], 1)
            self.assertEqual((f.output / "unchanged-runtime.bin").read_bytes(),
                             (f.payload / "unchanged-runtime.bin").read_bytes())
            self.assertEqual((f.output / "unchanged-runtime.bin").stat().st_mtime_ns, original_mtime)
            self.assertEqual(unchanged.stat().st_mtime_ns, original_mtime)
            new = FiniteMaintenance.bundle(f.output, result["manifest_sha256"])
            self.assertEqual((new["source_commit"], new["source_tree"]), (f.new_commit, f.new_tree))
            self.assertEqual(source_wheel.verify_application_wheel(
                f.output / "wheelhouse" / WHEEL_NAME, f.repository, f.new_commit), f.new_proof)
            self.assertEqual(result["native_installation"], "NOT_RUN")
            self.assertEqual(result["nvda"], "NOT_RUN")
            self.assertIs(result["inherited_acceptance_relabelled"], False)

    def test_same_version_stale_wheel_cannot_be_relabelled_as_successor(self):
        with fixture() as f:
            shutil.copyfile(f.old_wheel, f.wheel)
            with self.assertRaisesRegex(ValueError, "differs from committed source"):
                reseal(f)
            self.assertFalse(f.output.exists())

    def test_another_real_committed_package_change_is_refused_before_publication(self):
        with fixture(third_source=True) as f:
            with self.assertRaisesRegex(ValueError, "two reviewed package modules"):
                reseal(f)
            self.assertFalse(f.output.exists())

    def test_unrelated_valid_wheel_metadata_change_is_refused(self):
        with fixture(changed_metadata=True) as f:
            with self.assertRaisesRegex(ValueError, "two reviewed package modules"):
                reseal(f)
            self.assertFalse(f.output.exists())

    def test_original_changed_or_undeclared_payload_cannot_be_inherited(self):
        for variant in ("changed", "extra"):
            with self.subTest(variant=variant), fixture() as f:
                name = "unchanged-runtime.bin" if variant == "changed" else "unreviewed.bin"
                (f.payload / name).write_bytes(b"Unadmitted original bytes\n")
                with self.assertRaisesRegex(ValueError, "inventory"):
                    reseal(f)
                self.assertFalse(f.output.exists())

    def test_wrong_qualified_hash_or_source_tree_cannot_bless_a_new_payload(self):
        for changes in ({"qualified_wheel_sha256": "0" * 64}, {"successor_tree": "0" * 40}):
            with self.subTest(changes=changes), fixture() as f:
                with self.assertRaisesRegex(ValueError, "qualified successor source/wheel"):
                    reseal(f, **changes)
                self.assertFalse(f.output.exists())

    def test_only_one_exact_original_application_lock_line_is_replaced(self):
        with fixture() as f:
            raw = (f.payload / "install.lock").read_bytes()
            changed = subject.successor_lock(raw, f.old_proof, f.new_proof)
            self.assertEqual(changed.splitlines()[0], raw.splitlines()[0])
            self.assertEqual(len(changed.splitlines()), len(raw.splitlines()))
            for malformed in (raw + raw, raw.replace(b"--hash=sha256:", b"--hash=sha512:"),
                              raw.replace(b"\n", b"\r\n"), raw.rstrip(b"\n")):
                with self.subTest(malformed=malformed[-20:]), self.assertRaises(ValueError):
                    subject.successor_lock(malformed, f.old_proof, f.new_proof)

    def test_existing_destination_and_original_nested_destination_remain_untouched(self):
        with fixture() as f:
            f.output.mkdir(); marker = f.output / "owner.txt"; marker.write_bytes(b"Keep existing")
            before = original_maintenance.inventory(f.payload)[0]
            with self.assertRaisesRegex(ValueError, "new separate destination"):
                reseal(f)
            self.assertEqual(marker.read_bytes(), b"Keep existing")
            with self.assertRaisesRegex(ValueError, "new separate destination"):
                reseal(f, output=f.payload / "nested-successor")
            self.assertEqual(original_maintenance.inventory(f.payload)[0], before)

    def test_copy_time_original_mutation_is_not_published(self):
        with fixture() as f:
            actual_copy = subject.shutil.copyfile
            def copied_then_changed(source, destination, *args, **kwargs):
                result = actual_copy(source, destination, *args, **kwargs)
                Path(source).write_bytes(b"Original changed after its copy\n")
                return result
            with patch.object(subject.shutil, "copyfile", side_effect=copied_then_changed):
                with self.assertRaisesRegex(ValueError, "inventory"):
                    reseal(f)
            self.assertFalse(f.output.exists())

    def test_wheel_change_after_source_verification_is_refused(self):
        with fixture() as f:
            actual_verify = source_wheel.verify_application_wheel
            def verify_then_change(wheel, repository, commit):
                proof = actual_verify(wheel, repository, commit)
                if Path(wheel) == f.wheel:
                    with f.wheel.open("ab") as stream:
                        stream.write(b"changed after source verification")
                return proof
            with patch.object(source_wheel, "verify_application_wheel", side_effect=verify_then_change):
                with self.assertRaisesRegex(ValueError, "wheel changed before comparison"):
                    reseal(f)
            self.assertFalse(f.output.exists())


if __name__ == "__main__":
    unittest.main()
