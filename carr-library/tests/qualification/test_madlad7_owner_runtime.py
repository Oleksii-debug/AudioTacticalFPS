"""Finite installed-owner boundaries; no actual CORE install, weights or inference.

The real filesystem, pinned wheel auditor, owning RECORD checks, manifest parser,
Win32 deny-write handles and after-audit run against small synthetic files.
Only host-version/native enumeration and model objects are controlled fixtures.
The diagnostic runtime's original twenty-four tests are a separate unchanged gate.
"""
import copy
from contextlib import ExitStack, contextmanager
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[2]
PATH = ROOT / "scripts/qualification/madlad7_v2/madlad7_owner_runtime.py"
SPEC = importlib.util.spec_from_file_location("madlad7_owner_runtime_under_test", PATH)
runtime = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runtime)


def pin(raw):
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def wheel_bytes(name, version):
    import base64
    package = "yaml" if name == "pyyaml" else name
    distribution = name.replace("-", "_") + "-" + version + ".dist-info"
    requirement = "Requires-Dist: numpy\nRequires-Dist: pyyaml<7,>=5.3\n" if name == "ctranslate2" else ""
    files = {
        package + "/__init__.py": b"# finite package; never execute native content\n",
        distribution + "/METADATA": (
            "Metadata-Version: 2.1\nName: " + name + "\nVersion: " + version
            + "\nRequires-Python: >=3.9\n" + requirement + "\n").encode("ascii"),
        distribution + "/WHEEL": b"Wheel-Version: 1.0\nRoot-Is-Purelib: false\nTag: cp311-cp311-win_amd64\n",
    }
    if name == "ctranslate2":
        files[package + "/_ext.cp311-win_amd64.pyd"] = b"finite CT2 native-image identity; not executable"
    if name == "sentencepiece":
        files[package + "/_sentencepiece.cp311-win_amd64.pyd"] = b"finite SP native-image identity; not executable"
    record = "".join(path + ",sha256=" + base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).decode().rstrip("=")
        + "," + str(len(raw)) + "\n" for path, raw in files.items())
    files[distribution + "/RECORD"] = (record + distribution + "/RECORD,,\n").encode("ascii")
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path, raw in files.items():
            archive.writestr(path, raw)
    return output.getvalue()


VERIFIER = b"""import hashlib,json
def verify(root, *, manifest_bytes):
    value = json.loads(manifest_bytes)
    for name, checksum in value['files'].items():
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != checksum:
            raise ValueError('finite verifier whole-file refusal')
"""


class DirectoryLease:
    def __init__(self, path):
        self.path, self.entered, self.closed = path, False, False

    def __enter__(self):
        self.entered = True
        return self

    def __exit__(self, kind, value, traceback):
        self.closed = True


