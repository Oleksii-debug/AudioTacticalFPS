"""Portable admission/ownership contracts; no installer or product is executed.

Every package, interpreter, receipt and source proof below is synthetic parser
input. Passing these cases cannot qualify a Windows installation or publisher.
The actual receiver still repeats the committed Git/wheel oracle and invokes
the unchanged installed/bridge entry points only in its explicit native run.
"""
from copy import deepcopy
from hashlib import sha256
import importlib.util
import gzip
import io
import json
from pathlib import Path
import sys
import tarfile
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZIP_STORED


PROJECT = Path(__file__).resolve().parents[2]
SCRIPTS = PROJECT / "scripts"


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


contract = load("native_bridge_contract_test_subject", "schema_bridge_native_contract.py")
controller = load("native_bridge_controller_test_subject", "windows_schema_bridge_native_smoke.py")
worker = load("native_bridge_worker_test_subject", "schema_bridge_native_worker.py")


def file_record(path):
    raw = Path(path).read_bytes()
    return dict(path=str(path), bytes=len(raw), sha256=sha256(raw).hexdigest())


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(contract.json_bytes(value))
    return file_record(path)


def qualification(role, platform):
    expected = {key: contract.SOURCES[role][key]
                for key in ("commit", "tree", "source_tree")}
    if role == "a5":
        return dict(status="PASS", source_only=True,
            totals=dict(modules=49, passed=846, failed=0, skipped=0),
            lane="A5", source_before=expected, source_after=deepcopy(expected),
            exit_code=0, runtime=dict(schema=5, schema_fingerprint=contract.FINGERPRINTS[5],
                python=("3.11.9" if platform == "windows" else "3.11.18") + " SYNTHETIC"),
            module_results=[dict(status="PASS", suite=suite,
                                 passed=contract.A_CASE_COUNTS[suite],
                                 failed=0, skipped=0, pytest_exit=0)
                            for suite in contract.A_SUITES])
    manifest = contract.b_source_manifest()
    reports = {phase: dict(phase=phase, status="PASS", source_only=True,
        python="3.11.18 SYNTHETIC", application_build="NOT_RUN", application_install="NOT_RUN",
        identity_before=deepcopy(contract.B_PROOF_IDENTITY),
        identity_after=deepcopy(contract.B_PROOF_IDENTITY)) for phase in contract.B_SOURCE_PHASES}
    reports["identity"]["runtime"] = dict(schema=6, application_distribution="ABSENT",
                                         isolated=1, dont_write_bytecode=True, utf8_mode=1)
    groups = manifest["groups"]
    selected = dict(common=groups["common"], platform=groups[platform],
                    media=groups["windows_media"] if platform == "windows" else [],
                    loopback=groups["loopback"], mixed=groups["mixed"])
    obligation = manifest["mixed_platform"][platform]
    for phase, suites in selected.items():
        report = reports[phase]
        rows = []
        for suite in suites:
            row = dict(status="PASS", suite=suite, passed=1, failed=0, skipped=0, pytest_exit=0)
            if phase == "mixed":
                nodes = [node for node in manifest["mixed_platform"]["node_ids"]
                         if node.startswith(suite + "::")]
                skips = set(obligation["expected_skip_ids"]) & set(nodes)
                row.update(passed=len(nodes) - len(skips), skipped=len(skips),
                    node_results=[dict(nodeid=node,
                        status="SKIPPED" if node in skips else "PASSED",
                        skip_reason="Synthetic platform witness" if node in skips else None)
                        for node in nodes])
            rows.append(row)
        report.update(required_suites=suites, module_results=rows, exit_code=0,
            modules=len(rows), passed=sum(row["passed"] for row in rows),
            failed=0, skipped=sum(row["skipped"] for row in rows))
        if phase == "media":
            if platform == "linux":
                report["status"] = "NOT_SCHEDULED"
            else:
                report["media_runtime_before"] = dict(native_validation=dict(status="PASS"),
                                                       fixture="SYNTHETIC ONLY")
                report["media_runtime_after"] = deepcopy(report["media_runtime_before"])
    reports["mixed"]["expected_skip_ids"] = obligation["expected_skip_ids"]
    total_modules = 211 if platform == "windows" else 204
    reports["final"].update(groups={phase: reports[phase]["status"]
                                    for phase in contract.B_SOURCE_PHASES if phase != "final"},
        totals=dict(modules=total_modules, offline_modules=total_modules - 3, loopback_modules=3,
                    passed=sum(reports[phase]["passed"] for phase in selected),
                    failed=0, skipped=obligation["expected_skipped"]),
        platform_skip_obligations=deepcopy(obligation), strict_groups_skipped=0)
    return reports


SYNTHETIC_RUNTIME_FILES = {
    "python.exe": b"SYNTHETIC NON-EXECUTABLE BASE PYTHON\n",
    "python311.dll": b"SYNTHETIC NON-EXECUTABLE PYTHON DLL\n",
    "Lib/venv/scripts/nt/python.exe": b"SYNTHETIC NON-EXECUTABLE VENV LAUNCHER\n",
    "Lib/encodings/__init__.py": b"# Synthetic standard library, never imported.\n",
}


def runtime_archive(files=None, extra=None):
    """Deterministic inert tar; its digest is patched only inside source tests."""
    result = io.BytesIO()
    with gzip.GzipFile(filename="", fileobj=result, mode="wb", mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode="w") as package:
            for name, raw in (files or SYNTHETIC_RUNTIME_FILES).items():
                item = tarfile.TarInfo("python/" + name)
                item.size, item.mtime, item.mode = len(raw), 0, 0o644
                package.addfile(item, io.BytesIO(raw))
            if extra is not None:
                package.addfile(extra)
    return result.getvalue()


