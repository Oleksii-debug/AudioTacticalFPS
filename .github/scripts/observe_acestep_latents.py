"""Read-only predicted-latent and VAE observations for the fixed ACE worker.

Only five exact source-bound Python events are observed. The original worker
text, arguments other than its explicit diagnostic bootstrap, stdin, native
owner, model files and output conversion remain unchanged. Statistics cannot
establish audible quality. No tensor values or generated audio are published.
"""
from __future__ import annotations

import argparse
from array import array
from contextlib import contextmanager
from hashlib import sha1, sha256
import json
import math
import os
from pathlib import Path
import stat
import struct
import sys
import tempfile
import subprocess
from unittest import mock
from types import CodeType, SimpleNamespace
import unittest

WORKER_SHA256 = "5864d427eb048914ef46386c2e5b9ce6214326d566c2f56a394f0b2be1fd5d75"
WAVE_OBSERVER_BLOB = "45f3f7c6043d7ac88ed953a4b46f71740b1b1af6"
UPSTREAM_REVISION = "ca1e85fe9430179831e6bc6be790c332190a3866"
SOURCE_PINS = {
    "acestep/core/generation/handler/generate_music_decode.py": "b7330503c1c8277cdb72281c14ed6b711be2414c",
    "acestep/core/generation/handler/vae_decode_chunks.py": "8564de9ad285036a7f8c7ec7968f507ad16b150c",
    "acestep/audio_utils.py": "45d9a7ae9f31a76d4fbde0fe29b5eaa644935eb6",
}
METHODS = {
    "GenerateMusicDecodeMixin._prepare_generate_music_decode_state":
        "acestep/core/generation/handler/generate_music_decode.py",
    "GenerateMusicDecodeMixin._decode_generate_music_pred_latents":
        "acestep/core/generation/handler/generate_music_decode.py",
    "VaeDecodeChunksMixin._tiled_decode_inner":
        "acestep/core/generation/handler/vae_decode_chunks.py",
    "AudioSaver.save_audio": "acestep/audio_utils.py",
}
ROLES = ("raw_predicted_latents", "validated_predicted_latents", "actual_vae_return",
         "decoded_waveform", "audio_saver_input")
MAX_ELEMENTS = 2 * 1024**2
MAX_TENSOR_BYTES = MAX_ELEMENTS * 4
MAX_NEW_BUFFER_BYTES = 4 * MAX_TENSOR_BYTES
MAX_REPORT = 128 * 1024


def require(value, message):
    if not value:
        raise ValueError(message)


def identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
            info.st_ctime_ns, info.st_nlink, getattr(info, "st_file_attributes", 0))


def plain(path, maximum):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and not getattr(info, "st_file_attributes", 0) & 0x400
            and 0 <= info.st_size <= maximum, "Use a bounded ordinary observation file.")
    return info


def held_bytes(path, maximum=262144):
    path = Path(path)
    before = plain(path, maximum)
    with path.open("rb") as stream:
        require(identity(os.fstat(stream.fileno())) == identity(before), "Source changed before held read.")
        raw = stream.read(maximum + 1)
        require(len(raw) == before.st_size and identity(os.fstat(stream.fileno())) == identity(before)
                and identity(plain(path, maximum)) == identity(before), "Source changed during held read.")
    return raw


