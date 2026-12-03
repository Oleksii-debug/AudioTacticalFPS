"""Portable preparer boundaries; no package, compiler, installer or app is run.

The source-proof and wheel files are explicitly synthetic parser fixtures from
the native contract module. These cases exercise refusal, archive boundaries,
exact helper routing and first-error handling; they cannot qualify a build.
"""
from contextlib import contextmanager
from copy import deepcopy
from hashlib import sha256
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tarfile
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import warnings
from zipfile import ZipFile, ZipInfo

PROJECT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


subject = load("_native_artifact_preparer_tests",
               PROJECT / "scripts/prepare_schema_bridge_native_artifacts.py")
fixtures = load("_native_artifact_contract_fixtures",
                Path(__file__).with_name("test_native_bridge_contract.py"))


def request(root):
    fixture = fixtures.Inputs(root)
    value = dict(schema=subject.INPUT_SCHEMA, authority="ISOLATED_SYNTHETIC_TEST_ONLY",
                 repositories=fixture.value["repositories"],
                 qualification=fixture.value["qualification"])
    return fixture, value


def arguments(root, value):
    path = root / "request.json"
    path.write_bytes(subject.c.json_bytes(value))
    return SimpleNamespace(input=path, input_sha256=sha256(path.read_bytes()).hexdigest(),
        control_commit="1" * 40, output=root / "new-artifacts", timeout=7200,
        allow_application_build_and_host_preparation=True)


class Response(io.BytesIO):
    status = 200
    headers = {"Content-Encoding": "identity"}
    def geturl(self):
        return "https://ziglang.org/download/fixed.zip"


class Opener:
    def __init__(self, response):
        self.response, self.calls = response, []
    def open(self, request, timeout):
        self.calls.append((request.full_url, timeout))
        return self.response


