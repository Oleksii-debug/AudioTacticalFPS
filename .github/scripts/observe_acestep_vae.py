"""Observe the original CPU VAE in isolation; no DiT/text inference or gain repair."""
from __future__ import annotations

import argparse
from array import array
from contextlib import ExitStack
import hashlib
import importlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import runpy
import stat
import struct
import subprocess
import sys
import time
import traceback
import types

PRODUCT = "0eb9fa05721885e83b79dd007ed70ddc49909e71"
PRODUCT_TREE = "a6251f000dc59b0acb5873bf5fdfd40048a9c731"
INPUT_SHA = "c65d79a7591d2e216557c51c5604acad057af303f41f005e29f2d6d137caac15"
MODEL_REVISION = "19671f406d603126926c1b7e2adc169acbcade22"
SOURCE_REVISION = "ca1e85fe9430179831e6bc6be790c332190a3866"
SILENCE_SLICE_SHA = "d3dc2f3fe57f01917624cab1da7f44b4017032eea9981a95342d0c5ac633d5cf"
SOURCE_PINS = {
    "carr-library/packaging/build_acestep_companion.py": "d583eb7821f675d7aa4782621b9f2a8cface2aca",
    "carr-library/packaging/acestep-cpu-inputs.json": "a8f2676d9368fabef8f0d921cc4f8ea2815104a7",
    "carr-library/packaging/windows-acestep-cpu-cp311.lock": "d190a542f04558a576edd07f5db0a01958e7cf02",
    "carr-library/scripts/windows_acestep_qualification.py": "003752b33de575d855e14c5f7cf5626338a5f418",
    ".github/scripts/observe_acestep_latents.py": "b80b3bc82d6251706878b839600bc9bfbf9ed1f8",
    ".github/scripts/inspect_acestep_silence_latent.py": "93b374510fe07c2ed0e2da9f3c5d57e7149db49b",
}
ASSETS = {
    "vae/config.json": (425, "14e019904df567f26df750317a70e2bd08f9f8f3c40ff4a24c97d1cd3f20ccd2"),
    "vae/diffusion_pytorch_model.safetensors": (337431388, "da17edb604c40deaf09e9b24974e590d1ca83a374070e5d0884cfa4bed9a99b0"),
    "acestep-v15-turbo/silence_latent.pt": (3841215, "a778e9dd942f5e8b2c09c55370782d318834432b03dabbcdf70e6ed49ad6358b"),
}
RATE, FRAMES, CHANNELS, LATENT_FRAMES = 48000, 480000, 2, 250
MAX_WAVE_BYTES = FRAMES * CHANNELS * 4
MAX_JSON = 1024 * 1024
CHILD_SECONDS = 1200
LOADING_FIELDS = ("missing_keys", "unexpected_keys", "mismatched_keys", "error_msgs")
WAV_NAMES = ("authored-sine.wav", "original-silence-decoded.wav", "authored-sine-roundtrip.wav")


def require(value, message):
    if not value:
        raise ValueError(message)


def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns,
            info.st_nlink, getattr(info, "st_file_attributes", 0))


def directory(path):
    path = Path(path).absolute()
    for part in (*reversed(path.parents), path):
        row = part.lstat()
        require(stat.S_ISDIR(row.st_mode) and not part.is_symlink()
                and not getattr(row, "st_file_attributes", 0) & 0x400,
                "Use an existing ordinary diagnostic directory without redirection.")
    return path.resolve(strict=True)


def ordinary(path):
    row = Path(path).lstat()
    require(stat.S_ISREG(row.st_mode) and row.st_nlink == 1
            and not getattr(row, "st_file_attributes", 0) & 0x400,
            "Use one original ordinary file without aliases or redirection.")
    return row