def git_blob(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def code_objects(code):
    yield code
    for value in code.co_consts:
        if isinstance(value, CodeType):
            yield from code_objects(value)


def compile_bindings(package):
    package = Path(package).resolve(strict=True)
    bindings, sources = {}, {}
    for name, expected in SOURCE_PINS.items():
        path = package / name
        raw = held_bytes(path)
        require(git_blob(raw) == expected, "An exact original ACE observation source changed: " + name)
        module = compile(raw, str(path), "exec", dont_inherit=True, optimize=sys.flags.optimize)
        for qualified, source in METHODS.items():
            if source != name:
                continue
            matches = [code for code in code_objects(module) if code.co_qualname == qualified]
            require(len(matches) == 1, "An exact original observation frame is missing or ambiguous.")
            bindings[qualified] = (matches[0], str(path))
        sources[name] = {"git_blob": expected, "sha256": sha256(raw).hexdigest(), "bytes": len(raw)}
    require(set(bindings) == set(METHODS), "The original frame binding is incomplete.")
    return bindings, sources


def moments(values):
    count, total, square, peak, low, high, nonzero = 0, 0.0, 0.0, 0.0, math.inf, -math.inf, 0
    for value in values:
        require(math.isfinite(value), "An observed tensor contains nonfinite values.")
        count += 1
        total += value
        square += value * value
        peak = max(peak, abs(value))
        low, high = min(low, value), max(high, value)
        nonzero += value != 0
    require(count > 0, "An observed tensor axis is empty.")
    mean = total / count
    return {"elements": count, "minimum": low, "maximum": high, "mean": mean,
            "rms": math.sqrt(max(0.0, square / count)),
            "ac_rms": math.sqrt(max(0.0, square / count - mean * mean)),
            "peak": peak, "nonzero_elements": nonzero}


def float_statistics(raw, shape, layout):
    require(sys.byteorder == "little" and array("f").itemsize == 4,
            "Use the exact little-endian float32 observation format.")
    require(type(shape) is tuple and shape and all(type(n) is int and n > 0 for n in shape),
            "Invalid observed tensor shape.")
    elements = math.prod(shape)
    require(elements <= MAX_ELEMENTS and len(raw) == elements * 4,
            "The complete observed tensor exceeds its explicit byte allowance.")
    values = array("f")
    values.frombytes(raw)
    overall = moments(values)
    if layout == "BTC":
        require(len(shape) == 3 and shape[0] == 1 and 1 <= shape[2] <= 64, "Observe one bounded latent batch.")
        channels, frames = shape[2], shape[1]
        def offset(channel, frame):
            return frame * channels + channel
    elif layout in ("BCT", "CT"):
        require((layout == "BCT" and len(shape) == 3 and shape[0] == 1)
                or (layout == "CT" and len(shape) == 2), "Observe one bounded waveform batch.")
        channels, frames = shape[-2:]
        require(channels in (1, 2), "Observe only the actual mono/stereo waveform.")
        def offset(channel, frame):
            return channel * frames + frame
    else:
        raise ValueError("Unknown exact original tensor layout.")
    per_channel = [moments(values[offset(channel, frame)] for frame in range(frames))
                   for channel in range(channels)]
    correlation = None
    if channels == 2:
        left, right = per_channel
        if left["ac_rms"] and right["ac_rms"]:
            covariance = sum((values[offset(0, frame)] - left["mean"])
                             * (values[offset(1, frame)] - right["mean"]) for frame in range(frames)) / frames
            correlation = max(-1.0, min(1.0, covariance / (left["ac_rms"] * right["ac_rms"])))
    return {"overall": overall, "per_channel": per_channel, "channel_correlation": correlation,
            "frames": frames, "channels": channels, "layout": layout}


def tensor_statistics(value, layout):
    import torch
    require(isinstance(value, torch.Tensor), "The exact original value is not a torch tensor.")
    require(value.device.type == "cpu", "Observe original CPU tensors without device transfers.")
    require(value.dtype == torch.float32, "Observe original float32 tensors without dtype conversion.")
    shape = tuple(value.shape)
    require(value.layout == torch.strided and 0 < value.numel() <= MAX_ELEMENTS
            and value.element_size() == 4, "The original tensor exceeds the bounded dense geometry.")
    before_shape, before_stride = shape, tuple(value.stride())
    # One explicit bounded contiguous read may allocate at most8MiB. NumPy is a
    # shared view; bytes and the statistics array add at most two further8MiB
    # buffers. The final independent read may add one more8MiB buffer. No
    # .cpu(), dtype promotion, tensor reductions or in-place operation occurs.
    raw = value.detach().contiguous().numpy().tobytes(order="C")
    statistics = float_statistics(raw, shape, layout)
    before = sha256(raw).hexdigest()
    again = value.detach().contiguous().numpy().tobytes(order="C")
    require(tuple(value.shape) == before_shape and tuple(value.stride()) == before_stride
            and len(again) == len(raw) and sha256(again).hexdigest() == before,
            "An original tensor changed during its read-only observation.")
    statistics.update(shape=list(shape), strides=list(before_stride), device=str(value.device),
                      dtype=str(value.dtype), bytes=len(raw), sha256=before,
                      bytes_unchanged_during_observation=True,
                      maximum_new_buffer_bytes=MAX_NEW_BUFFER_BYTES)
    return statistics


class FrameObserver:
    def __init__(self, package):
        self.package = Path(package).resolve(strict=True)
        self.bindings, sources = compile_bindings(self.package)
        self.names = frozenset(name.rsplit(".", 1)[1] for name in self.bindings)
        self.report = {"schema": "resonance-acestep-original-tensor-observation/1", "status": "FAIL",
            "upstream_revision": UPSTREAM_REVISION, "sources": sources, "worker_sha256": WORKER_SHA256,
            "maximum_tensor_bytes": MAX_TENSOR_BYTES, "maximum_new_buffer_bytes": MAX_NEW_BUFFER_BYTES,
            "tensors": [], "errors": [], "gain_or_normalization_modified": False,
            "original_worker_returned": False,
            "listening": "NOT_RUN", "quality": "NOT_ATTESTED", "tensor_values_published": False}

    def profile(self, frame, event, argument):
        if event not in ("call", "return") or frame.f_code.co_name not in self.names:
            return
        qualified = frame.f_code.co_qualname
        if qualified not in self.bindings:
            return
        try:
            expected, filename = self.bindings[qualified]
            require(frame.f_code == expected and frame.f_code.co_filename == filename,
                    "The executing observation frame differs from the exact original source.")
            values = frame.f_locals
            if qualified.endswith("._prepare_generate_music_decode_state"):
                if event == "call":
                    role, tensor, layout = ROLES[0], values["outputs"]["target_latents"], "BTC"
                else:
                    if argument is None:  # An original exception is still original.
                        return
                    role, tensor, layout = ROLES[1], argument[0], "BTC"
            elif qualified.endswith("._tiled_decode_inner") and event == "return":
                if argument is None:
                    return
                role, tensor, layout = ROLES[2], argument, "BCT"
            elif qualified.endswith("._decode_generate_music_pred_latents") and event == "return":
                if argument is None:
                    return
                role, tensor, layout = ROLES[3], argument[0], "BCT"
            elif qualified == "AudioSaver.save_audio" and event == "call":
                role, tensor, layout = ROLES[4], values["audio_data"], "CT"
                require(values["channels_first"] is True and values["sample_rate"] == 48000,
                        "The original AudioSaver geometry differs.")
            else:
                return
            require(len(self.report["tensors"]) < len(ROLES)
                    and role == ROLES[len(self.report["tensors"])],
                    "The exact original tensor events were duplicated or reordered.")
            row = {"role": role, "method": qualified, "event": event,
                   "first_line": frame.f_code.co_firstlineno,
                   "source_git_blob": SOURCE_PINS[METHODS[qualified]],
                   "statistics": tensor_statistics(tensor, layout)}
            if role == ROLES[0]:
                row["original_latent_shift"] = values["latent_shift"]
                row["original_latent_rescale"] = values["latent_rescale"]
                require(row["original_latent_shift"] == 0 and row["original_latent_rescale"] == 1,
                        "The original fixed generation unexpectedly modified its latents.")
            elif role == ROLES[2]:
                row["actual_vae_input_shape"] = list(values["latents"].shape)
                row["chunk_size"] = int(values["chunk_size"])
                row["overlap"] = int(values["overlap"])
                row["offload_wav_to_cpu"] = bool(values["offload_wav_to_cpu"])
                row["direct_decode_branch"] = values["latents"].shape[0] == 1 and values["latents"].shape[-1] <= values["chunk_size"]
                row["fallback_called"] = "result" not in values or argument is not values.get("result")
                require(row["direct_decode_branch"] and not row["fallback_called"],
                        "The observed VAE result did not come from the exact direct original decode branch.")
            self.report["tensors"].append(row)
        except Exception as error:
            if len(self.report["errors"]) < 12:
                self.report["errors"].append({"method": qualified, "event": event,
                    "type": type(error).__name__, "message": str(error)[:2048]})

    def finish(self):
        _bindings, after = compile_bindings(self.package)
        require(after == self.report["sources"], "An original observation source changed during inference.")
        if not self.report["errors"] and [row["role"] for row in self.report["tensors"]] == list(ROLES):
            self.report["status"] = "OBSERVED"
        return self.report


def run_child(worker, package, report_path):
    require(sha256(worker.encode("utf-8")).hexdigest() == WORKER_SHA256,
            "The diagnostic bootstrap received another worker.")
    require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 18)
            and struct.calcsize("P") == 8 and sys.flags.isolated
            and sys.flags.no_site and sys.dont_write_bytecode,
            "Use the unchanged original isolated f317 worker role.")
    require(sys.getprofile() is None, "Do not replace another active Python profiler.")
    observer = FrameObserver(package)
    previous, primary = sys.getprofile(), None
    try:
        sys.setprofile(observer.profile)
        namespace = {"__name__": "__main__"}
        exec(compile(worker, "<string>", "exec", dont_inherit=True, optimize=sys.flags.optimize), namespace)
        observer.report["original_worker_returned"] = True
    except BaseException as error:
        primary = error
        observer.report["original_error"] = {"type": type(error).__name__, "message": str(error)[:2048]}
        raise
    finally:
        sys.setprofile(previous)
        try:
            report = observer.finish()
            raw = (json.dumps(report, ensure_ascii=True, allow_nan=False, sort_keys=True, indent=2) + "\n").encode("ascii")
            require(len(raw) <= MAX_REPORT, "The complete tensor observation exceeds its text bound.")
            with Path(report_path).open("xb") as stream:
                stream.write(raw)
        except BaseException as error:
            if primary is None:
                raise
            primary.add_note("Original tensor observation retention failed: " + type(error).__name__)