class ArtifactPreparerContracts(unittest.TestCase):
    def test_complete_source_request_is_only_a_read_only_source_view(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            _, value = request(root)
            before = {name for name in sys.modules
                      if name == "carr_library" or name.startswith("carr_library.")}
            with patch.object(subject.native, "git", side_effect=AssertionError("No command is allowed")) as git:
                result = subject.admit_request(subject.c.json_bytes(value))
            git.assert_not_called()
            self.assertEqual(len(result.qualifications), 16)
            self.assertEqual(result.build("a5").repository, root / "source-a5")
            self.assertNotIsInstance(result, subject.c.NativeInputs)
            self.assertNotIsInstance(result.build("b6"), subject.c.BuildInput)
            self.assertEqual(before, {name for name in sys.modules
                if name == "carr_library" or name.startswith("carr_library.")})

    def test_missing_final_source_proof_stops_before_any_command_or_output(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            _, value = request(root)
            del value["qualification"]["b6"]["windows"]["final"]
            args = arguments(root, value)
            with patch.object(subject, "source_admission",
                              side_effect=AssertionError("Read-only Git must not run")) as admission:
                with self.assertRaises(ValueError):
                    subject.build(args)
            admission.assert_not_called()
            self.assertFalse(args.output.exists())

    def test_rebound_control_receipt_stops_before_any_command(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            fixture, value = request(root)
            row = deepcopy(fixture.documents[("b6", "linux", "identity")])
            row["identity_before"]["control_commit"] = "0" * 40
            original = value["qualification"]["b6"]["linux"]["identity"]
            value["qualification"]["b6"]["linux"]["identity"] = fixtures.write_json(
                Path(original["path"]), row)
            args = arguments(root, value)
            with patch.object(subject, "source_admission",
                              side_effect=AssertionError("No command is allowed")) as admission:
                with self.assertRaises(ValueError):
                    subject.build(args)
            admission.assert_not_called()
            self.assertFalse(args.output.exists())

    def test_explicit_build_selection_precedes_even_reading_the_request(self):
        args = SimpleNamespace(allow_application_build_and_host_preparation=False)
        with patch.object(subject.c, "read_file", side_effect=AssertionError("No file read")) as read:
            with self.assertRaisesRegex(ValueError, "Explicit"):
                subject.build(args)
        read.assert_not_called()

    def test_archive_roundtrip_retains_original_bytes_and_exact_members(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = root / "tool.zip"
            payload = {"tool/LICENSE": b"synthetic public notice\n",
                       "tool/bin/tool.exe": b"SYNTHETIC NON-EXECUTABLE BYTES"}
            with ZipFile(archive, "w") as packed:
                for name, raw in payload.items():
                    packed.writestr(name, raw)
            original = archive.read_bytes()
            expected = subject.c.file_digest(archive, subject.MAX_ARCHIVE)
            actual = subject.expand_archive(archive, root / "expanded",
                                             kind="zip", expected=expected, root="tool")
            self.assertEqual(actual, {name: dict(bytes=len(raw), sha256=sha256(raw).hexdigest())
                                      for name, raw in payload.items()})
            self.assertEqual(archive.read_bytes(), original)
            self.assertEqual({name: (root / "expanded" / name).read_bytes() for name in payload}, payload)

    def test_zip_alias_traversal_and_link_inputs_never_touch_external_sentinel(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            sentinel = root / "preserve.txt"
            sentinel.write_bytes(b"original owned test sentinel")
            for index, kind in enumerate(("traversal", "case-alias", "link", "reserved", "wildcard")):
                with self.subTest(kind=kind):
                    archive = root / (str(index) + ".zip")
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore", UserWarning)
                        with ZipFile(archive, "w") as packed:
                            if kind == "traversal":
                                packed.writestr("../preserve.txt", b"must not be written")
                            elif kind == "case-alias":
                                packed.writestr("tool/A.txt", b"a")
                                packed.writestr("tool/a.txt", b"b")
                            elif kind == "link":
                                item = ZipInfo("tool/link")
                                item.create_system = 3
                                item.external_attr = 0o120777 << 16
                                packed.writestr(item, b"../../preserve.txt")
                            elif kind == "reserved":
                                packed.writestr("tool/CON.txt", b"x")
                            else:
                                packed.writestr("tool/file?.txt", b"x")
                    with self.assertRaises(ValueError):
                        subject.expand_archive(archive, root / ("out-" + str(index)),
                            kind="zip", expected=subject.c.file_digest(archive, subject.MAX_ARCHIVE))
                    self.assertEqual(sentinel.read_bytes(), b"original owned test sentinel")

    def test_tar_links_and_special_members_are_refused(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            for index, kind in enumerate((tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.FIFOTYPE)):
                with self.subTest(kind=kind):
                    archive = root / (str(index) + ".tar")
                    with tarfile.open(archive, "w") as packed:
                        item = tarfile.TarInfo("tool/member")
                        item.type, item.linkname = kind, "../../outside"
                        packed.addfile(item)
                    with self.assertRaisesRegex(ValueError, "Linked or special"):
                        subject.expand_archive(archive, root / ("out-" + str(index)), kind="tar",
                            expected=subject.c.file_digest(archive, subject.MAX_ARCHIVE))
                    self.assertFalse((root / ("out-" + str(index)) / "tool/member").exists())

    def test_changed_archive_is_refused_before_creating_destination(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = root / "changed.zip"
            with ZipFile(archive, "w") as packed:
                packed.writestr("tool/file", b"before")
            expected = subject.c.file_digest(archive, subject.MAX_ARCHIVE)
            archive.write_bytes(archive.read_bytes() + b"changed after admission")
            destination = root / "must-not-exist"
            with self.assertRaisesRegex(ValueError, "changed before extraction"):
                subject.expand_archive(archive, destination, kind="zip", expected=expected)
            self.assertFalse(destination.exists())

    def test_wheelhouse_inventory_accepts_real_large_files_under_its_own_bound(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root / "synthetic-dependency.whl"
            block, digest = b"not an executable or real wheel\n" * 1024, sha256()
            with path.open("wb") as output:
                for _ in range(600):
                    output.write(block)
                    digest.update(block)
            self.assertGreater(path.stat().st_size, 16 * 1024**2)
            result = subject.observed_files(root, maximum_files=1, maximum_bytes=32 * 1024**2)
            self.assertEqual(result, {path.name: dict(bytes=path.stat().st_size, sha256=digest.hexdigest())})
            with self.assertRaises(ValueError):
                subject.observed_files(root, maximum_files=1, maximum_bytes=16 * 1024**2)

    def test_public_download_retains_exact_hash_and_closes_the_original_response(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            raw = b"synthetic archive bytes"
            response = Response(raw)
            opener = Opener(response)
            destination = root / "tool.zip"
            pin = dict(url=response.geturl(), bytes=len(raw), sha256=sha256(raw).hexdigest())
            result = subject.download(pin, destination, subject.time.monotonic() + 10, opener=opener)
            self.assertEqual(result, dict(path=str(destination), bytes=len(raw), sha256=pin["sha256"]))
            self.assertTrue(response.closed)
            self.assertEqual(destination.read_bytes(), raw)
            self.assertEqual(opener.calls, [(pin["url"], 30)])

    def test_public_download_preserves_primary_read_error_when_response_close_also_fails(self):
        first = OSError("original network read failed")
        events = []
        class BrokenResponse(Response):
            def read(self, size):
                raise first
            def close(self):
                if self.closed:
                    return
                events.append("close-response")
                super().close()
                raise OSError("secondary response close failed")
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            response = BrokenResponse(b"unused")
            pin = dict(url=response.geturl(), bytes=6, sha256=sha256(b"unused").hexdigest())
            with self.assertRaises(OSError) as caught:
                subject.download(pin, root / "partial.zip", subject.time.monotonic() + 10,
                                 opener=Opener(response))
            self.assertIs(caught.exception, first)
            self.assertEqual(events, ["close-response"])
            self.assertTrue(response.closed)
            self.assertTrue((root / "partial.zip").exists())
            self.assertTrue(any("secondary response close" in note for note in first.__notes__))

    def test_exact_helper_bootstrap_keeps_selected_source_sibling_and_literal_arguments(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            project = root / "project Київ & spaces"
            helper = project / "packaging/subfolder/helper.py"
            helper.parent.mkdir(parents=True)
            (project / "src").mkdir()
            (helper.parent / "_artifact_contract_fixture.py").write_text(
                "VALUE = 'explicit sibling bytes'\n", encoding="utf-8")
            output = root / "helper.json"
            helper.write_text(
                "import json,sys\nfrom pathlib import Path\n"
                "from _artifact_contract_fixture import VALUE\n"
                "Path(sys.argv[1]).write_text(json.dumps([VALUE,sys.argv]),encoding='utf-8')\n",
                encoding="utf-8")
            try:
                with patch.object(sys, "path", list(sys.path)), patch.object(sys, "argv",
                    ["-c", str(project), str(helper), str(output), "literal & argument"]):
                    exec(compile(subject.HELPER_BOOTSTRAP, "<fixed-source-bootstrap>", "exec"), {})
            finally:
                sys.modules.pop("_artifact_contract_fixture", None)
            self.assertEqual(json.loads(output.read_text(encoding="utf-8")),
                             ["explicit sibling bytes", [str(helper), str(output), "literal & argument"]])

    def test_owned_command_error_survives_receipt_failure_after_settlement(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            first, events = RuntimeError("original child failure"), []
            class Owner:
                def __init__(self, view, command, label, maximum):
                    self.path = view.report / (label + ".log")
                    self.record = dict(pid=123, exit_code=None, quiescent=False, cleanup_error=None)
                def __enter__(self):
                    self.path.write_bytes(b"original child diagnostic")
                    events.append("entered")
                    return self
                def wait(self):
                    raise first
                def __exit__(self, kind, error, traceback):
                    self.record["quiescent"] = True
                    events.append("settled")
                    return False
            preparation = subject.Preparation.__new__(subject.Preparation)
            preparation.ordinal, preparation.root, preparation.report = 0, root, root
            preparation.environment, preparation.process, preparation.processes = {}, None, []
            preparation.remaining = lambda maximum: maximum
            def failed_receipt(path, value):
                events.append("receipt")
                raise OSError("secondary receipt failure")
            with patch.object(subject.native, "Owner", Owner), patch.object(subject, "save", failed_receipt):
                with self.assertRaises(RuntimeError) as caught:
                    preparation.run(["synthetic-command-never-executed"], "synthetic")
            self.assertIs(caught.exception, first)
            self.assertEqual(events, ["entered", "settled", "receipt"])
            self.assertEqual((root / "01-synthetic.log").read_bytes(), b"original child diagnostic")
            self.assertTrue(any("secondary receipt failure" in note for note in first.__notes__))

    def test_partial_phases_and_unsettled_or_failed_children_cannot_publish_an_input(self):
        completed = list(subject.PHASES[:-1])
        record = dict(pid=123, exit_code=0, quiescent=True, cleanup_error=None,
                      operator_runtime_before=dict(synthetic=True),
                      operator_runtime_after=dict(synthetic=True))
        subject.require_prepared_sequence(completed, [record])
        for phases in (completed[:-1], completed[1:], completed + [completed[-1]], []):
            with self.subTest(phases=phases), self.assertRaises(ValueError):
                subject.require_prepared_sequence(phases, [record])
        for changed in (
            [], [dict(record, quiescent=False)], [dict(record, exit_code=1)],
            [dict(record, exit_code=False)], [dict(record, pid=0)],
            [dict(record, cleanup_error="cleanup did not finish")],
            [dict(record, operator_runtime_after={})], [dict(record, runtime_error="changed")],
            [dict(record, operator_runtime_before={}, operator_runtime_after={})],
        ):
            with self.subTest(records=changed), self.assertRaises(ValueError):
                subject.require_prepared_sequence(completed, changed)

    def test_host_observation_rejects_B_or_wrong_request_hash_before_source_or_app_loading(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            value = dict(schema="carr-schema-bridge-host-observation/2", role="b6",
                repository=str(root), wheel={}, wheel_receipt={}, prefix=str(root),
                operator_runtime={}, pyvenv_cfg={}, control_commit="1" * 40,
                output=str(root / "must-not-exist.json"))
            path = root / "request.json"
            path.write_bytes(subject.c.json_bytes(value))
            with patch.object(subject.native, "source_identity",
                              side_effect=AssertionError("Source command must not run")) as source:
                for checksum in ("0" * 64, sha256(path.read_bytes()).hexdigest()):
                    with self.subTest(checksum=checksum), self.assertRaises(ValueError):
                        subject.observe_host(path, checksum)
            source.assert_not_called()
            self.assertFalse((root / "must-not-exist.json").exists())


if __name__ == "__main__":
    unittest.main()
