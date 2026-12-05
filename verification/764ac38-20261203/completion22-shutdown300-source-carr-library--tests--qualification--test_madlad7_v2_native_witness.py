"""Finite real-file controls for the MADLAD7 v2 retained Windows witness.

Only kernel observation functions are simulated. Persistent payload and sealed
CORE manifests, file bytes, hashes and hard links are real finite fixtures.
No DLL, model, subprocess, owner, network or inference is loaded or executed.
These seven methods are separate from full93 transcript/scoring contracts.
"""
from __future__ import annotations
import copy
import ctypes
from ctypes import wintypes
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

APPLICATION = Path(__file__).resolve().parents[2]
ROOT = APPLICATION / "scripts/qualification/madlad7_v2"

def load_source(name, path, blob):
    raw = path.read_bytes()
    actual = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
    if actual != blob:
        raise AssertionError("The selected real source fixture changed.")
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise AssertionError("The selected source module cannot be loaded.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


session = load_source("_madlad7_v2_native_witness_contract_subject",
    ROOT / "madlad7_v2_session_evidence.py", "316fc4cb38fb999cacc5f214234cdd6c46436f3b")


def encoded(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


class FiniteWindows:
    """Only the observation API is simulated; all module files are real."""
    def __init__(self, executable, system, paths):
        self.executable, self.system, self.paths = executable, system, list(paths)
        self.handle, self.state, self.belongs = 7001, 0x102, True
        self.opened, self.closed, self.close_ok = [], [], True
        self.needed_override = None
        self.query_ok, self.enumerate_ok = True, True

    def OpenProcess(self, access, inherit, pid):
        self.opened.append((access, inherit, pid))
        return self.handle

    def CloseHandle(self, handle):
        self.closed.append(handle)
        return self.close_ok

    def IsProcessInJob(self, handle, job, result):
        result._obj.value = self.belongs
        return True

    def WaitForSingleObject(self, handle, milliseconds):
        if handle != self.handle or milliseconds != 0:
            raise AssertionError("The witness used a different process or blocking wait.")
        return self.state

    def QueryFullProcessImageNameW(self, handle, flags, output, size):
        output.value = str(self.executable)
        size._obj.value = len(output.value)
        return self.query_ok

    def GetSystemDirectoryW(self, output, size):
        output.value = str(self.system)
        return len(output.value)

    def K32EnumProcessModulesEx(self, handle, output, size, needed, flags):
        for index in range(min(len(self.paths), 4096)):
            output[index] = index + 100
        needed._obj.value = (len(self.paths) * ctypes.sizeof(wintypes.HMODULE)
                             if self.needed_override is None else self.needed_override)
        return self.enumerate_ok

    def K32GetModuleFileNameExW(self, process, module, output, size):
        value = module.value if hasattr(module, "value") else module
        output.value = str(self.paths[value - 100])
        return len(output.value)


class MadladV2NativeWitnessContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="madlad7-v2-witness-contract-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve(strict=True)

    def process_fixture(self):
        payload, bundle = self.root / "payload", self.root / "installed/app"
        system = self.root / "windows/System32"
        executable = bundle / "runtime/python.exe"
        crt = bundle / "native-runtime/bin/msvcp140.dll"
        crt1 = bundle / "native-runtime/bin/msvcp140_1.dll"
        ct2 = payload / "site/ctranslate2/_ext.cp311-win_amd64.pyd"
        sp = payload / "site/sentencepiece/_sentencepiece.cp311-win_amd64.pyd"
        kernel = system / "kernel32.dll"
        model = payload / "model/model.bin"
        wheel = payload / "wheels/finite.whl"
        paths = [executable, crt, crt1, ct2, sp, kernel]
        for index, path in enumerate((*paths, model, wheel)):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(("public finite nonexecutable fixture " + str(index)).encode("ascii"))
        def row(path):
            raw = path.read_bytes()
            return {"bytes": len(raw), "sha256": session.sha(raw)}
        payload_files = {path.relative_to(payload).as_posix(): row(path)
                         for path in (ct2, sp, model, wheel)}
        payload_raw = encoded({"schema": "resonance-madlad7-owner-runtime/2",
            "status": "PREPARED", "files": payload_files})
        (payload / "manifest.json").write_bytes(payload_raw)
        input_files = dict(payload_files)
        input_files["manifest.json"] = {"bytes": len(payload_raw), "sha256": session.sha(payload_raw)}
        sealed = {path.relative_to(bundle).as_posix(): row(path) for path in (executable, crt, crt1)}
        core_manifest = {"source_commit": session.APP, "source_tree": session.APP_TREE,
            "target": "Windows x64 / CPython 3.11", "bundled_python": True,
            "bundled_native_runtime": True, "bundled_model": False,
            "files": {name: value["sha256"] for name, value in sealed.items()}}
        core_raw = encoded(core_manifest)
        (bundle / "bundle-manifest.json").write_bytes(core_raw)
        admission = {"schema": "resonance-madlad7-owner-admitted-runtime/2", "admission": "PASS",
            "manifest_sha256": session.sha(payload_raw), "input_files": input_files,
            "python": {"bundle_root": str(bundle), "bundle_manifest_sha256": session.sha(core_raw),
                "bundle_profile": "PREPARED_CORE18",
                "application_commit": session.APP, "application_tree": session.APP_TREE,
                "base_executable": str(executable), "sealed_runtime_files": sealed},
            "actual_runtime_process": {"executable": str(executable)}}
        owner = SimpleNamespace(pid=202, _job=9001, returncode=None,
            _process_ids=lambda: [202, 303], _members={}, _verified_members=set(),
            _carr_family_quiescent=False, _process=SimpleNamespace(hProcess=7010, hThread=None))
        owner.poll = lambda: owner.returncode
        api = FiniteWindows(executable, system, paths)
        return payload, admission, owner, api, bundle

    def witness(self, fixture, *, admission=None):
        payload, original, owner, api, bundle = fixture
        return session.NativeWitness(owner, owner.pid, payload,
                                     original if admission is None else admission, bundle, api=api)

    def test_named_native_handle_membership_and_real_shipped_modules_then_exact_settlement(self):
        fixture = self.process_fixture()
        payload, admission, owner, api, bundle = fixture
        witness = self.witness(fixture)
        self.addCleanup(witness.close)
        self.assertEqual(api.opened, [(0x00100410, False, 202)])
        observed = witness.modules()
        self.assertEqual([row["scope"] for row in observed["modules"]],
            ["SEALED_INSTALLED_CORE", "SEALED_INSTALLED_CORE", "SEALED_INSTALLED_CORE",
             "AUDITED_TARGET_SITE", "AUDITED_TARGET_SITE", "WINDOWS_SYSTEM32"])
        self.assertEqual(observed["pid"], owner.pid)
        self.assertTrue(observed["same_private_job"])
        self.assertTrue(observed["native_is_owned_worker"])
        self.assertFalse(observed["host_visual_studio_dependency"])
        self.assertEqual(observed["module_count"], 6)
        self.assertEqual(observed["modules"][1]["sha256"],
                         admission["python"]["sealed_runtime_files"]["native-runtime/bin/msvcp140.dll"]["sha256"])
        self.assertEqual(observed["modules"][3]["sha256"],
                         admission["input_files"]["site/ctranslate2/_ext.cp311-win_amd64.pyd"]["sha256"])
        self.assertEqual(observed["modules"][4]["sha256"],
                         admission["input_files"]["site/sentencepiece/_sentencepiece.cp311-win_amd64.pyd"]["sha256"])
        api.state = 0
        owner._carr_family_quiescent, owner._job, owner.returncode = True, None, 1
        owner._process.hProcess = None
        settled = witness.settlement()
        self.assertTrue(settled["exact_native_handle_signaled"])
        self.assertTrue(settled["native_is_owned_worker"])
        self.assertEqual(settled["native_pid"], owner.pid)
        witness.close(); witness.close()
        self.assertEqual(api.closed, [7001])

    def test_foreign_dead_or_nonmember_pid_refuses_and_closes_only_its_own_opened_handle(self):
        fixture = self.process_fixture()
        payload, admission, owner, api, bundle = fixture
        for bad in (0, True, 101, 303, 0x100000000, 999):
            with self.subTest(pid=bad), self.assertRaisesRegex(AssertionError, "exact owned Job"):
                session.NativeWitness(owner, bad, payload, admission, bundle, api=api)
        for field, bad in (("returncode", 0), ("_job", None), ("_process_ids", lambda: [303])):
            original = getattr(owner, field)
            setattr(owner, field, bad)
            with self.subTest(field=field), self.assertRaisesRegex(AssertionError, "exact owned Job"):
                self.witness(fixture)
            setattr(owner, field, original)
        for label, mutate in (
            ("payload-hash", lambda value: value.update(manifest_sha256="0" * 64)),
            ("payload-map", lambda value: value["input_files"].pop("model/model.bin")),
            ("core-hash", lambda value: value["python"].update(bundle_manifest_sha256="0" * 64)),
            ("application-commit", lambda value: value["python"].update(application_commit="1" * 40)),
            ("application-tree", lambda value: value["python"].update(application_tree="2" * 40)),
            ("sealed-map", lambda value: value["python"]["sealed_runtime_files"].pop("native-runtime/bin/msvcp140_1.dll")),
        ):
            changed = copy.deepcopy(admission)
            mutate(changed)
            self.assertNotEqual(changed, admission)
            with self.subTest(authority=label), self.assertRaises(AssertionError):
                self.witness(fixture, admission=changed)
        self.assertEqual(api.opened, [])
        api.belongs = False
        with self.assertRaisesRegex(AssertionError, "retained worker"):
            self.witness(fixture)
        self.assertEqual(api.closed, [7001])
        api.belongs, api.state = True, 0
        with self.assertRaisesRegex(AssertionError, "not alive"):
            self.witness(fixture)
        self.assertEqual(api.closed, [7001, 7001])
        api.state, api.query_ok = 0x102, False
        with self.assertRaisesRegex(AssertionError, "identify the native executable"):
            self.witness(fixture)
        self.assertEqual(api.closed, [7001, 7001, 7001])
        api.query_ok = True
        changed = copy.deepcopy(admission)
        changed["actual_runtime_process"]["executable"] = str(api.paths[1])
        with self.assertRaisesRegex(AssertionError, "direct base interpreter"):
            self.witness(fixture, admission=changed)
        self.assertEqual(api.closed, [7001, 7001, 7001, 7001])
        self.assertEqual(owner._job, 9001)
        self.assertIsNone(owner.returncode)

    def test_loaded_host_crt_foreign_path_missing_primary_and_duplicate_modules_refuse(self):
        fixture = self.process_fixture()
        payload, admission, owner, api, bundle = fixture
        witness = self.witness(fixture); self.addCleanup(witness.close)
        original = list(api.paths)
        for index, declared in enumerate(original[:-1]):
            shadow = api.system / declared.name
            shadow.write_bytes(declared.read_bytes())
            paths = list(original)
            paths[index] = shadow
            api.paths = paths
            with self.subTest(shadow=declared.name), self.assertRaisesRegex(AssertionError, "packaged native basename"):
                witness.modules()
        foreign = self.root / "host-visual-studio/other.dll"
        foreign.parent.mkdir(); foreign.write_bytes(b"foreign finite file")
        for paths in (original[:-1] + [foreign], original[1:],
                      [path for path in original if path != original[3]],
                      [path for path in original if path != original[4]],
                      original + [original[0]]):
            api.paths = paths
            with self.subTest(paths=[path.name for path in paths]), self.assertRaises(AssertionError):
                witness.modules()
        api.paths = original
        self.assertEqual(witness.modules()["module_count"], 6)

    def test_real_loaded_module_byte_change_hardlink_and_unlisted_local_file_refuse(self):
        fixture = self.process_fixture()
        payload, admission, owner, api, bundle = fixture
        witness = self.witness(fixture); self.addCleanup(witness.close)
        for path in api.paths[:-1]:
            raw = path.read_bytes()
            path.write_bytes(raw + b"changed")
            with self.subTest(changed=path.name), self.assertRaisesRegex(AssertionError, "audited site or sealed CORE"):
                witness.modules()
            path.write_bytes(raw)
        crt = api.paths[1]
        alias = self.root / "hardlink.dll"; os.link(crt, alias)
        with self.assertRaisesRegex(AssertionError, "ordinary"):
            witness.modules()
        alias.unlink()
        extra = payload / "site/unlisted.dll"; extra.write_bytes(b"new")
        api.paths.append(extra)
        with self.assertRaisesRegex(AssertionError, "host or foreign"):
            witness.modules()
        api.paths.pop()
        self.assertEqual(witness.modules()["module_count"], 6)

    def test_module_buffer_bounds_and_every_stock_settlement_requirement_stay_strict(self):
        fixture = self.process_fixture()
        payload, admission, owner, api, bundle = fixture
        witness = self.witness(fixture); self.addCleanup(witness.close)
        for needed in (0, 1, 4097 * ctypes.sizeof(wintypes.HMODULE)):
            api.needed_override = needed
            with self.subTest(needed=needed), self.assertRaisesRegex(AssertionError, "module inventory"):
                witness.modules()
        api.needed_override = None
        api.enumerate_ok = False
        with self.assertRaisesRegex(AssertionError, "module inventory"):
            witness.modules()
        api.enumerate_ok = True
        with self.assertRaisesRegex(AssertionError, "not become signaled"):
            witness.settlement()
        api.state = 0
        owner._carr_family_quiescent, owner._job, owner.returncode = True, None, 0
        owner._process.hProcess, owner._process.hThread = None, None
        mutations = [
            (owner, "_carr_family_quiescent", False), (owner, "_job", 1),
            (owner, "_members", {303: 7012}), (owner, "_verified_members", {303}),
            (owner, "returncode", None), (owner._process, "hProcess", 1),
            (owner._process, "hThread", 1)]
        for obj, name, value in mutations:
            original = getattr(obj, name); setattr(obj, name, value)
            with self.subTest(field=name), self.assertRaisesRegex(AssertionError, "complete Job"):
                witness.settlement()
            setattr(obj, name, original)
        self.assertTrue(witness.settlement()["job_handle_closed"])

    def test_witness_close_failure_retains_handle_for_retry_without_foreign_termination(self):
        fixture = self.process_fixture()
        api = fixture[3]
        witness = self.witness(fixture)
        api.close_ok = False
        with self.assertRaisesRegex(AssertionError, "witness handle"):
            witness.close()
        self.assertEqual(witness.handle, 7001)
        api.close_ok = True
        witness.close()
        self.assertIsNone(witness.handle)
        self.assertEqual(api.closed, [7001, 7001])
        self.assertEqual(fixture[2]._job, 9001)
        self.assertIsNone(fixture[2].returncode)

    def test_real_windows_api_binding_assigns_pointer_safe_signatures_without_loading_a_dll(self):
        class Function:
            pass
        names = ("OpenProcess", "CloseHandle", "IsProcessInJob", "WaitForSingleObject",
                 "QueryFullProcessImageNameW", "K32EnumProcessModulesEx",
                 "K32GetModuleFileNameExW", "GetSystemDirectoryW")
        kernel = SimpleNamespace(**{name: Function() for name in names})
        opened = []
        def loader(name, *, use_last_error):
            opened.append((name, use_last_error))
            return kernel
        with patch.object(session.ctypes, "WinDLL", loader, create=True):
            self.assertIs(session.windows_api(), kernel)
        self.assertEqual(opened, [("kernel32", True)])
        self.assertEqual(kernel.OpenProcess.argtypes, [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD])
        self.assertIs(kernel.OpenProcess.restype, wintypes.HANDLE)
        self.assertEqual(kernel.IsProcessInJob.argtypes,
                         [wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)])
        self.assertEqual(kernel.K32EnumProcessModulesEx.argtypes,
                         [wintypes.HANDLE, ctypes.POINTER(wintypes.HMODULE), wintypes.DWORD,
                          ctypes.POINTER(wintypes.DWORD), wintypes.DWORD])
        self.assertIs(kernel.WaitForSingleObject.restype, wintypes.DWORD)
        self.assertEqual(kernel.CloseHandle.argtypes, [wintypes.HANDLE])
        self.assertIs(kernel.CloseHandle.restype, wintypes.BOOL)


if __name__ == "__main__":
    unittest.main()