def bootstrap(worker, package, report_path, observer_path, observer_sha256):
    return (
        "from pathlib import Path as _P\nfrom hashlib import sha256 as _H\n"
        "_p=" + repr(str(observer_path)) + "\n"
        "_r=_P(_p).read_bytes()\n"
        "if len(_r)>262144 or _H(_r).hexdigest()!=" + repr(observer_sha256) + ": raise ValueError('Tensor observer source changed')\n"
        "_n={'__name__':'ace_readonly_tensor_child','__file__':_p}\n"
        "exec(compile(_r,_p,'exec'),_n)\n"
        "_n['run_child'](" + repr(worker) + "," + repr(str(package)) + "," + repr(str(report_path)) + ")\n"
    )


@contextmanager
def observe_owned_worker(music, observations, observer_path):
    original = music._run
    worker = music._ACESTEP_WORKER
    require(sha256(worker.encode("utf-8")).hexdigest() == WORKER_SHA256, "The exact original ACE worker changed.")
    observer_path = Path(observer_path).resolve(strict=True)
    observer_raw = held_bytes(observer_path)
    observer_sha = sha256(observer_raw).hexdigest()

    def run(command, *positional, **options):
        if (len(command) != 7 or list(command[1:6]) != ["-I", "-S", "-B", "-u", "-c"]
                or command[-1] != worker):
            return original(command, *positional, **options)
        require(not observations, "Observe only one original fixed ACE worker.")
        data = options.get("data")
        require(type(data) is bytes and len(data) <= 65536, "The original request is not one bounded exact byte string.")
        request = json.loads(data)
        stage = Path(request["stage"]).resolve(strict=True)
        package = Path(request["package_dir"]).resolve(strict=True)
        require(stage == Path(options["cwd"]).resolve(strict=True) and stage.name.startswith(".ace-step-"),
                "The actual original worker stage changed.")
        report_path = stage / "readonly-latent-observation.json"
        require(not report_path.exists(), "The tensor observation path already exists.")
        child = bootstrap(worker, package, report_path, observer_path, observer_sha)
        forwarded = list(command)
        forwarded[-1] = child
        row = {"worker_sha256": WORKER_SHA256, "observer_sha256": observer_sha,
            "diagnostic_bootstrap_sha256": sha256(child.encode("utf-8")).hexdigest(),
            "worker_flags": list(command[1:6]), "stdin_sha256": sha256(data).hexdigest(),
            "argv_scope": "ONLY_C_BODY_REPLACED_BY_EXPLICIT_READ_ONLY_BOOTSTRAP",
            "original_worker_source_unchanged": True, "errors": []}
        observations.append(row)
        try:
            return original(forwarded, *positional, **options)
        finally:
            try:
                raw = held_bytes(report_path, MAX_REPORT)
                row["child_report_sha256"], row["child_report_bytes"] = sha256(raw).hexdigest(), len(raw)
                row["child"] = json.loads(raw)
                require(sha256(held_bytes(observer_path)).hexdigest() == observer_sha,
                        "The original observer source changed during the owned process.")
            except Exception as error:
                row["errors"].append({"type": type(error).__name__, "message": str(error)[:2048]})
    music._run = run
    try:
        yield
    finally:
        music._run = original


