"""Consequential runtime admission controls; no model weights or inference."""
import copy
from contextlib import ExitStack, contextmanager
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[2]
PATH = ROOT / "scripts/qualification/madlad7/prepare_madlad7_runtime.py"
SPEC = importlib.util.spec_from_file_location("madlad7_runtime_under_test", PATH)
runtime = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runtime)


def pin(raw):
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def wheel_bytes(name, version, *, nested=True, wrong_record=False, foreign=False):
    distribution = name.replace("-", "_") + "-" + version + ".dist-info"
    if foreign:
        distribution = "foreign-1.dist-info"
    requirement = "Requires-Dist: numpy\nRequires-Dist: pyyaml<7,>=5.3\n" if name == "ctranslate2" else ""
    files = {
        name + "/__init__.py": b"# finite source fixture\n",
        distribution + "/METADATA": (
            "Metadata-Version: 2.1\nName: " + name + "\nVersion: " + version
            + "\nRequires-Python: >=3.9\n" + requirement + "\n").encode(),
        distribution + "/WHEEL": b"Wheel-Version: 1.0\nRoot-Is-Purelib: false\nTag: cp311-cp311-win_amd64\n",
    }
    if nested:
        for item in ("METADATA", "WHEEL", "RECORD"):
            files[name + "/_vendor/nested-1.dist-info/" + item] = ("ordinary nested " + item).encode()
    import base64
    record = "".join(path + ",sha256=" + base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).decode().rstrip("=")
        + "," + str(len(raw)) + "\n" for path, raw in files.items())
    files[distribution + "/RECORD"] = (record + distribution + "/RECORD,,\n").encode()
    if wrong_record:
        files[name + "/_vendor/nested-1.dist-info/RECORD"] += b"tamper"
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path, raw in files.items():
            archive.writestr(path, raw)
    return stream.getvalue()


def fixture_wheels(root, *, altered=None):
    root.mkdir()
    result = []
    for original in runtime.WHEELS:
        options = altered.get(original["name"], {}) if altered else {}
        raw = wheel_bytes(original["name"], original["version"], **options)
        row = {**original, **pin(raw)}
        (root / row["filename"]).write_bytes(raw)
        result.append(row)
    return result


class Response:
    def __init__(self, raw=b"abc", status=200, headers=None, chunks=None):
        self.raw, self.status = raw, status
        self.headers = {"Content-Length": str(len(raw))} if headers is None else headers
        self.chunks = list(chunks) if chunks is not None else [raw, b""]
        self.closed = False

    def getheader(self, name, default=None):
        return self.headers.get(name, default)

    def read1(self, size):
        chunk = self.chunks.pop(0)
        return chunk

    def close(self):
        self.closed = True


class Connection:
    queue = []
    calls = []
    instances = []

    def __init__(self, host, port, **kwargs):
        self.host, self.port, self.closed = host, port, False
        self.__class__.instances.append(self)

    def request(self, method, path, headers):
        self.__class__.calls.append((self.host, self.port, method, path, dict(headers)))

    def getresponse(self):
        return self.__class__.queue.pop(0)

    def close(self):
        self.closed = True


class CommitFunction:
    def __init__(self, name, value, calls):
        self.name, self.value, self.calls = name, value, calls

    def __call__(self, *args):
        self.calls.append((self.name, args))
        if isinstance(self.value, BaseException):
            raise self.value
        return self.value


def capacity_state(commit=None):
    return {"available_physical_bytes": runtime.MODEL_FILES["model.bin"]["bytes"] + 3 * runtime.GIB,
        "available_commit_bytes": runtime.COMMIT_ADMISSION_BYTES if commit is None else commit,
        "total_physical_bytes": 16 * runtime.GIB, "total_commit_bytes": 64 * runtime.GIB,
        "logical_processors": 2}


