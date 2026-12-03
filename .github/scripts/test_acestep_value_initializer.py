"""Model-free original-initializer and owned-child contracts.

The tiny upstream APIs are explicit inert fixtures. Original worker prefix,
product _binary/_run, native process ownership, audit guard and cleanup are real.
"""
from __future__ import annotations

import argparse
import ast
from contextlib import ExitStack
import hashlib
import importlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

RUNNER_BLOB = "7562f623b9f08fc150e719ced7822ea3959463c1"
HERE = Path(__file__).resolve().parent
RUNNER = HERE / "observe_acestep_loaded_values.py"
raw_runner = RUNNER.read_bytes()
assert hashlib.sha1(b"blob " + str(len(raw_runner)).encode("ascii") + b"\0" + raw_runner).hexdigest() == RUNNER_BLOB
spec = importlib.util.spec_from_file_location("_ace_initializer_contract", RUNNER)
C = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = C
spec.loader.exec_module(C)
PRODUCT_ROOT = None
WORKER = None
PRODUCT_FILES = {
    "audio/music.py": "345515381aa159d3d9c5ba74c7ac9a555742aa77",
    "audio/engines.py": "a38d198d7ff10a3e634f375eab0cac2473bcb174",
    "audio/capture_process.py": "f55ee680c0d1e0924f030c60e1532dcd14670da6",
    "audio/windows_job.py": "64953a31f6949c9f85ff5a2c6426f6126715e473",
}
OBSERVED_CHILDREN = []


class InitializerContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve(strict=True)
        self.engines = importlib.import_module("carr_library.audio.engines")
        self.music = importlib.import_module("carr_library.audio.music")
        self.assertEqual(Path(self.engines.__file__).resolve(), PRODUCT_ROOT / "src/carr_library/audio/engines.py")
        self.assertEqual(Path(self.music.__file__).resolve(), PRODUCT_ROOT / "src/carr_library/audio/music.py")
        self.assertEqual(self.music._ACESTEP_WORKER, WORKER)
        self.assertIs(self.music._run, self.engines._run)

    def fixture(self, ready=True):
        root, stage = self.root / "component", self.root / "stage"
        package = root / "runtime/Lib/site-packages"
        (package / "acestep").mkdir(parents=True)
        stage.mkdir()
        for name in ("acestep-v15-turbo", "vae", "Qwen3-Embedding-0.6B"):
            (root / "checkpoints" / name).mkdir(parents=True)
        files = {
            "torch.py": (
                "seed=threads=None\n"
                "def manual_seed(value):\n    global seed\n    seed=value\n"
                "def set_num_threads(value):\n    global threads\n    threads=value\n"),
            "acestep/__init__.py": "",
            "acestep/model_downloader.py": (
                "from pathlib import Path\n"
                "def check_model_exists(name, checkpoints):\n    return (Path(checkpoints)/name).is_dir()\n"
                "def _check_code_mismatch(name, checkpoints):\n    return False\n"),
            "acestep/inference.py": (
                "def forbidden(*a,**k):\n    raise AssertionError('No generation API may execute')\n"
                "GenerationParams=GenerationConfig=generate_music=forbidden\n"),
            "acestep/handler.py": (
                "import json,pathlib,torch\n"
                "class AceStepHandler:\n"
                "    def initialize_service(self, **kw):\n"
                "        checked=self._ensure_models_present(checkpoint_path=pathlib.Path(kw['project_root'])/'checkpoints',config_path=kw['config_path'],prefer_source='inert-fixture',vae_variant=None)\n"
                "        self._sync_model_code_if_needed(kw['config_path'],pathlib.Path(kw['project_root'])/'checkpoints')\n"
                "        row={'kwargs':kw,'seed':torch.seed,'threads':torch.threads,'offline_presence':checked is None}\n"
                "        pathlib.Path(self._progress_estimates_path).write_bytes((json.dumps(row,sort_keys=True)+'\\n').encode('ascii'))\n"
                "        return 'explicit inert initializer', " + repr(ready) + "\n"),
        }
        for name, text in files.items():
            (package / name).write_bytes(text.encode("ascii"))
        request = {"root": str(root), "stage": str(stage), "package_dir": str(package),
                   "model_name": "acestep-v15-turbo", "device": "cpu", "seed": 42, "threads": 2}
        return root, stage, request

    def run_owned(self, code, stage, data):
        processes, streams, rows, argv_rows = [], [], [], []
        old_start, old_stop = self.engines.start_owned_process, self.engines.stop_owned_process
        def remember(argv, **options):
            process = old_start(argv, **options)
            processes.append(process)
            streams.extend((options["stdin_file"], options["stdout"], options["stderr"]))
            argv_rows.append(tuple(argv))
            return process
        binary = self.engines._binary(Path(sys.executable).resolve(strict=True))
        self.assertIsInstance(binary, Path)
        command = [binary, "-I", "-S", "-B", "-u", "-c", code]
        error, output = None, None
        with patch.object(self.engines, "start_owned_process", remember):
            try:
                with C.observe_owned_launch(self.engines, command, rows):
                    output = self.engines._run(command, data=data, cwd=stage, timeout=15,
                        cancelled=lambda: self.music._stage_budget(stage, lambda: False))
            except BaseException as caught:
                error = caught
            self.assertIs(self.engines.start_owned_process, remember)
            self.assertIs(self.engines.stop_owned_process, old_stop)
        self.assertIs(self.engines.start_owned_process, old_start)
        self.assertEqual(len(processes), 1)
        self.assertEqual(argv_rows, [tuple(str(item) for item in command)])
        process = processes[0]
        self.assertIsNotNone(process.returncode)
        self.assertTrue(getattr(process, "_carr_family_quiescent", False))
        self.assertTrue(all(stream.closed for stream in streams))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["returncode"], process.returncode)
        self.assertTrue(rows[0]["owned_cleanup_completed"])
        self.assertEqual(rows[0]["errors"], [])
        if os.name == "nt":
            self.assertEqual(type(process).__module__ + "." + type(process).__name__,
                             "carr_library.audio.windows_job.JobProcess")
        OBSERVED_CHILDREN.append({
            "returncode": process.returncode, "owner": type(process).__module__ + "." + type(process).__name__,
            "family_quiescent": True, "streams_closed": True, "argv_normalization_observed": True,
            "initialization_scope": "EXPLICIT_INERT_UPSTREAM_APIS", "model_values": "NOT_RUN"})
        return output, error, rows

    def initializer_child(self, ready=True, extra=""):
        root, stage, request = self.fixture(ready)
        code = (
            "import __future__,hashlib,json,pathlib,sys\n"
            "_p=" + repr(str(RUNNER)) + "\n_r=pathlib.Path(_p).read_bytes()\n"
            "assert hashlib.sha1(b'blob '+str(len(_r)).encode('ascii')+b'\\0'+_r).hexdigest()==" + repr(RUNNER_BLOB) + "\n"
            "_n={'__name__':'inert_initializer_test','__file__':_p}\n"
            "exec(compile(_r,_p,'exec',dont_inherit=True),_n)\n"
            "_s=_n['execute_initializer'](" + repr(WORKER) + ")\n"
            + extra +
            "print(json.dumps({'ready':_s['ready'],'generation_names':[k for k in ('params','config','result') if k in _s],"
            "'inherited_annotations':bool(_s['export_pcm16'].__code__.co_flags & __future__.annotations.compiler_flag)},sort_keys=True))\n")
        output, error, rows = self.run_owned(code, stage, json.dumps(request).encode("ascii"))
        return root, stage, request, output, error, rows

    def test_exact_original_and_shift_worker_share_only_one_initialization_prefix(self):
        prefix = C.initializer_source(WORKER)
        original = WORKER.replace("        shift=3.0 if job['model_name'] == 'acestep-v15-turbo' else 1.0,\n", "")
        self.assertEqual(hashlib.sha256(original.encode()).hexdigest(), C.ORIGINAL_WORKER_SHA)
        self.assertEqual(C.initializer_source(original), prefix)
        self.assertEqual(len(prefix.encode()), 7874)
        self.assertEqual(hashlib.sha256(prefix.encode()).hexdigest(), C.PREFIX_SHA)

    def test_modified_worker_and_unreviewed_boundary_refuse(self):
        for changed in (WORKER + "\n", WORKER.replace("seed", "seEd", 1),
                        WORKER.replace("    params = GenerationParams(", "    other = GenerationParams(")):
            with self.subTest(changed=hashlib.sha256(changed.encode()).hexdigest()), self.assertRaises(ValueError):
                C.initializer_source(changed)

    def test_real_isolated_initializer_preserves_exact_original_arguments_and_no_generation(self):
        root, stage, request, output, error, rows = self.initializer_child()
        self.assertIsNone(error)
        self.assertEqual(json.loads(output), {"ready": True, "generation_names": [], "inherited_annotations": False})
        observed = json.loads((stage / "progress-estimates.json").read_bytes())
        self.assertEqual(observed, {
            "kwargs": {"project_root": str(root), "config_path": "acestep-v15-turbo", "device": "cpu",
                       "compile_model": False, "use_mlx_dit": False, "vae_checkpoint": "official"},
            "seed": 42, "threads": 2, "offline_presence": True})
        self.assertEqual(rows[0]["returncode"], 0)

    def test_actual_prefix_code_does_not_inherit_runner_future_flags(self):
        _, _, _, output, error, _ = self.initializer_child()
        self.assertIsNone(error)
        self.assertFalse(json.loads(output)["inherited_annotations"])

    def test_actual_original_ready_failure_and_owned_cleanup_are_preserved(self):
        _, stage, _, output, error, rows = self.initializer_child(ready=False)
        self.assertIsNone(output)
        self.assertIsInstance(error, self.engines.EngineUnavailable)
        self.assertIn("ACE-Step initialization did not succeed", rows[0]["stderr_tail"])
        self.assertTrue((stage / "progress-estimates.json").is_file())

    def test_actual_original_stage_write_guard_remains_after_initialization(self):
        forbidden = self.root / "outside-the-child-stage.txt"
        extra = "pathlib.Path(" + repr(str(forbidden)) + ").write_bytes(b'forbidden')\n"
        _, _, _, output, error, rows = self.initializer_child(extra=extra)
        self.assertIsNone(output)
        self.assertIsInstance(error, self.engines.EngineUnavailable)
        self.assertIn("ACE-Step worker may only write its staging directory", rows[0]["stderr_tail"])
        self.assertFalse(forbidden.exists())

    def test_real_original_nonzero_child_preserves_status_stderr_and_stream_lifetime(self):
        stage = self.root / "ordinary-child"
        stage.mkdir()
        code = "import sys\nsys.stderr.buffer.write(b'actual owned failure\\n')\nraise SystemExit(17)\n"
        output, error, rows = self.run_owned(code, stage, b"")
        self.assertIsNone(output)
        self.assertIsInstance(error, self.engines.EngineUnavailable)
        self.assertEqual(str(error), "Local engine failed with exit code 17.")
        self.assertEqual(rows[0]["returncode"], 17)
        self.assertEqual(rows[0]["stderr_tail"], "actual owned failure\n")

    def test_real_original_stage_budget_accepts_only_callable_cancellation(self):
        stage = self.root / "budget"
        stage.mkdir()
        (stage / "actual.json").write_bytes(b"{}\n")
        self.assertFalse(self.music._stage_budget(stage, lambda: False))
        self.assertTrue(self.music._stage_budget(stage, lambda: True))
        with self.assertRaises(TypeError):
            self.music._stage_budget(stage, None)

    def tiny_reports(self):
        stage = self.root / "report-stage"
        source = stage / ".loaded-values"
        source.mkdir(parents=True)
        rows = {}
        for name in ("value-dit.json", "value-text.json"):
            raw = (json.dumps({"scope": "EXPLICIT_SYNTHETIC_REPORT", "role": name}, sort_keys=True) + "\n").encode("ascii")
            rows[name] = C.write_new(source / name, raw)
        report = {"status": "FAIL", "files": rows, "models": {}, "generation": "NOT_RUN"}
        C.write_json(source / "loaded-values-child.json", report)
        return stage, source, report

    def test_real_small_report_inventory_roundtrip_preserves_exact_bytes(self):
        stage, source, report = self.tiny_reports()
        destination = self.root / "retained"
        actual = C.copy_reports(stage, destination)
        self.assertEqual(actual["status"], "RETAINED")
        self.assertEqual(actual["child"], report)
        self.assertEqual({p.name for p in destination.iterdir()}, {p.name for p in source.iterdir()})
        for path in source.iterdir():
            self.assertEqual((destination / path.name).read_bytes(), path.read_bytes())
        self.assertEqual(actual["child"]["status"], "FAIL")

    def test_corrupted_missing_and_extra_child_files_refuse(self):
        for mode in ("corrupt", "missing", "extra"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temporary:
                original_root, self.root = self.root, Path(temporary).resolve(strict=True)
                try:
                    stage, source, _ = self.tiny_reports()
                    if mode == "corrupt":
                        path = source / "value-dit.json"
                        path.write_bytes(path.read_bytes().replace(b"SYNTHETIC", b"SYNTHEtiC"))
                    elif mode == "missing":
                        (source / "value-text.json").unlink()
                    else:
                        (source / "extra.json").write_bytes(b"{}\n")
                    with self.assertRaises(ValueError):
                        C.copy_reports(stage, self.root / "retained")
                finally:
                    self.root = original_root

    def test_same_size_original_report_mutation_during_copy_is_refused(self):
        stage, source, _ = self.tiny_reports()
        original_write = C.write_new
        changed = False
        def write(path, raw):
            nonlocal changed
            result = original_write(path, raw)
            if not changed:
                changed = True
                target = source / "value-dit.json"
                target.write_bytes(target.read_bytes().replace(b"SYNTHETIC", b"SYNTHEtiC"))
            return result
        with patch.object(C, "write_new", write), self.assertRaisesRegex(ValueError, "changed during retention"):
            C.copy_reports(stage, self.root / "retained")

    def test_byte_identical_child_directory_replacement_during_copy_refuses(self):
        stage, source, _ = self.tiny_reports()
        original_write = C.write_new
        changed = False
        def write(path, raw):
            nonlocal changed
            result = original_write(path, raw)
            if not changed:
                changed = True
                old = source.with_name("original-retained")
                source.rename(old)
                source.mkdir()
                for entry in old.iterdir():
                    (source / entry.name).write_bytes(entry.read_bytes())
            return result
        with patch.object(C, "write_new", write), self.assertRaisesRegex(ValueError, "changed during retention"):
            C.copy_reports(stage, self.root / "retained")


def main():
    global PRODUCT_ROOT, WORKER
    parser = argparse.ArgumentParser()
    parser.add_argument("--product-root", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    C.require(sys.flags.isolated and sys.dont_write_bytecode, "Use the isolated source-test interpreter.")
    PRODUCT_ROOT = C.directory(args.product_root)
    original = {}
    for name, expected in PRODUCT_FILES.items():
        raw = C.read_bytes(PRODUCT_ROOT / "src/carr_library" / name, C.MAX_SOURCE)
        C.require(C.blob(raw) == expected, "The actual original process source changed: " + name)
        original[name] = raw
    tree = ast.parse(original["audio/music.py"])
    values = [node.value.value for node in tree.body if isinstance(node, ast.Assign)
              and any(isinstance(target, ast.Name) and target.id == "_ACESTEP_WORKER" for target in node.targets)
              and isinstance(node.value, ast.Constant)]
    C.require(len(values) == 1, "The actual original worker assignment is ambiguous.")
    WORKER = values[0]
    C.initializer_source(WORKER)
    sys.path.insert(0, str(PRODUCT_ROOT / "src"))
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(InitializerContracts)
    C.require(suite.countTestCases() == 12, "Require all twelve source and actual owned-child contracts.")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    unchanged = (C.read_bytes(RUNNER, C.MAX_SOURCE) == raw_runner
                 and all(C.read_bytes(PRODUCT_ROOT / "src/carr_library" / name, C.MAX_SOURCE) == raw
                         for name, raw in original.items()))
    passed = (result.wasSuccessful() and result.testsRun == 12 and not result.skipped
              and not result.expectedFailures and not result.unexpectedSuccesses and unchanged)
    report = {"schema": "resonance-acestep-initializer-contracts/1", "status": "PASS" if passed else "FAIL",
              "tests_run": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
              "skipped": len(result.skipped), "expected_failures": len(result.expectedFailures),
              "unexpected_successes": len(result.unexpectedSuccesses), "source_unchanged": unchanged,
              "source_files": PRODUCT_FILES, "runner_git_blob": RUNNER_BLOB,
              "initializer_prefix_sha256": C.PREFIX_SHA, "owned_children": OBSERVED_CHILDREN,
              "model_acquisition": "NOT_RUN", "actual_model_values": "NOT_RUN",
              "generation": "NOT_RUN", "quality": "NOT_ATTESTED"}
    C.write_json(args.report, report)
    print(json.dumps(report, ensure_ascii=True, sort_keys=True), flush=True)
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