def observe(arguments):
    wave_path = Path(__file__).with_name("observe_acestep_signal.py")
    raw = held_bytes(wave_path)
    require(git_blob(raw.replace(b"\r\n", b"\n")) == WAVE_OBSERVER_BLOB,
            "The existing original WAV observation changed.")
    namespace = {"__name__": "ace_original_signal_observer", "__file__": str(wave_path)}
    exec(compile(raw, str(wave_path), "exec"), namespace)
    from carr_library.audio import music
    report = {"schema": "resonance-acestep-latent-native-observation/1", "status": "FAIL",
              "product_sha": "0eb9fa05721885e83b79dd007ed70ddc49909e71",
              "worker_sha256": WORKER_SHA256, "wave_observer_git_blob": WAVE_OBSERVER_BLOB,
              "source_frames": SOURCE_PINS, "owned_workers": [],
              "inference_claim": "RETAINED_ORIGINAL_QUALIFIER_ONLY",
              "listening": "NOT_RUN", "quality": "NOT_ATTESTED", "gain_or_normalization_modified": False}
    primary = None
    try:
        with observe_owned_worker(music, report["owned_workers"], Path(__file__)):
            result = namespace["observe"](arguments)
        report["original_signal_qualification_exit"] = result
        require(result == 0 and len(report["owned_workers"]) == 1
                and not report["owned_workers"][0]["errors"]
                and report["owned_workers"][0]["child"]["status"] == "OBSERVED"
                and report["owned_workers"][0]["child"]["original_worker_returned"] is True,
                "The original qualification or complete five-point observation did not pass.")
        report["status"] = "OBSERVED"
        return 0
    except BaseException as error:
        primary = error
        report["error"] = {"type": type(error).__name__, "message": str(error)[:2048]}
        raise
    finally:
        try:
            raw = (json.dumps(report, ensure_ascii=True, allow_nan=False, sort_keys=True, indent=2) + "\n").encode("ascii")
            require(len(raw) <= MAX_REPORT, "The retained tensor observation is oversized.")
            with arguments.latents.open("xb") as stream:
                stream.write(raw)
            print(raw.decode("ascii"), end="", flush=True)
        except BaseException as error:
            if primary is None:
                raise
            primary.add_note("Tensor observation retention failed: " + type(error).__name__)



