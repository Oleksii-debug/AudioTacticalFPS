"""Finite source contracts for the new conversion inputs and owned boundary."""
from __future__ import annotations

from argparse import Namespace
import hashlib
import http.client
import importlib.util
import io
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import types
import unittest
import zipfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
HELPERS = ROOT / "scripts/qualification/res09"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, HELPERS / file)
    value = importlib.util.module_from_spec(spec)
    sys.modules[name] = value
    spec.loader.exec_module(value)
    return value


data = load("_q3_test_inputs", "prepare_qwen3_conversion.py")
owner = load("_q3_test_owner", "own_qwen3_conversion.py")
converter = load("_q3_test_converter", "convert_qwen3_offline.py")
METADATA = HELPERS / "qwen3-input-metadata.json"


class Response:
    status = 200
    headers = {"Content-Encoding": "identity"}

    def __init__(self, payload):
        self.stream = io.BytesIO(payload)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.stream.close()

    def read1(self, amount):
        return self.stream.read(amount)


class Opener:
    def __init__(self, payload=None, error=None):
        self.payload, self.error, self.calls = payload, error, []

    def open(self, request, timeout):
        self.calls.append(request)
        if self.error:
            raise self.error
        return Response(self.payload)


class Qwen3ConversionContracts(unittest.TestCase):
    def test_source_imports_do_not_load_runtime_or_model_packages(self):
        self.assertFalse({"torch", "numpy", "transformers", "safetensors", "gguf"} & set(sys.modules))

    def test_exact_official_metadata_and_closed_lock(self):
        value, assets, wheels, lock = data.records(METADATA, data.METADATA_SHA256)
        self.assertEqual(13, len(assets))
        self.assertEqual(8060917568, sum(row["bytes"] for row in assets))
        self.assertEqual(27, len(wheels))
        self.assertEqual(240398003, sum(row["bytes"] for row in wheels))
        self.assertEqual((HELPERS / "qwen3-conversion-wheels.lock").read_bytes(), lock.encode("utf-8"))
        self.assertEqual(data.LOCK_SHA256, hashlib.sha256(lock.encode()).hexdigest())
        self.assertEqual("1.26.4", {row["name"]: row["version"] for row in wheels}["numpy"])

    def test_metadata_refuses_tampering_or_new_digest(self):
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "metadata.json"
            target.write_bytes(METADATA.read_bytes() + b"\n")
            with self.assertRaisesRegex(RuntimeError, "changed"):
                data.records(target, data.METADATA_SHA256)
            with self.assertRaisesRegex(RuntimeError, "exact admitted"):
                data.records(target, hashlib.sha256(target.read_bytes()).hexdigest())

    def test_finite_filenames_and_https_authorities(self):
        for name in ("../model", "a/b", "a\\b", "C:model", ".", "..", ""):
            with self.subTest(name=name), self.assertRaises(RuntimeError):
                data.filename(name)
        for url in ("http://huggingface.co/x", "https://evil.invalid/x",
                    "https://user:password@huggingface.co/x", "https://huggingface.co:444/x",
                    "https://huggingface.co/x#payload"):
            with self.subTest(url=url), self.assertRaises(RuntimeError):
                data.allowed(url)
        self.assertEqual("https://us.aws.cdn.hf.co/x", data.allowed("https://us.aws.cdn.hf.co/x"))

    def test_download_checks_exact_body_and_rehashes_ordinary_bytes(self):
        payload = b"small pinned body"
        row = {"url": "https://huggingface.co/fixed", "bytes": len(payload),
               "sha256": hashlib.sha256(payload).hexdigest()}
        opener = Opener(payload)
        with tempfile.TemporaryDirectory() as temporary, patch.object(data, "build_opener", return_value=opener):
            target = Path(temporary) / "input.bin"
            result = data.fetch(row, target, time.monotonic() + 10)
            self.assertEqual(payload, target.read_bytes())
            self.assertEqual(row["sha256"], result["sha256"])
            self.assertEqual(1, len(opener.calls))
            self.assertNotIn("Authorization", opener.calls[0].headers)

    def test_wrong_size_hash_and_signed_transport_text_cannot_be_admitted(self):
        row = {"url": "https://huggingface.co/fixed", "bytes": 3, "sha256": hashlib.sha256(b"abc").hexdigest()}
        for payload in (b"ab", b"abcd", b"def"):
            with self.subTest(payload=payload), tempfile.TemporaryDirectory() as temporary:
                with patch.object(data, "build_opener", return_value=Opener(payload)), self.assertRaises(RuntimeError):
                    data.fetch(row, Path(temporary) / "input.bin", time.monotonic() + 10)
        with tempfile.TemporaryDirectory() as temporary:
            opener = Opener(error=http.client.InvalidURL("private-signed-query"))
            with patch.object(data, "build_opener", return_value=opener), self.assertRaises(RuntimeError) as caught:
                data.fetch(row, Path(temporary) / "input.bin", time.monotonic() + 10)
            self.assertIn("InvalidURL", str(caught.exception))
            self.assertNotIn("private-signed-query", str(caught.exception))

    def test_late_acquisition_receipt_error_stays_fail(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            receipt = root / "receipt.json"
            argv = ["prepare_qwen3_conversion.py", "acquire", "--metadata", str(METADATA),
                    "--metadata-sha256", data.METADATA_SHA256, "--phase", "wheels",
                    "--output", str(root / "inputs"), "--receipt", str(receipt)]
            usage = data.shutil.disk_usage(root)
            with patch.object(sys, "argv", argv), patch.object(data, "acquire", return_value={"status": "PINNED_INPUTS_ACQUIRED"}):
                with patch.object(data.shutil, "disk_usage", side_effect=[usage, OSError("late disk check")]):
                    with self.assertRaises(OSError):
                        data.main()
            result = json.loads(receipt.read_text())
            self.assertEqual("FAIL", result["status"])
            self.assertEqual("OSError", result["error_type"])
            self.assertEqual("acquire", result["stage"])

    def test_metadata_refusal_is_written_before_any_acquisition(self):
        with tempfile.TemporaryDirectory() as temporary:
            receipt = Path(temporary) / "receipt.json"
            argv = ["prepare_qwen3_conversion.py", "acquire", "--metadata", str(METADATA),
                    "--metadata-sha256", "0" * 64, "--phase", "model", "--output", str(Path(temporary) / "inputs"),
                    "--receipt", str(receipt)]
            with patch.object(sys, "argv", argv), patch.object(data, "acquire") as acquired:
                with self.assertRaises(RuntimeError):
                    data.main()
                acquired.assert_not_called()
            result = json.loads(receipt.read_text())
            self.assertEqual("FAIL", result["status"])
            self.assertEqual("metadata_admission", result["stage"])

    def test_unclosed_installed_environment_is_rejected_before_wheel_reads(self):
        with patch.object(data.distributions, "distributions", return_value=[]):
            with self.assertRaisesRegex(RuntimeError, "exact27"):
                data.audit(Namespace(wheels=Path("/not-opened")), [{"name": "torch", "version": "2.2.1+cpu"}])

    def test_native_owner_settles_child_and_same_session_descendant(self):
        self.assertEqual("linux", sys.platform)
        with tempfile.TemporaryDirectory() as temporary:
            ready = Path(temporary) / "ready"
            child_code = (
                "import pathlib,subprocess,sys,time;"
                "p=subprocess.Popen([sys.executable,'-I','-B','-c',"
                "'import signal,time;signal.signal(signal.SIGTERM,signal.SIG_IGN);time.sleep(60)']);"
                "pathlib.Path(sys.argv[1]).write_text(str(p.pid));time.sleep(60)"
            )
            process = subprocess.Popen([sys.executable, "-I", "-B", "-c", child_code, str(ready)],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            try:
                until = time.monotonic() + 5
                while not ready.exists() and time.monotonic() < until:
                    time.sleep(.02)
                self.assertTrue(ready.exists())
                self.assertEqual(process.pid, os.getpgid(int(ready.read_text())))
                owner.settle(process)
                self.assertIsNotNone(process.poll())
                self.assertFalse(owner.group_alive(process.pid))
            finally:
                if owner.group_alive(process.pid):
                    os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=5)

    def _ordinary_wheel_fixture(self, root, shape="normal"):
        wheel_root = root / "wheels"
        prefix = root / "prefix"
        site = prefix / "lib/python3.12/site-packages"
        wheel_root.mkdir()
        site.mkdir(parents=True)
        rows, distributions = [], []
        nested = "pkg00/_vendor/vendor-9.0.dist-info/RECORD"
        for index in range(27):
            name, version = "pkg" + str(index).zfill(2), "1.0"
            record = name + "-" + version + ".dist-info/RECORD"
            members = {
                name + "/__init__.py": b"ordinary module\n",
                name + "-" + version + ".dist-info/METADATA": ("Name: " + name + "\nVersion: 1.0\n").encode(),
                record: b"generated RECORD excluded from installed comparison\n",
            }
            if index == 0:
                members[nested] = b"vendored,original bytes remain immutable\n"
                if shape == "missing":
                    del members[record]
                elif shape == "foreign":
                    members["alien-1.0.dist-info/RECORD"] = b"foreign distribution\n"
            wheel = wheel_root / (name + "-1.0-py3-none-any.whl")
            with zipfile.ZipFile(wheel, "w") as archive:
                for relative, raw in members.items():
                    archive.writestr(relative, raw)
                    if relative != record and relative != "alien-1.0.dist-info/RECORD":
                        target = site / relative
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(raw)
            rows.append({"name": name, "version": version, "filename": wheel.name,
                         "bytes": wheel.stat().st_size, "sha256": hashlib.sha256(wheel.read_bytes()).hexdigest()})
            distributions.append(Namespace(metadata={"Name": name}, version=version))
        return Namespace(wheels=wheel_root), rows, distributions, prefix, site, nested

    def test_complete27_audit_compares_nested_record_as_ordinary_installed_bytes(self):
        with tempfile.TemporaryDirectory() as temporary:
            args, rows, values, prefix, site, nested = self._ordinary_wheel_fixture(Path(temporary))
            with patch.object(data.distributions, "distributions", return_value=values):
                with patch.object(data.sys, "prefix", str(prefix)), patch.object(data.sysconfig, "get_path", return_value=str(site)):
                    result = data.audit(args, rows)
            self.assertEqual(27, result["wheel_count"])
            self.assertEqual(27, result["original_record_members"])
            matched = [item for item in result["installed_files"] if item["path"].replace("\\", "/").endswith(nested)]
            self.assertEqual(1, len(matched))
            self.assertEqual(hashlib.sha256((site / nested).read_bytes()).hexdigest(), matched[0]["sha256"])

    def test_nested_vendored_record_tampering_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            args, rows, values, prefix, site, nested = self._ordinary_wheel_fixture(Path(temporary))
            original = (site / nested).read_bytes()
            (site / nested).write_bytes(b"V" + original[1:])
            with patch.object(data.distributions, "distributions", return_value=values):
                with patch.object(data.sys, "prefix", str(prefix)), patch.object(data.sysconfig, "get_path", return_value=str(site)):
                    with self.assertRaisesRegex(RuntimeError, "Installed bytes differ"):
                        data.audit(args, rows)

    def test_missing_or_foreign_top_level_record_is_rejected(self):
        for shape in ("missing", "foreign"):
            with self.subTest(shape=shape), tempfile.TemporaryDirectory() as temporary:
                args, rows, values, prefix, site, _ = self._ordinary_wheel_fixture(Path(temporary), shape)
                with patch.object(data.distributions, "distributions", return_value=values):
                    with patch.object(data.sys, "prefix", str(prefix)), patch.object(data.sysconfig, "get_path", return_value=str(site)):
                        with self.assertRaisesRegex(RuntimeError, "top-level RECORD"):
                            data.audit(args, rows)

    def _native_origin_fixture(self, root):
        prefix = root / "prefix"
        package = prefix / "torch"
        package.mkdir(parents=True)
        init = package / "__init__.py"
        init.write_bytes(b"# synthetic package origin\n")
        extension = package / ("_C" + converter.importlib.machinery.EXTENSION_SUFFIXES[0])
        extension.write_bytes(b"synthetic immutable native-origin witness; never imported")
        torch = types.ModuleType("torch")
        torch.__file__ = str(init)
        native = types.ModuleType("torch._C")
        native.__file__ = str(extension)
        native._VariableFunctions = object()
        child = types.ModuleType("torch._C._autograd")
        nested = types.ModuleType("torch._C._autograd.profiler")
        torch._C, native._autograd, child.profiler = native, child, nested
        modules = {"torch": torch, "torch._C": native, child.__name__: child, nested.__name__: nested}
        installed = {path.relative_to(prefix).as_posix(): {"path": path.relative_to(prefix).as_posix(),
                     "bytes": path.stat().st_size, "sha256": data.digest(path)} for path in (init, extension)}
        return prefix, package, modules, installed, child, nested

    def test_registered_native_children_anchor_to_original_extension_bytes(self):
        with tempfile.TemporaryDirectory() as temporary:
            prefix, _, modules, installed, child, nested = self._native_origin_fixture(Path(temporary))
            with patch.object(converter, "sys", Namespace(modules=modules, prefix=str(prefix))):
                direct = converter.native_module_origin(child.__name__, child, prefix, installed, data)
                deep = converter.native_module_origin(nested.__name__, nested, prefix, installed, data)
            self.assertEqual("torch._C", direct["native_extension_parent"])
            self.assertEqual([child.__name__], direct["registered_chain"])
            self.assertEqual([nested.__name__, child.__name__], deep["registered_chain"])
            self.assertEqual(data.digest(Path(direct["path"])), direct["sha256"])

    def test_unbound_nonmodule_nonextension_and_unhashed_native_origins_refuse(self):
        for case in ("unbound", "nonmodule", "nonextension", "outside", "changed"):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                prefix, package, modules, installed, child, _ = self._native_origin_fixture(root)
                selected = child
                if case == "unbound":
                    selected = types.ModuleType(child.__name__)
                    modules[child.__name__] = selected
                elif case == "nonmodule":
                    selected = Namespace()
                elif case == "nonextension":
                    source = package / "ordinary.py"
                    source.write_bytes(b"# ordinary Python cannot own native child modules\n")
                    modules["torch._C"].__file__ = str(source)
                elif case == "outside":
                    outside = root / ("outside" + converter.importlib.machinery.EXTENSION_SUFFIXES[0])
                    outside.write_bytes(b"outside witness")
                    modules["torch._C"].__file__ = str(outside)
                else:
                    installed[next(key for key in installed if "_C." in key)]["sha256"] = "0" * 64
                with patch.object(converter, "sys", Namespace(modules=modules, prefix=str(prefix))):
                    with self.assertRaises(RuntimeError):
                        converter.native_module_origin(child.__name__, selected, prefix, installed, data)

    def test_exact_vf_proxy_requires_python_source_and_native_function_identity(self):
        with tempfile.TemporaryDirectory() as temporary:
            prefix, package, modules, installed, _, _ = self._native_origin_fixture(Path(temporary))
            source = package / "_VF.py"
            source.write_text(
                "class VFModule(types.ModuleType):\n"
                "    def __init__(self, name):\n"
                "        super().__init__(name)\n"
                "        self.vf = torch._C._VariableFunctions\n"
                "    def __getattr__(self, attr):\n"
                "        return getattr(self.vf, attr)\n", encoding="utf-8")
            namespace = {"__name__": "torch._VF", "types": types, "torch": modules["torch"]}
            exec(compile(source.read_bytes(), str(source), "exec"), namespace)
            proxy = namespace["VFModule"]("torch._VF")
            modules["torch._VF"] = modules["torch"]._VF = proxy
            installed["torch/_VF.py"] = {"path": "torch/_VF.py", "bytes": source.stat().st_size, "sha256": data.digest(source)}
            with patch.object(converter, "sys", Namespace(modules=modules, prefix=str(prefix))):
                result = converter.vf_module_origin(proxy, prefix, installed, data)
                self.assertEqual("torch._VF.VFModule", result["python_proxy"])
                self.assertEqual(data.digest(source), result["source"]["sha256"])
                original = proxy.vf
                proxy.vf = object()
                with self.assertRaisesRegex(RuntimeError, "native function owner"):
                    converter.vf_module_origin(proxy, prefix, installed, data)
                proxy.vf = original
                type(proxy).__getattr__ = lambda self, name: None
                with self.assertRaisesRegex(RuntimeError, "method source"):
                    converter.vf_module_origin(proxy, prefix, installed, data)

    def test_ordinary_file_and_namespace_origin_checks_stay_inside_prefix(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            prefix = root / "prefix"
            package = prefix / "numpy"
            package.mkdir(parents=True)
            source = package / "__init__.py"
            source.write_bytes(b"# ordinary fixture\n")
            module = types.ModuleType("numpy")
            module.__file__ = str(source)
            with patch.object(converter, "sys", Namespace(modules={"numpy": module}, prefix=str(prefix))):
                result = converter.origins(root, data, {"installed_files": []})
                self.assertEqual(data.digest(source), result["numpy"]["sha256"])
                del module.__file__
                module.__path__ = [str(package)]
                self.assertEqual([str(package)], converter.origins(root, data, {"installed_files": []})["numpy"]["namespace_paths"])
                module.__path__ = [str(root)]
                with self.assertRaisesRegex(RuntimeError, "namespace"):
                    converter.origins(root, data, {"installed_files": []})

    def test_failed_child_tail_is_bounded_json_not_workflow_commands(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "child.log"
            path.write_bytes(b"A" * 70000 + b"\n::error::not a workflow command\n##[warning]inert\n")
            encoded_tail = owner.failure_tail(path)
            self.assertNotIn("::", encoded_tail)
            self.assertNotIn("##[", encoded_tail)
            result = json.loads(encoded_tail)
            self.assertEqual(path.stat().st_size, result["log_bytes"])
            self.assertLessEqual(len(result["owned_child_log_tail"].encode()), 65536)
            self.assertTrue(result["owned_child_log_tail"].endswith("##[warning]inert\n"))

    def _backend_proxy_fixture(self, root, leaf):
        prefix, package, modules, installed, _, _ = self._native_origin_fixture(root)
        backend_dir = package / "backends"
        backend_dir.mkdir()
        base_source = backend_dir / "__init__.py"
        base_source.write_text(
            "class PropModule(types.ModuleType):\n"
            "    def __init__(self, original, name):\n"
            "        super().__init__(name)\n"
            "        self.m = original\n"
            "    def __getattr__(self, attr):\n"
            "        return self.m.__getattribute__(attr)\n", encoding="utf-8")
        parent = types.ModuleType("torch.backends")
        parent.__file__ = str(base_source)
        vars(parent).update(types=types)
        exec(compile(base_source.read_bytes(), str(base_source), "exec"), vars(parent))
        modules["torch"].backends = parent
        modules["torch.backends"] = parent
        source = backend_dir / leaf / "__init__.py"
        source.parent.mkdir()
        class_name = {"cudnn": "CudnnModule", "mkldnn": "MkldnnModule", "quantized": "QuantizedEngine"}[leaf]
        if leaf == "quantized":
            body = ("class QuantizedEngine(types.ModuleType):\n"
                    "    def __init__(self, original, name):\n"
                    "        super().__init__(name)\n"
                    "        self.m = original\n"
                    "    def __getattr__(self, attr):\n"
                    "        return self.m.__getattribute__(attr)\n")
        else:
            body = ("class " + class_name + "(PropModule):\n"
                    "    def __init__(self, original, name):\n"
                    "        super().__init__(original, name)\n")
        source.write_text(body, encoding="utf-8")
        name = "torch.backends." + leaf
        original = types.ModuleType(name)
        original.__file__ = str(source)
        vars(original).update(types=types, torch=modules["torch"], PropModule=parent.PropModule)
        exec(compile(source.read_bytes(), str(source), "exec"), vars(original))
        proxy = vars(original)[class_name](original, name)
        setattr(parent, leaf, proxy)
        modules[name] = proxy
        for path in (base_source, source):
            key = path.relative_to(prefix).as_posix()
            installed[key] = {"path": key, "bytes": path.stat().st_size, "sha256": data.digest(path)}
        return prefix, modules, installed, proxy, original, source

    def test_all_three_stock_backend_proxy_shapes_bind_wrapped_source_and_native_owner(self):
        for leaf in ("cudnn", "mkldnn", "quantized"):
            with self.subTest(leaf=leaf), tempfile.TemporaryDirectory() as temporary:
                prefix, modules, installed, proxy, original, source = self._backend_proxy_fixture(Path(temporary), leaf)
                with patch.object(converter, "sys", Namespace(modules=modules, prefix=str(prefix))):
                    report = converter.backend_proxy_origin(original.__name__, proxy, prefix, installed, data)
                    self.assertEqual(data.digest(source), report["source"]["sha256"])
                    self.assertEqual(original.__name__, report["wrapped_module"])
                    self.assertEqual(data.digest(Path(modules["torch._C"].__file__)),
                                     report["native_extension"]["sha256"])
                    self.assertEqual(leaf == "quantized", report["shared_proxy_source"] is None)
                    observed = converter.origins(Path(temporary), data, {"installed_files": list(installed.values())})
                    self.assertEqual(report, observed[original.__name__])

    def test_backend_proxy_refuses_unbound_original_class_method_and_native_changes(self):
        for case in ("unbound", "original", "class", "method", "base", "native"):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as temporary:
                prefix, modules, installed, proxy, original, source = self._backend_proxy_fixture(Path(temporary), "cudnn")
                if case == "unbound":
                    modules["torch.backends"].cudnn = types.ModuleType(original.__name__)
                elif case == "original":
                    proxy.m = types.ModuleType(original.__name__)
                elif case == "class":
                    vars(original)["CudnnModule"] = types.ModuleType
                elif case == "method":
                    type(proxy).__init__ = lambda self, *args: None
                elif case == "base":
                    vars(original)["PropModule"] = types.ModuleType
                else:
                    installed[next(key for key in installed if "_C." in key)]["sha256"] = "0" * 64
                with patch.object(converter, "sys", Namespace(modules=modules, prefix=str(prefix))):
                    with self.assertRaises(RuntimeError):
                        converter.backend_proxy_origin(original.__name__, proxy, prefix, installed, data)

    def test_unknown_backend_and_changed_wrapped_source_remain_refused(self):
        with tempfile.TemporaryDirectory() as temporary:
            prefix, modules, installed, proxy, original, source = self._backend_proxy_fixture(Path(temporary), "quantized")
            with patch.object(converter, "sys", Namespace(modules=modules, prefix=str(prefix))):
                with self.assertRaisesRegex(RuntimeError, "Unadmitted backend"):
                    converter.backend_proxy_origin("torch.backends.other", proxy, prefix, installed, data)
                raw = source.read_bytes()
                source.write_bytes(b"#" + raw[1:])
                with self.assertRaisesRegex(RuntimeError, "audited original wheel"):
                    converter.backend_proxy_origin(original.__name__, proxy, prefix, installed, data)



if __name__ == "__main__":
    unittest.main()
