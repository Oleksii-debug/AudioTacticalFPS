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


if __name__ == "__main__":
    unittest.main()