class Held:
    """Hash the same descriptor and pathname before and after the native experiment."""
    def __init__(self, path, size, expected, stack):
        self.path = Path(path)
        directory(self.path.parent)
        self.before = ordinary(self.path)
        require(type(size) is int and 0 <= size <= 512 * 1024**2
                and self.before.st_size == size and len(expected) == 64,
                "The independently pinned diagnostic input has another size.")
        self.size, self.expected = size, expected
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(self.path, flags)
        try:
            self.stream = os.fdopen(fd, "rb")
        except BaseException:
            os.close(fd)
            raise
        stack.enter_context(self.stream)
        self.verify()

    def verify(self):
        require(identity(os.fstat(self.stream.fileno())) == identity(self.before)
                and identity(ordinary(self.path)) == identity(self.before),
                "The held diagnostic input changed identity.")
        self.stream.seek(0)
        sha, used = hashlib.sha256(), 0
        while chunk := self.stream.read(1024 * 1024):
            used += len(chunk)
            require(used <= self.size, "The held diagnostic input grew.")
            sha.update(chunk)
        require(used == self.size and sha.hexdigest() == self.expected
                and identity(os.fstat(self.stream.fileno())) == identity(self.before)
                and identity(ordinary(self.path)) == identity(self.before),
                "The original diagnostic input bytes changed.")
        self.stream.seek(0)
        return {"bytes": used, "sha256": sha.hexdigest()}

    def bytes(self, maximum):
        require(self.size <= maximum, "This bounded read must not load large model weights.")
        self.verify()
        raw = self.stream.read(self.size + 1)
        require(len(raw) == self.size and digest(raw) == self.expected, "The held input read changed.")
        self.stream.seek(0)
        return raw


def read_bytes(path, maximum):
    info = ordinary(path)
    require(info.st_size <= maximum, "The source or receipt exceeds its byte bound.")
    with Path(path).open("rb") as stream:
        require(identity(os.fstat(stream.fileno())) == identity(info), "The bounded input changed before read.")
        raw = stream.read(maximum + 1)
        require(len(raw) == info.st_size and identity(os.fstat(stream.fileno())) == identity(info)
                and identity(ordinary(path)) == identity(info), "The bounded input changed during read.")
    return raw


def write_new(path, raw):
    require(type(raw) is bytes and len(raw) <= 16 * 1024**2, "The diagnostic output exceeds its fixed bound.")
    directory(Path(path).parent)
    with Path(path).open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return {"bytes": len(raw), "sha256": digest(raw)}


def write_json(path, value):
    raw = (json.dumps(value, sort_keys=True, ensure_ascii=True, indent=2, allow_nan=False) + "\n").encode("ascii")
    require(len(raw) <= MAX_JSON, "The complete causal report exceeds its explicit bound.")
    return write_new(path, raw)


def checked_sources(diagnostic):
    rows = {}
    for name, expected in SOURCE_PINS.items():
        raw = read_bytes(diagnostic / name, 256 * 1024)
        require(blob(raw) == expected, "An original reviewed runtime/helper changed: " + name)
        rows[name] = {"git_blob": expected, "bytes": len(raw), "sha256": digest(raw)}
    return rows


def module(path, name, expected):
    raw = read_bytes(path, 256 * 1024)
    require(blob(raw) == expected, "An exact diagnostic dependency changed.")
    result = types.ModuleType(name)
    result.__file__ = str(path)
    # Dataclass annotations resolve through the real registered diagnostic module.
    sys.modules[name] = result
    try:
        exec(compile(raw, str(path), "exec", dont_inherit=True, optimize=sys.flags.optimize), result.__dict__)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return result


def selected_assets(inputs):
    require(inputs.get("product_sha") == PRODUCT and inputs.get("source", {}).get("revision") == SOURCE_REVISION
            and inputs.get("model", {}).get("repository") == "ACE-Music/Ace-Step1.5"
            and inputs["model"].get("revision") == MODEL_REVISION, "The original model/source authority changed.")
    rows = inputs["model"].get("files")
    require(type(rows) is list and len(rows) == 18, "The original model closure changed.")
    chosen = {}
    for name, (size, expected) in ASSETS.items():
        matching = [row for row in rows if row.get("path") == name]
        url = ("https://huggingface.co/ACE-Music/Ace-Step1.5/resolve/" + MODEL_REVISION + "/" + name + "?download=true")
        require(len(matching) == 1 and matching[0].get("bytes") == size
                and matching[0].get("sha256") == expected and matching[0].get("url") == url,
                "A fixed VAE diagnostic input changed or is ambiguous: " + name)
        chosen[name] = dict(matching[0])
    require(sum(row["bytes"] for row in chosen.values()) == 341273028,
            "Only the original VAE/config/silence input total is permitted.")
    return chosen


