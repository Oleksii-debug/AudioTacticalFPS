"""Private settled-worker diagnostics preserve the real observer and native verdict."""
import hashlib
import importlib.util
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

PATH = Path(__file__).resolve().parents[2]/"scripts/qualify_dev4_owner_pack.py"
spec = importlib.util.spec_from_file_location("dev4_private_native_contract",PATH)
q = importlib.util.module_from_spec(spec)
spec.loader.exec_module(q)


class PrivateNativeCaptureContracts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.path = self.root/"stderr.log"
        self.sink = self.path.open("w+b")
        self.source = tempfile.TemporaryFile()
        self.raw = b"private original path and https://private.invalid/?signature=PRIVATE\nOSError: exact failure\n"
        self.source.write(self.raw)
        self.source.flush()
        self.source.seek(3)
        self.record = {"status":"OBSERVED","family_settled":True,
            "stderr_bytes":len(self.raw),"tail_bytes":len(self.raw),
            "tail_sha256":hashlib.sha256(self.raw).hexdigest(),"terminal_exception":"OSError"}
        self.calls = []
        def original(*args):
            self.calls.append(args)
            return self.record
        self.original = original
        self.observer = SimpleNamespace(worker_diagnostic=original)
        self.process = SimpleNamespace(_carr_family_quiescent=True,poll=lambda:1)
        self.result = {}

    def tearDown(self):
        self.source.close()
        self.sink.close()
        self.tmp.cleanup()

    def invoke(self):
        return self.observer.worker_diagnostic(self.process,self.source,"synthesis","RUNNING",None)

    def test_exact_settled_private_tail_preserves_delegate_result_and_stream_position(self):
        restore = q.install_private_worker_stderr(self.observer,self.result,self.path,self.sink)
        before = dict(self.record)
        try:
            self.assertIs(self.invoke(),self.record)
        finally:
            restore()
        self.assertEqual(self.record,before)
        self.assertEqual(len(self.calls),1)
        self.assertEqual(self.calls[0],(self.process,self.source,"synthesis","RUNNING",None))
        self.assertEqual(self.source.tell(),3)
        self.assertIs(self.observer.worker_diagnostic,self.original)
        self.assertIn(self.raw,self.path.read_bytes())
        self.assertEqual(self.result["private_worker_stderr"],[
            {"status":"RETAINED","bytes":len(self.raw),"sha256":self.record["tail_sha256"]}])

    def test_live_or_unobserved_family_is_not_read_or_retained(self):
        restore = q.install_private_worker_stderr(self.observer,self.result,self.path,self.sink)
        try:
            self.process._carr_family_quiescent = False
            self.assertIs(self.invoke(),self.record)
            self.process._carr_family_quiescent = True
            self.record["status"] = "UNAVAILABLE"
            self.assertIs(self.invoke(),self.record)
        finally:
            restore()
        self.assertEqual(self.source.tell(),3)
        self.assertEqual(self.path.read_bytes(),b"")
        self.assertEqual(self.result["private_worker_stderr"],[])

    def test_mismatched_tail_is_not_written_and_does_not_replace_native_diagnostic(self):
        self.record["tail_sha256"] = "0"*64
        restore = q.install_private_worker_stderr(self.observer,self.result,self.path,self.sink)
        try:
            self.assertIs(self.invoke(),self.record)
        finally:
            restore()
        self.assertEqual(self.path.read_bytes(),b"")
        self.assertEqual(self.source.tell(),3)
        self.assertEqual(self.result["private_worker_stderr"],
                         [{"status":"FAIL","code":"PRIVATE_CAPTURE_FAILED"}])

    def test_destination_substitution_is_refused_before_installing_an_observer(self):
        other = self.root/"public.log"
        other.write_bytes(b"")
        with self.assertRaises(ValueError):
            q.install_private_worker_stderr(self.observer,self.result,other,self.sink)
        self.assertIs(self.observer.worker_diagnostic,self.original)
        self.assertFalse(self.calls)
        self.assertEqual(other.read_bytes(),b"")

    def test_failed_private_write_cannot_replace_original_worker_verdict(self):
        class BrokenSink:
            def fileno(inner):
                return self.sink.fileno()
            def write(inner,value):
                raise OSError("private failure must not escape")
            def flush(inner):
                raise AssertionError("failed write must not flush")
        restore = q.install_private_worker_stderr(self.observer,self.result,self.path,BrokenSink())
        try:
            self.assertIs(self.invoke(),self.record)
        finally:
            restore()
        self.assertEqual(self.path.read_bytes(),b"")
        self.assertEqual(self.record["terminal_exception"],"OSError")
        self.assertEqual(len(self.calls),1)
        self.assertEqual(self.result["private_worker_stderr"][0]["code"],"PRIVATE_CAPTURE_FAILED")

    def test_restore_recovers_original_callback_even_if_current_callback_changed(self):
        restore = q.install_private_worker_stderr(self.observer,self.result,self.path,self.sink)
        self.observer.worker_diagnostic = lambda *args: None
        with self.assertRaises(ValueError):
            restore()
        self.assertIs(self.observer.worker_diagnostic,self.original)


if __name__ == "__main__":
    unittest.main()
