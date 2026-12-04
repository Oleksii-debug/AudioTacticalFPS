"""Source-only candidate for exact official Marian pair conversion.

No downloading or inference. A separately reviewed complete metadata contract
is mandatory; the unbound preparation template is deliberately refused.
The caller owns the pinned environment, offline namespace and finite lifetime.
The delivered direction retains exact original tokenizer/card bytes and notices.
"""
from pathlib import Path
import argparse
import errno
import hashlib
import importlib.metadata as metadata
import json
import os
import re
import socket
import stat
import sys
import time

MODELS = {
    "en-uk": {
        "repository": "Helsinki-NLP/opus-mt-en-uk",
        "revision": "634fdc4b28bf0c8a1d4359cbbcfb29190a09dc0e",
        "weight_bytes": 305081481,
        "weight_sha256": "1fc8dc07ff5880253c0a51946f28ee4977efb84fa4e4586258994845b7384780",
        "beams": 4,
    },
    "uk-en": {
        "repository": "Helsinki-NLP/opus-mt-uk-en",
        "revision": "1b9a2a0d1aa2a329d8476d2be5c7b0b27d5397b0",
        "weight_bytes": 305081481,
        "weight_sha256": "db67251736c28c6c703ce2ad11fbf2134f0d95b7ef053352d9e9df0f1b7ec633",
        "beams": 6,
    },
}
INPUT_FILES = frozenset({
    "pytorch_model.bin", "README.md", "config.json", "generation_config.json",
    "source.spm", "target.spm", "vocab.json", "tokenizer_config.json",
})
VERSIONS = {
    "torch": "2.9.1+cpu", "transformers": "4.57.6",
    "ctranslate2": "4.9.1", "sentencepiece": "0.2.3",
    "numpy": "1.26.4", "sacremoses": "0.1.1",
}
APACHE_SHA256 = "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"
APACHE_BYTES = 11358
TOKENIZER_FILES = INPUT_FILES - {"pytorch_model.bin"}
SOURCE_HASHES = {
    "ctranslate2.converters.transformers": "69b43681a70248d11f92dc80cf034278acb8a6e2cca1b96bcfc3f5cfc7c50e14",
    "transformers.modeling_utils": "bf1c6b2a43cf7c36fb79f37c981424dd6ae78eb863fcaa5d2a37e76c9828611d",
    "transformers.models.marian.tokenization_marian": "e0ec7547cd7c839738c7fa51e3526025f3a101939a2d74d10e03903d0ace9115",
}

def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def file_receipt(path):
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1,
            "Expected one ordinary owned file: " + str(path))
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    fd = os.open(path, flags)
    digest = hashlib.sha256()
    git = hashlib.sha1(b"blob " + str(before.st_size).encode("ascii") + b"\0")
    identity = lambda row: (row.st_dev, row.st_ino, row.st_size, row.st_mtime_ns, row.st_ctime_ns)
    try:
        require(identity(os.fstat(fd)) == identity(before), "File changed before reading")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            while block := stream.read(1024 * 1024):
                digest.update(block)
                git.update(block)
        require(identity(os.fstat(fd)) == identity(before), "File changed while reading")
    finally:
        os.close(fd)
    require(identity(path.lstat()) == identity(before), "File path changed while reading")
    return {"bytes": before.st_size, "sha256": digest.hexdigest(), "git_blob": git.hexdigest()}


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate contract field")
        result[key] = value
    return result


def load_contract(path, expected_sha256):
    require(re.fullmatch(r"[0-9a-f]{64}", expected_sha256) is not None,
            "Exact reviewed metadata identity required")
    before = file_receipt(path)
    require(before["bytes"] <= 1024 * 1024 and before["sha256"] == expected_sha256,
            "Reviewed metadata identity differs")
    value = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    require(file_receipt(path) == before, "Metadata changed while parsing")
    require(type(value) is dict and set(value) == {"schema", "status", "models"},
            "Complete official pair metadata required")
    require(value["schema"] == "resonance-marian-official-inputs/1"
            and value["status"] == "PINNED" and type(value["models"]) is dict
            and set(value["models"]) == set(MODELS), "Unbound model metadata")
    for direction, fixed in MODELS.items():
        row = value["models"][direction]
        require(type(row) is dict and set(row) == {"repository", "revision", "license", "files"},
                "Exact model metadata shape required")
        require(row["repository"] == fixed["repository"] and row["revision"] == fixed["revision"]
                and row["license"] == "Apache-2.0", "Unexpected official model identity")
        require(type(row["files"]) is dict and set(row["files"]) == INPUT_FILES,
                "Complete tokenizer/model metadata required")
        for name, info in row["files"].items():
            require(type(info) is dict and set(info) == {"bytes", "kind", "digest"},
                    "Complete file identity required")
            require(type(info["bytes"]) is int and 0 < info["bytes"] <= 320 * 1024**2
                    and info["kind"] in ("sha256", "git_blob")
                    and type(info["digest"]) is str
                    and re.fullmatch(r"[0-9a-f]{64}" if info["kind"] == "sha256"
                                     else r"[0-9a-f]{40}", info["digest"]) is not None,
                    "Unbound official file identity")
        weight = row["files"]["pytorch_model.bin"]
        require(weight["bytes"] == fixed["weight_bytes"] and weight["kind"] == "sha256"
                and weight["digest"] == fixed["weight_sha256"],
                "Official checkpoint bytes differ")
        require(sum(item["bytes"] for name, item in row["files"].items()
                    if name != "pytorch_model.bin") <= 16 * 1024**2,
                "Tokenizer metadata allowance exceeded")
    return value, before