def check_input_inventory(root, chosen):
    root = directory(root)
    actual = set()
    for parent, dirs, files in os.walk(root, followlinks=False):
        for name in dirs:
            directory(Path(parent) / name)
        for name in files:
            path = Path(parent) / name
            ordinary(path)
            actual.add(path.relative_to(root).as_posix())
    require(actual == set(chosen), "Only the three original diagnostic inputs may exist.")
    with ExitStack() as stack:
        held = {name: Held(root / name, row["bytes"], row["sha256"], stack) for name, row in chosen.items()}
        return {name: value.verify() for name, value in held.items()}


def acquire_selected(root, chosen, downloader, verify_prepared):
    require(not os.path.lexists(root), "Use a new diagnostic input directory.")
    parent = directory(root.parent)
    parent_identity = (parent.stat().st_dev, parent.stat().st_ino)
    verify_prepared()
    root.mkdir()
    root_identity = (root.stat().st_dev, root.stat().st_ino)
    for name, row in chosen.items():
        downloader(row, root / name)
    # Never re-seal modified runtime bytes after potentially long downloads.
    verify_prepared()
    require((directory(root).stat().st_dev, root.stat().st_ino) == root_identity
            and (directory(parent).stat().st_dev, parent.stat().st_ino) == parent_identity,
            "An owned acquisition directory was replaced.")
    return check_input_inventory(root, chosen)


def installed_host_identity(product):
    # Preload the installed packages before the existing builder adds its source
    # tree for packaging-only helpers. No source package may replace this wheel.
    namespace = {}
    exec(runpy.run_path(str(product / "scripts/ci_check.py"))["INSTALLED_IDENTITY"], namespace)
    packages = {name: Path(importlib.import_module(name).__file__).resolve().parent
                for name in ("carr_library", "bootstrap")}
    site = (Path(sys.prefix) / "Lib/site-packages").resolve(strict=True)
    require(all(path.is_relative_to(site) for path in packages.values()),
            "The controller must use its installed exact product wheel.")
    return namespace["verify_packaged_python"](product, packages)


def host_context(args):
    diagnostic, product, work = directory(args.diagnostic), directory(args.product), directory(args.work)
    require(not work.is_relative_to(diagnostic) and not work.is_relative_to(product.parent)
            and not diagnostic.is_relative_to(work) and not product.parent.is_relative_to(work),
            "Acquisition and results must stay outside both source checkouts.")
    for ref, expected in (("HEAD", PRODUCT), ("HEAD^{tree}", PRODUCT_TREE)):
        actual = subprocess.check_output(["git", "-C", str(product.parent), "rev-parse", ref],
                                         timeout=10, text=True).strip()
        require(actual == expected, "The separate fixed application source changed.")
    subprocess.run(["git", "-C", str(product.parent), "diff", "--exit-code", "--quiet", "HEAD", "--"],
                   timeout=10, check=True)
    sources = checked_sources(diagnostic)
    installed_host_identity(product)
    builder = module(diagnostic / "carr-library/packaging/build_acestep_companion.py",
                     "causal_existing_ace_builder", SOURCE_PINS["carr-library/packaging/build_acestep_companion.py"])
    pins, raw, _lock = builder.inputs()
    require(digest(raw) == INPUT_SHA, "The complete original input record changed.")
    chosen = selected_assets(pins)
    prepared_raw = read_bytes(work / "prepared-runtime.json", 16 * 1024**2)
    require(digest(prepared_raw) == args.preparation_sha256, "Use the exact original runtime preparation.")
    prepared = json.loads(prepared_raw)
    require(prepared.get("status") == "PREPARED_RUNTIME" and prepared.get("product_sha") == PRODUCT
            and prepared.get("input_sha256") == INPUT_SHA, "The prepared native runtime has another authority.")
    def verify():
        require(read_bytes(work / "prepared-runtime.json", 16 * 1024**2) == prepared_raw,
                "The retained original preparation record changed.")
        builder._check_inventory(work / "companion", prepared["files"])
    verify()
    return diagnostic, product, work, builder, chosen, prepared, sources, verify