SYNTHETIC_RUNTIME_ARCHIVE = runtime_archive()


class Inputs:
    """Actual small files with explicitly synthetic non-executable payloads."""
    def __init__(self, root):
        self.root, self.documents, self.payloads = root, {}, {}
        self.value = dict(schema=contract.INPUT_SCHEMA, authority="ISOLATED_SYNTHETIC_TEST_ONLY",
                          repositories={}, builds={}, hosts={}, qualification={})
        self.runtime_root = root / "SYNTHETIC-operator-python"
        self.runtime_root.mkdir()
        for name, raw in SYNTHETIC_RUNTIME_FILES.items():
            path = self.runtime_root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        self.runtime_archive = root / "SYNTHETIC-runtime.tar.gz"
        self.runtime_archive.write_bytes(SYNTHETIC_RUNTIME_ARCHIVE)
        self.value["operator_runtime"] = dict(archive=file_record(self.runtime_archive),
                                               root=str(self.runtime_root))
        for role in contract.SOURCES:
            source = contract.SOURCES[role]["commit"]
            repository = root / ("source-" + role)
            repository.mkdir()
            self.value["repositories"][role] = str(repository)
            folder = root / ("artifacts-" + role)
            folder.mkdir()
            wheel = folder / "universal_research_library-1.0-py3-none-any.whl"
            payload = {
                "carr_library/__init__.py": ("# Synthetic contract-only " + role + "\n").encode(),
                "bootstrap/__init__.py": b"# Synthetic bootstrap; never imported.\n",
            }
            with ZipFile(wheel, "x", compression=ZIP_STORED) as archive:
                for name, raw in payload.items():
                    archive.writestr(name, raw)
            self.payloads[role] = payload
            wheel_spec = file_record(wheel)
            wheel_report = dict(source_commit=source, wheel_sha256=wheel_spec["sha256"],
                project_name="universal-research-library", project_version="1.0",
                payload_files=2, required_runtime_files=2)
            if role == "b6":
                wheel_report["source_tree"] = contract.SOURCES[role]["tree"]
            wheel_receipt = write_json(folder / "wheel-source.json", wheel_report)
            setup = folder / "ResonanceSetup.exe"
            setup.write_bytes(("SYNTHETIC NON-EXECUTABLE SETUP " + role).encode())
            setup_spec = file_record(setup)
            setup_report = dict(schema=1, status="BUILT_NOT_INSTALLED", source_commit=source,
                application_version="1.0", bundle_manifest_sha256="1" * 64,
                template_sha256="2" * 64, maintenance_sha256={k: "3" * 64 for k in contract.HELPERS},
                release_status="unsigned-private-candidate", authenticode_verified=False,
                windows_installation_verified=False, nvda_verified=False,
                setup_sha256=setup_spec["sha256"], setup_bytes=setup_spec["bytes"],
                toolchain=dict(synthetic_contract_fixture=True),
                managed_upgrade_protocol="carr-managed-upgrade/1")
            setup_receipt = write_json(folder / "setup-build.json", setup_report)
            build = dict(wheel=wheel_spec, wheel_receipt=wheel_receipt, setup=setup_spec,
                         setup_receipt=setup_receipt, target=None, target_receipt=None)
            self.value["builds"][role] = build
            self.documents[(role, "wheel_receipt")] = wheel_report
            self.documents[(role, "setup_receipt")] = setup_report
            if role != "a0":
                self.target(role)
        for role in ("a0", "a5"):
            prefix = root / ("host-" + role)
            python = prefix / "Scripts/python.exe"
            python.parent.mkdir(parents=True)
            python.write_bytes(SYNTHETIC_RUNTIME_FILES["Lib/venv/scripts/nt/python.exe"])
            site = prefix / "Lib/site-packages"
            for name, raw in self.payloads[role].items():
                path = site / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(raw)
            payload = {name: dict(bytes=len(raw), sha256=sha256(raw).hexdigest())
                       for name, raw in self.payloads[role].items()}
            cfg = prefix / "pyvenv.cfg"
            cfg.write_text("home = " + str(self.runtime_root) + "\n"
                "include-system-site-packages = false\nversion = 3.11.18\n"
                "executable = " + str(self.runtime_root / "python.exe") + "\n"
                "command = " + str(self.runtime_root / "python.exe")
                + " -m venv --without-pip " + str(prefix) + "\n", encoding="utf-8")
            record = dict(schema=contract.HOST_SCHEMA,
                runtime_root=str(self.runtime_root), pyvenv_cfg=file_record(cfg),
                source_commit=contract.SOURCES[role]["commit"],
                wheel_sha256=self.value["builds"][role]["wheel"]["sha256"],
                python=str(python), prefix=str(prefix), site_packages=str(site),
                python_sha256=file_record(python)["sha256"], python_version=[3, 11, 18],
                payload_sha256=sha256(contract.json_bytes(payload)).hexdigest())
            self.value["hosts"][role] = write_json(root / ("host-" + role + ".json"), record)
            self.documents[(role, "host")] = record
        for role in ("a5", "b6"):
            self.value["qualification"][role] = {}
            for platform in ("linux", "windows"):
                value = qualification(role, platform)
                if role == "a5":
                    path = root / (role + "-" + platform + "-SYNTHETIC-source-proof.json")
                    self.value["qualification"][role][platform] = write_json(path, value)
                    self.documents[(role, platform)] = value
                else:
                    self.value["qualification"][role][platform] = {}
                    for phase, report in value.items():
                        path = root / (role + "-" + platform + "-" + phase +
                                       "-SYNTHETIC-source-proof.json")
                        self.value["qualification"][role][platform][phase] = write_json(path, report)
                        self.documents[(role, platform, phase)] = report
                    self.documents[(role, platform)] = value["final"]

    def target(self, role, embedded=None):
        build = self.value["builds"][role]
        setup = Path(build["setup"]["path"])
        receipt = Path(build["setup_receipt"]["path"])
        path = setup.parent / "managed-update.zip"
        with ZipFile(path, "w", compression=ZIP_STORED) as archive:
            archive.writestr("ResonanceSetup.exe", setup.read_bytes() if embedded is None else embedded)
            archive.writestr("setup-build.json", receipt.read_bytes())
        build["target"] = file_record(path)
        report = dict(schema=1, kind="unsigned-managed-update-target",
            source_commit=contract.SOURCES[role]["commit"], application_version="1.0",
            target="managed-update.zip", bytes=build["target"]["bytes"],
            sha256=build["target"]["sha256"], setup_sha256=build["setup"]["sha256"],
            setup_receipt_sha256=build["setup_receipt"]["sha256"],
            bundle_manifest_sha256=self.documents[(role, "setup_receipt")]["bundle_manifest_sha256"],
            managed_upgrade_protocol="carr-managed-upgrade/1",
            publisher_authority="NOT_PROVISIONED", native_update="NOT_RUN",
            audio_transfer_payload=False)
        build["target_receipt"] = write_json(path.parent / "target-build.json", report)
        self.documents[(role, "target_receipt")] = report

    def replace(self, role, key, value):
        if key in ("linux", "windows"):
            if role == "b6":
                self.replace_phase(key, "final", value)
                return
            slot = self.value["qualification"][role]
        elif key == "host":
            path = Path(self.value["hosts"][role]["path"])
            self.value["hosts"][role] = write_json(path, value)
            self.documents[(role, key)] = value
            return
        else:
            slot = self.value["builds"][role]
        slot[key] = write_json(Path(slot[key]["path"]), value)
        self.documents[(role, key)] = value

    def replace_phase(self, platform, phase, value):
        slot = self.value["qualification"]["b6"][platform]
        slot[phase] = write_json(Path(slot[phase]["path"]), value)
        self.documents[("b6", platform, phase)] = value
        if phase == "final":
            self.documents[("b6", platform)] = value

    def raw(self):
        return contract.json_bytes(self.value)