class SourceObservationContracts(unittest.TestCase):
    """Real bytes, exact code objects and isolated child; never a neural claim."""
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="ace-observation-")
        self.root = Path(self.temporary.name).resolve(strict=True)
        self.addCleanup(self.temporary.cleanup)

    def raw(self, values):
        return array("f", values).tobytes()

    def test_in_phase_stereo_has_actual_moments_and_positive_correlation(self):
        raw = self.raw([1.0, -1.0, 0.5, -0.5] * 2)
        result = float_statistics(raw, (2, 4), "CT")
        self.assertEqual(result["per_channel"][0]["mean"], 0.0)
        self.assertAlmostEqual(result["per_channel"][0]["rms"], math.sqrt(0.625))
        self.assertAlmostEqual(result["channel_correlation"], 1.0)
        self.assertEqual(raw, self.raw([1.0, -1.0, 0.5, -0.5] * 2))

    def test_opposite_stereo_is_distinguished_from_quiet_source(self):
        row = float_statistics(self.raw([1.0, -1.0, -1.0, 1.0]), (2, 2), "CT")
        self.assertAlmostEqual(row["channel_correlation"], -1.0)
        self.assertEqual([x["peak"] for x in row["per_channel"]], [1.0, 1.0])

    def test_dc_mean_is_separate_from_ac_rms(self):
        row = float_statistics(self.raw([0.001] * 16), (1, 1, 16), "BCT")
        self.assertGreater(row["overall"]["rms"], 0.0009)
        self.assertLess(row["overall"]["ac_rms"], 1e-9)
        self.assertIsNone(row["channel_correlation"])

    def test_latent_layout_has_independent_channel_statistics(self):
        row = float_statistics(self.raw([1.0, 10.0, 3.0, 30.0]), (1, 2, 2), "BTC")
        self.assertEqual([x["mean"] for x in row["per_channel"]], [2.0, 20.0])
        self.assertEqual((row["frames"], row["channels"]), (2, 2))

    def test_nonfinite_original_bytes_are_refused_without_replacement(self):
        for value in (math.nan, math.inf, -math.inf):
            raw = self.raw([value])
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "nonfinite"):
                float_statistics(raw, (1, 1), "CT")
            self.assertEqual(len(raw), 4)

    def test_complete_geometry_and_explicit_memory_limit_are_required(self):
        cases = [(b"\0" * 3, (1, 1), "CT"),
                 (b"", (1, MAX_ELEMENTS + 1), "CT"),
                 (self.raw([0.0]), (0, 1), "CT"),
                 (self.raw([0.0] * 3), (3, 1), "CT"),
                 (self.raw([0.0]), (1, 1), "UNKNOWN")]
        for raw, shape, layout in cases:
            with self.subTest(shape=shape, layout=layout), self.assertRaises(ValueError):
                float_statistics(raw, shape, layout)

    def synthetic_binding(self):
        source = (b"class GenerateMusicDecodeMixin:\n"
                  b"    def _prepare_generate_music_decode_state(self):\n"
                  b"        return 'original unchanged result'\n")
        path = self.root / "fixture.py"
        path.write_bytes(source)
        name = "GenerateMusicDecodeMixin._prepare_generate_music_decode_state"
        return source, path, {path.name: git_blob(source)}, {name: path.name}

    def test_exact_retained_source_is_bound_without_executing_it(self):
        raw, path, pins, methods = self.synthetic_binding()
        with mock.patch.dict(SOURCE_PINS, pins, clear=True), mock.patch.dict(METHODS, methods, clear=True):
            bindings, before = compile_bindings(self.root)
            self.assertEqual(set(bindings), set(methods))
            self.assertEqual(next(iter(bindings.values()))[1], str(path))
            self.assertEqual(before[path.name]["sha256"], sha256(raw).hexdigest())
            path.write_bytes(raw + b"\n# changed source\n")
            with self.assertRaisesRegex(ValueError, "exact original ACE observation source changed"):
                compile_bindings(self.root)

    def test_different_executing_filename_cannot_satisfy_original_frame_binding(self):
        raw, path, pins, methods = self.synthetic_binding()
        with mock.patch.dict(SOURCE_PINS, pins, clear=True), mock.patch.dict(METHODS, methods, clear=True):
            observer = FrameObserver(self.root)
            foreign = {}
            exec(compile(raw, str(self.root / "different.py"), "exec"), foreign)
            previous = sys.getprofile()
            try:
                sys.setprofile(observer.profile)
                result = foreign["GenerateMusicDecodeMixin"]()._prepare_generate_music_decode_state()
            finally:
                sys.setprofile(previous)
            self.assertEqual(result, "original unchanged result")
            self.assertEqual(observer.report["tensors"], [])
            self.assertTrue(observer.report["errors"])
            self.assertIn("exact original source", observer.report["errors"][0]["message"])

    def test_real_isolated_bootstrap_preserves_worker_input_and_original_arguments(self):
        observer = self.root / "synthetic_observer.py"
        raw = (
            "import json,pathlib,sys\n"
            "def run_child(worker, package, report_path):\n"
            "    raw=sys.stdin.buffer.read()\n"
            "    pathlib.Path(report_path).write_bytes(json.dumps({'worker':worker,'package':package,"
            "'input_hex':raw.hex(),'isolated':sys.flags.isolated,'no_site':sys.flags.no_site},"
            "ensure_ascii=True).encode('ascii'))\n"
        ).encode("ascii")
        observer.write_bytes(raw)
        target = self.root / "synthetic-bootstrap.json"
        worker, data = "ORIGINAL synthetic worker \u03a9\n", b'{"unchanged":"request"}'
        command = bootstrap(worker, self.root, target, observer, sha256(raw).hexdigest())
        subprocess.run([sys.executable, "-I", "-S", "-B", "-X", "utf8", "-c", command],
                       input=data, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)
        row = json.loads(target.read_bytes())
        self.assertEqual(row, {"worker": worker, "package": str(self.root),
                              "input_hex": data.hex(), "isolated": 1, "no_site": 1})
        self.assertEqual(observer.read_bytes(), raw)

    def owner_fixture(self):
        stage = self.root / ".ace-step-observation"
        stage.mkdir()
        package = self.root / "packages"
        package.mkdir()
        source = self.root / "observer.py"
        source.write_bytes(b"# explicit synthetic observer fixture\n")
        worker = "synthetic unchanged worker"
        command = [str(self.root / "python.exe"), "-I", "-S", "-B", "-u", "-c", worker]
        data = json.dumps({"stage": str(stage), "package_dir": str(package)}, ensure_ascii=True).encode("ascii")
        return stage, source, worker, command, data

    def test_owned_invocation_forwards_original_options_and_result_then_restores(self):
        stage, source, worker, command, data = self.owner_fixture()
        calls, rows, sentinel = [], [], object()
        def original(actual, *positional, **options):
            calls.append((actual, positional, options))
            (stage / "readonly-latent-observation.json").write_bytes(
                b'{"status":"OBSERVED","original_worker_returned":true}')
            return sentinel
        music = SimpleNamespace(_run=original, _ACESTEP_WORKER=worker)
        options = dict(data=data, cwd=stage, timeout=3600,
                       cancelled=lambda: False, env={"ORIGINAL": "unchanged"})
        with mock.patch.dict(globals(), WORKER_SHA256=sha256(worker.encode()).hexdigest()):
            with observe_owned_worker(music, rows, source):
                self.assertIs(music._run(command, "positional", **options), sentinel)
        self.assertIs(music._run, original)
        self.assertEqual(calls[0][0][:-1], command[:-1])
        self.assertNotEqual(calls[0][0][-1], command[-1])
        self.assertEqual(calls[0][1], ("positional",))
        self.assertEqual(calls[0][2], options)
        self.assertIs(calls[0][2]["data"], data)
        self.assertEqual(rows[0]["stdin_sha256"], sha256(data).hexdigest())
        self.assertEqual(rows[0]["errors"], [])

    def test_observation_failure_keeps_original_exception_and_restores_owner(self):
        stage, source, worker, command, data = self.owner_fixture()
        original_error, rows = RuntimeError("original owned failure"), []
        def original(*args, **options):
            raise original_error
        music = SimpleNamespace(_run=original, _ACESTEP_WORKER=worker)
        with mock.patch.dict(globals(), WORKER_SHA256=sha256(worker.encode()).hexdigest()):
            with self.assertRaises(RuntimeError) as caught:
                with observe_owned_worker(music, rows, source):
                    music._run(command, data=data, cwd=stage)
        self.assertIs(caught.exception, original_error)
        self.assertIs(music._run, original)
        self.assertEqual(rows[0]["errors"][0]["type"], "FileNotFoundError")

    def test_unrelated_owned_command_is_forwarded_without_bootstrap_or_observation(self):
        stage, source, worker, command, data = self.owner_fixture()
        calls, rows, sentinel = [], [], object()
        def original(*args, **options):
            calls.append((args, options))
            return sentinel
        music = SimpleNamespace(_run=original, _ACESTEP_WORKER=worker)
        unrelated = ["existing-ffmpeg.exe", "-version"]
        with mock.patch.dict(globals(), WORKER_SHA256=sha256(worker.encode()).hexdigest()):
            with observe_owned_worker(music, rows, source):
                self.assertIs(music._run(unrelated, data=b"fixed"), sentinel)
        self.assertEqual(calls, [((unrelated,), {"data": b"fixed"})])
        self.assertEqual(rows, [])
        self.assertIs(music._run, original)


    def test_actual_worker_compilation_keeps_its_own_future_flags_and_annotations(self):
        """Real compile/exec in run_child; host/frame admission is explicitly synthetic."""
        class CompilerOnlyObserver:
            def __init__(self, package):
                self.report = {"scope": "SYNTHETIC_COMPILER_CONTRACT",
                               "original_worker_returned": False}
            def profile(self, frame, event, argument):
                pass
            def finish(self):
                return self.report
        host = SimpleNamespace(platform="win32", version_info=(3, 11, 18),
            dont_write_bytecode=True,
            flags=SimpleNamespace(isolated=1, no_site=1, optimize=sys.flags.optimize),
            getprofile=sys.getprofile, setprofile=sys.setprofile)
        for inherited in (False, True):
            worker = ("from __future__ import annotations\n" if inherited else "") + (
                "import __future__\n"
                "def original(value: int) -> int:\n    return value\n"
                "expected={'value':'int','return':'int'} if " + repr(inherited) +
                " else {'value':int,'return':int}\n"
                "assert original.__annotations__==expected, original.__annotations__\n"
                "assert bool(original.__code__.co_flags & __future__.annotations.compiler_flag)=="
                + repr(inherited) + "\n")
            destination = self.root / ("own-future-" + str(inherited) + ".json")
            previous = sys.getprofile()
            with self.subTest(own_future=inherited), mock.patch.dict(globals(),
                    sys=host, FrameObserver=CompilerOnlyObserver,
                    WORKER_SHA256=sha256(worker.encode("utf-8")).hexdigest()):
                run_child(worker, self.root, destination)
            self.assertIs(sys.getprofile(), previous)
            row = json.loads(destination.read_bytes())
            self.assertEqual(row, {"scope": "SYNTHETIC_COMPILER_CONTRACT",
                                  "original_worker_returned": True})