def acquire(args):
    _diag, _product, work, builder, chosen, _prepared, sources, verify = host_context(args)
    imports = json.loads(read_bytes(args.evidence / "native-imports.json", MAX_JSON))
    require(imports.get("status") == "PASS" and imports.get("product_sha") == PRODUCT
            and imports.get("pcm_file_qualification") == "PASS", "Actual original native imports must precede weights.")
    observed = builder.capacity(work)
    builder.admit_capacity(observed, sum(row["bytes"] for row in chosen.values()) + 1024**3)
    inventory = acquire_selected(work / "vae-inputs", chosen, builder.download, verify)
    report = {"status": "INPUTS_VERIFIED", "scope": "VAE_ONLY_CAUSAL_DIAGNOSTIC",
              "product_sha": PRODUCT, "model_revision": MODEL_REVISION, "sources": sources,
              "resources": observed, "files": inventory, "preparation_sha256": args.preparation_sha256,
              "dit_or_text_weights_acquired": False, "native_experiment": "NOT_RUN"}
    write_json(args.evidence / "vae-inputs.json", report)
    print(json.dumps(report, ensure_ascii=True), flush=True)


def checked_loading(value):
    require(type(value) is dict and set(value) == set(LOADING_FIELDS)
            and all(type(value[name]) is list for name in LOADING_FIELDS),
            "The original loader returned an unrecognized loading_info record.")
    raw = json.dumps(value, ensure_ascii=True, sort_keys=True, allow_nan=False).encode("ascii")
    require(len(raw) <= 128 * 1024, "Complete original loading diagnostics exceed their bound.")
    return {name: value[name] for name in LOADING_FIELDS}


def sine_bytes(frames=FRAMES):
    require(type(frames) is int and 0 < frames <= FRAMES and sys.byteorder == "little" and array("f").itemsize == 4,
            "Use the bounded little-endian float32 authored input.")
    values = array("f")
    for frequency in (440, 660):
        values.extend(0.1 * math.sin(2 * math.pi * frequency * frame / RATE) for frame in range(frames))
    return values.tobytes()


def float_wav_bytes(planar, frames):
    require(type(planar) is bytes and type(frames) is int and 0 < frames <= FRAMES
            and len(planar) == frames * CHANNELS * 4, "A complete bounded stereo float32 waveform is required.")
    values = array("f")
    values.frombytes(planar)
    require(sys.byteorder == "little" and values.itemsize == 4 and all(math.isfinite(x) for x in values),
            "Authored evidence must be finite little-endian float32.")
    interleaved = bytearray(len(planar))
    for channel in range(CHANNELS):
        for frame in range(frames):
            incoming, outgoing = 4 * (channel * frames + frame), 4 * (frame * CHANNELS + channel)
            interleaved[outgoing:outgoing + 4] = planar[incoming:incoming + 4]
    header = struct.pack("<4sI4s4sIHHIIHH4sII4sI",
        b"RIFF", 48 + len(interleaved), b"WAVE", b"fmt ", 16, 3, CHANNELS, RATE,
        RATE * CHANNELS * 4, CHANNELS * 4, 32, b"fact", 4, frames, b"data", len(interleaved))
    require(len(header) == 56, "The exact authored IEEE-float WAV geometry changed.")
    return header + interleaved


def compare_audio(original, reconstructed, frames=FRAMES):
    require(type(frames) is int and 0 < frames <= FRAMES
            and len(original) == len(reconstructed) == frames * 2 * 4,
            "Compare only complete equal stereo float32 timelines.")
    first, second = array("f"), array("f")
    first.frombytes(original)
    second.frombytes(reconstructed)
    require(all(math.isfinite(x) for x in first) and all(math.isfinite(x) for x in second),
            "Do not derive comparisons from nonfinite samples.")
    rows = []
    for channel in range(2):
        start, end = channel * frames, (channel + 1) * frames
        ma = math.fsum(first[start:end]) / frames
        mb = math.fsum(second[start:end]) / frames
        va = math.fsum((first[i] - ma)**2 for i in range(start, end)) / frames
        vb = math.fsum((second[i] - mb)**2 for i in range(start, end)) / frames
        cov = math.fsum((first[i] - ma) * (second[i] - mb) for i in range(start, end)) / frames
        rows.append({"channel": channel,
            "rmse": math.sqrt(math.fsum((first[i] - second[i])**2 for i in range(start, end)) / frames),
            "correlation": cov / math.sqrt(va * vb) if va and vb else None,
            "input_ac_rms": math.sqrt(va), "output_ac_rms": math.sqrt(vb),
            "output_to_input_ac_rms_ratio": math.sqrt(vb / va) if va else None,
            "sample_shift_or_gain_applied": False})
    return rows


