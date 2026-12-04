"""Offline ABI admission for the fixed stock Marian conversion environment only."""
import argparse
import hashlib
import importlib.metadata as metadata
import importlib.util
import json
import os
from pathlib import Path
import sys

INPUT_BLOB = "6efbaa5bf4c022c6440db6a0b19d6adf4df074c4"
CONVERTER_BLOB = "4874a8a9788e634cccbe24accd4dba5ed1912a83"


def require(value, message):
    if not value:
        raise RuntimeError(message)


def load(name, filename, expected):
    path = Path(__file__).with_name(filename)
    raw = path.read_bytes()
    require(hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() == expected,
            "Reviewed preflight helper changed.")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--wheels", type=Path, required=True)
    parser.add_argument("--host-netns", required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    require(sys.platform == "linux" and sys.version_info[:3] == (3, 12, 16)
            and sys.flags.isolated and sys.dont_write_bytecode and os.getuid() != 0,
            "Use the fixed ordinary isolated conversion interpreter.")
    require(os.readlink("/proc/self/ns/net") != args.host_netns, "Missing native network isolation.")
    require(not args.receipt.exists(), "Preflight receipt must be new.")
    report = {"schema": "resonance-marian-offline-abi/1", "status": "FAIL",
              "model_weights": "NOT_ACQUIRED_OR_OPENED", "conversion": "NOT_RUN", "inference": "NOT_RUN"}
    try:
        inputs = load("_marian_inputs", "prepare_marian_inputs.py", INPUT_BLOB)
        converter = load("_marian_converter", "convert_marian_pair_safely.py", CONVERTER_BLOB)
        _, _, closures, _ = inputs.records(args.metadata, inputs.METADATA_SHA256)
        report["installed_before"] = inputs.audit_installed(args, closures["conversion"])
        report["offline"] = converter.verify_offline()
        for key, value in {"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
                           "HF_HUB_DISABLE_TELEMETRY": "1", "TORCH_FORCE_WEIGHTS_ONLY_LOAD": "1",
                           "USE_TORCH": "1", "USE_TF": "0", "USE_FLAX": "0",
                           "TOKENIZERS_PARALLELISM": "false"}.items():
            os.environ[key] = value
        import torch
        import ctranslate2
        import sentencepiece
        from transformers import MarianMTModel, MarianTokenizer
        from sacremoses import MosesPunctNormalizer
        versions = {name: metadata.version(name) for name in converter.VERSIONS}
        require(versions == converter.VERSIONS and torch.__version__ == "2.9.1+cpu"
                and torch.version.cuda is None, "Pinned stock CPU framework versions differ.")
        torch.set_num_threads(2)
        torch.set_num_interop_threads(1)
        tensor = torch.ones((2, 2), dtype=torch.float32)
        require(float((tensor @ tensor).sum()) == 8.0, "Stock CPU tensor ABI check failed.")
        checkpoint = Path.cwd() / "owned-abi-state-dict.pt"
        require(not checkpoint.exists(), "ABI scratch checkpoint must be new.")
        torch.save({"weight": tensor}, checkpoint)
        restored = torch.load(checkpoint, weights_only=True, map_location="cpu")
        require(type(restored) is dict and set(restored) == {"weight"}
                and torch.equal(restored["weight"], tensor), "Stock safe state-dict loading failed.")
        checkpoint_identity = {"bytes": checkpoint.stat().st_size,
                               "sha256": hashlib.sha256(checkpoint.read_bytes()).hexdigest()}
        checkpoint.unlink()
        supported = sorted(ctranslate2.get_supported_compute_types("cpu"))
        require("int8" in supported or "int8_float32" in supported, "Stock CT2 CPU int8 ABI is unavailable.")
        require(MarianMTModel.__name__ == "MarianMTModel" and MarianTokenizer.__name__ == "MarianTokenizer"
                and callable(MosesPunctNormalizer(lang="en").normalize), "Stock Marian tokenizer/model class unavailable.")
        prefix = Path(sys.prefix).resolve(strict=True)
        origins = {}
        for name, expected in converter.SOURCE_HASHES.items():
            if name == "ctranslate2.converters.transformers":
                from ctranslate2.converters import TransformersConverter
            path = Path(sys.modules[name].__file__).resolve(strict=True)
            require(path.is_relative_to(prefix), "Framework source escaped the private environment.")
            row = converter.file_receipt(path)
            require(row["sha256"] == expected, "Reviewed stock framework source changed.")
            origins[name] = row
        report["installed_after"] = inputs.audit_installed(args, closures["conversion"])
        require(report["installed_after"] == report["installed_before"], "Pinned framework files changed during ABI checks.")
        report.update(status="PASS_ABI_AND_OFFLINE_SOURCE_PREFLIGHT", versions=versions,
                      framework_origins=origins, cpu_compute_types=supported,
                      synthetic_state_dict=checkpoint_identity, weights_only=True,
                      native_namespace=os.readlink("/proc/self/ns/net"))
    except BaseException as error:
        report["error_type"] = type(error).__name__
        report["error"] = str(error) if type(error) is RuntimeError else "Fixed ABI admission failed."
        raise
    finally:
        with args.receipt.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False)
            stream.write("\n")


if __name__ == "__main__":
    main()