TENSOR_PACKAGE = None


class ActualTensorContracts(unittest.TestCase):
    """Only actual small CPU tensors and original source; no checkpoint loading."""
    @classmethod
    def setUpClass(cls):
        import torch
        cls.torch = torch
        require(Path(torch.__file__).resolve().is_relative_to(TENSOR_PACKAGE),
                "The native tensor contracts loaded a different torch installation.")

    def test_actual_cpu_in_phase_tensor_is_unchanged(self):
        value = self.torch.tensor([[[1.0, -1.0], [1.0, -1.0]]], dtype=self.torch.float32)
        before = value.clone()
        result = tensor_statistics(value, "BCT")
        self.assertEqual(result["shape"], [1, 2, 2])
        self.assertAlmostEqual(result["channel_correlation"], 1.0)
        self.assertTrue(self.torch.equal(value, before))

    def test_actual_cpu_opposite_channels_are_not_reported_as_quiet_source(self):
        value = self.torch.tensor([[[1.0, -1.0], [-1.0, 1.0]]], dtype=self.torch.float32)
        result = tensor_statistics(value, "BCT")
        self.assertAlmostEqual(result["channel_correlation"], -1.0)
        self.assertEqual(result["overall"]["peak"], 1.0)

    def test_actual_noncontiguous_tensor_preserves_values_and_strides(self):
        value = self.torch.tensor([[1.0, 2.0], [3.0, 4.0], [5.0, 6.0]],
                                 dtype=self.torch.float32).transpose(0, 1)
        before, stride = value.clone(), value.stride()
        self.assertFalse(value.is_contiguous())
        result = tensor_statistics(value, "CT")
        self.assertEqual([row["mean"] for row in result["per_channel"]], [3.0, 4.0])
        self.assertTrue(self.torch.equal(value, before))
        self.assertEqual(value.stride(), stride)

    def test_non_cpu_tensor_is_refused_without_device_copy(self):
        value = self.torch.empty((1, 2), dtype=self.torch.float32, device="meta")
        with self.assertRaisesRegex(ValueError, "without device transfers"):
            tensor_statistics(value, "CT")
        self.assertEqual(value.device.type, "meta")

    def test_other_dtype_is_refused_without_promotion(self):
        value = self.torch.tensor([[1.0, 2.0]], dtype=self.torch.float16)
        with self.assertRaisesRegex(ValueError, "without dtype conversion"):
            tensor_statistics(value, "CT")
        self.assertEqual(value.dtype, self.torch.float16)

    def test_nonfinite_actual_tensor_cannot_produce_statistics(self):
        value = self.torch.tensor([[1.0, math.nan]], dtype=self.torch.float32)
        with self.assertRaisesRegex(ValueError, "nonfinite"):
            tensor_statistics(value, "CT")
        self.assertTrue(self.torch.isnan(value[0, 1]).item())

    def test_actual_tensor_above_explicit_cap_is_refused_before_copy(self):
        value = self.torch.empty((1, MAX_ELEMENTS + 1), dtype=self.torch.float32)
        with self.assertRaisesRegex(ValueError, "bounded dense geometry"):
            tensor_statistics(value, "CT")
        self.assertEqual(value.numel(), MAX_ELEMENTS + 1)

    def test_all_four_loaded_original_method_frames_match_the_retained_source(self):
        from acestep.core.generation.handler.generate_music_decode import GenerateMusicDecodeMixin
        from acestep.core.generation.handler.vae_decode_chunks import VaeDecodeChunksMixin
        from acestep.audio_utils import AudioSaver
        classes = {value.__name__: value for value in (GenerateMusicDecodeMixin, VaeDecodeChunksMixin, AudioSaver)}
        bindings, sources = compile_bindings(TENSOR_PACKAGE)
        for name, (code, filename) in bindings.items():
            owner, method = name.split(".")
            actual = getattr(classes[owner], method).__code__
            self.assertEqual(actual, code)
            self.assertEqual(actual.co_filename, filename)
        self.assertEqual(set(sources), set(SOURCE_PINS))