def verify_assets(root, expected):
    require(root.is_dir() and not root.is_symlink(), "Expected ordinary model directory")
    require(root.resolve(strict=True) == root, "Official source path must be canonical")
    require({p.name for p in root.iterdir()} == INPUT_FILES, "Official checkpoint file set changed")
    result = {}
    for name, expected_row in sorted(expected.items()):
        row = file_receipt(root / name)
        require(row["bytes"] == expected_row["bytes"]
                and row[expected_row["kind"]] == expected_row["digest"],
                "Official asset differs: " + name)
        result[name] = row
    return result

def verified_copy(source, destination, expected):
    """Copy one admitted ordinary file into a new file, then verify both ends."""
    require(file_receipt(source) == expected, "Source changed before delivery copy")
    with source.open("rb") as incoming, destination.open("xb") as outgoing:
        while block := incoming.read(1024 * 1024):
            outgoing.write(block)
        outgoing.flush()
        os.fsync(outgoing.fileno())
    require(file_receipt(source) == expected and file_receipt(destination) == expected,
            "Delivery copy differs from the admitted original")
    return dict(expected)


def license_receipt(path, expected_sha256):
    require(expected_sha256 == APACHE_SHA256, "Use the fixed canonical Apache license")
    row = file_receipt(path)
    require(row["bytes"] == APACHE_BYTES and row["sha256"] == APACHE_SHA256,
            "Canonical Apache notice bytes differ")
    return row


def delivery_inventory(root):
    require(root.is_dir() and not root.is_symlink()
            and root.resolve(strict=True) == root, "Expected canonical delivery directory")
    require({path.name for path in root.iterdir()}
            == {"ct2", "tokenizer", "notices", "provenance.json"},
            "Complete converted direction layout differs")
    for directory in ("ct2", "tokenizer", "notices"):
        path = root / directory
        require(path.is_dir() and not path.is_symlink()
                and path.resolve(strict=True) == path, "Delivery subdirectory differs")
        require(all(child.is_file() and not child.is_symlink() for child in path.iterdir()),
                "Unexpected nested delivery path")
    require({path.name for path in (root / "tokenizer").iterdir()} == TOKENIZER_FILES,
            "Complete original tokenizer/card set differs")
    require({path.name for path in (root / "notices").iterdir()}
            == {"APACHE-2.0.txt", "MODEL-CARD.md"}, "Complete notices differ")
    files = {path.relative_to(root).as_posix(): file_receipt(path)
             for path in sorted(root.rglob("*")) if path.is_file()}
    require(1 < len(files) <= 32 and all(row["bytes"] > 0 for row in files.values())
            and sum(row["bytes"] for row in files.values()) < 512 * 1024**2,
            "Complete delivery inventory exceeds its allowance")
    return files


