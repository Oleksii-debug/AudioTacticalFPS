"""Bounded two-postimage source composition; no actual neural execution."""
import hashlib
import importlib
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = ROOT / "plan3-review/carr-library"
sys.path[:0] = [str(ROOT / "plan3-test-deps"), str(BASE / "src"), str(BASE / "scripts")]
inventory = json.loads((HERE / "identities.json").read_text())

def blob(path):
    raw = Path(path).read_bytes()
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()

for row in inventory["exact_dependency_reads"]:
    qualified = ROOT / "plan3-review" / row["path"]
    assert blob(qualified) == row["qualified_sha"], row["path"]
    if not row["unchanged"]:
        assert blob(HERE / Path(row["path"]).name) == row["receiver_sha"], row["path"]

def overlay(name, path):
    parent, leaf = name.rsplit(".", 1)
    package = importlib.import_module(parent)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    setattr(package, leaf, module)
    assert Path(module.__file__).resolve() == path.resolve()

# Only the two exact changed postimages are overlaid; every other module is
# explicitly the frozen qualification source. This is not a full receiver test.
overlay("carr_library.native_file_metadata", HERE / "native_file_metadata.py")
overlay("carr_library.audio.production", HERE / "production.py")
import filelock
assert filelock.__version__ == "4.2.4", filelock.__version__
module = importlib.import_module("test_acestep_multiscene_qualification")
suite = unittest.defaultTestLoader.loadTestsFromModule(module)
assert suite.countTestCases() == 8
temp_root = ROOT / "plan3-audit/receiver-2001-test-temp"
temp_root.mkdir(exist_ok=True)
assert shutil.disk_usage(temp_root).free >= 400 * 1024**2, "Insufficient shared temporary disk space"
tempfile.tempdir = str(temp_root)
started = time.monotonic()
result = unittest.TextTestRunner(verbosity=2).run(suite)
receipt = {
    "scope": "Two receiver postimages on frozen qualification dependencies",
    "qualified_source": inventory["qualified_source"],
    "receiver_postimages_from": inventory["observed_receiver"],
    "files": [r for r in inventory["exact_dependency_reads"] if not r["unchanged"]],
    "tests": result.testsRun,
    "failures": len(result.failures),
    "errors": len(result.errors),
    "skipped": len(result.skipped),
    "status": "PASS" if result.wasSuccessful() and not result.skipped else "FAIL",
    "elapsed_seconds": time.monotonic() - started,
    "filelock_version": filelock.__version__,
    "actual_ffmpeg": True,
    "actual_neural_execution": "NOT_RUN: synthetic worker response in source fixture",
    "network_model_and_negative_admission": "NOT_QUALIFIED by this source rehearsal",
    "full_receiver_source_and_native_acceptance": "NOT_RUN",
    "old_completed_run_key_equal_to_new_revision": "NOT_CLAIMED",
}
(HERE / "source-compatibility-result.json").write_text(json.dumps(receipt, indent=2) + "\n")
assert not list(temp_root.iterdir()), "Source test left its temporary project behind"
temp_root.rmdir()
print(json.dumps(receipt, indent=2))
raise SystemExit(0 if receipt["status"] == "PASS" else 1)