def require_geometry(value, shape, torch):
    require(isinstance(value, torch.Tensor) and tuple(value.shape) == shape
            and value.device.type == "cpu" and value.dtype == torch.float32
            and value.layout == torch.strided and value.numel() * 4 <= 8 * 1024**2,
            "The actual VAE returned another device, dtype or bounded ten-second geometry.")


def observe_audio(value, name, observer, output, torch):
    require(name in WAV_NAMES, "Only authored diagnostic audio may be retained.")
    require_geometry(value, (1, 2, FRAMES), torch)
    stats = observer.tensor_statistics(value, "BCT")
    raw = value.detach().contiguous().numpy().tobytes(order="C")
    require(digest(raw) == stats["sha256"], "The waveform changed between observation and retention.")
    record = write_new(output / name, float_wav_bytes(raw, FRAMES))
    record.update(frames=FRAMES, channels=CHANNELS, sample_rate=RATE,
                  subtype="IEEE_FLOAT_32", raw_planar_sha256=stats["sha256"])
    return stats, raw, record


def native(args):
    require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 18)
            and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.flags.utf8_mode,
            "Use the original full f317 Windows interpreter with -I -S -B -X utf8.")
    diagnostic, work, product = directory(args.diagnostic), directory(args.work), directory(args.product)
    output = directory(args.evidence / "vae-authored")
    root, runtime = work / "companion", work / "companion/runtime"
    require(Path(sys.executable).resolve() == (runtime / "python.exe").resolve(),
            "The native experiment must use the exact prepared interpreter.")
    report = {"schema": "resonance-original-vae-causal-observation/1", "status": "FAIL",
        "scope": "VAE_ONLY_CAUSAL_DIAGNOSTIC", "product_sha": PRODUCT, "product_tree": PRODUCT_TREE,
        "model_revision": MODEL_REVISION, "upstream_revision": SOURCE_REVISION,
        "original_full_music_run": {"run_id": 47171021658, "job_id": 144484092936, "terminal_result": "FAIL"},
        "dit_or_text_inference": "NOT_RUN", "gain_or_normalization_modified": False,
        "quality": "NOT_ATTESTED", "listening": "NOT_RUN", "distribution": "NOT_CLEARED",
        "audio_scope": "AUTHORED_SYNTHETIC_SINE_AND_ORIGINAL_SILENCE_DECODE_ONLY",
        "preparation_sha256": args.preparation_sha256, "phase": "admission", "errors": [], "audio": {}}
    error = None
    started = time.monotonic()
    try:
        report["sources"] = checked_sources(diagnostic)
        raw_inputs = read_bytes(root / "provenance/acestep-cpu-inputs.json", 128 * 1024)
        require(digest(raw_inputs) == INPUT_SHA, "The original CPU input record changed.")
        inputs = json.loads(raw_inputs)
        chosen = selected_assets(inputs)
        prepared_raw = read_bytes(work / "prepared-runtime.json", 16 * 1024**2)
        require(digest(prepared_raw) == args.preparation_sha256, "The original preparation identity changed.")
        files = json.loads(prepared_raw)["files"]
        report["inputs_before"] = check_input_inventory(work / "vae-inputs", chosen)
        site = directory(runtime / "Lib/site-packages")
        sys.path.insert(0, str(site))
        versions = {row.metadata["Name"].lower().replace("_", "-"): row.version
                    for row in importlib.metadata.distributions(path=[str(site)])}
        require(versions == {row["name"]: row["version"] for row in inputs["wheels"]},
                "The actual bundled runtime differs from the unchanged forty-four-wheel closure.")
        report["versions"] = versions
        import torch
        import soundfile
        from diffusers.models import AutoencoderOobleck
        require(torch.__version__ == "2.7.1+cpu" and torch.version.cuda is None and not torch.cuda.is_available(),
                "Use only the original CPU Torch runtime.")
        torch.set_num_threads(2)
        torch.manual_seed(42)
        report["cpu_threads"] = torch.get_num_threads()
        report["module_sources"] = {}
        for name in ("torch", "soundfile", "diffusers", "diffusers.models.autoencoders.autoencoder_oobleck",
                     "diffusers.models.modeling_utils", "safetensors"):
            loaded = importlib.import_module(name)
            path = Path(loaded.__file__).resolve(strict=True)
            require(path.is_relative_to(site), "A native experiment module loaded outside the prepared runtime.")
            relative = path.relative_to(root).as_posix()
            raw = read_bytes(path, 2 * 1024**2)
            require(files.get(relative) == digest(raw), "A loaded source differs from the original prepared bytes.")
            report["module_sources"][name] = {"path": relative, "bytes": len(raw), "sha256": digest(raw)}
        native_api = runpy.run_path(str(product / "scripts/public_windows_asr_probe.py"))
        native_api["require_bundled_native_modules"](report, runtime, phase="VAE causal before")
        observer = module(diagnostic / ".github/scripts/observe_acestep_latents.py", "causal_tensor_observer",
                          SOURCE_PINS[".github/scripts/observe_acestep_latents.py"])
        passive = module(diagnostic / ".github/scripts/inspect_acestep_silence_latent.py", "causal_passive_silence",
                         SOURCE_PINS[".github/scripts/inspect_acestep_silence_latent.py"])
        with ExitStack() as stack:
            held = {name: Held(work / "vae-inputs" / name, row["bytes"], row["sha256"], stack)
                    for name, row in chosen.items()}
            config = json.loads(held["vae/config.json"].bytes(425))
            require(config.get("_class_name") == "AutoencoderOobleck" and config.get("audio_channels") == 2
                    and config.get("decoder_input_channels") == 64
                    and config.get("downsampling_ratios") == [2, 4, 4, 6, 10]
                    and config.get("sampling_rate") == RATE, "Use the exact original 48kHz VAE architecture.")
            report["original_config"] = config
            report["phase"] = "loading_original_vae"
            write_json(output / "phase-loading.json", report)
            vae, info = AutoencoderOobleck.from_pretrained(
                str(work / "vae-inputs/vae"), torch_dtype=torch.float32,
                local_files_only=True, use_safetensors=True, output_loading_info=True)
            report["loading_info"] = checked_loading(info)
            write_json(output / "loading-info.json", {"loading_info": report["loading_info"], "config": config})
            require(not any(info.values()), "The original VAE did not load all checkpoint keys exactly.")
            vae.to(device="cpu", dtype=torch.float32).eval()
            require(vae.hop_length == 1920 and vae.sampling_rate == RATE and not vae.use_slicing,
                    "The original direct CPU VAE geometry changed.")
            params = list(vae.parameters())
            require(params and all(p.device.type == "cpu" and p.dtype == torch.float32 for p in params),
                    "The original VAE parameters must remain CPU float32.")
            report["model"] = {"parameters": sum(p.numel() for p in params),
                "tensors": len(params), "dtype": "torch.float32", "device": "cpu",
                "training": vae.training, "hop_length": vae.hop_length, "slicing": vae.use_slicing,
                "latent_sampling": "MODE_NO_RANDOM_SAMPLE"}
            del params
            payloads, _inventory = passive.archive_parts(
                held["acestep-v15-turbo/silence_latent.pt"].bytes(3841215))
            _description, silence_raw = passive.passive_slice(payloads)
            del payloads
            require(len(silence_raw) == 64000 and digest(silence_raw) == SILENCE_SLICE_SHA,
                    "The first 250 original silence frames changed.")
            silence = torch.frombuffer(bytearray(silence_raw), dtype=torch.float32).reshape(1, 250, 64).transpose(1, 2).contiguous()
            require_geometry(silence, (1, 64, LATENT_FRAMES), torch)
            report["silence_latents"] = observer.tensor_statistics(silence.transpose(1, 2), "BTC")
            require(report["silence_latents"]["sha256"] == SILENCE_SLICE_SHA, "The original silence layout changed.")
            with torch.inference_mode():
                report["phase"] = "decode_original_silence"
                write_json(output / "phase-silence.json", report)
                decoded_silence = vae.decode(silence, return_dict=False)[0]
                stats, _raw, audio = observe_audio(decoded_silence, WAV_NAMES[1], observer, output, torch)
                report["silence_output"], report["audio"][WAV_NAMES[1]] = stats, audio
                del decoded_silence, _raw, silence, silence_raw
                raw_input = sine_bytes()
                authored = torch.frombuffer(bytearray(raw_input), dtype=torch.float32).reshape(1, 2, FRAMES)
                stats, verified_input, audio = observe_audio(authored, WAV_NAMES[0], observer, output, torch)
                require(raw_input == verified_input, "The authored sine was changed before encoding.")
                report["sine_input"], report["audio"][WAV_NAMES[0]] = stats, audio
                report["sine_recipe"] = {"frames": FRAMES, "sample_rate": RATE, "channels": 2,
                    "frequencies_hz": [440, 660], "amplitude": 0.1, "initial_phase_radians": 0,
                    "dtype": "float32", "gain_after_authorship": "NONE"}
                report["phase"] = "encode_authored_sine"
                write_json(output / "phase-sine.json", report)
                encoded = vae.encode(authored).latent_dist.mode()
                require_geometry(encoded, (1, 64, LATENT_FRAMES), torch)
                report["sine_latents"] = observer.tensor_statistics(encoded.transpose(1, 2), "BTC")
                report["phase"] = "decode_authored_sine"
                decoded = vae.decode(encoded, return_dict=False)[0]
                stats, reconstructed, audio = observe_audio(decoded, WAV_NAMES[2], observer, output, torch)
                report["sine_output"], report["audio"][WAV_NAMES[2]] = stats, audio
                report["sine_comparison"] = compare_audio(raw_input, reconstructed)
                require(observer.tensor_statistics(authored, "BCT") == report["sine_input"],
                        "The original authored input changed during the VAE roundtrip.")
                del decoded, reconstructed, encoded, authored, verified_input, raw_input
            report["inputs_after"] = {name: item.verify() for name, item in held.items()}
            require(report["inputs_after"] == report["inputs_before"], "Original VAE inputs changed during execution.")
        native_api["require_bundled_native_modules"](report, runtime, phase="VAE causal after")
        require(checked_sources(diagnostic) == report["sources"], "The diagnostic's original dependencies changed.")
        report.update(status="OBSERVED", phase="complete", original_inputs_unchanged=True,
                      actual_encode_calls=1, actual_decode_calls=2)
    except BaseException as caught:
        error = caught
        report["errors"].append({"type": type(caught).__name__, "message": str(caught)[:4096],
                                 "traceback": traceback.format_exc()[-16384:]})
    report["elapsed_seconds"] = time.monotonic() - started
    write_json(output / "vae-native.json", report)
    if error is not None:
        raise error
    return report