def retain_delivery(source, output, inputs, license_path, license_identity,
                    direction, contract_identity, converted_files):
    require(set(inputs) == INPUT_FILES and direction in MODELS,
            "Exact original input inventory and direction required")
    require({path.name for path in output.iterdir()} == {"ct2"},
            "Only the fresh converted model may precede delivery")
    fixed = MODELS[direction]
    (output / "tokenizer").mkdir()
    (output / "notices").mkdir()
    for name in sorted(TOKENIZER_FILES):
        verified_copy(source / name, output / "tokenizer" / name, inputs[name])
    verified_copy(license_path, output / "notices/APACHE-2.0.txt", license_identity)
    verified_copy(source / "README.md", output / "notices/MODEL-CARD.md", inputs["README.md"])
    provenance = {
        "schema": "resonance-marian-converted-direction/1", "direction": direction,
        "repository": fixed["repository"], "revision": fixed["revision"],
        "license": "Apache-2.0 (Hugging Face converted distribution)",
        "source_weight_sha256": fixed["weight_sha256"],
        "metadata_contract": contract_identity, "apache_license": license_identity,
        "original_inputs": inputs, "converted_files": converted_files,
        "tokenizer_files": sorted(TOKENIZER_FILES),
        "conversion": {"class": "stock TransformersConverter",
                       "quantization": "int8", "weights_only": True,
                       "local_files_only": True, "trust_remote_code": False},
        "generation_equivalence": "NOT_CLAIMED", "quality": "NOT_EVALUATED",
        "original_opus_npz_distribution": "NOT_USED",
    }
    with (output / "provenance.json").open("x", encoding="utf-8") as stream:
        json.dump(provenance, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    return delivery_inventory(output)


def verify_offline():
    rows = []
    for family, endpoint in ((socket.AF_INET, ("198.51.100.1", 443)),
                             (socket.AF_INET6, ("2001:db8::1", 443, 0, 0))):
        with socket.socket(family, socket.SOCK_STREAM) as probe:
            probe.settimeout(2)
            try:
                probe.connect(endpoint)
            except OSError as exc:
                require(exc.errno in (errno.ENETUNREACH, errno.EACCES, errno.EPERM),
                        "External network must be blocked by the namespace")
                rows.append({"family": int(family), "errno": exc.errno})
            else:
                raise RuntimeError("External network is reachable")
    return rows



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--direction", choices=sorted(MODELS), required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--contract-sha256", required=True)
    parser.add_argument("--license-file", type=Path, required=True)
    parser.add_argument("--license-sha256", required=True)
    args = parser.parse_args()
    require(sys.platform == "linux" and sys.version_info[:2] == (3, 12) and sys.flags.isolated,
            "Use the pinned isolated Linux CPython 3.12 interpreter")
    source, output, receipt = args.source.absolute(), args.output.absolute(), args.receipt.absolute()
    require(not output.exists() and not output.is_symlink(), "Converted output must be new")
    require(not receipt.exists() and not receipt.is_symlink(), "Receipt must be new")
    require(source.resolve(strict=True) == source
            and output.parent.resolve(strict=True) == output.parent,
            "Model paths must have ordinary resolved parents")
    require(not output.is_relative_to(source) and not source.is_relative_to(output),
            "Converted output must be separate from the official checkpoint")
    require(not receipt.is_relative_to(source) and not receipt.is_relative_to(output),
            "Receipt must be separate from input and converted model")
    receipt.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    fixed = MODELS[args.direction]
    report = {"status": "FAIL", "direction": args.direction,
              "upstream_repository": fixed["repository"], "upstream_revision": fixed["revision"],
              "license": "Apache-2.0 (Hugging Face converted distribution)",
              "conversion": "NOT_RUN", "inference": "NOT_RUN",
              "source": str(source), "output": str(output)}
    try:
        contract, contract_identity = load_contract(args.contract.absolute(), args.contract_sha256)
        expected = contract["models"][args.direction]["files"]
        report["metadata_contract"] = contract_identity
        apache = args.license_file.absolute()
        require(apache.resolve(strict=True) == apache, "License path must be canonical")
        apache_identity = license_receipt(apache, args.license_sha256)
        report["apache_license"] = apache_identity
        report["inputs_before"] = verify_assets(source, expected)
        config = json.loads((source / "config.json").read_text(encoding="utf-8"), object_pairs_hook=unique)
        generation = json.loads((source / "generation_config.json").read_text(encoding="utf-8"),
                                object_pairs_hook=unique)
        require(config.get("model_type") == "marian"
                and config.get("architectures") == ["MarianMTModel"]
                and "auto_map" not in config and config.get("max_position_embeddings") == 512
                and config.get("vocab_size") == 61587 and config.get("eos_token_id") == 0
                and config.get("pad_token_id") == 61586
                and config.get("encoder_layers") == config.get("decoder_layers") == 6
                and config.get("d_model") == 512, "Official Marian architecture differs")
        require(generation.get("num_beams") == fixed["beams"]
                and generation.get("renormalize_logits") is True
                and generation.get("max_length") == 512,
                "Official generation metadata differs")
        report["offline"] = verify_offline()
        for name, version in VERSIONS.items():
            require(metadata.version(name) == version, "Pinned runtime version differs: " + name)
        for key, value in {
            "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
            "HF_HUB_DISABLE_TELEMETRY": "1", "TORCH_FORCE_WEIGHTS_ONLY_LOAD": "1",
            "USE_TORCH": "1", "USE_TF": "0", "USE_FLAX": "0",
            "TOKENIZERS_PARALLELISM": "false",
        }.items():
            os.environ[key] = value

        import ctranslate2
        import torch
        from ctranslate2.converters import TransformersConverter
        from transformers import MarianMTModel, MarianTokenizer
        from sacremoses import MosesPunctNormalizer

        require(torch.__version__ == VERSIONS["torch"] and torch.version.cuda is None,
                "Conversion must use the pinned stock CPU Torch build")
        torch.set_num_threads(2)
        torch.set_num_interop_threads(1)
        origins, loads = {}, []
        prefix = Path(sys.prefix).resolve(strict=True)
        for name, expected_hash in SOURCE_HASHES.items():
            module = sys.modules[name]
            path = Path(module.__file__).resolve(strict=True)
            require(path.is_relative_to(prefix), "Framework escaped the isolated prefix: " + name)
            row = file_receipt(path)
            require(row["sha256"] == expected_hash, "Reviewed framework source differs: " + name)
            origins[name] = {"path": str(path), **row}
        report["framework_origins"] = origins
        report["versions"] = {name: metadata.version(name) for name in VERSIONS}
        source_language, target_language = args.direction.split("-")

        class SafeLocalMarianConverter(TransformersConverter):
            def load_model(self, model_class, model_name_or_path, **kwargs):
                require(model_class is MarianMTModel
                        and Path(model_name_or_path).resolve(strict=True) == source,
                        "Unexpected upstream model loader or path")
                kwargs.update(weights_only=True, local_files_only=True, trust_remote_code=False,
                              use_safetensors=False, dtype=torch.float32)
                loads.append({"kind": "model", "class": model_class.__name__,
                              "weights_only": True, "local_files_only": True,
                              "trust_remote_code": False, "use_safetensors": False,
                              "dtype": "float32"})
                return super().load_model(model_class, model_name_or_path, **kwargs)

            def load_tokenizer(self, tokenizer_class, model_name_or_path, **kwargs):
                require(Path(model_name_or_path).resolve(strict=True) == source,
                        "Unexpected tokenizer path")
                kwargs.update(local_files_only=True, trust_remote_code=False, use_fast=False,
                              source_lang=source_language, target_lang=target_language)
                tokenizer = super().load_tokenizer(tokenizer_class, model_name_or_path, **kwargs)
                require(type(tokenizer) is MarianTokenizer and tokenizer.model_max_length == 512
                        and tokenizer.eos_token == "</s>" and tokenizer.eos_token_id == 0
                        and tokenizer.pad_token_id == 61586 and tokenizer.vocab_size == 61587
                        and tokenizer.supported_language_codes == []
                        and type(getattr(tokenizer.punc_normalizer, "__self__", None))
                            is MosesPunctNormalizer, "Unexpected bilingual Marian tokenizer")
                loads.append({"kind": "tokenizer", "class": type(tokenizer).__name__,
                              "local_files_only": True, "trust_remote_code": False,
                              "use_fast": False, "source_lang": source_language,
                              "target_lang": target_language, "normalizer": "sacremoses/0.1.1"})
                return tokenizer

        converter = SafeLocalMarianConverter(str(source), trust_remote_code=False)
        report["conversion"] = "RUNNING"
        output.mkdir()
        ct2 = output / "ct2"
        converted = converter.convert(str(ct2), quantization="int8", force=False)
        require(Path(converted).resolve(strict=True) == ct2
                and [row["kind"] for row in loads] == ["model", "tokenizer"],
                "Stock conversion did not use both explicit local loading hooks")
        require(ctranslate2.contains_model(str(ct2)), "Converted model is not recognized")
        files = {p.name: file_receipt(p) for p in sorted(ct2.iterdir())}
        require("model.bin" in files and "config.json" in files and 1 < len(files) <= 16
                and sum(x["bytes"] for x in files.values()) < 512 * 1024**2,
                "Unexpected converted output inventory")
        ct2_config = json.loads((ct2 / "config.json").read_text(encoding="utf-8"),
                               object_pairs_hook=unique)
        require(ct2_config.get("eos_token") == "</s>"
                and ct2_config.get("decoder_start_token") == "</s>"
                and ct2_config.get("add_source_eos", False) is False,
                "Converted EOS convention differs")
        report["delivered_files"] = retain_delivery(
            source, output, report["inputs_before"], apache, apache_identity,
            args.direction, contract_identity, files)
        report["inputs_after"] = verify_assets(source, expected)
        require(report["inputs_after"] == report["inputs_before"], "Official checkpoint changed")
        require(file_receipt(args.contract.absolute()) == contract_identity,
                "Reviewed metadata changed during conversion")
        require(license_receipt(apache, args.license_sha256) == apache_identity,
                "Canonical Apache license changed during conversion")
        require(delivery_inventory(output) == report["delivered_files"],
                "Complete direction output changed during final audit")
        report.update(status="PASS", conversion="PASS", quantization="int8", loading=loads,
                      converted_files=files, source_eos="exactly one tokenizer EOS",
                      generation_equivalence="NOT_CLAIMED", quality="NOT_EVALUATED")
    except BaseException as exc:
        report.update(status="FAIL", error_type=type(exc).__name__, error=str(exc))
        raise
    finally:
        report["elapsed_seconds"] = round(time.monotonic() - started, 3)
        with receipt.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())


if __name__ == "__main__":
    main()