@contextmanager
def commit_controls(states, *, allocated=0x123400, released=True,
                    elapsed=1.0, process_effect=None, disk_values=None, times=None):
    calls = []
    kernel = types.SimpleNamespace(
        VirtualAlloc=CommitFunction("allocate", allocated, calls),
        VirtualFree=CommitFunction("release", released, calls))
    memories = iter(states)
    processes = iter(process_effect) if process_effect is not None else None
    disks = iter(disk_values) if disk_values is not None else None
    default_process = {"private_commit_bytes": 123, "peak_pagefile_bytes": 456,
        "working_set_bytes": 789, "peak_working_set_bytes": 987}
    def observe(kind, values, default=None):
        calls.append((kind, ()))
        value = next(values) if values is not None else default
        if isinstance(value, BaseException):
            raise value
        return copy.deepcopy(value)
    with ExitStack() as stack:
        stack.enter_context(patch.object(runtime, "memory", side_effect=lambda: observe("memory", memories)))
        stack.enter_context(patch.object(runtime, "process_memory",
            side_effect=lambda: observe("process", processes, default_process)))
        dll = stack.enter_context(patch.object(runtime.ctypes, "WinDLL", return_value=kernel))
        stack.enter_context(patch.object(runtime.ctypes, "set_last_error"))
        stack.enter_context(patch.object(runtime.ctypes, "get_last_error", return_value=1455))
        stack.enter_context(patch.object(runtime.time, "monotonic",
            side_effect=times if times is not None else [100.0, 100.0 + elapsed]))
        stack.enter_context(patch.object(runtime, "COMMIT_PROBE_ALLOCATED", False))
        stack.enter_context(patch.object(runtime.shutil, "disk_usage", side_effect=lambda _:
            types.SimpleNamespace(free=next(disks) if disks is not None else 100 * runtime.GIB)))
        yield types.SimpleNamespace(calls=calls, kernel=kernel, dll=dll)


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        Connection.queue, Connection.calls, Connection.instances = [], [], []

    def tearDown(self):
        self.tmp.cleanup()

    def network(self, responses, row=None):
        Connection.queue = list(responses)
        selected = {**runtime.WHEELS[0], **pin(b"abc")} if row is None else row
        target = self.root / "download.bin"
        with patch.object(runtime.http.client, "HTTPSConnection", Connection), \
                patch.object(runtime.shutil, "disk_usage", return_value=types.SimpleNamespace(free=100 * runtime.GIB)):
            result = runtime.fetch(selected, target, runtime.time.monotonic() + 10)
        return result, target

    def test_real_minimal_environment_native_architecture_and_preflight_refusal_detail(self):
        # Exact54f75 environment construction: no architecture hints or tokens.
        system = Path(os.environ["SystemRoot"]).resolve(strict=True)
        base = Path(sys.base_prefix).resolve(strict=True)
        environment = {
            "SystemRoot": str(system), "WINDIR": str(system),
            "COMSPEC": str(system / "System32/cmd.exe"),
            "PATH": os.pathsep.join(map(str, (base, base / "DLLs", system / "System32", system))),
            "TEMP": str(self.root), "TMP": str(self.root),
            "OMP_NUM_THREADS": "2", "MKL_NUM_THREADS": "2", "OPENBLAS_NUM_THREADS": "2",
        }
        if "SystemDrive" in os.environ:
            environment["SystemDrive"] = os.environ["SystemDrive"]
        self.assertNotIn("PROCESSOR_ARCHITECTURE", environment)
        self.assertNotIn("PROCESSOR_ARCHITEW6432", environment)
        code = (
            "import importlib.util,json,platform,sys\n"
            "spec=importlib.util.spec_from_file_location('actual_architecture_child',sys.argv[1])\n"
            "module=importlib.util.module_from_spec(spec)\n"
            "spec.loader.exec_module(module)\n"
            "value={'legacy_machine':platform.machine(),'host':module.host()}\n"
            "print(json.dumps(value,sort_keys=True))\n")
        command = [sys.executable, "-I", "-S", "-B", "-X", "utf8"]
        result = subprocess.run(command + ["-c", code, str(PATH)],
            env=environment, cwd=self.root, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15, check=False)
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", errors="replace"))
        self.assertLessEqual(len(result.stdout), 8192)
        self.assertEqual(result.stderr, b"")
        value = json.loads(result.stdout)
        self.assertEqual(value["legacy_machine"], "")
        self.assertEqual(value["host"]["machine"], "AMD64")
        self.assertEqual(value["host"]["native_architecture"], {
            "api": "IsWow64Process2", "process_machine": 0,
            "native_machine": 0x8664, "machine": "AMD64"})
        self.assertEqual(value["host"]["executable_sha256"],
                         hashlib.sha256(Path(sys.executable).read_bytes()).hexdigest())
        # The real CLI must retain a fixed pretry phase/class without path text.
        private = self.root / "private-qualification-input-must-not-be-printed.json"
        result = subprocess.run(command + [str(PATH), "--root", str(self.root / "new-runtime"),
            "--metadata", str(private), "--evidence", str(self.root)],
            env=environment, cwd=self.root, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15, check=False)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b"")
        refusal = result.stderr.decode("utf-8").strip()
        prefix = "MADLAD7 runtime preparation refused: "
        self.assertTrue(refusal.startswith(prefix))
        self.assertEqual(json.loads(refusal[len(prefix):]),
                         {"phase": "metadata", "error_type": "FileNotFoundError"})
        self.assertNotIn(str(private), refusal)
        self.assertNotIn(private.name, refusal)
        self.assertFalse((self.root / "new-runtime").exists())
        # Consequential native failures cannot be rescued by environment hints.
        class Function:
            def __init__(self, call):
                self.call = call
            def __call__(self, *args):
                return self.call(*args)
        for success, process_machine, native_machine in (
                (False, 0, 0), (True, 0x14c, 0x8664),
                (True, 0, 0xaa64), (True, 0x8664, 0x8664)):
            with self.subTest(success=success, process=process_machine, native=native_machine):
                def observe(handle, process, native):
                    self.assertEqual(handle, -1)
                    process._obj.value, native._obj.value = process_machine, native_machine
                    return success
                kernel = types.SimpleNamespace(
                    GetCurrentProcess=Function(lambda: -1),
                    IsWow64Process2=Function(observe))
                with patch.object(runtime.ctypes, "WinDLL", return_value=kernel), \
                        patch.dict(os.environ, {"PROCESSOR_ARCHITECTURE": "AMD64",
                                                "PROCESSOR_ARCHITEW6432": "AMD64"}):
                    with self.assertRaises(ValueError):
                        runtime.native_architecture()

    def test_exact_auditor_source_and_fixed_model_contract(self):
        auditor = runtime.auditor()
        self.assertTrue(callable(auditor.audit_archive))
        self.assertEqual(runtime.MODEL_FILES["model.bin"], {
            "bytes": 8312279065, "sha256": "028675a47ec8a287161d24c01a62796595124d48e9972eacba4b08150ef09ba5"})
        self.assertEqual(set(runtime.MODEL_FILES), {"model.bin", "spiece.model", "config.json",
                                                   "shared_vocabulary.json", "README.md"})
        self.assertEqual(runtime.VERSIONS, {"ctranslate2": "4.9.1", "numpy": "2.4.6",
                                          "pyyaml": "6.0.4", "sentencepiece": "0.2.3"})
        self.assertEqual(runtime.RUNTIME["compute_type"], "int8_float32")

    def test_actual_four_wheel_crc_record_and_nested_owner(self):
        folder = self.root / "wheels"
        rows = fixture_wheels(folder)
        with patch.object(runtime, "WHEELS", rows):
            api, expected, report = runtime.audited_wheels(folder, "3.11.9")
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(len(report["wheels"]), 4)
        self.assertEqual(len(report["dependency_closure"]["active_dependencies"]), 2)
        for name in runtime.VERSIONS:
            self.assertIn(name + "/_vendor/nested-1.dist-info/RECORD", expected)
        self.assertEqual(report["totals"]["members"], len(expected))

    def test_nested_record_tamper_and_foreign_owner_are_refused(self):
        for options in ({"wrong_record": True}, {"foreign": True}):
            with self.subTest(options=options):
                folder = self.root / ("wheels" + str(len(list(self.root.iterdir()))))
                rows = fixture_wheels(folder, altered={"ctranslate2": options})
                with patch.object(runtime, "WHEELS", rows), self.assertRaises((ValueError, RuntimeError)):
                    runtime.audited_wheels(folder, "3.11.9")

    def test_raw_nul_member_name_is_refused_before_donor(self):
        folder = self.root / "wheels"
        rows = fixture_wheels(folder)
        row = rows[0]
        path = folder / row["filename"]
        raw = path.read_bytes()
        old = (row["name"] + "/__init__.py").encode()
        new = old[:2] + b"\0" + old[3:]
        self.assertEqual(raw.count(old), 2)
        changed = raw.replace(old, new)
        path.write_bytes(changed)
        rows[0] = {**row, **pin(changed)}
        with patch.object(runtime, "WHEELS", rows), self.assertRaisesRegex(ValueError, "raw ZIP"):
            runtime.audited_wheels(folder, "3.11.9")

    def test_dependency_grammar_tags_and_missing_provider_fail_closed(self):
        folder = self.root / "wheels"
        rows = fixture_wheels(folder)
        with patch.object(runtime, "WHEELS", rows):
            _, _, report = runtime.audited_wheels(folder, "3.11.9")
        self.assertTrue(runtime.satisfies("6.0.4", ">=5.3,<7"))
        for spec in (">=7", ">=5; python_version>'3'", "[extra]", " @ https://example.test/a",
                     "~=6", "!=5", ">=x"):
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                runtime.satisfies("6.0.4", spec)
        for change in ("setuptools", "marker", "tag", "python"):
            audits = copy.deepcopy(report["wheels"])
            if change == "setuptools":
                audits[0]["requires_dist"].append("setuptools")
            elif change == "marker":
                audits[0]["requires_dist"].append("numpy; sys_platform=='win32'")
            elif change == "tag":
                audits[0]["wheel_tags"] = ["cp312-cp312-win_amd64"]
            else:
                audits[0]["requires_python"] = ">=3.12"
            with self.subTest(change=change), self.assertRaises(ValueError):
                runtime.closure(audits, "3.11.9")

    def test_exact_extraction_reaudit_tamper_and_extra_file(self):
        folder = self.root / "wheels"
        rows = fixture_wheels(folder)
        with patch.object(runtime, "WHEELS", rows):
            api, expected, report = runtime.audited_wheels(folder, "3.11.9")
        site = self.root / "site"
        measured = runtime.extract_site(folder, site, expected, api)
        self.assertEqual(set(measured), set(expected))
        target = site / next(iter(expected))
        original = target.read_bytes()
        target.write_bytes(original + b"tamper")
        with self.assertRaises(RuntimeError):
            api.audit_target_tree(site, expected)
        target.write_bytes(original)
        (site / "unexpected.txt").write_bytes(b"extra")
        with self.assertRaises(RuntimeError):
            api.audit_target_tree(site, expected)

    def test_fresh_capacity_checks_physical_commit_cpu_and_disk(self):
        base = capacity_state()
        with commit_controls([base]) as control:
            measured = runtime.capacity(self.root, downloading=True)
            control.dll.assert_not_called()
        self.assertTrue(measured["memory_estimate_is_not_actual_peak"])
        self.assertEqual(measured["commit_admission_bytes"], 28 * runtime.GIB)
        # Below-threshold commit is covered by the allocation/refusal controls;
        # these original physical/CPU/disk failures must stop before any probe.
        for field in ("available_physical_bytes", "logical_processors"):
            changed = dict(base)
            changed[field] = 1
            with self.subTest(field=field), commit_controls([changed]) as control:
                with self.assertRaises(ValueError):
                    runtime.capacity(self.root, downloading=False)
                control.dll.assert_not_called()
        with commit_controls([base], disk_values=[1]) as control:
            with self.assertRaises(ValueError):
                runtime.capacity(self.root, downloading=True)
            control.dll.assert_not_called()

    def test_exact_https_redirect_whole_hash_and_closed_connections(self):
        first = Response(status=302, headers={"Location": "https://us.aws.cdn.hf.co/fixed?signature=private"})
        second = Response()
        result, target = self.network([first, second])
        self.assertEqual(target.read_bytes(), b"abc")
        self.assertEqual(result["sha256"], hashlib.sha256(b"abc").hexdigest())
        self.assertEqual(result["final_host"], "us.aws.cdn.hf.co")
        self.assertTrue(first.closed and second.closed)
        self.assertTrue(all(item.closed for item in Connection.instances))
        self.assertEqual(len(Connection.calls), 2)
        self.assertTrue(all(item[2] == "GET" and "Authorization" not in item[4] for item in Connection.calls))
        self.assertNotIn("signature", json.dumps(result))

    def test_http_status_framing_tamper_and_foreign_redirect_refuse(self):
        cases = [Response(status=403), Response(headers={"Content-Length": "2"}),
                 Response(headers={"Content-Length": "3", "Content-Encoding": "gzip"}),
                 Response(headers={"Content-Length": "3", "Content-Range": "bytes 0-2/4"}),
                 Response(headers={"Content-Length": "3", "Transfer-Encoding": "chunked"}),
                 Response(raw=b"bad"),
                 Response(status=302, headers={"Location": "https://foreign.test/fixed"})]
        for response in cases:
            with self.subTest(headers=response.headers, status=response.status), self.assertRaises(RuntimeError):
                self.network([response])
            self.assertFalse((self.root / "download.bin").exists())
            self.assertTrue(response.closed)
            self.assertTrue(all(item.closed for item in Connection.instances))

    def test_download_deadline_overrun_and_existing_output_preserved(self):
        target = self.root / "download.bin"
        target.write_bytes(b"old")
        with self.assertRaises(ValueError):
            runtime.fetch(runtime.WHEELS[0], target, runtime.time.monotonic() + 10)
        self.assertEqual(target.read_bytes(), b"old")
        target.unlink()
        with patch.object(runtime.time, "monotonic", return_value=10), self.assertRaises(RuntimeError):
            runtime.fetch(runtime.WHEELS[0], target, 9)
        self.assertFalse(target.exists())
        with self.assertRaises(RuntimeError):
            self.network([Response(chunks=[b"abcd", b""])])
        self.assertFalse(target.exists())
        for url in ("http://huggingface.co/file", "https://huggingface.co/unknown",
                    "https://user@huggingface.co/file"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                runtime.allowed(url, first=True)

    def test_real_windows_held_input_blocks_write_and_replace(self):
        self.assertEqual(os.name, "nt", "this gate must run on native Windows")
        path = self.root / "held.bin"
        path.write_bytes(b"original")
        replacement = self.root / "replacement.bin"
        replacement.write_bytes(b"new")
        with runtime.held_reader(path) as stream:
            self.assertEqual(runtime.digest_stream(stream, 8), hashlib.sha256(b"original").hexdigest())
            with self.assertRaises(PermissionError):
                path.write_bytes(b"changed")
            with self.assertRaises(PermissionError):
                os.replace(replacement, path)
            self.assertEqual(path.read_bytes(), b"original")
        os.replace(replacement, path)
        self.assertEqual(path.read_bytes(), b"new")

    def test_real_hardlinked_input_and_exclusive_evidence_refusal(self):
        path, alias = self.root / "one.bin", self.root / "two.bin"
        path.write_bytes(b"input")
        os.link(path, alias)
        with self.assertRaises(ValueError):
            runtime.plain(path)
        alias.unlink()
        with runtime.held_reader(path):
            pass
        destination = self.root / "evidence.json"
        runtime.write_new(destination, {"value": 1})
        before = destination.read_bytes()
        with self.assertRaises(FileExistsError):
            runtime.write_new(destination, {"value": 2})
        self.assertEqual(destination.read_bytes(), before)
        with self.assertRaises(ValueError):
            runtime.write_new(self.root / "oversized.json", {"x": "many"}, limit=2)
        self.assertFalse((self.root / "oversized.json").exists())

    def test_native_image_admission_uses_actual_shipped_paths_and_refuses_foreign(self):
        base, site, system = self.root / "python", self.root / "runtime", self.root / "system32"
        for folder in (base, site, system):
            folder.mkdir()
        files = {}
        for name in ("site/ctranslate2/_ext.cp311-win_amd64.pyd",
                     "site/sentencepiece/_sentencepiece.cp311-win_amd64.pyd"):
            path = site / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(name.encode())
            files[name] = pin(name.encode())
        os_image = system / "kernel32.dll"
        os_image.write_bytes(b"finite OS image")
        paths = [str(site / name) for name in files] + [str(os_image)]
        with patch.object(runtime.sys, "base_prefix", str(base)), \
                patch.object(runtime, "system_directory", return_value=system), \
                patch.object(runtime, "module_paths", return_value=paths), ExitStack() as stack:
            measured = runtime.native_inventory(site, files, stack, {})
        self.assertEqual([row["scope"] for row in measured],
                         ["AUDITED_TARGET_SITE", "AUDITED_TARGET_SITE", "WINDOWS_SYSTEM32"])
        foreign = self.root / "host-vs.dll"
        foreign.write_bytes(b"not admitted")
        with patch.object(runtime.sys, "base_prefix", str(base)), \
                patch.object(runtime, "system_directory", return_value=system), \
                patch.object(runtime, "module_paths", return_value=paths + [str(foreign)]), \
                ExitStack() as stack, self.assertRaises(ValueError):
            runtime.native_inventory(site, files, stack, {})

    def context(self, *, body_error=False, unload_error=False):
        root = self.root / ("runtime" + str(len(list(self.root.iterdir()))))
        root.mkdir()
        payload = root / "input.bin"
        payload.write_bytes(b"held content")
        expected = {"input.bin": pin(b"held content")}
        identity = {"scope": "finite actual-held-file fixture"}
        translator = types.SimpleNamespace(device="cpu", compute_type="int8_float32",
            num_translators=1, model_is_loaded=True, num_queued_batches=0, num_active_batches=0)
        def unload():
            if unload_error:
                raise OSError("finite unload failure")
            translator.model_is_loaded = False
        translator.unload_model = unload
        calls = []
        def create(*args, **kwargs):
            calls.append((args, kwargs))
            return translator
        sp = types.SimpleNamespace(load=lambda path: True, get_piece_size=lambda: 256000,
            unk_id=lambda: 0, eos_id=lambda: 2, piece_to_id=lambda piece: {"<2en>": 38, "<2uk>": 148}[piece])
        modules = {
            "numpy": types.SimpleNamespace(__version__="2.4.6"),
            "yaml": types.SimpleNamespace(__version__="6.0.4"),
            "sentencepiece": types.SimpleNamespace(__version__="0.2.3", SentencePieceProcessor=lambda: sp),
            "ctranslate2": types.SimpleNamespace(__version__="4.9.1", Translator=create,
                get_supported_compute_types=lambda device: {"int8_float32"}),
        }
        evidence = self.root / (root.name + "-evidence")
        old_path = list(runtime.sys.path)
        with patch.object(runtime, "host", return_value=identity), \
                patch.object(runtime, "manifest", return_value=({}, expected)), \
                patch.object(runtime, "capacity", return_value={"measured": True}), \
                patch.object(runtime, "isolated_site"), \
                patch.object(runtime, "imported_identity", return_value={"versions": runtime.VERSIONS}), \
                patch.object(runtime, "native_inventory", return_value=[]), \
                patch.object(runtime, "process_memory", return_value={"peak_working_set_bytes": 1}), \
                patch.object(runtime, "memory", return_value={"available_physical_bytes": 1}), \
                patch.dict(runtime.sys.modules, modules):
            try:
                with runtime.admitted_runtime(root, "a" * 64, threads=2, evidence=evidence) as (tokenizer, engine, admitted):
                    self.assertIs(tokenizer, sp)
                    self.assertIs(engine, translator)
                    self.assertEqual(admitted["runtime"], runtime.RUNTIME)
                    self.assertEqual(admitted["manifest_sha256"], "a" * 64)
                    with self.assertRaises(PermissionError):
                        payload.write_bytes(b"changed")
                    if body_error:
                        raise InterruptedError("finite diagnostic cancellation")
            finally:
                self.assertEqual(runtime.sys.path, old_path)
        return root, evidence, translator, calls

    def test_context_yields_exact_runtime_and_audits_held_bytes_after_unload(self):
        root, evidence, translator, calls = self.context()
        self.assertEqual(calls[0][1], {"device": "cpu", "compute_type": "int8_float32",
                                      "intra_threads": 2, "inter_threads": 1})
        self.assertFalse(translator.model_is_loaded)
        after = runtime.decode((evidence / "runtime-after.json").read_bytes())
        self.assertEqual(after["status"], "PASS_INPUTS_AND_NATIVE_IDLE")
        self.assertTrue(after["held_input_after_audit"] and after["diagnostic_returned"])
        self.assertEqual(after["native_pending_before_unload"], {"queued": 0, "active": 0})
        (root / "input.bin").write_bytes(b"unlocked")

    def test_context_original_failure_retained_after_real_handle_audit(self):
        with self.assertRaises(InterruptedError):
            self.context(body_error=True)
        evidence = next(path for path in self.root.iterdir() if path.name.endswith("-evidence"))
        after = runtime.decode((evidence / "runtime-after.json").read_bytes())
        self.assertEqual(after["diagnostic_error_type"], "InterruptedError")
        self.assertFalse(after["diagnostic_returned"])
        self.assertTrue(after["held_input_after_audit"] and after["model_unloaded"])
        root = next(path for path in self.root.iterdir() if not path.name.endswith("-evidence"))
        (root / "input.bin").write_bytes(b"unlocked")

    def test_context_unload_failure_cannot_publish_after_pass(self):
        with self.assertRaises(OSError):
            self.context(unload_error=True)
        evidence = next(path for path in self.root.iterdir() if path.name.endswith("-evidence"))
        self.assertFalse((evidence / "runtime-after.json").exists())
        failed = runtime.decode((evidence / "runtime-after-failure.json").read_bytes())
        self.assertEqual(failed["status"], "FAIL")
        root = next(path for path in self.root.iterdir() if not path.name.endswith("-evidence"))
        (root / "input.bin").write_bytes(b"unlocked")

    def test_measured_four_wheel_metadata_keeps_unselected_sentencepiece_extras_inactive(self):
        # Exact metadata projection from original 2ed22eed045c9eabc93d799e22e6f722bfc235fe.
        # Every wheel had already passed its complete byte, CRC and RECORD admission.
        audits = json.loads(r'''
[
  {
    "name": "ctranslate2",
    "version": "4.9.1",
    "wheel_version": "1.0",
    "root_is_purelib": "false",
    "wheel_tags": [
      "cp311-cp311-win_amd64"
    ],
    "requires_python": ">=3.9",
    "requires_dist": [
      "numpy",
      "pyyaml<7,>=5.3"
    ]
  },
  {
    "name": "numpy",
    "version": "2.4.6",
    "wheel_version": "1.0",
    "root_is_purelib": "false",
    "wheel_tags": [
      "cp311-cp311-win_amd64"
    ],
    "requires_python": ">=3.11",
    "requires_dist": []
  },
  {
    "name": "pyyaml",
    "version": "6.0.4",
    "wheel_version": "1.0",
    "root_is_purelib": "false",
    "wheel_tags": [
      "cp311-cp311-win_amd64"
    ],
    "requires_python": ">=3.10",
    "requires_dist": []
  },
  {
    "name": "sentencepiece",
    "version": "0.2.3",
    "wheel_version": "1.0",
    "root_is_purelib": "false",
    "wheel_tags": [
      "cp311-cp311-win_amd64"
    ],
    "requires_python": ">=3.10",
    "requires_dist": [
      "numpy; extra == \"numpy\"",
      "protobuf; extra == \"protobuf\"",
      "pytest; extra == \"test\"",
      "numpy; extra == \"test\"",
      "protobuf; extra == \"test\""
    ]
  }
]
''')
        report = runtime.closure(audits, "3.11.9")
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["selected_extras"], [])
        self.assertFalse(report["optional_or_host_dependencies_used"])
        self.assertEqual(report["active_dependencies"], [
            {"distribution": "ctranslate2", "requirement": "numpy",
             "selected": "numpy", "version": "2.4.6"},
            {"distribution": "ctranslate2", "requirement": "pyyaml<7,>=5.3",
             "selected": "pyyaml", "version": "6.0.4"},
        ])
        inactive = report["inactive_optional_requirements"]
        self.assertEqual([row["requirement"] for row in inactive], audits[3]["requires_dist"])
        self.assertEqual([(row["distribution"], row["name"], row["extra"], row["active"])
                          for row in inactive], [
            ("sentencepiece", "numpy", "numpy", False),
            ("sentencepiece", "protobuf", "protobuf", False),
            ("sentencepiece", "pytest", "test", False),
            ("sentencepiece", "numpy", "test", False),
            ("sentencepiece", "protobuf", "test", False),
        ])
        self.assertEqual(set(runtime.VERSIONS), {"ctranslate2", "numpy", "pyyaml", "sentencepiece"})
        # No other marker, extra, source URL or active missing provider is admitted.
        refused = (
            'numpy; extra == "unrequested"',
            'numpy; extra != "numpy"',
            'numpy; extra == "numpy" or python_version >= "3"',
            'numpy; sys_platform == "win32"',
            'numpy; extra == "numpy" ',
            "numpy[numpy]", "protobuf", "pytest",
            "numpy @ https://example.test/numpy.whl",
        )
        for item in refused:
            changed = copy.deepcopy(audits)
            changed[3]["requires_dist"].append(item)
            with self.subTest(requirement=item), self.assertRaises(ValueError):
                runtime.closure(changed, "3.11.9")
        changed = copy.deepcopy(audits)
        changed[0]["requires_dist"].append(audits[3]["requires_dist"][0])
        with self.assertRaises(ValueError):
            runtime.closure(changed, "3.11.9")
        changed = copy.deepcopy(audits)
        changed[3]["requires_dist"].append(changed[3]["requires_dist"][0])
        with self.assertRaises(ValueError):
            runtime.closure(changed, "3.11.9")
        changed = copy.deepcopy(audits)
        changed[0]["requires_dist"][1] = "pyyaml>=7"
        with self.assertRaises(ValueError):
            runtime.closure(changed, "3.11.9")
        with self.assertRaises(ValueError):
            runtime.closure(audits, "3.9.9")

    def test_commit_boundary_skips_allocation_and_retains_json_native_receipt(self):
        for extra in (0, 1):
            target = self.root / ("capacity-skip-" + str(extra) + ".json")
            with commit_controls([capacity_state(runtime.COMMIT_ADMISSION_BYTES + extra)]) as control:
                measured = runtime.capacity(self.root, downloading=False, evidence=target)
                control.dll.assert_not_called()
                self.assertFalse(any(name in ("allocate", "release") for name, _ in control.calls))
            report = json.loads(target.read_bytes())
            self.assertEqual(report["status"], "PASS")
            self.assertEqual(report["admission"], measured)
            self.assertEqual(report["commit_probe"]["status"], "NOT_NEEDED")
            self.assertFalse(report["commit_probe"]["allocation_attempted"])
            self.assertIsNone(report["commit_probe"]["released"])
            self.assertFalse(measured["process_peak_includes_capacity_probe"])
            self.assertEqual(measured["historical_v1_peak_process_commit_bytes"], 26313523200)
            self.assertEqual(measured["historical_v1_peak_working_set_bytes"], 14366752768)
            self.assertTrue(measured["commit_admission_is_not_a_peak_guarantee"])

    def test_commit_probe_exact_win32_arguments_release_before_json_and_sticky_peak_scope(self):
        low, held, released = capacity_state(1), capacity_state(0), capacity_state()
        target = self.root / "capacity-probed.json"
        actual_write = runtime.write_new
        with commit_controls([low, held, released, released],
                             times=[100.0, 101.0, 102.0, 103.0]) as control:
            def write(path, value, **kwargs):
                control.calls.append(("write", ()))
                return actual_write(path, value, **kwargs)
            with patch.object(runtime, "write_new", side_effect=write):
                measured = runtime.capacity(self.root, downloading=False, evidence=target)
            self.assertEqual([name for name, _ in control.calls],
                ["memory", "process", "allocate", "memory", "process",
                 "release", "memory", "process", "write"])
            self.assertEqual([args for name, args in control.calls if name == "allocate"],
                             [(None, 28 * runtime.GIB, 0x3000, 0x04)])
            self.assertEqual([args for name, args in control.calls if name == "release"],
                             [(0x123400, 0, 0x8000)])
            self.assertEqual(control.kernel.VirtualAlloc.argtypes,
                [runtime.ctypes.c_void_p, runtime.ctypes.c_size_t,
                 runtime.wintypes.DWORD, runtime.wintypes.DWORD])
            self.assertIs(control.kernel.VirtualAlloc.restype, runtime.ctypes.c_void_p)
            self.assertEqual(control.kernel.VirtualFree.argtypes,
                [runtime.ctypes.c_void_p, runtime.ctypes.c_size_t, runtime.wintypes.DWORD])
            self.assertIs(control.kernel.VirtualFree.restype, runtime.wintypes.BOOL)
            # A later skipped probe in this same process cannot erase the peak qualifier.
            later = runtime.capacity(self.root, downloading=False)
            self.assertEqual(later["commit_probe"]["status"], "NOT_NEEDED")
            self.assertTrue(later["process_peak_includes_capacity_probe"])
            self.assertEqual(sum(name == "allocate" for name, _ in control.calls), 1)
        report = json.loads(target.read_bytes())
        self.assertEqual(report["admission"], measured)
        probe = report["commit_probe"]
        self.assertEqual(probe["status"], "PASS_RELEASED")
        self.assertTrue(probe["allocation_succeeded"] and probe["release_succeeded"])
        self.assertEqual(probe["before"]["global"], low)
        self.assertEqual(probe["held"]["global"], held)
        self.assertEqual(probe["released"]["global"], released)
        self.assertEqual(probe["released"], probe["after_attempt"])
        self.assertEqual(probe["elapsed_seconds"], 1.0)
        self.assertFalse(probe["pages_touched"] or probe["system_settings_changed"])
        self.assertTrue(measured["process_peak_includes_capacity_probe"])
        serialized = target.read_text("ascii")
        self.assertNotIn(str(0x123400), serialized)
        self.assertNotIn(str(self.root), serialized)

    def test_commit_probe_failure_and_cancellation_preserve_primary_and_always_attempt_release(self):
        process = {"private_commit_bytes": 1}
        for label in ("allocation_null", "allocation_error", "held_error", "held_cancel",
                      "release_false", "primary_and_release", "after_error"):
            primary = (KeyboardInterrupt("private cancellation text") if label == "held_cancel"
                else RuntimeError("private exception text"))
            low, held, high = capacity_state(1), capacity_state(0), capacity_state()
            allocated = 0 if label == "allocation_null" else (
                primary if label == "allocation_error" else 0x123400)
            release = label not in ("release_false", "primary_and_release")
            states = ([low, high] if label in ("allocation_null", "allocation_error")
                else [low, held, primary if label == "after_error" else high])
            effects = ([process, primary, process]
                if label in ("held_error", "held_cancel", "primary_and_release") else None)
            target = self.root / ("capacity-" + label + ".json")
            with self.subTest(label=label), commit_controls(states, allocated=allocated,
                    released=release, process_effect=effects) as control:
                with self.assertRaises(BaseException) as caught:
                    runtime.capacity(self.root, downloading=False, evidence=target)
                if label not in ("allocation_null", "release_false"):
                    self.assertIs(caught.exception, primary)
                else:
                    self.assertIsInstance(caught.exception, ValueError)
                expected_frees = 0 if label in ("allocation_null", "allocation_error") else 1
                self.assertEqual(sum(name == "release" for name, _ in control.calls), expected_frees)
            report = json.loads(target.read_bytes())
            self.assertEqual(report["status"], "FAIL")
            probe = report["commit_probe"]
            self.assertEqual(probe["status"], "FAIL")
            self.assertEqual(probe["release_attempted"], bool(expected_frees))
            if label == "allocation_null":
                self.assertEqual(probe["allocation_error_code"], 1455)
            if not release:
                self.assertEqual(probe["release_error_code"], 1455)
                self.assertEqual(probe["release_error_type"], "ValueError")
                self.assertIsNone(probe["released"])
            if label == "primary_and_release":
                self.assertEqual(probe["primary_error_type"], "RuntimeError")
            self.assertNotIn("private exception text", target.read_text("ascii"))
            self.assertNotIn("private cancellation text", target.read_text("ascii"))

    def test_commit_probe_postrelease_deadline_capacity_and_fresh_disk_bounds(self):
        for label in ("exact", "elapsed", "commit", "physical", "disk"):
            final = capacity_state()
            if label == "commit":
                final["available_commit_bytes"] -= 1
            if label == "physical":
                final["available_physical_bytes"] -= 1
            target = self.root / ("capacity-bound-" + label + ".json")
            with self.subTest(label=label), commit_controls(
                    [capacity_state(1), capacity_state(0), final],
                    elapsed=60.001 if label == "elapsed" else 60.0,
                    disk_values=[100 * runtime.GIB, 1] if label == "disk" else None) as control:
                if label == "exact":
                    measured = runtime.capacity(self.root, downloading=False, evidence=target)
                    self.assertEqual(measured["available_commit_bytes"], 28 * runtime.GIB)
                else:
                    with self.assertRaises(ValueError):
                        runtime.capacity(self.root, downloading=False, evidence=target)
                self.assertEqual(sum(name == "release" for name, _ in control.calls), 1)
            report = json.loads(target.read_bytes())
            self.assertEqual(report["status"], "PASS" if label == "exact" else "FAIL")
            self.assertTrue(report["commit_probe"]["release_succeeded"])
            self.assertIsNotNone(report["commit_probe"]["released"])

    def test_capacity_evidence_collision_never_replaces_file_or_masks_primary_cancellation(self):
        target = self.root / "existing-capacity.json"
        target.write_bytes(b"foreign evidence")
        with commit_controls([capacity_state()]):
            with self.assertRaises(FileExistsError):
                runtime.capacity(self.root, downloading=False, evidence=target)
        self.assertEqual(target.read_bytes(), b"foreign evidence")
        cancel = KeyboardInterrupt("not for retained evidence")
        with commit_controls([capacity_state(1), capacity_state(0), capacity_state()],
                process_effect=[{}, cancel, {}]) as control:
            with self.assertRaises(KeyboardInterrupt) as caught:
                runtime.capacity(self.root, downloading=False, evidence=target)
            self.assertIs(caught.exception, cancel)
            self.assertEqual(sum(name == "release" for name, _ in control.calls), 1)
        self.assertEqual(target.read_bytes(), b"foreign evidence")
        self.assertEqual(cancel.__notes__, ["capacity evidence retention failed: FileExistsError"])

    def test_real_windows_commit_release_abi_with_small_finite_allocation(self):
        # Exercise the real ABI with64KiB only; this is not a28GiB/model-capacity claim.
        initial = runtime.memory()
        initial["available_commit_bytes"] = 0
        record = {}
        with patch.object(runtime, "COMMIT_ADMISSION_BYTES", 64 * 1024), \
                patch.object(runtime, "COMMIT_PROBE_ALLOCATED", False):
            after = runtime._admit_commit(initial, record)
            self.assertTrue(runtime.COMMIT_PROBE_ALLOCATED)
        self.assertEqual(record["allocation_bytes"], 64 * 1024)
        self.assertEqual(record["status"], "PASS_RELEASED")
        self.assertTrue(record["allocation_succeeded"] and record["release_succeeded"])
        self.assertGreaterEqual(after["available_commit_bytes"], 64 * 1024)
        self.assertGreater(record["held"]["process"]["private_commit_bytes"], 0)
        self.assertGreater(record["released"]["process"]["private_commit_bytes"], 0)
        self.assertFalse(record["pages_touched"] or record["system_settings_changed"])



if __name__ == "__main__":
    unittest.main(verbosity=2)
