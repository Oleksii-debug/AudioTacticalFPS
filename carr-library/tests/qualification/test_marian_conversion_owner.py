"""The original real owned-process family contract on the Marian controller."""
import importlib.util
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(os.environ["MARIAN_PREPARATION_ROOT"]).resolve(strict=True)
spec = importlib.util.spec_from_file_location("_marian_owner_contract", ROOT / "own_marian_conversion.py")
owner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(owner)


class OwnerContracts(unittest.TestCase):
    def test_owner_source_imports_no_runtime_or_model_packages(self):
        self.assertFalse({"torch", "numpy", "transformers", "ctranslate2", "sentencepiece"}
                         & set(sys.modules))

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



if __name__ == "__main__":
    unittest.main()
