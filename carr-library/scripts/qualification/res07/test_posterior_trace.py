"""Synthetic trace-boundary tests; no weights, CLI inference or acoustic claim."""
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
from unittest import mock
import wave

import posterior_trace as trace


class PosteriorTraceContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = shutil.which("g++")
        if not compiler:
            raise RuntimeError("The declared isolated C++ contract compiler is required.")
        cls.build = tempfile.TemporaryDirectory(prefix="res07-trace-contract-")
        root = Path(cls.build.name)
        section = trace.PATCH.read_text().split("diff --git a/app/res07_posterior_trace.h", 1)[1]
        header = "\n".join(line[1:] for line in section.splitlines()
                            if line.startswith("+") and not line.startswith("+++")) + "\n"
        (root / "res07_posterior_trace.h").write_text(header)
        cls.executable = root / "trace-contract"
        source = Path(__file__).with_name("posterior_trace_reference.cpp")
        result = subprocess.run([compiler, "-std=c++17", "-O0", "-Wall", "-Wextra", "-Werror",
            "-I", str(root), str(source), "-o", str(cls.executable)],
            capture_output=True, timeout=30)
        if result.returncode:
            raise RuntimeError(result.stderr.decode("utf-8", "replace"))

    @classmethod
    def tearDownClass(cls):
        cls.build.cleanup()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="res07-trace-test-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def cpp(self, mode="default"):
        return subprocess.run([str(self.executable), mode], capture_output=True, timeout=5)

    def payload(self, mode="default"):
        result = self.cpp(mode)
        self.assertEqual(result.returncode, 0, result.stderr)
        raw, rttm = result.stdout.split(b"--RTTM--\n", 1)
        return raw, rttm

    def decode(self, raw, profile="default"):
        return trace.decode(raw, binding_sha256="a" * 64, model_sha256="b" * 64,
                            pcm_sha256="c" * 64, profile=profile)

    def prepared(self):
        executable, model, pcm = (self.root / name for name in ("synthetic.exe", "synthetic.gguf", "public.wav"))
        executable.write_bytes(b"SYNTHETIC executable identity only; never executed")
        model.write_bytes(b"SYNTHETIC model identity only; no model")
        with wave.open(str(pcm), "wb") as stream:
            stream.setnchannels(1)
            stream.setsampwidth(2)
            stream.setframerate(16000)
            stream.writeframes(b"\0" * 960000)
        arguments = dict(executable=executable, model=model, pcm=pcm, parent=self.root,
            expected_executable_sha256=hashlib.sha256(executable.read_bytes()).hexdigest(),
            expected_pcm_sha256=hashlib.sha256(pcm.read_bytes()).hexdigest(), recording_id="synthetic")
        with mock.patch.dict(trace.probe.MODEL, sha256=hashlib.sha256(model.read_bytes()).hexdigest()):
            result = trace.prepare(**arguments)
        return result, arguments

    def bundle(self):
        prepared, _ = self.prepared()
        root = Path(prepared["directory"])
        binding = json.loads((root / "binding.json").read_bytes())
        raw, rttm = self.payload()
        value = json.loads(raw)
        value.update(binding_sha256=prepared["binding_sha256"],
            model_sha256=binding["assets"]["model"]["sha256"],
            pcm_sha256=binding["assets"]["pcm"]["sha256"])
        raw = trace._json_bytes(value)
        (root / "posterior.json").write_bytes(raw)
        (root / "native.rttm").write_bytes(rttm)
        # Explicit synthetic caller receipt, never actual native execution.
        receipt = dict(schema="res07-posterior-execution/1", binding_sha256=prepared["binding_sha256"],
            argv=prepared["argv"], returncode=0, stdout_sha256=hashlib.sha256(rttm).hexdigest(),
            trace_sha256=hashlib.sha256(raw).hexdigest())
        (root / "execution.json").write_bytes(trace._json_bytes(receipt))
        return root, prepared, hashlib.sha256((root / "execution.json").read_bytes()).hexdigest()

    def test_exact_f32_and_timebase_bits_roundtrip_from_cpp(self):
        raw, _ = self.payload()
        value, probabilities, period = self.decode(raw)
        self.assertEqual(struct.pack(">f", probabilities[0]).hex(), "80000000")
        self.assertEqual(struct.pack(">d", period).hex(), value["seconds_per_frame_f64"])
        self.assertEqual(len(probabilities), value["frame_count"] * value["num_speakers"])

    def test_replay_matches_exact_pinned_cpp_functions(self):
        for mode, profile in (("default", "default"), ("variant", "lower-short-turns"), ("ties", "default")):
            with self.subTest(mode=mode):
                raw, rttm = self.payload(mode)
                value, probabilities, period = self.decode(raw, profile)
                report = trace.replay(value, probabilities, period, "synthetic", rttm)
                self.assertEqual(report["status"], "REPLAY_MATCH")
                self.assertEqual(report["causal_classification"], "NOT_INFERRED")
                self.assertEqual(len(report["stages"]), value["num_speakers"])

    def test_cpp_exporter_rejects_bad_boundaries(self):
        for mode in ("short-matrix", "frame-cap", "channel-cap", "compacted", "nan", "negative",
                     "infinite-time", "duration-cap", "identity"):
            with self.subTest(mode=mode):
                result = self.cpp(mode)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")

    def test_decoder_rejects_malformed_or_wrong_context(self):
        original = json.loads(self.payload()[0])
        mutations = {"frame_count": True, "num_speakers": 9, "frame_probs_start": 1,
            "binding_sha256": "d" * 64, "layout": "channel-major", "mode": "full-attention",
            "probability_f32_hex": original["probability_f32_hex"][:-8],
            "seconds_per_frame_f64": "7ff0000000000000", "upstream": "unreviewed"}
        for key, value in mutations.items():
            with self.subTest(key=key):
                bad = dict(original, **{key: value})
                with self.assertRaises(ValueError):
                    self.decode(trace._json_bytes(bad))
        for raw in (b" " * (trace.MAX_TRACE + 1), b'{"schema":1,"schema":2}',
                    trace._json_bytes(dict(original, probability_f32_hex="7fc00000" + original["probability_f32_hex"][8:]))):
            with self.assertRaises(ValueError):
                self.decode(raw)

    def test_wrong_crop_duration_and_inconsistent_timebase_are_rejected(self):
        original = json.loads(self.payload()[0])
        for key, value in (("audio_duration_f64", trace._bits(29.0, 8)),
                           ("seconds_per_frame_f64", trace._bits(0.1, 8))):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.decode(trace._json_bytes(dict(original, **{key: value})))

    def test_mismatching_native_rows_never_release_stages(self):
        raw, rttm = self.payload()
        value, probabilities, period = self.decode(raw)
        with self.assertRaisesRegex(ValueError, "no stage attribution"):
            trace.replay(value, probabilities, period, "synthetic", rttm.replace(b"speaker_1", b"speaker_8"))
        with self.assertRaisesRegex(ValueError, "no stage attribution"):
            trace.replay(value, probabilities, period, "synthetic", b"".join(reversed(rttm.splitlines(keepends=True))))

    def test_windows_crlf_preserves_raw_digest_and_exact_line_content(self):
        raw, rttm = self.payload()
        native = rttm.replace(b"\n", b"\r\n")
        value, probabilities, period = self.decode(raw)
        report = trace.replay(value, probabilities, period, "synthetic", native)
        self.assertEqual(report["native_rttm_sha256"], hashlib.sha256(native).hexdigest())
        self.assertEqual(report["native_line_ending"], "CRLF")

    def test_malformed_native_line_endings_are_rejected(self):
        raw, rttm = self.payload()
        value, probabilities, period = self.decode(raw)
        for bad in (rttm[:-1], rttm.replace(b"\n", b"\r"),
                    rttm.replace(b"\n", b"\r\n", 1), rttm + b"\n"):
            with self.subTest(bad=bad[-30:]), self.assertRaises(ValueError):
                trace.replay(value, probabilities, period, "synthetic", bad)

    def test_preparation_is_unique_and_does_not_execute(self):
        prepared, arguments = self.prepared()
        model = arguments["model"]
        with mock.patch.dict(trace.probe.MODEL, sha256=hashlib.sha256(model.read_bytes()).hexdigest()):
            second = trace.prepare(**arguments)
        self.assertNotEqual(prepared["directory"], second["directory"])
        self.assertNotEqual(prepared["binding_sha256"], second["binding_sha256"])
        self.assertEqual(prepared["execution"], "NOT_RUN")
        self.assertEqual(sorted(p.name for p in Path(prepared["directory"]).iterdir()), ["binding.json"])
        self.assertNotIn("--force", prepared["argv"])

    def test_preparation_rejects_foreign_asset_before_new_directory(self):
        _, arguments = self.prepared()
        before = set(self.root.iterdir())
        arguments["executable"].write_bytes(b"foreign replacement")
        with self.assertRaisesRegex(ValueError, "identity differs"):
            trace.prepare(**arguments)
        self.assertEqual(set(self.root.iterdir()), before)

    def test_synthetic_observed_bundle_publishes_only_scoped_match(self):
        root, prepared, receipt_sha = self.bundle()
        result = trace.verify(root, prepared["binding_sha256"], receipt_sha)
        self.assertEqual(result["status"], "REPLAY_MATCH")
        self.assertEqual(result["acceptance"], "NOT_CERTIFIED")
        self.assertIn("NOT_INDEPENDENTLY_OBSERVED", result["execution"])
        self.assertEqual(json.loads((root / "verification.json").read_bytes()), result)

    def test_cross_invocation_binding_retains_failure_without_stages(self):
        root, prepared, receipt_sha = self.bundle()
        payload = json.loads((root / "posterior.json").read_bytes())
        payload["binding_sha256"] = "d" * 64
        (root / "posterior.json").write_bytes(trace._json_bytes(payload))
        result = trace.verify(root, prepared["binding_sha256"], receipt_sha)
        self.assertEqual(result["status"], "FAIL")
        self.assertNotIn("stages", result)
        self.assertTrue((root / "posterior.json").exists())

    def test_wrong_observed_receipt_retains_failure_without_stages(self):
        root, prepared, receipt_sha = self.bundle()
        result = trace.verify(root, prepared["binding_sha256"], "0" * 64)
        self.assertEqual(result["status"], "FAIL")
        self.assertNotIn("stages", result)
        self.assertTrue((root / "execution.json").exists())
        # A JSON false is not the observed integer process exit code zero.
        (root / "verification.json").unlink()
        receipt = json.loads((root / "execution.json").read_bytes())
        receipt["returncode"] = False
        data = trace._json_bytes(receipt)
        (root / "execution.json").write_bytes(data)
        result = trace.verify(root, prepared["binding_sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual(result["status"], "FAIL")
        self.assertNotIn("stages", result)

    def test_foreign_verification_output_is_preserved(self):
        root, prepared, receipt_sha = self.bundle()
        path = root / "verification.json"
        path.write_bytes(b"foreign output")
        with self.assertRaises((OSError, ValueError)):
            trace.verify(root, prepared["binding_sha256"], receipt_sha)
        self.assertEqual(path.read_bytes(), b"foreign output")


if __name__ == "__main__":
    unittest.main()