class NativeInputContracts(unittest.TestCase):
    def setUp(self):
        # Only these inert parser fixtures replace the fixed public archive
        # hash; no runtime qualification or native command uses this patch.
        selected = patch.object(contract, "PYTHON_ARCHIVE_SHA256",
                                sha256(SYNTHETIC_RUNTIME_ARCHIVE).hexdigest())
        selected.start()
        self.addCleanup(selected.stop)

    def test_complete_synthetic_inputs_are_read_only_observations(self):
        with TemporaryDirectory() as temporary:
            fixture = Inputs(Path(temporary))
            before = {str(p): p.read_bytes() for p in fixture.root.rglob("*") if p.is_file()}
            observed = contract.admit_inputs(fixture.raw())
            self.assertIsInstance(observed, contract.NativeInputs)
            self.assertFalse(hasattr(observed, "apply"))
            self.assertEqual([b.role for b in observed.builds], ["a0", "a5", "b6"])
            self.assertEqual([h.role for h in observed.hosts], ["a0", "a5"])
            self.assertEqual(before, {str(p): p.read_bytes()
                                     for p in fixture.root.rglob("*") if p.is_file()})

    def test_missing_or_mismatched_receipts_stop_before_any_external_command(self):
        def missing(fixture):
            Path(fixture.value["builds"]["a0"]["wheel_receipt"]["path"]).unlink()

        def wheel_source(fixture):
            value = deepcopy(fixture.documents[("a0", "wheel_receipt")])
            value["source_commit"] = contract.B6
            fixture.replace("a0", "wheel_receipt", value)

        def setup_identity(fixture):
            value = deepcopy(fixture.documents[("a5", "setup_receipt")])
            value["setup_sha256"] = "f" * 64
            fixture.replace("a5", "setup_receipt", value)

        def target_identity(fixture):
            fixture.target("b6", embedded=b"X" * fixture.value["builds"]["b6"]["setup"]["bytes"])

        for mutation in (missing, wheel_source, setup_identity, target_identity):
            with self.subTest(mutation=mutation.__name__), TemporaryDirectory() as temporary:
                fixture = Inputs(Path(temporary))
                mutation(fixture)
                path = fixture.root / "inputs.json"
                path.write_bytes(fixture.raw())
                args = ["--inputs", str(path), "--inputs-sha256", file_record(path)["sha256"],
                        "--control-commit", "c" * 40, "--work", str(fixture.root / "new-work"),
                        "--evidence", str(fixture.root / "new-evidence"),
                        "--disposable-windows-account"]
                with patch.object(controller.subprocess, "run",
                                  side_effect=AssertionError("NO external command is allowed")) as run:
                    with self.assertRaises((ValueError, FileNotFoundError)):
                        controller.main(args)
                    run.assert_not_called()
                self.assertFalse((fixture.root / "new-work").exists())
                self.assertFalse((fixture.root / "new-evidence").exists())

    def test_wheel_receipts_require_each_exact_committed_oracle_shape(self):
        variants = (
            ("a0", "unexpected-tree"), ("a5", "unexpected-tree"),
            ("b6", "missing-tree"), ("b6", "wrong-tree"),
            ("b6", "src-subtree"), ("b6", "boolean-tree"),
            ("b6", "extra-field"),
        )
        for role, mutation in variants:
            with self.subTest(role=role, mutation=mutation), TemporaryDirectory() as temporary:
                fixture = Inputs(Path(temporary))
                # Both legacy six-field A receipts and the actual seven-field B
                # receipt pass before the independently changed boundary below.
                contract.admit_inputs(fixture.raw())
                value = deepcopy(fixture.documents[(role, "wheel_receipt")])
                if mutation == "unexpected-tree":
                    value["source_tree"] = contract.SOURCES[role]["tree"]
                elif mutation == "missing-tree":
                    value.pop("source_tree")
                elif mutation == "wrong-tree":
                    value["source_tree"] = contract.SOURCES["a5"]["tree"]
                elif mutation == "src-subtree":
                    value["source_tree"] = contract.SOURCES["b6"]["source_tree"]
                elif mutation == "boolean-tree":
                    value["source_tree"] = True
                else:
                    value["unreviewed_authority"] = "PASS"
                fixture.replace(role, "wheel_receipt", value)
                with patch.object(controller.subprocess, "run",
                                  side_effect=AssertionError("No command during receipt admission")) as run:
                    with self.assertRaises(ValueError):
                        contract.admit_inputs(fixture.raw())
                    run.assert_not_called()

    def test_prepared_host_must_match_both_package_payload_and_interpreter_receipt(self):
        for mutation in ("payload", "python", "source"):
            with self.subTest(mutation=mutation), TemporaryDirectory() as temporary:
                fixture = Inputs(Path(temporary))
                record = fixture.documents[("a5", "host")]
                if mutation == "payload":
                    (Path(record["site_packages"]) / "bootstrap/__init__.py").write_bytes(b"Changed.")
                elif mutation == "python":
                    Path(record["python"]).write_bytes(b"Other interpreter.")
                else:
                    record = deepcopy(record)
                    record["source_commit"] = contract.A0
                    fixture.replace("a5", "host", record)
                with self.assertRaises(ValueError):
                    contract.admit_inputs(fixture.raw())

    def test_incomplete_rebound_or_wrong_runtime_source_proofs_are_refused(self):
        variants = ("a-source", "a-module", "a-bool", "a-runtime", "b-source", "b-group", "b-totals")
        for mutation in variants:
            with self.subTest(mutation=mutation), TemporaryDirectory() as temporary:
                fixture = Inputs(Path(temporary))
                role = "a5" if mutation.startswith("a-") else "b6"
                value = deepcopy(fixture.documents[(role, "windows")])
                if mutation == "a-source":
                    value["source_before"]["commit"] = contract.B6
                elif mutation == "a-module":
                    value["module_results"].pop()
                elif mutation == "a-bool":
                    value["module_results"][0]["failed"] = False
                elif mutation == "a-runtime":
                    value["runtime"]["python"] = "3.11.999 deceptive prefix"
                elif mutation == "b-source":
                    value["identity_after"]["product"]["commit"] = contract.A5
                elif mutation == "b-group":
                    value["groups"]["loopback"] = "NOT_RUN"
                else:
                    value["totals"]["modules"] -= 1
                fixture.replace(role, "windows", value)
                with self.assertRaises(ValueError):
                    contract.admit_inputs(fixture.raw())

    def test_current_b_requires_all_original_phases_and_every_strict_suite(self):
        for mutation in ("missing-phase", "foreign-control", "missing-suite", "strict-skip"):
            with self.subTest(mutation=mutation), TemporaryDirectory() as temporary:
                fixture = Inputs(Path(temporary))
                if mutation == "missing-phase":
                    del fixture.value["qualification"]["b6"]["windows"]["platform"]
                else:
                    phase = "identity" if mutation == "foreign-control" else "common"
                    report = deepcopy(fixture.documents[("b6", "windows", phase)])
                    if mutation == "foreign-control":
                        report["identity_before"]["control_commit"] = "a" * 40
                    elif mutation == "missing-suite":
                        row = report["module_results"].pop()
                        report["modules"] -= 1
                        report["passed"] -= row["passed"]
                    else:
                        report["module_results"][0]["skipped"] = 1
                        report["skipped"] = 1
                    fixture.replace_phase("windows", phase, report)
                with self.assertRaises(ValueError):
                    contract.admit_inputs(fixture.raw())

    def test_mixed_platform_admission_uses_actual_nodes_not_only_skip_totals(self):
        for platform in ("linux", "windows"):
            for mutation in ("missing-node", "duplicate-node", "wrong-skip", "unexpected-skip"):
                with self.subTest(platform=platform, mutation=mutation), TemporaryDirectory() as temporary:
                    fixture = Inputs(Path(temporary))
                    report = deepcopy(fixture.documents[("b6", platform, "mixed")])
                    nodes = report["module_results"][0]["node_results"]
                    if mutation == "missing-node":
                        nodes.pop()
                    elif mutation == "duplicate-node":
                        nodes[0] = deepcopy(nodes[1])
                    elif mutation == "wrong-skip":
                        skip = next(node for node in nodes if node["status"] == "SKIPPED")
                        passed = next(node for node in nodes if node["status"] == "PASSED")
                        # Keep exactly the same aggregate skip count.
                        skip["status"], skip["skip_reason"] = "PASSED", None
                        passed["status"], passed["skip_reason"] = "SKIPPED", "unaccepted"
                    else:
                        node = next(node for node in nodes if node["status"] == "PASSED")
                        node["status"], node["skip_reason"] = "SKIPPED", "unaccepted"
                    fixture.replace_phase(platform, "mixed", report)
                    with self.assertRaises(ValueError):
                        contract.admit_inputs(fixture.raw())

    def test_b_final_totals_and_native_media_must_match_all_original_group_results(self):
        for mutation in ("passed-total", "boolean-failure", "platform-omission", "media-change"):
            with self.subTest(mutation=mutation), TemporaryDirectory() as temporary:
                fixture = Inputs(Path(temporary))
                phase = "media" if mutation == "media-change" else "final"
                report = deepcopy(fixture.documents[("b6", "windows", phase)])
                if mutation == "passed-total":
                    report["totals"]["passed"] += 1
                elif mutation == "boolean-failure":
                    report["totals"]["failed"] = False
                elif mutation == "platform-omission":
                    report["platform_skip_obligations"]["expected_skip_ids"].pop()
                else:
                    report["media_runtime_after"]["fixture"] = "CHANGED"
                fixture.replace_phase("windows", phase, report)
                with self.assertRaises(ValueError):
                    contract.admit_inputs(fixture.raw())

    def test_duplicate_json_nonfinite_numbers_and_an_aliased_input_are_refused(self):
        for raw in (b'{"schema":1,"schema":2}', b'{"schema":NaN}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                contract.decode(raw)
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            original, alias = root / "original", root / "alias"
            original.write_bytes(b"Original bytes.")
            import os
            os.link(original, alias)
            with self.assertRaises(ValueError):
                contract.admit_file(file_record(alias), 1024)
            self.assertEqual(original.read_bytes(), b"Original bytes.")


    def test_runtime_authority_cannot_be_resealed_or_replaced_by_a_manifest(self):
        for mutation in ("archive-bytes", "manifest", "absent"):
            with self.subTest(mutation=mutation), TemporaryDirectory() as temporary:
                fixture = Inputs(Path(temporary))
                contract.admit_inputs(fixture.raw())
                if mutation == "archive-bytes":
                    fixture.runtime_archive.write_bytes(SYNTHETIC_RUNTIME_ARCHIVE + b"resealed")
                    fixture.value["operator_runtime"]["archive"] = file_record(fixture.runtime_archive)
                elif mutation == "manifest":
                    fixture.value["operator_runtime"]["files"] = {
                        "python.exe": file_record(fixture.runtime_root / "python.exe")}
                else:
                    fixture.value.pop("operator_runtime")
                with patch.object(controller, "contract", return_value=contract), \
                     patch.object(controller.subprocess, "run",
                                  side_effect=AssertionError("No external command before admission")) as run:
                    path = fixture.root / "native-input.json"
                    path.write_bytes(fixture.raw())
                    with self.assertRaises(ValueError):
                        controller.main(["--inputs", str(path), "--inputs-sha256", file_record(path)["sha256"],
                            "--control-commit", "c" * 40, "--work", str(fixture.root / "new-work"),
                            "--evidence", str(fixture.root / "new-evidence"), "--disposable-windows-account"])
                    run.assert_not_called()
                self.assertFalse((fixture.root / "new-work").exists())

    def test_complete_runtime_tree_rejects_changed_files_and_unlisted_empty_directories(self):
        for mutation in ("base", "dll", "stdlib", "extra-file", "extra-directory", "bytecode"):
            with self.subTest(mutation=mutation), TemporaryDirectory() as temporary:
                fixture = Inputs(Path(temporary))
                observed = contract.admit_inputs(fixture.raw())
                original_archive = fixture.runtime_archive.read_bytes()
                selected = {"base": "python.exe", "dll": "python311.dll",
                            "stdlib": "Lib/encodings/__init__.py"}
                if mutation in selected:
                    (fixture.runtime_root / selected[mutation]).write_bytes(b"substituted")
                elif mutation == "extra-directory":
                    (fixture.runtime_root / "unlisted-empty").mkdir()
                else:
                    name = "Lib/extra.pyc" if mutation == "bytecode" else "extra.dll"
                    (fixture.runtime_root / name).write_bytes(b"unlisted")
                with self.assertRaisesRegex(ValueError, "actual operator base tree"):
                    observed.recheck_runtime()
                self.assertEqual(fixture.runtime_archive.read_bytes(), original_archive)

    def test_venv_redirection_and_resealed_stub_are_refused_independently_of_receipts(self):
        for mutation in ("home", "executable", "version", "shared-site", "duplicate", "extra", "stub"):
            with self.subTest(mutation=mutation), TemporaryDirectory() as temporary:
                fixture = Inputs(Path(temporary))
                contract.admit_inputs(fixture.raw())
                record = deepcopy(fixture.documents[("a5", "host")])
                cfg = Path(record["pyvenv_cfg"]["path"])
                text = cfg.read_text(encoding="utf-8")
                if mutation == "home":
                    text = text.replace("home = " + str(fixture.runtime_root),
                                        "home = " + str(fixture.root))
                elif mutation == "executable":
                    text = text.replace("executable = " + str(fixture.runtime_root / "python.exe"),
                                        "executable = " + str(fixture.root / "foreign.exe"))
                elif mutation == "version":
                    text = text.replace("version = 3.11.18", "version = 3.11.9")
                elif mutation == "shared-site":
                    text = text.replace("include-system-site-packages = false",
                                        "include-system-site-packages = true")
                elif mutation == "duplicate":
                    text += "home = " + str(fixture.runtime_root) + "\n"
                elif mutation == "extra":
                    text += "unreviewed-base = accepted\n"
                else:
                    python = Path(record["python"])
                    python.write_bytes(b"RESEALED BUT NOT ARCHIVE-DERIVED STUB")
                    record["python_sha256"] = file_record(python)["sha256"]
                cfg.write_text(text, encoding="utf-8")
                record["pyvenv_cfg"] = file_record(cfg)
                fixture.replace("a5", "host", record)
                with self.assertRaises(ValueError):
                    contract.admit_inputs(fixture.raw())

    def test_runtime_tar_rejects_special_paths_before_any_expansion_or_execution(self):
        for kind in ("symlink", "hardlink", "fifo", "alias", "collision", "traversal"):
            with self.subTest(kind=kind), TemporaryDirectory() as temporary:
                root = Path(temporary)
                fixture = Inputs(root)
                extra = tarfile.TarInfo("python/extra")
                if kind == "symlink":
                    extra.type, extra.linkname = tarfile.SYMTYPE, "../outside"
                elif kind == "hardlink":
                    extra.type, extra.linkname = tarfile.LNKTYPE, "python/python.exe"
                elif kind == "fifo":
                    extra.type = tarfile.FIFOTYPE
                elif kind == "alias":
                    extra.name, extra.type = "python/PYTHON.EXE", tarfile.REGTYPE
                elif kind == "collision":
                    extra.name, extra.type = "python/python.exe", tarfile.DIRTYPE
                else:
                    extra.name, extra.type = "python/../outside", tarfile.REGTYPE
                raw = runtime_archive(extra=extra)
                fixture.runtime_archive.write_bytes(raw)
                selected = dict(archive=file_record(fixture.runtime_archive),
                                root=str(fixture.runtime_root))
                before = {str(p): p.read_bytes() for p in root.rglob("*") if p.is_file()}
                with patch.object(contract, "PYTHON_ARCHIVE_SHA256", sha256(raw).hexdigest()):
                    with self.assertRaises(ValueError):
                        contract.admit_runtime(selected)
                self.assertEqual(before, {str(p): p.read_bytes()
                                          for p in root.rglob("*") if p.is_file()})

    def test_owned_command_revalidates_runtime_before_start_and_after_family_settlement(self):
        for phase in ("before", "after", "after-primary"):
            with self.subTest(phase=phase), TemporaryDirectory() as temporary:
                root = Path(temporary)
                fixture = Inputs(root)
                observed = contract.admit_inputs(fixture.raw())
                events, streams = [], []
                original = RuntimeError("original owned operation")
                dll = fixture.runtime_root / "python311.dll"

                def start(*args, **kwargs):
                    events.append("started")
                    streams.append(kwargs["stdout"])
                    return SimpleNamespace(pid=1234)

                def stop(child):
                    self.assertFalse(streams[0].closed)
                    events.append("quiescent")
                    dll.write_bytes(b"base changed after real owner boundary")
                    return True

                receiver = SimpleNamespace(c=contract, report=root, work=root, environment={},
                    processes=[], remaining=lambda maximum: maximum,
                    validate_runtime=observed.recheck_runtime,
                    process=SimpleNamespace(start_owned_process=start, stop_owned_process=stop))
                if phase == "before":
                    dll.write_bytes(b"changed before native command")
                with self.assertRaises((ValueError, RuntimeError)) as raised:
                    with controller.Owner(receiver, ["synthetic-non-executable"], "runtime-" + phase, 30):
                        if phase == "after-primary":
                            raise original
                if phase == "before":
                    self.assertEqual(events, [])
                    self.assertFalse((root / ("runtime-" + phase + ".log")).exists())
                else:
                    self.assertEqual(events, ["started", "quiescent"])
                    self.assertTrue(streams[0].closed)
                    self.assertTrue(receiver.processes[0]["quiescent"])
                    self.assertIn("runtime_error", receiver.processes[0])
                    if phase == "after-primary":
                        self.assertIs(raised.exception, original)
                        self.assertIn("fixed runtime identity", " ".join(original.__notes__))

    def test_actual_external_worker_base_identity_must_match_the_pinned_cfg(self):
        with TemporaryDirectory() as temporary:
            fixture = Inputs(Path(temporary))
            observed = contract.admit_inputs(fixture.raw())
            host = observed.host("a5")
            request = dict(prefix=str(host.prefix), program=str(fixture.root / "managed-program"),
                role="a5", operator_runtime=observed.runtime.value(),
                pyvenv_cfg=dict(path=str(host.pyvenv_cfg.path), bytes=host.pyvenv_cfg.bytes,
                                sha256=host.pyvenv_cfg.sha256))
            with patch.object(worker.sys, "base_prefix", str(observed.runtime.root)), \
                 patch.object(worker.sys, "_base_executable", str(observed.runtime.root / "python.exe")):
                self.assertEqual(worker._operator_runtime(contract, request), observed.runtime.recheck())
                with patch.object(worker.sys, "base_prefix", str(fixture.root)):
                    with self.assertRaisesRegex(ValueError, "loaded another base"):
                        worker._operator_runtime(contract, request)
            installed = dict(request, prefix=str(Path(request["program"]) / "app/.venv"),
                             operator_runtime=None, pyvenv_cfg=None)
            self.assertIsNone(worker._operator_runtime(contract, installed))
            with self.assertRaises(ValueError):
                worker._operator_runtime(contract, dict(request, operator_runtime=None))

    def test_runtime_parser_close_preserves_the_original_failure(self):
        original = ValueError("primary authenticated archive decode")
        closed = []
        class Stream:
            def close(self):
                closed.append(True)
                raise OSError("secondary parser close")
        with self.assertRaises(ValueError) as raised:
            with contract._closing_input(Stream(), "synthetic archive"):
                raise original
        self.assertIs(raised.exception, original)
        self.assertEqual(closed, [True])
        self.assertIn("secondary parser close", " ".join(original.__notes__))


class NativeVerdictContracts(unittest.TestCase):
    def _bridge(self, action="apply", status="complete"):
        operation = dict(operation=action, status=status, bridge_source_commit=contract.A5,
                         source_commit=contract.B6, schema=6 if status == "complete" else 5,
                         data_directory_replaced=False)
        if action == "review":
            operation.update(executable_authority=False)
        host = dict(schema="carr-schema5-bridge-host/1", status="host-unchanged",
                    source_commit=contract.A5, wheel_sha256="a" * 64)
        return operation, host

    def test_operation_requires_later_actual_exact_host_proof(self):
        operation, host = self._bridge()
        raw = contract.json_bytes(operation) + contract.json_bytes(host)
        self.assertEqual(contract.bridge_success(0, raw, "apply", wheel_sha256="a" * 64,
                                                 expected_status="complete")[0], operation)
        variants = (
            (1, raw), (0, contract.json_bytes(operation)),
            (0, contract.json_bytes(host) + contract.json_bytes(operation)),
            (0, raw + contract.json_bytes(host)),
            (0, contract.json_bytes(dict(operation, source_commit=contract.A0)) +
                 contract.json_bytes(host)),
        )
        for code, value in variants:
            with self.subTest(code=code, raw=value), self.assertRaises(ValueError):
                contract.bridge_success(code, value, "apply", wheel_sha256="a" * 64,
                                        expected_status="complete")

    def test_review_cannot_claim_execution_and_rollback_requires_genuine_v5(self):
        operation, host = self._bridge("review", "review-only")
        raw = contract.json_bytes(operation) + contract.json_bytes(host)
        contract.bridge_success(0, raw, "review", wheel_sha256="a" * 64,
                                expected_status="review-only")
        operation["executable_authority"] = True
        with self.assertRaises(ValueError):
            contract.bridge_success(0, contract.json_bytes(operation) + contract.json_bytes(host),
                                    "review", wheel_sha256="a" * 64, expected_status="review-only")
        operation, host = self._bridge("recover", "rolled-back")
        operation["schema"] = 6
        with self.assertRaises(ValueError):
            contract.bridge_success(0, contract.json_bytes(operation) + contract.json_bytes(host),
                                    "recover", wheel_sha256="a" * 64, expected_status="rolled-back")

    def test_fault_requires_observed_fixed_boundary_and_owned_stage_handshake(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            live, stage = root / "live", root / ".resonance-schema-token/staged-data"
            handshake = dict(schema="carr-native-schema-stage-owner/1", status="LOCK_HELD",
                transaction="a" * 32, live_root=str(live), staged_root=str(stage),
                plan_sha256="b" * 64, pid=1234)
            arguments = dict(transaction="a" * 32, live=live, stage=stage, plan_sha256="b" * 64)
            result = contract.fault_observation(1, contract.FAULT.encode(), handshake, **arguments)
            self.assertEqual(result["child_stderr_reason"], "NOT_OBSERVED")
            for code, raw, value in (
                    (0, contract.FAULT.encode(), handshake),
                    (1, b"unrelated installer error", handshake),
                    (1, contract.FAULT.encode(), dict(handshake, pid=True)),
                    (1, contract.FAULT.encode(), dict(handshake, staged_root=str(live))),
                    (1, contract.FAULT.encode(), dict(handshake, plan_sha256="c" * 64))):
                with self.subTest(code=code, raw=raw, handshake=value), self.assertRaises(ValueError):
                    contract.fault_observation(code, raw, value, **arguments)

    def test_only_complete_cleaned_scenario_with_exact_later_bytes_can_pass(self):
        process = dict(quiescent=True, cleanup_error=None,
                       operator_runtime_before=dict(synthetic=True),
                       operator_runtime_after=dict(synthetic=True))
        before = dict(database="LATER B EDITS", payload="LATER B ORIGINAL")
        result = contract.final_result(contract.REQUIRED_STEPS, processes=[process],
                                       before_edits=before, after_recovery=deepcopy(before))
        self.assertEqual(result["postcommit_current_bytes"], "PRESERVED")
        self.assertEqual(result["production_publisher"], "NOT_QUALIFIED")
        for steps, processes, after, failure in (
                (contract.REQUIRED_STEPS[:-1], [process], before, None),
                (contract.REQUIRED_STEPS, [dict(process, quiescent=False)], before, None),
                (contract.REQUIRED_STEPS, [dict(process, cleanup_error="close")], before, None),
                (contract.REQUIRED_STEPS, [dict(process, operator_runtime_after={})], before, None),
                (contract.REQUIRED_STEPS, [dict(process, runtime_error="changed")], before, None),
                (contract.REQUIRED_STEPS, [process], dict(before, database="OLD V5"), None),
                (contract.REQUIRED_STEPS, [process], before, RuntimeError("original failure"))):
            with self.subTest(steps=len(steps), processes=processes), self.assertRaises(ValueError):
                contract.final_result(steps, processes=processes, before_edits=before,
                                      after_recovery=after, failure=failure)


class NativeOwnerContracts(unittest.TestCase):
    def test_post_spawn_pid_failure_settles_child_before_closing_owned_log(self):
        with TemporaryDirectory() as temporary:
            root, events = Path(temporary), []
            failure = RuntimeError("post-spawn PID observation")

            class Child:
                @property
                def pid(self):
                    raise failure

            child = Child()
            holder = {}

            def start(*args, **kwargs):
                events.append("started")
                holder["stream"] = kwargs["stdout"]
                return child

            def stop(value):
                self.assertIs(value, child)
                self.assertFalse(holder["stream"].closed)
                events.append("quiescent")
                return True

            receiver = SimpleNamespace(c=contract, report=root, work=root, environment={},
                processes=[], remaining=lambda maximum: maximum,
                validate_runtime=lambda: dict(synthetic=True),
                process=SimpleNamespace(start_owned_process=start, stop_owned_process=stop))
            with self.assertRaises(RuntimeError) as raised:
                with controller.Owner(receiver, [str(root / "nonexecuted.exe")], "owned-test", 2):
                    self.fail("The failed startup must not enter its body.")
            self.assertIs(raised.exception, failure)
            self.assertEqual(events, ["started", "quiescent"])
            self.assertTrue(holder["stream"].closed)
            self.assertTrue(receiver.processes[0]["quiescent"])

    def test_secondary_log_close_keeps_the_original_failure_after_native_cleanup(self):
        with TemporaryDirectory() as temporary:
            root, events = Path(temporary), []
            receiver = SimpleNamespace(c=contract, report=root, work=root,
                processes=[], remaining=lambda maximum: maximum,
                validate_runtime=lambda: dict(synthetic=True),
                process=SimpleNamespace(stop_owned_process=lambda child: events.append("quiescent") or True))
            owner = controller.Owner(receiver, [str(root / "nonexecuted.exe")], "close-test", 2)
            owner.child = object()
            owner.record["operator_runtime_before"] = dict(synthetic=True)

            class BadLog:
                def close(self):
                    events.append("close")
                    raise OSError("secondary log-close failure")

            owner.stream = BadLog()
            original = RuntimeError("original receiver failure")
            self.assertFalse(owner.__exit__(RuntimeError, original, None))
            self.assertEqual(events, ["quiescent", "close"])
            self.assertTrue(owner.record["quiescent"])
            self.assertIn("secondary log-close", " ".join(original.__notes__))

    def test_copied_installer_reader_spans_command_and_closes_after_success_or_failure(self):
        for fails in (False, True):
            with self.subTest(command_fails=fails), TemporaryDirectory() as temporary:
                root = Path(temporary)
                payload = b"SYNTHETIC NON-EXECUTABLE A0 SETUP"
                original = root / "original-setup.exe"
                original.write_bytes(payload)
                setup = contract.FileInput(original, len(payload), sha256(payload).hexdigest())
                copied = root / "A0-source-baseline-setup.exe"
                opened, observed = [], []
                open_reader = contract._open_reader
                failure = RuntimeError("observed installer command failure")

                def observe_reader(path):
                    stream = open_reader(path)
                    opened.append((Path(path), stream))
                    return stream

                def run(command, label, maximum):
                    self.assertEqual(command[0], copied)
                    self.assertEqual((label, maximum), ("install-A0", 1800))
                    retained = [stream for path, stream in opened
                                if path == copied and not stream.closed]
                    self.assertEqual(len(retained), 1)
                    retained[0].seek(0)
                    self.assertEqual(retained[0].read(), payload)
                    observed.append(retained[0])
                    if fails:
                        raise failure
                    return 0, b"synthetic command boundary"

                receiver = controller.Receiver.__new__(controller.Receiver)
                receiver.c, receiver.work, receiver.report = contract, root, root
                receiver.program = root / "Not installed"
                receiver.inputs = SimpleNamespace(build=lambda role: SimpleNamespace(setup=setup))
                receiver.install_attempted = False
                receiver.run = run
                receiver.program_identity = lambda *args: {"synthetic": True}
                receiver.passed = lambda *args: None
                receiver.worker_run = lambda *args, **kwargs: {"data": {"synthetic": True}}
                with patch.object(contract, "_open_reader", side_effect=observe_reader):
                    if fails:
                        with self.assertRaises(RuntimeError) as raised:
                            receiver.install_baseline()
                        self.assertIs(raised.exception, failure)
                    else:
                        receiver.install_baseline()
                self.assertTrue(receiver.install_attempted)
                self.assertEqual(len(observed), 1)
                self.assertTrue(observed[0].closed)
                self.assertTrue(all(stream.closed for _, stream in opened))

    def test_failed_owned_uninstall_keeps_protected_identity_for_recovery(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            program = root / "Installed Україна Ω"
            program.mkdir()
            (program / "unins000.exe").write_bytes(b"SYNTHETIC NON-EXECUTABLE")
            (root / "anchor-ownership.json").write_bytes(b"Owned test anchor retained.")
            receiver = controller.Receiver.__new__(controller.Receiver)
            receiver.c, receiver.work, receiver.report = contract, root, root
            receiver.program, receiver.install_attempted = program, True
            original = RuntimeError("actual owned uninstall did not complete")
            calls = []
            receiver.run = lambda *args, **kwargs: (_ for _ in ()).throw(original)
            receiver.worker_run = lambda *args, **kwargs: calls.append(args)
            with patch.object(controller, "registry", return_value={"InstallLocation": str(program)}):
                with self.assertRaises(RuntimeError) as raised:
                    receiver.cleanup(success=False)
            self.assertIs(raised.exception, original)
            self.assertEqual(calls, [])
            self.assertTrue((root / "anchor-ownership.json").exists())
            self.assertIn("anchor was retained", " ".join(original.__notes__))


if __name__ == "__main__":
    unittest.main(verbosity=2)