class OwnerRuntimeContracts(unittest.TestCase):
    def setUp(self):
        self.assertEqual(os.name, "nt", "the owner boundary gate requires native Windows")
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.serial = 0

    def tearDown(self):
        self.tmp.cleanup()

    def new(self, label):
        self.serial += 1
        return self.root / (label + "-" + str(self.serial))

    def core(self, *, verifier=VERIFIER):
        root = self.new("core")
        root.mkdir()
        raw_files = {
            "runtime/python.exe": b"finite direct CORE base executable",
            "runtime/python311.dll": b"finite CORE interpreter DLL",
            "native-runtime/bin/msvcp140.dll": b"finite sealed MSVC provider",
            "native-runtime/bin/msvcp140_1.dll": b"finite sealed MSVC provider one",
            "install_windows.py": verifier,
        }
        wheel_name = "wheelhouse/universal_research_library-0.2.0.dev3-py3-none-any.whl"
        wheel = wheel_bytes("universal_research_library", "0.2.0.dev3")
        raw_files[wheel_name] = wheel
        proof = {"source_commit": runtime.APPLICATION_COMMIT, "source_tree": runtime.APPLICATION_TREE,
                 "wheel_sha256": pin(wheel)["sha256"]}
        raw_files["application-source.json"] = runtime.canonical(proof)
        for name, raw in raw_files.items():
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        venv_exe = root / ".venv/Scripts/python.exe"
        venv_exe.parent.mkdir(parents=True)
        venv_exe.write_bytes(b"finite venv redirector; never executed")
        (root / ".venv/.installation-complete").write_bytes(b"finite marker\n")
        manifest = {"schema": 1, "source_commit": runtime.APPLICATION_COMMIT,
            "source_tree": runtime.APPLICATION_TREE, "target": "Windows x64 / CPython 3.11",
            "bundled_python": True, "bundled_native_runtime": True, "bundled_model": False,
            "files": {name: pin(raw)["sha256"] for name, raw in raw_files.items()}}
        (root / "bundle-manifest.json").write_bytes(runtime.canonical(manifest))
        return types.SimpleNamespace(root=root, base=root / "runtime", venv=root / ".venv",
            wheel_name=wheel_name, wheel=wheel, verifier=verifier, proof=proof,
            manifest=manifest, raw_files=raw_files)

    def rewrite_bundle(self, bundle, manifest=None):
        value = bundle.manifest if manifest is None else manifest
        (bundle.root / "bundle-manifest.json").write_bytes(runtime.canonical(value))

    def process(self, bundle, *, direct=True):
        value = types.SimpleNamespace(**vars(sys))
        value.version = "3.11.18 (finite installed-CORE identity fixture)"
        value.version_info = (3, 11, 18, "final", 0)
        value.platform = "win32"
        value.implementation = types.SimpleNamespace(name="cpython")
        value.flags = types.SimpleNamespace(isolated=1, no_site=1 if direct else 0)
        value.dont_write_bytecode = True
        value.base_prefix = str(bundle.base)
        value._base_executable = str(bundle.base / "python.exe")
        value.prefix = str(bundle.base if direct else bundle.venv)
        value.executable = str(bundle.base / "python.exe" if direct else bundle.venv / "Scripts/python.exe")
        value.path = [str(bundle.base)]
        value.modules = sys.modules
        return value

    @contextmanager
    def core_controls(self, bundle, *, direct=True):
        process = self.process(bundle, direct=direct)
        with ExitStack() as stack:
            stack.enter_context(patch.object(runtime, "sys", process))
            stack.enter_context(patch.object(runtime, "INSTALLER_BYTES", len(bundle.verifier)))
            stack.enter_context(patch.object(runtime, "INSTALLER_SHA256", pin(bundle.verifier)["sha256"]))
            stack.enter_context(patch.object(runtime, "INSTALLER_BLOB", git_blob(bundle.verifier)))
            stack.enter_context(patch.object(runtime, "APPLICATION_WHEEL_BYTES", len(bundle.wheel)))
            stack.enter_context(patch.object(runtime, "APPLICATION_WHEEL_SHA256", pin(bundle.wheel)["sha256"]))
            stack.enter_context(patch.object(runtime, "native_architecture", return_value={
                "api": "IsWow64Process2", "process_machine": 0,
                "native_machine": 0x8664, "machine": "AMD64"}))
            yield process

    @contextmanager
    def payload_inputs(self):
        kit = self.new("kit-wheels")
        kit.mkdir()
        rows = []
        for original in runtime.WHEELS:
            raw = wheel_bytes(original["name"], original["version"])
            row = {**original, **pin(raw)}
            (kit / row["filename"]).write_bytes(raw)
            rows.append(row)
        contents = {name: ("finite model input " + name + "\n").encode("ascii")
                    for name in runtime.MODEL_FILES}
        model = {name: pin(raw) for name, raw in contents.items()}
        metadata = {"schema": "resonance-madlad7-metadata/1",
            "status": "IMMUTABLE_METADATA_ADMITTED_NO_MODEL_EXECUTION",
            "input_contract": {"files": model}, "repository": runtime.REPOSITORY,
            "revision": runtime.REVISION}
        metadata_path = self.new("metadata").with_suffix(".json")
        raw_metadata = runtime.canonical(metadata)
        metadata_path.write_bytes(raw_metadata)
        with patch.object(runtime, "WHEELS", rows), patch.object(runtime, "MODEL_FILES", model), \
                patch.object(runtime, "METADATA_BYTES", len(raw_metadata)), \
                patch.object(runtime, "METADATA_SHA256", pin(raw_metadata)["sha256"]):
            yield types.SimpleNamespace(kit=kit, rows=rows, model=model, contents=contents,
                metadata=metadata, metadata_path=metadata_path, metadata_raw=raw_metadata)

    def prepared(self, inputs, host_identity):
        root = self.new("payload")
        root.mkdir()
        (root / "wheels").mkdir()
        (root / "model").mkdir()
        for row in inputs.rows:
            (root / "wheels" / row["filename"]).write_bytes((inputs.kit / row["filename"]).read_bytes())
        for name, raw in inputs.contents.items():
            (root / "model" / name).write_bytes(raw)
        api, site, report = runtime.audited_wheels(root / "wheels", "3.11.18")
        runtime.extract_site(root / "wheels", root / "site", site, api)
        files = runtime.inventory(root)
        value = {"schema": "resonance-madlad7-owner-runtime/2", "status": "PREPARED",
            "repository": runtime.REPOSITORY, "revision": runtime.REVISION, "files": files,
            "model": runtime.MODEL_FILES, "wheels": runtime.WHEELS, "runtime": runtime.RUNTIME,
            "python": host_identity, "metadata_sha256": runtime.METADATA_SHA256,
            "dependency_closure": report["dependency_closure"], "owner": runtime.owner_identity()}
        identity = runtime.write_new(root / "manifest.json", value, limit=runtime.MAX_MANIFEST)
        return types.SimpleNamespace(root=root, value=value, files=files, site=site,
            report=report, identity=identity)

    def rewrite_payload(self, payload, value):
        raw = runtime.canonical(value)
        (payload.root / "manifest.json").write_bytes(raw)
        return pin(raw)["sha256"]

    @contextmanager
    def dll_controls(self):
        leases = []
        def add(path):
            lease = DirectoryLease(path)
            leases.append(lease)
            return lease
        with patch.object(runtime.os, "add_dll_directory", side_effect=add):
            yield leases

    def native_paths(self, payload, bundle):
        system = self.new("system32")
        system.mkdir()
        kernel = system / "kernel32.dll"
        kernel.write_bytes(b"finite unrelated system image")
        paths = [
            payload.root / "site/ctranslate2/_ext.cp311-win_amd64.pyd",
            payload.root / "site/sentencepiece/_sentencepiece.cp311-win_amd64.pyd",
            bundle.base / "python311.dll",
            bundle.root / "native-runtime/bin/msvcp140.dll", kernel]
        return system, paths

    def test_execution_distinguishes_direct_base_from_installed_venv(self):
        bundle = self.core()
        with self.core_controls(bundle):
            value = runtime.execution_identity(require_direct=True)
            self.assertEqual(value["mode"], "DIRECT_CORE_BASE_ISOLATED_NO_SITE")
            self.assertEqual(value["executable"], str(bundle.base / "python.exe"))
            self.assertTrue(value["no_site"] and value["isolated"] and value["dont_write_bytecode"])
        with self.core_controls(bundle, direct=False):
            value = runtime.execution_identity()
            self.assertEqual(value["mode"], "INSTALLED_CORE_VENV_CONTROLLER")
            self.assertEqual(value["base_executable"], str(bundle.base / "python.exe"))
            self.assertFalse(value["no_site"])
            with self.assertRaises(ValueError):
                runtime.execution_identity(require_direct=True)

    def test_execution_refuses_foreign_versions_flags_and_paths(self):
        bundle = self.core()
        foreign = self.new("foreign.exe")
        foreign.write_bytes(b"finite foreign interpreter")
        variants = [
            ("version_info", (3, 11, 9, "final", 0)),
            ("platform", "linux"), ("dont_write_bytecode", False),
            ("implementation", types.SimpleNamespace(name="pypy")),
            ("flags", types.SimpleNamespace(isolated=0, no_site=1)),
            ("flags", types.SimpleNamespace(isolated=1, no_site=0)),
            ("executable", str(foreign)), ("_base_executable", str(foreign)),
            ("prefix", str(bundle.venv)), ("executable", "runtime/python.exe"),
            ("executable", str(bundle.base / ".." / "runtime/python.exe")),
        ]
        for key, value in variants:
            with self.subTest(key=key, value=str(value)), self.core_controls(bundle) as process:
                setattr(process, key, value)
                with self.assertRaises(ValueError):
                    runtime.execution_identity(require_direct=True)
        alias = self.new("hardlink.exe")
        os.link(bundle.base / "python.exe", alias)
        with self.core_controls(bundle), self.assertRaises(ValueError):
            runtime.execution_identity()
        alias.unlink()
        with self.core_controls(bundle):
            self.assertEqual(runtime.execution_identity()["mode"], "DIRECT_CORE_BASE_ISOLATED_NO_SITE")

    def test_host_verifies_complete_finite_bundle_and_has_stable_identity(self):
        bundle = self.core()
        with self.core_controls(bundle):
            direct = runtime.host()
        with self.core_controls(bundle, direct=False):
            venv = runtime.host()
        self.assertEqual(direct, venv)
        self.assertEqual(direct["application_commit"], runtime.APPLICATION_COMMIT)
        self.assertEqual(direct["application_tree"], runtime.APPLICATION_TREE)
        self.assertEqual(direct["application_wheel"], {
            "path": bundle.wheel_name, **pin(bundle.wheel)})
        self.assertEqual(set(direct["sealed_runtime_files"]), {
            "runtime/python.exe", "runtime/python311.dll",
            "native-runtime/bin/msvcp140.dll", "native-runtime/bin/msvcp140_1.dll"})
        self.assertEqual(json.loads(runtime.canonical(direct)), direct)
        self.assertEqual(direct["base_executable_sha256"], pin(bundle.raw_files["runtime/python.exe"])["sha256"])

    def test_host_refuses_old_app_flags_marker_and_wheel_authority(self):
        bundle = self.core()
        cases = [
            ("source_commit", "48f08eea2b57d42e83d45493fda24c9df9db3898"),
            ("source_tree", "0" * 40), ("schema", True),
            ("target", "Windows ARM64"), ("bundled_python", False),
            ("bundled_native_runtime", False), ("bundled_model", True)]
        with self.core_controls(bundle):
            for key, replacement in cases:
                changed = copy.deepcopy(bundle.manifest)
                changed[key] = replacement
                self.rewrite_bundle(bundle, changed)
                with self.subTest(key=key), self.assertRaises(ValueError):
                    runtime.host()
            self.rewrite_bundle(bundle)
            marker = bundle.root / ".venv/.installation-complete"
            marker.unlink()
            with self.assertRaises(FileNotFoundError):
                runtime.host()
            marker.write_bytes(b"finite marker\n")
            # A newly self-consistent manifest still cannot select another wheel.
            changed = copy.deepcopy(bundle.manifest)
            path = bundle.root / bundle.wheel_name
            path.write_bytes(bundle.wheel + b"foreign bytes")
            changed["files"][bundle.wheel_name] = pin(path.read_bytes())["sha256"]
            self.rewrite_bundle(bundle, changed)
            with self.assertRaises(ValueError):
                runtime.host()
            path.write_bytes(bundle.wheel)
            self.rewrite_bundle(bundle)
            extra_name = "wheelhouse/universal_research_library-0.2.0.dev4-py3-none-any.whl"
            (bundle.root / extra_name).write_bytes(bundle.wheel)
            changed = copy.deepcopy(bundle.manifest)
            changed["files"][extra_name] = pin(bundle.wheel)["sha256"]
            self.rewrite_bundle(bundle, changed)
            with self.assertRaises(ValueError):
                runtime.host()

    def test_host_refuses_source_proof_and_unpinned_or_mutating_verifier(self):
        bundle = self.core()
        with self.core_controls(bundle):
            for key in ("source_commit", "source_tree", "wheel_sha256"):
                changed_proof = dict(bundle.proof)
                changed_proof[key] = "0" * (64 if key == "wheel_sha256" else 40)
                raw = runtime.canonical(changed_proof)
                (bundle.root / "application-source.json").write_bytes(raw)
                changed = copy.deepcopy(bundle.manifest)
                changed["files"]["application-source.json"] = pin(raw)["sha256"]
                self.rewrite_bundle(bundle, changed)
                with self.subTest(proof=key), self.assertRaises(ValueError):
                    runtime.host()
            (bundle.root / "application-source.json").write_bytes(bundle.raw_files["application-source.json"])
            self.rewrite_bundle(bundle)
            verifier = bundle.root / "install_windows.py"
            verifier.write_bytes(bundle.verifier + b"# foreign verifier\n")
            with self.assertRaises(ValueError):
                runtime.host()
            changed = copy.deepcopy(bundle.manifest)
            changed["files"]["install_windows.py"] = pin(verifier.read_bytes())["sha256"]
            self.rewrite_bundle(bundle, changed)
            with self.assertRaises(ValueError):
                runtime.host()
        refusing = self.core(verifier=b"def verify(root, *, manifest_bytes):\n    raise RuntimeError('finite verifier refusal')\n")
        with self.core_controls(refusing), self.assertRaisesRegex(RuntimeError, "finite verifier refusal"):
            runtime.host()
        mutating = self.core(verifier=VERIFIER + b"    (root / 'bundle-manifest.json').write_bytes(manifest_bytes + b' ')\n")
        with self.core_controls(mutating), self.assertRaisesRegex(ValueError, "authority changed"):
            runtime.host()

    def test_manifest_requires_distinct_v2_owner_and_real_wheel_closure(self):
        bundle = self.core()
        with self.core_controls(bundle), self.payload_inputs() as inputs:
            payload = self.prepared(inputs, runtime.host())
            value, expected = runtime.manifest(payload.root, payload.identity["sha256"])
            self.assertEqual(value, payload.value)
            self.assertEqual(set(expected), set(payload.files) | {"manifest.json"})
            self.assertEqual(expected, runtime.inventory(payload.root))
            self.assertEqual(value["owner"]["engine"], "madlad7-ct2-cpu-v2")
            self.assertEqual(value["owner"]["protocol"], "madlad7b-ct2-translation/2")
            self.assertEqual(value["owner"]["profile_id"], "madlad7-local-v2")
            self.assertEqual(value["owner"]["port"], 18093)
            self.assertEqual(value["owner"]["model_alias"], runtime.MODEL_ALIAS)
            self.assertEqual(len(value["dependency_closure"]["active_dependencies"]), 2)
            self.assertEqual(value["dependency_closure"]["selected_extras"], [])
            self.assertEqual(len(value["wheels"]), 4)
            self.assertTrue(callable(runtime.auditor().audit_archive))

    def test_manifest_refuses_legacy_identity_edited_recipe_and_payload_changes(self):
        bundle = self.core()
        with self.core_controls(bundle), self.payload_inputs() as inputs:
            payload = self.prepared(inputs, runtime.host())
            changes = [
                ("schema", None, "resonance-madlad7-runtime/1"),
                ("owner", "protocol", "madlad7b-ct2-translation/1"),
                ("owner", "port", 18091), ("owner", "profile_id", "madlad7-local-v1"),
                ("owner", "recipe_sha256", "0" * 64),
                ("owner", "core_sha256", "0" * 64),
                ("python", "application_commit", "0" * 40),
                ("runtime", "intra_threads", 4)]
            for outer, inner, replacement in changes:
                value = copy.deepcopy(payload.value)
                if inner is None:
                    value[outer] = replacement
                else:
                    value[outer][inner] = replacement
                checksum = self.rewrite_payload(payload, value)
                with self.subTest(outer=outer, inner=inner), self.assertRaises(ValueError):
                    runtime.manifest(payload.root, checksum)
            checksum = self.rewrite_payload(payload, payload.value)
            extra = payload.root / "unlisted.bin"
            extra.write_bytes(b"extra")
            with self.assertRaises(ValueError):
                runtime.manifest(payload.root, checksum)
            extra.unlink()
            model = payload.root / "model/model.bin"
            model.write_bytes(model.read_bytes() + b"tamper")
            with self.assertRaises(ValueError):
                runtime.manifest(payload.root, checksum)
            model.write_bytes(inputs.contents["model.bin"])
            site_file = payload.root / "site/numpy/__init__.py"
            site_file.write_bytes(site_file.read_bytes() + b"tamper")
            with self.assertRaises((ValueError, RuntimeError)):
                runtime.manifest(payload.root, checksum)

    def test_prepare_copies_exact_four_wheels_and_fetches_only_five_model_inputs(self):
        bundle = self.core()
        with self.core_controls(bundle, direct=False), self.payload_inputs() as inputs:
            root, evidence = self.new("prepared"), self.new("preparation-evidence")
            evidence.mkdir()
            before_kit = runtime.inventory(inputs.kit)
            calls = []
            def model_fetch(row, destination, deadline, *, cancelled):
                calls.append((dict(row), Path(destination)))
                self.assertFalse(cancelled())
                name = Path(destination).name
                raw = inputs.contents[name]
                self.assertEqual(pin(raw), {key: row[key] for key in ("bytes", "sha256")})
                Path(destination).write_bytes(raw)
                return {"status": "PASS", **pin(raw), "final_host": "huggingface.co"}
            with patch.object(runtime, "capacity", return_value={"finite_capacity_fixture": True}) as capacity, \
                    patch.object(runtime, "fetch", side_effect=model_fetch), \
                    patch.object(runtime.shutil, "disk_usage", return_value=types.SimpleNamespace(free=100 * runtime.GIB)):
                result = runtime.prepare(root, inputs.metadata_path, evidence, wheel_sources=inputs.kit)
            self.assertEqual(len(calls), 5)
            self.assertEqual({path.name for _, path in calls}, set(inputs.contents))
            for row, path in calls:
                self.assertEqual(row["url"], "https://huggingface.co/" + runtime.REPOSITORY
                    + "/resolve/" + runtime.REVISION + "/" + path.name)
                self.assertEqual(path.parent, root / "model")
            self.assertEqual(capacity.call_count, 2)
            self.assertEqual(runtime.inventory(inputs.kit), before_kit)
            self.assertEqual(result, pin((root / "manifest.json").read_bytes()))
            value, expected = runtime.manifest(root, result["sha256"])
            self.assertEqual(value["owner"], runtime.owner_identity())
            preparation = runtime.decode((evidence / "preparation.json").read_bytes())
            self.assertEqual(preparation["actual_preparation_process"]["mode"], "INSTALLED_CORE_VENV_CONTROLLER")
            self.assertEqual(preparation["model_import"], "NOT_RUN")
            self.assertEqual(preparation["inference"], "NOT_RUN")
            self.assertEqual(len(preparation["acquired"]), 9)
            for row in inputs.rows:
                copied = preparation["acquired"]["wheels/" + row["filename"]]
                self.assertEqual(copied["source"], "PINNED_OWNER_KIT_ORIGINAL_WHEEL")
                self.assertEqual((root / "wheels" / row["filename"]).read_bytes(),
                                 (inputs.kit / row["filename"]).read_bytes())

    def test_prepare_refuses_cancellation_wrong_metadata_and_incomplete_wheels_before_capacity(self):
        bundle = self.core()
        with self.core_controls(bundle), self.payload_inputs() as inputs:
            for kind in ("cancel", "metadata", "wheels", "nested_evidence"):
                root = self.new("preparation-refused")
                evidence = root / "evidence" if kind == "nested_evidence" else self.new("external-evidence")
                evidence.mkdir(parents=True)
                original_metadata = inputs.metadata_path.read_bytes()
                first = inputs.kit / inputs.rows[0]["filename"]
                first_raw = first.read_bytes()
                if kind == "metadata":
                    inputs.metadata_path.write_bytes(original_metadata + b" ")
                elif kind == "wheels":
                    first.unlink()
                with self.subTest(kind=kind), patch.object(runtime, "capacity") as capacity, \
                        patch.object(runtime, "fetch") as fetch, patch.object(runtime, "copy_wheel") as copied:
                    with self.assertRaises((ValueError, InterruptedError)):
                        runtime.prepare(root, inputs.metadata_path, evidence, wheel_sources=inputs.kit,
                                        cancelled=lambda: kind == "cancel")
                    capacity.assert_not_called()
                    fetch.assert_not_called()
                    copied.assert_not_called()
                    if kind != "nested_evidence":
                        self.assertFalse(root.exists())
                inputs.metadata_path.write_bytes(original_metadata)
                if not first.exists():
                    first.write_bytes(first_raw)

    def test_copy_real_wheel_roundtrip_keeps_original_and_releases_handles(self):
        raw = wheel_bytes("sentencepiece", "0.2.3")
        source, target = self.new("original.whl"), self.new("copied.whl")
        source.write_bytes(raw)
        with patch.object(runtime.shutil, "disk_usage", return_value=types.SimpleNamespace(free=100 * runtime.GIB)):
            result = runtime.copy_wheel(source, target, pin(raw), lambda: False)
        self.assertEqual(result, {"status": "PASS", "source": "PINNED_OWNER_KIT_ORIGINAL_WHEEL", **pin(raw)})
        self.assertEqual(source.read_bytes(), raw)
        self.assertEqual(target.read_bytes(), raw)
        with zipfile.ZipFile(target) as archive:
            self.assertIsNone(archive.testzip())
            self.assertIn("sentencepiece-0.2.3.dist-info/RECORD", archive.namelist())
        source.write_bytes(b"source unlocked")
        target.write_bytes(b"copy unlocked")

    def test_copy_tamper_cancellation_and_disk_failure_remove_only_owned_output(self):
        raw = wheel_bytes("numpy", "2.4.6")
        self.assertLess(len(raw), 1024 ** 2)
        for kind in ("wrong_size", "wrong_hash", "cancel_before_read", "cancel_after_write", "disk"):
            source, target = self.new("original.whl"), self.new("refused.whl")
            source.write_bytes(raw)
            row = pin(raw)
            if kind == "wrong_size":
                row["bytes"] += 1
            elif kind == "wrong_hash":
                row["sha256"] = "0" * 64
            ticks = []
            def cancelled():
                ticks.append(1)
                return kind == "cancel_before_read" or (kind == "cancel_after_write" and len(ticks) == 2)
            free = 0 if kind == "disk" else 100 * runtime.GIB
            with self.subTest(kind=kind), \
                    patch.object(runtime.shutil, "disk_usage", return_value=types.SimpleNamespace(free=free)), \
                    self.assertRaises((ValueError, InterruptedError)):
                runtime.copy_wheel(source, target, row, cancelled)
            self.assertFalse(target.exists())
            self.assertEqual(source.read_bytes(), raw)
            source.write_bytes(b"unlocked after refusal")

    def test_copy_cancel_after_close_preserves_foreign_replacement(self):
        raw = wheel_bytes("numpy", "2.4.6")
        self.assertLess(len(raw), 1024 ** 2)
        source, target, foreign = self.new("original.whl"), self.new("target.whl"), self.new("foreign.whl")
        source.write_bytes(raw)
        foreign.write_bytes(b"foreign replacement remains owned by its creator")
        ticks, observed = [], []
        def cancelled():
            ticks.append(1)
            if len(ticks) == 3:
                # Both real copy streams have closed before the final cancellation callback.
                original_id = (target.stat().st_dev, target.stat().st_ino)
                replacement_id = (foreign.stat().st_dev, foreign.stat().st_ino)
                self.assertNotEqual(original_id, replacement_id)
                os.replace(foreign, target)
                observed.append(target.read_bytes())
                return True
            return False
        with patch.object(runtime.shutil, "disk_usage", return_value=types.SimpleNamespace(free=100 * runtime.GIB)), \
                self.assertRaises(InterruptedError):
            runtime.copy_wheel(source, target, pin(raw), cancelled)
        self.assertEqual(len(ticks), 3)
        self.assertEqual(observed, [b"foreign replacement remains owned by its creator"])
        self.assertEqual(target.read_bytes(), observed[0])
        self.assertEqual(source.read_bytes(), raw)

    def test_copy_refuses_existing_destination_and_hardlinked_original(self):
        raw = wheel_bytes("pyyaml", "6.0.4")
        source, target = self.new("original.whl"), self.new("target.whl")
        source.write_bytes(raw)
        target.write_bytes(b"existing target")
        with self.assertRaises(ValueError):
            runtime.copy_wheel(source, target, pin(raw), lambda: False)
        self.assertEqual(target.read_bytes(), b"existing target")
        target.unlink()
        alias = self.new("linked.whl")
        os.link(source, alias)
        with self.assertRaises(ValueError):
            runtime.copy_wheel(source, target, pin(raw), lambda: False)
        self.assertFalse(target.exists())
        self.assertEqual(source.read_bytes(), raw)

    def test_core_dll_handles_deny_write_and_close_directory_scope(self):
        bundle = self.core()
        with self.core_controls(bundle):
            identity = runtime.host()
            retained = {}
            with self.dll_controls() as leases:
                with ExitStack() as stack:
                    runtime.hold_core_dlls(identity, stack, retained)
                    self.assertEqual(len(retained), 2)
                    self.assertEqual(len(leases), 1)
                    self.assertTrue(leases[0].entered)
                    self.assertFalse(leases[0].closed)
                    for path, stream, info in retained.values():
                        self.assertFalse(stream.closed)
                        self.assertEqual(runtime.digest_stream(stream, info.st_size), runtime.digest(path))
                        with self.assertRaises(PermissionError):
                            path.write_bytes(b"cannot overwrite held CORE DLL")
                        replacement = self.new("replacement.dll")
                        replacement.write_bytes(b"replacement")
                        with self.assertRaises(PermissionError):
                            os.replace(replacement, path)
                self.assertTrue(leases[0].closed)
                self.assertTrue(all(stream.closed for _, stream, _ in retained.values()))
            for path, _, _ in retained.values():
                path.write_bytes(b"released after scope")

    def test_core_dll_refusals_close_previously_admitted_handles(self):
        for kind in ("hash", "extra", "nested", "directory_api"):
            bundle = self.core()
            with self.core_controls(bundle):
                identity = runtime.host()
                directory = bundle.root / "native-runtime/bin"
                if kind == "hash":
                    identity["sealed_runtime_files"]["native-runtime/bin/msvcp140_1.dll"]["sha256"] = "0" * 64
                elif kind == "extra":
                    (directory / "foreign.dll").write_bytes(b"extra")
                elif kind == "nested":
                    name = "native-runtime/bin/nested/foreign.dll"
                    (bundle.root / name).parent.mkdir()
                    (bundle.root / name).write_bytes(b"nested")
                    identity["sealed_runtime_files"][name] = pin(b"nested")
                retained = {}
                with self.subTest(kind=kind), self.dll_controls() as leases:
                    with (patch.object(runtime.os, "add_dll_directory",
                            side_effect=OSError("finite directory API refusal")) if kind == "directory_api" else ExitStack()):
                        with self.assertRaises((ValueError, OSError)):
                            with ExitStack() as stack:
                                runtime.hold_core_dlls(identity, stack, retained)
                self.assertTrue(all(stream.closed for _, stream, _ in retained.values()))
                for path in directory.glob("*.dll"):
                    path.write_bytes(b"all admitted handles settled")

    def test_native_inventory_binds_real_site_core_and_unrelated_system_bytes(self):
        bundle = self.core()
        with self.core_controls(bundle), self.payload_inputs() as inputs:
            core = runtime.host()
            payload = self.prepared(inputs, core)
            system, paths = self.native_paths(payload, bundle)
            retained = {}
            with patch.object(runtime, "module_paths", return_value=list(map(str, paths))), \
                    patch.object(runtime, "system_directory", return_value=system), ExitStack() as stack:
                measured = runtime.native_inventory(payload.root, payload.files, stack, retained, core)
                self.assertEqual([row["scope"] for row in measured], [
                    "AUDITED_TARGET_SITE", "AUDITED_TARGET_SITE", "SEALED_INSTALLED_CORE",
                    "SEALED_INSTALLED_CORE", "WINDOWS_SYSTEM32"])
                self.assertEqual(len(retained), 2)
                for row, path in zip(measured, paths):
                    self.assertEqual({key: row[key] for key in ("bytes", "sha256")}, pin(path.read_bytes()))
                for path, stream, _ in retained.values():
                    self.assertFalse(stream.closed)
                    with self.assertRaises(PermissionError):
                        path.write_bytes(b"held image")
            self.assertTrue(all(stream.closed for _, stream, _ in retained.values()))

    def test_native_inventory_refuses_system32_shadow_of_every_shipped_image_kind(self):
        bundle = self.core()
        with self.core_controls(bundle), self.payload_inputs() as inputs:
            core = runtime.host()
            payload = self.prepared(inputs, core)
            system, paths = self.native_paths(payload, bundle)
            selected = [
                bundle.root / "native-runtime/bin/msvcp140.dll",
                bundle.base / "python311.dll", bundle.base / "python.exe",
                payload.root / "site/ctranslate2/_ext.cp311-win_amd64.pyd",
                payload.root / "site/sentencepiece/_sentencepiece.cp311-win_amd64.pyd"]
            for original in selected:
                shadow = system / original.name
                shadow.write_bytes(original.read_bytes())
                with self.subTest(name=original.name), \
                        patch.object(runtime, "module_paths", return_value=list(map(str, paths + [shadow]))), \
                        patch.object(runtime, "system_directory", return_value=system), \
                        patch.object(runtime, "system_image", wraps=runtime.system_image) as admitted_system:
                    with self.assertRaisesRegex(ValueError, "shipped native basename"):
                        with ExitStack() as stack:
                            runtime.native_inventory(payload.root, payload.files, stack, {}, core)
                    # Only the legitimate unrelated kernel32 entry reached generic OS admission.
                    self.assertEqual([call.args for call in admitted_system.call_args_list], [(paths[-1],)])
                shadow.unlink()

    def test_native_inventory_refuses_foreign_images_changed_hashes_and_missing_native_members(self):
        bundle = self.core()
        with self.core_controls(bundle), self.payload_inputs() as inputs:
            core = runtime.host()
            payload = self.prepared(inputs, core)
            system, paths = self.native_paths(payload, bundle)
            foreign = self.new("host-provider.dll")
            foreign.write_bytes(b"outside admitted roots")
            cases = [("foreign", paths + [foreign], payload.files, core),
                     ("missing_ct2", paths[1:], payload.files, core),
                     ("missing_sp", [paths[0]] + paths[2:], payload.files, core)]
            wrong_files = copy.deepcopy(payload.files)
            wrong_files["site/ctranslate2/_ext.cp311-win_amd64.pyd"]["sha256"] = "0" * 64
            cases.append(("site_hash", paths, wrong_files, core))
            wrong_core = copy.deepcopy(core)
            wrong_core["sealed_runtime_files"]["runtime/python311.dll"]["sha256"] = "0" * 64
            cases.append(("core_hash", paths, payload.files, wrong_core))
            for kind, selected, files, identity in cases:
                with self.subTest(kind=kind), patch.object(runtime, "module_paths", return_value=list(map(str, selected))), \
                        patch.object(runtime, "system_directory", return_value=system), self.assertRaises(ValueError):
                    with ExitStack() as stack:
                        runtime.native_inventory(payload.root, files, stack, {}, identity)

    def test_context_refuses_venv_threads_and_nested_evidence_before_import(self):
        bundle = self.core()
        payload = self.new("context-refusal")
        payload.mkdir()
        with self.core_controls(bundle, direct=False), \
                patch.object(runtime, "manifest") as manifest, \
                patch.object(runtime, "isolated_site") as imports:
            evidence = self.new("never-created-evidence")
            with self.assertRaises(ValueError):
                with runtime.admitted_runtime(payload, "a" * 64, evidence=evidence):
                    self.fail("venv must never yield a native runtime")
            manifest.assert_not_called()
            imports.assert_not_called()
            self.assertFalse(evidence.exists())
        with self.core_controls(bundle):
            for threads in (True, 1, 4):
                evidence = self.new("wrong-thread-evidence")
                with self.subTest(threads=threads), patch.object(runtime, "manifest") as manifest:
                    with self.assertRaises(ValueError):
                        with runtime.admitted_runtime(payload, "a" * 64, threads=threads, evidence=evidence):
                            self.fail("wrong thread count must not yield")
                    manifest.assert_not_called()
                    self.assertFalse(evidence.exists())
            with patch.object(runtime, "manifest") as manifest, patch.object(runtime, "isolated_site") as imports:
                with self.assertRaises(ValueError):
                    with runtime.admitted_runtime(payload, "a" * 64, evidence=payload / "evidence"):
                        self.fail("nested evidence must not yield")
                manifest.assert_not_called()
                imports.assert_not_called()

    def run_context(self, *, body_error=None, unload_error=None, marker_error=None):
        bundle = self.core()
        with self.core_controls(bundle) as process, self.payload_inputs() as inputs:
            class MarkerOutput(io.StringIO):
                attempts = 0
                def write(stream, value):
                    stream.attempts += 1
                    if marker_error is not None:
                        raise marker_error
                    return super().write(value)
            process.stderr = MarkerOutput()
            core = runtime.host()
            payload = self.prepared(inputs, core)
            system, paths = self.native_paths(payload, bundle)
            evidence = self.new("context-evidence")
            calls, observations = [], []
            translator = types.SimpleNamespace(device="cpu", compute_type="int8_float32",
                num_translators=1, model_is_loaded=True, num_queued_batches=0, num_active_batches=0)
            def unload():
                observations.append("unload")
                if unload_error is not None:
                    raise unload_error
                translator.model_is_loaded = False
            translator.unload_model = unload
            def create(*args, **kwargs):
                calls.append((args, kwargs))
                return translator
            sp = types.SimpleNamespace(
                load=lambda path: path == str(payload.root / "model/spiece.model"),
                get_piece_size=lambda: 256000, unk_id=lambda: 0, eos_id=lambda: 2,
                piece_to_id=lambda piece: {"<2en>": 38, "<2uk>": 148}[piece])
            modules = {}
            for name, version in (("numpy", "2.4.6"), ("yaml", "6.0.4"),
                                  ("sentencepiece", "0.2.3"), ("ctranslate2", "4.9.1")):
                module = types.ModuleType(name)
                module.__version__ = version
                module.__file__ = str(payload.root / "site" / name / "__init__.py")
                modules[name] = module
            modules["sentencepiece"].SentencePieceProcessor = lambda: sp
            modules["ctranslate2"].Translator = create
            modules["ctranslate2"].get_supported_compute_types = lambda device: {"int8_float32"} if device == "cpu" else set()
            old_path = list(process.path)
            def site_entry(site):
                observations.append("isolated_site")
                process.path.insert(0, str(site))
            measured_process = {"private_commit_bytes": 1234, "peak_pagefile_bytes": 5678,
                "working_set_bytes": 2345, "peak_working_set_bytes": 6789}
            record = types.SimpleNamespace(bundle=bundle, payload=payload, evidence=evidence,
                translator=translator, calls=calls, observations=observations, identity=None, leases=None,
                marker_output=process.stderr)
            self.last_context = record
            with patch.object(runtime, "capacity", return_value={"finite_capacity_fixture": True}), \
                    patch.object(runtime, "isolated_site", side_effect=site_entry), \
                    patch.object(runtime, "module_paths", return_value=list(map(str, paths))), \
                    patch.object(runtime, "system_directory", return_value=system), \
                    patch.object(runtime, "process_memory", return_value=measured_process), \
                    patch.object(runtime, "memory", return_value={"available_commit_bytes": 28 * runtime.GIB}), \
                    patch.object(runtime, "COMMIT_PROBE_ALLOCATED", True), \
                    patch.dict(sys.modules, modules), self.dll_controls() as leases:
                record.leases = leases
                try:
                    with runtime.admitted_runtime(payload.root, payload.identity["sha256"],
                            threads=2, evidence=evidence) as (tokenizer, engine, admitted):
                        self.assertIs(tokenizer, sp)
                        self.assertIs(engine, translator)
                        record.identity = admitted
                        for path in (payload.root / "model/model.bin",
                                     bundle.root / "native-runtime/bin/msvcp140.dll"):
                            with self.assertRaises(PermissionError):
                                path.write_bytes(b"must remain held during session")
                        if body_error is not None:
                            raise body_error
                finally:
                    self.assertEqual(process.path, old_path)
                    self.assertTrue(all(lease.closed for lease in leases))
            return record

    def test_context_admits_exact_owner_and_audits_real_files_after_idle_unload(self):
        for marker_error in (None, OSError("finite closed diagnostic pipe")):
            with self.subTest(marker_error=type(marker_error).__name__):
                record = self.run_context(marker_error=marker_error)
                identity = record.identity
                self.assertEqual(identity["schema"], "resonance-madlad7-owner-admitted-runtime/2")
                self.assertEqual(identity["actual_runtime_process"]["mode"], "DIRECT_CORE_BASE_ISOLATED_NO_SITE")
                self.assertEqual({key: identity[key] for key in runtime.owner_identity()}, runtime.owner_identity())
                self.assertEqual(identity["python"]["application_commit"], runtime.APPLICATION_COMMIT)
                self.assertEqual(identity["held_input_handles"], len(record.payload.files) + 1)
                self.assertEqual(identity["imported"]["versions"], runtime.VERSIONS)
                self.assertEqual(record.calls, [((str(record.payload.root / "model"),), {
                    "device": "cpu", "compute_type": "int8_float32", "intra_threads": 2, "inter_threads": 1})])
                self.assertEqual(record.observations, ["isolated_site", "unload"])
                self.assertFalse(record.translator.model_is_loaded)
                after = runtime.decode((record.evidence / "runtime-after.json").read_bytes())
                self.assertEqual(after["schema"], "resonance-madlad7-owner-runtime-after/2")
                self.assertEqual(after["status"], "PASS_INPUTS_AND_NATIVE_IDLE")
                self.assertTrue(after["session_returned"] and after["held_input_after_audit"] and after["model_unloaded"])
                self.assertIsNone(after["session_error_type"])
                self.assertEqual(after["native_pending_before_unload"], {"queued": 0, "active": 0})
                self.assertEqual(after["parent_job_settlement"], "CALLER_REQUIRED")
                self.assertTrue(after["process_peak_includes_capacity_probe"])
                self.assertEqual(after["files"], identity["input_files"])
                self.assertEqual(after["native_modules_after"], identity["native_modules_before"])
                self.assertNotIn("diagnostic_returned", after)
                self.assertEqual(json.loads(runtime.canonical(after)), after)
                (record.payload.root / "model/model.bin").write_bytes(b"unlocked payload")
                (record.bundle.root / "native-runtime/bin/msvcp140.dll").write_bytes(b"unlocked CORE DLL")
                if marker_error is None:
                    lines = record.marker_output.getvalue().splitlines()
                    self.assertEqual([line.split()[1] for line in lines],
                        ['phase=' + value for value in ('native_idle', 'model_unload',
                         'imports_and_images', 'held_inputs', 'inventory', 'sealed_images', 'report', 'complete')])
                    for line in lines:
                        self.assertLessEqual(len(line), 160)
                        self.assertRegex(line, r'^MADLAD7_V2_AFTER phase=[a-z_]+ monotonic_ms=[0-9]+$')
                else:
                    self.assertEqual(record.marker_output.attempts, 8)
                    self.assertEqual(record.marker_output.getvalue(), '')

    def test_context_preserves_original_cancellation_after_held_file_audit(self):
        for marker_error in (None, OSError("finite closed diagnostic pipe")):
            with self.subTest(marker_error=type(marker_error).__name__):
                original = InterruptedError("finite owner cancellation")
                with self.assertRaises(InterruptedError) as caught:
                    self.run_context(body_error=original, marker_error=marker_error)
                self.assertIs(caught.exception, original)
                record = self.last_context
                after = runtime.decode((record.evidence / "runtime-after.json").read_bytes())
                self.assertFalse(after["session_returned"])
                self.assertEqual(after["session_error_type"], "InterruptedError")
                self.assertTrue(after["held_input_after_audit"] and after["model_unloaded"])
                self.assertEqual(after["parent_job_settlement"], "CALLER_REQUIRED")
                self.assertFalse(record.translator.model_is_loaded)
                (record.payload.root / "model/model.bin").write_bytes(b"unlocked after cancellation")
                (record.bundle.root / "native-runtime/bin/msvcp140.dll").write_bytes(b"unlocked after cancellation")
                self.assertGreaterEqual(record.marker_output.attempts, 8)
                if marker_error is not None:
                    self.assertEqual(record.marker_output.getvalue(), '')

    def test_context_unload_failure_never_publishes_pass_or_replaces_primary_error(self):
        for marker_error in (None, OSError("finite closed diagnostic pipe")):
            for primary in (None, InterruptedError("finite primary cancellation")):
                cleanup = OSError("finite unload failure")
                expected = cleanup if primary is None else primary
                with self.subTest(primary=type(primary).__name__), self.assertRaises(type(expected)) as caught:
                    self.run_context(body_error=primary, unload_error=cleanup, marker_error=marker_error)
                self.assertIs(caught.exception, expected)
                record = self.last_context
                self.assertFalse((record.evidence / "runtime-after.json").exists())
                failed = runtime.decode((record.evidence / "runtime-after-failure.json").read_bytes())
                self.assertEqual(failed["status"], "FAIL")
                self.assertEqual(failed["error_type"], "OSError")
                self.assertEqual(failed["session_error_type"], "InterruptedError" if primary is not None else None)
                self.assertTrue(record.translator.model_is_loaded)
                self.assertTrue(all(lease.closed for lease in record.leases))
                (record.payload.root / "model/model.bin").write_bytes(b"released after failed cleanup")
                (record.bundle.root / "native-runtime/bin/msvcp140.dll").write_bytes(b"released after failed cleanup")
                if marker_error is None:
                    self.assertEqual([line.split()[1] for line in record.marker_output.getvalue().splitlines()],
                                     ['phase=native_idle', 'phase=model_unload', 'phase=failed'])
                else:
                    self.assertEqual(record.marker_output.attempts, 3)
                    self.assertEqual(record.marker_output.getvalue(), '')


if __name__ == "__main__":
    unittest.main()
