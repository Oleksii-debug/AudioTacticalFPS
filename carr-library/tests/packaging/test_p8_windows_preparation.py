"""Inert preparation boundaries and fault-injected publication; no model calls."""
import ctypes
from hashlib import sha256
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import tempfile
from time import monotonic
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import urllib.error
import zipfile

from carr_library.audio import windows_job

ROOT = Path(__file__).absolute().parents[2]
spec = importlib.util.spec_from_file_location("p8_windows_setup_under_test",
    ROOT / "packaging/prepare_p8_windows.py")
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


class Body(io.BytesIO):
    status = 200
    def __init__(self, raw, headers=None):
        super().__init__(raw)
        self.headers = {} if headers is None else headers
    def geturl(self):
        return "https://huggingface.co/fixed-body"


class PreparationControls(unittest.TestCase):
    def row(self, raw=b"fixed"):
        return {"url": "https://huggingface.co/fixed-body", "bytes": len(raw),
                "maximum_bytes": len(raw), "sha256": sha256(raw).hexdigest()}

    def acquisition(self, raw=b"fixed", *, row=None, headers=None, maximum_total=100):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        destination = Path(temporary.name) / "original"
        record, budget = {}, {"bytes": 0}
        response = Body(raw, headers)
        def first(url, hosts, deadline, target):
            target["requests_started"] += 1
            return response
        with patch.object(setup, "public_response", side_effect=first) as opened:
            try:
                setup.download(row or self.row(), destination, monotonic() + 5,
                               record, budget, maximum_total)
            finally:
                self.assertEqual(opened.call_count, 1)
        return destination, record, budget

    def test_fixed_plan_is_inert_and_api_response_bytes_are_not_refetched(self):
        with patch.object(setup, "public_response", side_effect=AssertionError("network")), \
                patch.object(windows_job, "JobProcess", side_effect=AssertionError("process")):
            result = setup.plan()
        self.assertEqual(result["status"], "INERT_PLAN")
        self.assertEqual(result["network_requests"], 0)
        self.assertEqual(result["model_calls"], 0)
        self.assertEqual(len(result["metadata"]), 9)
        self.assertTrue(all("/api/" not in row["url"] for row in result["metadata"]))
        self.assertEqual(sum(r["bytes"] for r in result["metadata"]), 31921)
        self.assertEqual(result["output"]["total_bytes"], 1075455672)

    def test_changed_lock_is_rejected_before_import_or_network(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "lock.json"
            path.write_bytes(b'{"changed":true}\n')
            with patch.object(setup, "LOCK_PATH", path), self.assertRaises(setup.PreparationError):
                setup.load_lock()

    def test_duplicate_nonfinite_and_invalid_utf8_metadata_are_rejected(self):
        for raw in (b'{"x":1,"x":2}', b'{"x":NaN}', b'"\xff"'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                setup.decode(raw)

    def test_one_exact_body_is_preserved_and_verified(self):
        path, record, budget = self.acquisition()
        self.assertEqual(path.read_bytes(), b"fixed")
        self.assertEqual(record["status"], "VERIFIED")
        self.assertEqual(record["requests_started"], 1)
        self.assertEqual(budget["bytes"], 5)

    def test_size_hash_encoding_and_aggregate_errors_do_not_retry(self):
        cases = [
            {"raw": b"short", "row": self.row(b"longer")},
            {"raw": b"wrong", "row": self.row()},
            {"raw": b"too-long", "row": self.row()},
            {"headers": {"Content-Encoding": "gzip"}},
            {"headers": {"Content-Length": "999"}},
            {"headers": {"Content-Length": "4"}},
            {"maximum_total": 4},
        ]
        for case in cases:
            with self.subTest(case=case), self.assertRaises(setup.PreparationError):
                self.acquisition(**case)

    def test_failed_hash_retains_exact_partial_and_first_error(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "original"
            record = {}
            response = Body(b"wrong")
            with patch.object(setup, "public_response", return_value=response):
                with self.assertRaises(setup.PreparationError):
                    setup.download(self.row(), path, monotonic() + 5, record, {"bytes": 0}, 10)
            self.assertFalse(path.exists())
            self.assertEqual(path.with_name("original.partial").read_bytes(), b"wrong")
            self.assertEqual(record["status"], "ERROR")
            self.assertEqual(record["sha256"], sha256(b"wrong").hexdigest())

    def test_existing_original_and_partial_are_never_replaced(self):
        for name in ("original", "original.partial"):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temporary:
                path = Path(temporary) / "original"
                old = Path(temporary) / name
                old.write_bytes(b"first")
                with patch.object(setup, "public_response", side_effect=AssertionError("network")):
                    with self.assertRaises(setup.PreparationError):
                        setup.download(self.row(), path, monotonic() + 5, {}, {"bytes": 0}, 10)
                self.assertEqual(old.read_bytes(), b"first")

    def test_fixed_git_identity_is_checked_in_addition_to_sha256(self):
        row = self.row()
        row["git_blob"] = "0" * 40
        with self.assertRaises(setup.PreparationError):
            self.acquisition(row=row)

    def test_url_userinfo_plaintext_foreign_host_and_fragment_are_rejected(self):
        for url in ("http://huggingface.co/x", "https://user:secret@huggingface.co/x",
                    "https://evil.example/x", "https://huggingface.co:444/x",
                    "https://huggingface.co/x#fragment"):
            with self.subTest(url=url), self.assertRaises(setup.PreparationError):
                setup.checked_url(url, setup.MODEL_HOSTS)

    def test_foreign_redirect_is_rejected_before_second_get(self):
        class Redirect:
            calls = 0
            def open(self, request, timeout):
                self.calls += 1
                raise urllib.error.HTTPError(request.full_url, 302, "redirect",
                    {"Location": "https://evil.example/body"}, None)
        opener = Redirect()
        with self.assertRaises(setup.PreparationError):
            setup.public_response("https://huggingface.co/fixed", setup.MODEL_HOSTS,
                                  monotonic() + 5, {"requests_started": 0, "redirects": []}, opener)
        self.assertEqual(opener.calls, 1)

    def test_redirect_chain_is_finite_and_sends_no_credentials(self):
        class Redirect:
            calls = 0
            def open(self, request, timeout):
                self.calls += 1
                headers = {k.casefold(): v for k, v in request.header_items()}
                if "authorization" in headers or "cookie" in headers:
                    raise AssertionError("credentials")
                raise urllib.error.HTTPError(request.full_url, 302, "redirect",
                    {"Location": "/next"}, None)
        opener = Redirect()
        with self.assertRaises(setup.PreparationError):
            setup.public_response("https://huggingface.co/fixed", setup.MODEL_HOSTS,
                                  monotonic() + 5, {"requests_started": 0, "redirects": []}, opener)
        self.assertEqual(opener.calls, 6)

    def wheel(self, names, *, link=False):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "inert.whl"
        with zipfile.ZipFile(path, "w") as archive:
            for name in names:
                item = zipfile.ZipInfo(name)
                # Preserve the deliberately raw name on Windows and POSIX.
                item.filename = item.orig_filename = name
                item.create_system = 3
                item.external_attr = (stat.S_IFLNK | 0o777) << 16 if link else (stat.S_IFREG | 0o600) << 16
                archive.writestr(item, b"tiny")
        return path

    def test_reader_wheel_raw_names_and_windows_collisions_fail_closed(self):
        cases = [["../escape"], ["/absolute"], ["bad\\name"], ["zero\0suffix"],
                 ["trailing. "], ["CON.txt"], ["colon:name"], ["same.py", "SAME.py"]]
        for names in cases:
            with self.subTest(names=names), self.assertRaises(setup.PreparationError):
                setup.wheel_inventory(self.wheel(names), maximum_members=20, maximum_expanded=100)

    def test_reader_wheel_link_member_and_expansion_bounds_fail_closed(self):
        for path, members, expanded in ((self.wheel(["link"], link=True), 10, 100),
                                        (self.wheel(["a", "b"]), 1, 100),
                                        (self.wheel(["a"]), 10, 3)):
            with self.subTest(path=path), self.assertRaises(setup.PreparationError):
                setup.wheel_inventory(path, maximum_members=members, maximum_expanded=expanded)

    def test_reader_wheel_inventory_retains_all_member_sizes_and_crc(self):
        result = setup.wheel_inventory(self.wheel(["pkg/a.py", "pkg/b.py"]),
                                       maximum_members=10, maximum_expanded=100)
        self.assertEqual((result["members"], result["expanded_bytes"]), (2, 8))
        self.assertEqual([r["name"] for r in result["entries"]], ["pkg/a.py", "pkg/b.py"])
        self.assertTrue(all(len(r["crc32"]) == 8 for r in result["entries"]))

    def synthetic_resource(self, root):
        rows = []
        for name, raw in (("model_no_yes.onnx", b"tiny-graph"), ("tokenizer.json", b"tiny-tokenizer")):
            (root / name).write_bytes(raw)
            rows.append({"local": name, "bytes": len(raw), "maximum_bytes": len(raw),
                         "sha256": sha256(raw).hexdigest()})
        return {"output": {"files": rows, "total_bytes": sum(r["bytes"] for r in rows)}}

    def test_admission_requires_exact_two_file_inventory_and_each_hash(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            lock = self.synthetic_resource(root)
            self.assertEqual(set(setup.admit_resource(root, lock, monotonic() + 5)),
                             {"model_no_yes.onnx", "tokenizer.json"})
            (root / "extra").write_bytes(b"x")
            with self.assertRaises(setup.PreparationError):
                setup.admit_resource(root, lock, monotonic() + 5)
            (root / "extra").unlink()
            (root / "model_no_yes.onnx").write_bytes(b"other-data")
            with self.assertRaises(setup.PreparationError):
                setup.admit_resource(root, lock, monotonic() + 5)

    def test_resource_deadline_rejects_before_admission(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            lock = self.synthetic_resource(root)
            with self.assertRaises(setup.PreparationError):
                setup.admit_resource(root, lock, monotonic() - 1)

    def test_helper_environment_strips_case_variant_proxy_and_python_settings(self):
        original = {"SYSTEMROOT": r"C:\Windows", "Path": "untrusted",
                    "HTTP_PROXY": "http://secret", "PYTHONPATH": "untrusted",
                    "pip_index_url": "https://secret", "HF_TOKEN": "secret"}
        with patch.dict(os.environ, original, clear=True):
            # On POSIX this is an inert mapping test, so use a native absolute root.
            os.environ["SYSTEMROOT"] = str(Path(tempfile.gettempdir()).absolute())
            before = dict(os.environ)
            result = setup.clean_environment(Path(tempfile.gettempdir()).absolute())
            self.assertEqual(dict(os.environ), before)
        folded = {k.casefold() for k in result}
        self.assertFalse(folded & {"http_proxy", "pythonpath", "pip_index_url", "hf_token"})
        self.assertEqual(result["PIP_NO_INDEX"], "1")
        self.assertEqual(result["OMP_NUM_THREADS"], "2")

    def test_relative_traversal_and_existing_destination_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            for candidate in (Path("relative"), Path(temporary) / ".." / "elsewhere", Path(temporary)):
                with self.subTest(candidate=candidate), self.assertRaises(setup.PreparationError):
                    setup.external_new(candidate)

    def test_cleanup_is_two_bounded_attempts_and_does_not_erase_first_error(self):
        class Owner:
            calls = 0
            def close(self):
                self.calls += 1
                raise RuntimeError("still running")
        owner = Owner()
        report = {"first_error": {"type": "OriginalFailure"}}
        self.assertFalse(setup.bounded_close(owner, report))
        self.assertEqual(owner.calls, 2)
        self.assertEqual(report["cleanup"]["status"], "UNCONFIRMED")
        self.assertEqual(report["first_error"], {"type": "OriginalFailure"})

    def test_cleanup_first_failure_then_confirmation_is_recorded(self):
        class Owner:
            calls = 0
            def close(self):
                self.calls += 1
                if self.calls == 1:
                    raise RuntimeError("still draining")
                return True
        report = {}
        self.assertTrue(setup.bounded_close(Owner(), report))
        self.assertEqual([r["confirmed"] for r in report["cleanup"]["attempts"]], [False, True])

    def test_error_receipt_does_not_echo_signed_transport_urls(self):
        error = urllib.error.URLError("https://host/private?token=secret")
        result = setup.safe_error(error)
        self.assertEqual(result, {"type": "URLError"})
        self.assertNotIn("secret", json.dumps(result))

    def test_failed_checkpoint_preserves_previous_receipt(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "receipt.json"
            setup.checkpoint(path, {"first": True})
            first = path.read_bytes()
            with patch.object(setup.os, "replace", side_effect=OSError("disk")):
                with self.assertRaises(OSError):
                    setup.checkpoint(path, {"first": False})
            self.assertEqual(path.read_bytes(), first)
            self.assertTrue(path.with_name("receipt.json.next").exists())

    def parent_attempt(self, *, child_exit=0, child_error=None, cleanup_failure=False,
                       cleanup_interrupt=False, changed_source=False):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name)
        output, evidence = folder / "pair", folder / "evidence"
        lock, _ = setup.load_lock()
        lock = json.loads(json.dumps(lock))
        for row, raw in zip(lock["output"]["files"], (b"tiny-graph", b"tiny-tokenizer")):
            row.update(bytes=len(raw), maximum_bytes=len(raw), sha256=sha256(raw).hexdigest())
        lock["output"]["total_bytes"] = 24
        original = {"source": {"sha256": "original"}}
        calls = {"sources": 0, "close": 0}
        def inventory(*args):
            calls["sources"] += 1
            return {"source": {"sha256": "changed"}} if changed_source and calls["sources"] > 1 else original
        class FakeOwnedWorker:
            def __init__(self, args, **options):
                request = json.loads((evidence / "worker-request.json").read_text(encoding="utf-8"))
                stage = Path(request["stage"])
                for row, raw in zip(lock["output"]["files"], (b"tiny-graph", b"tiny-tokenizer")):
                    (stage / row["local"]).write_bytes(raw)
                receipt = {"execution_status": "COMPLETE" if child_exit == 0 else "ERROR",
                           "first_error": child_error, "source_unchanged": True}
                setup.checkpoint(evidence / "worker-receipt.json", receipt)
                self.pid, self.returncode = 123, child_exit
                self.resource_limits = {"job_memory_limit_bytes": options["memory_limit_bytes"],
                                        "cpu_count": options["cpu_count"]}
            def poll(self):
                return self.returncode
            def close(self):
                calls["close"] += 1
                if cleanup_interrupt and calls["close"] == 1:
                    raise KeyboardInterrupt("Ctrl+C during owned-process cleanup")
                if cleanup_failure:
                    raise RuntimeError("not quiet")
                return True
        with patch.object(setup, "windows_python"), patch.object(setup, "load_lock", return_value=(lock, b"{}")), \
                patch.object(setup, "source_inventory", side_effect=inventory), \
                patch.object(setup, "clean_environment", return_value={}), \
                patch.object(setup.shutil, "disk_usage", return_value=SimpleNamespace(free=10 * 1024**3)), \
                patch.object(windows_job, "JobProcess", FakeOwnedWorker):
            report = setup.prepare(output, evidence, accepted=True)
        return output, evidence, report, calls

    def test_confirmed_worker_and_exact_bytes_publish_once(self):
        output, evidence, report, calls = self.parent_attempt()
        self.assertTrue(output.exists())
        self.assertTrue(report["published"])
        self.assertEqual(report["execution_status"], "COMPLETE")
        self.assertEqual(calls["close"], 1)
        self.assertEqual(report["quality_acceptance"], "NOT_ASSESSED")
        self.assertFalse(report["production_activation"])

    def test_original_worker_failure_preserves_stage_and_never_publishes(self):
        error = {"stage": "fixed_acquisition", "type": "PreparationError", "message": "original"}
        output, evidence, report, calls = self.parent_attempt(child_exit=2, child_error=error)
        self.assertFalse(output.exists())
        self.assertFalse(report["published"])
        self.assertEqual(report["first_error"], error)
        self.assertEqual(Path(report["private_stage"]).joinpath("model_no_yes.onnx").read_bytes(), b"tiny-graph")
        self.assertEqual(calls["close"], 1)

    def test_unconfirmed_cleanup_prevents_publication_after_successful_worker(self):
        output, evidence, report, calls = self.parent_attempt(cleanup_failure=True)
        self.assertFalse(output.exists())
        self.assertFalse(report["published"])
        self.assertEqual(calls["close"], 2)
        self.assertEqual(report["cleanup"]["status"], "UNCONFIRMED")

    def test_changed_source_prevents_publication_after_successful_worker(self):
        output, evidence, report, calls = self.parent_attempt(changed_source=True)
        self.assertFalse(output.exists())
        self.assertFalse(report["published"])
        self.assertEqual(report["execution_status"], "ERROR")


    def test_original_worker_error_precedes_secondary_cleanup_failure(self):
        error = {"stage": "exact_graph_transform", "type": "OriginalFailure"}
        output, evidence, report, calls = self.parent_attempt(
            child_exit=2, child_error=error, cleanup_failure=True)
        self.assertEqual(report["first_error"], error)
        self.assertFalse(output.exists())
        self.assertEqual(calls["close"], 2)
        self.assertTrue(report["secondary_errors"])


    def test_cleanup_keyboard_interrupt_then_confirmation_never_publishes(self):
        output, evidence, report, calls = self.parent_attempt(cleanup_interrupt=True)
        self.assertFalse(output.exists())
        self.assertFalse(report["published"])
        self.assertEqual(report["execution_status"], "ERROR")
        self.assertEqual(report["first_error"],
                         {"stage": "worker_cleanup", "type": "KeyboardInterrupt"})
        self.assertEqual(report["cleanup"]["process_control"],
                         {"type": "KeyboardInterrupt"})
        self.assertEqual(report["cleanup"]["status"], "QUIESCENT")
        self.assertEqual(calls["close"], 2)
        saved = json.loads((evidence / "preparation-receipt.json").read_bytes())
        self.assertEqual(saved["execution_status"], "ERROR")
        self.assertFalse(saved["published"])
        self.assertEqual(saved["first_error"], report["first_error"])
        self.assertEqual(saved["cleanup"]["process_control"],
                         {"type": "KeyboardInterrupt"})

    def test_cleanup_keyboard_interrupt_preserves_original_worker_error(self):
        original = {"stage": "exact_graph_transform", "type": "OriginalFailure"}
        output, evidence, report, calls = self.parent_attempt(
            child_exit=2, child_error=original, cleanup_interrupt=True)
        self.assertFalse(output.exists())
        self.assertFalse(report["published"])
        self.assertEqual(report["execution_status"], "ERROR")
        self.assertEqual(report["first_error"], original)
        self.assertIn({"stage": "worker_cleanup", "type": "KeyboardInterrupt"},
                      report["secondary_errors"])
        self.assertEqual(report["cleanup"]["process_control"],
                         {"type": "KeyboardInterrupt"})
        self.assertEqual(report["cleanup"]["status"], "QUIESCENT")
        self.assertEqual(calls["close"], 2)
        saved = json.loads((evidence / "preparation-receipt.json").read_bytes())
        self.assertEqual(saved["first_error"], original)
        self.assertIn({"stage": "worker_cleanup", "type": "KeyboardInterrupt"},
                      saved["secondary_errors"])
        self.assertFalse(saved["published"])


if __name__ == "__main__":
    unittest.main()