def run_tests(kind, expected):
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(kind)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    require(result.testsRun == expected and result.wasSuccessful()
            and not result.skipped and not result.expectedFailures and not result.unexpectedSuccesses,
            "Every exact original observation contract must pass without exclusions.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--tensor-selftest", action="store_true")
    parser.add_argument("--package-dir", type=Path)
    parser.add_argument("--qualifier", type=Path)
    parser.add_argument("--signals", type=Path)
    parser.add_argument("--latents", type=Path)
    parser.add_argument("original", nargs=argparse.REMAINDER)
    arguments = parser.parse_args(argv)
    if arguments.selftest:
        require(not arguments.tensor_selftest, "Choose one explicit observation contract phase.")
        return run_tests(SourceObservationContracts, 13)
    if arguments.tensor_selftest:
        require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 18)
                and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
                and struct.calcsize("P") == 8 and arguments.package_dir is not None,
                "Use the original isolated f317 native CPU runtime for tensor contracts.")
        global TENSOR_PACKAGE
        TENSOR_PACKAGE = arguments.package_dir.resolve(strict=True)
        sys.path.insert(0, str(TENSOR_PACKAGE))
        return run_tests(ActualTensorContracts, 8)
    if any(value is None for value in (arguments.qualifier, arguments.signals, arguments.latents)):
        parser.error("Supply the unchanged qualifier, WAV report and new bounded tensor report.")
    return observe(arguments)


if __name__ == "__main__":
    raise SystemExit(main())