def require_native_report(report, expected_inputs):
    require(report.get("status") == "OBSERVED" and report.get("product_sha") == PRODUCT
            and report.get("product_tree") == PRODUCT_TREE and report.get("model_revision") == MODEL_REVISION
            and report.get("errors") == [] and report.get("original_inputs_unchanged") is True
            and report.get("inputs_before") == report.get("inputs_after") == expected_inputs
            and report.get("actual_encode_calls") == 1 and report.get("actual_decode_calls") == 2
            and report.get("gain_or_normalization_modified") is False
            and report.get("dit_or_text_inference") == "NOT_RUN"
            and set(report.get("audio", {})) == set(WAV_NAMES),
            "The complete original VAE observation did not finish with its exact inputs.")
    require(not any(checked_loading(report.get("loading_info")).values()),
            "A partial model load cannot be labeled a complete VAE observation.")
    return report


def run(args):
    diagnostic, product, work, builder, chosen, _prepared, sources, verify = host_context(args)
    from carr_library.audio.capture_process import run_process
    from carr_library.audio.capture_types import AudioBudget
    count = installed_host_identity(product)
    observed = builder.capacity(work)
    builder.admit_capacity(observed, 1024**3)
    inputs = check_input_inventory(work / "vae-inputs", chosen)
    output = args.evidence / "vae-authored"
    require(not os.path.lexists(output), "Use a new authored-output directory.")
    output.mkdir()
    output_identity = (output.stat().st_dev, output.stat().st_ino)
    temp = work / "vae-local-state"
    temp.mkdir()
    environment = dict(os.environ, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1", HF_HUB_DISABLE_IMPLICIT_TOKEN="1",
        HF_HOME=str(temp), TORCH_HOME=str(temp), XDG_CACHE_HOME=str(temp),
        TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp), PYTHONDONTWRITEBYTECODE="1",
        OMP_NUM_THREADS="2", MKL_NUM_THREADS="2", OPENBLAS_NUM_THREADS="1")
    report = {"schema": "resonance-original-vae-owned-process/1", "status": "FAIL",
        "product_sha": PRODUCT, "source_tree": PRODUCT_TREE, "sources": sources,
        "verified_packaged_python_files": count, "resources_before": observed,
        "inputs": inputs, "preparation_sha256": args.preparation_sha256,
        "model_inference_scope": "VAE_ONLY", "full_music_inference": "NOT_RUN",
        "quality": "NOT_ATTESTED", "distribution": "NOT_CLEARED"}
    error = None
    try:
        command = [str(work / "companion/runtime/python.exe"), "-I", "-S", "-B", "-X", "utf8",
                   str(Path(__file__).resolve()), "native", "--diagnostic", str(diagnostic),
                   "--product", str(product), "--work", str(work), "--evidence", str(args.evidence),
                   "--preparation-sha256", args.preparation_sha256]
        result = run_process(command, budget=AudioBudget(timeout=CHILD_SECONDS,
            max_log_bytes=1024**2, max_output_bytes=32 * 1024**2, max_staging_files=64,
            reserve_disk_bytes=1024**3), owned_tree=True, allow_failure=True,
            watch=(output,), cwd=temp, env=environment)
        report["child"] = {"returncode": result.returncode, "elapsed": result.elapsed, "owned_family_joined": True}
        report["stdout"] = write_new(args.evidence / "vae-child.stdout.txt", result.stdout)
        report["stderr"] = write_new(args.evidence / "vae-child.stderr.txt", result.stderr)
        require(result.returncode == 0, "The actual owned VAE child failed; retain its original report and diagnostics.")
        raw = read_bytes(output / "vae-native.json", MAX_JSON)
        actual = require_native_report(json.loads(raw), inputs)
        for name, record in actual["audio"].items():
            info = ordinary(output / name)
            require(info.st_size == record["bytes"] <= MAX_WAVE_BYTES + 56,
                    "An authored audio artifact changed length.")
            with ExitStack() as stack:
                Held(output / name, record["bytes"], record["sha256"], stack).verify()
        report["native_report"] = {"bytes": len(raw), "sha256": digest(raw)}
        report["audio"] = actual["audio"]
        report["status"] = "OBSERVED"
    except BaseException as caught:
        error = caught
        report["error"] = {"type": type(caught).__name__, "message": str(caught)[:4096]}
    finally:
        try:
            verify()
            require(check_input_inventory(work / "vae-inputs", chosen) == inputs,
                    "The complete original causal inputs changed.")
            require((directory(output).stat().st_dev, output.stat().st_ino) == output_identity,
                    "The owned authored evidence directory changed.")
            require(checked_sources(diagnostic) == sources, "The original diagnostic dependencies changed.")
            report["prepared_runtime_unchanged"] = True
        except BaseException as final_error:
            report["status"] = "FAIL"
            report["final_integrity_error"] = {"type": type(final_error).__name__, "message": str(final_error)[:4096]}
            if error is None:
                error = final_error
            else:
                error.add_note("Final diagnostic integrity refusal: " + str(final_error))
        write_json(args.evidence / "vae-process.json", report)
    if error is not None:
        raise error
    print(json.dumps(report, ensure_ascii=True), flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("acquire", "run", "native"))
    parser.add_argument("--diagnostic", type=Path, required=True)
    parser.add_argument("--product", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--preparation-sha256", required=True)
    args = parser.parse_args()
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
            "Use the isolated bytecode-free UTF-8 diagnostic interpreter.")
    args.evidence = directory(args.evidence)
    if args.phase != "native":
        require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 9),
                "Use the original Windows x64 controller.")
    globals()[args.phase](args)


if __name__ == "__main__":
    main()
