"""Convert one exact official M2M-100 checkpoint with stock safe local loading.

This is a qualification helper, not a shipped translator or provisioning API.
The caller owns the isolated pinned environment, network namespace and deadline.
"""
from pathlib import Path
import argparse
import errno
import hashlib
import importlib.metadata as metadata
import json
import os
import socket
import stat
import sys
import time

REVISION = "55c2e61bbf05dfb8d7abccdc3fae6fc8512fd636"
ASSETS = {
    "pytorch_model.bin": (1935796948, "sha256", "d907ea45e4e4b9db163382a6674f6218b3c59566fe06d77f4055c208b4e87ed1"),
    "sentencepiece.bpe.model": (2423393, "sha256", "d8f7c76ed2a5e0822be39f0a4f95a55eb19c78f4593ce609e2edbc2aea4d380a"),
    "README.md": (4603, "git_blob", "98b99edb1de68441bb0c87a9645c8f2e35ea34d0"),
    "config.json": (908, "git_blob", "93359f73052bad5dc918b1d53c1c75e89fd6a257"),
    "generation_config.json": (233, "git_blob", "ba941101cd3e90b113db16712f4a20372268e767"),
    "special_tokens_map.json": (1140, "git_blob", "c6c3195f9bb7856df9a3fdd0252bcf99ff209f5d"),
    "tokenizer_config.json": (298, "git_blob", "c0acb40bd22d2a992d273bb6a2b1c99c37613e4f"),
    "vocab.json": (3708092, "git_blob", "380e263bf4efc45fa72251fb19336a9593307bc4"),
}
VERSIONS = {
    "torch": "2.9.1+cpu", "transformers": "4.57.6",
    "ctranslate2": "4.9.1", "sentencepiece": "0.2.3", "numpy": "1.26.4",
}
SOURCE_HASHES = {
    "ctranslate2.converters.transformers": "69b43681a70248d11f92dc80cf034278acb8a6e2cca1b96bcfc3f5cfc7c50e14",
    "transformers.modeling_utils": "bf1c6b2a43cf7c36fb79f37c981424dd6ae78eb863fcaa5d2a37e76c9828611d",
    "transformers.models.m2m_100.tokenization_m2m_100": "65601569d344a09f580820d27bb944cc622fa7db5d042f517c210b4c6475c078",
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


def verify_assets(root):
    require(root.is_dir() and not root.is_symlink(), "Expected ordinary model directory")
    require({p.name for p in root.iterdir()} == set(ASSETS), "Official checkpoint file set changed")
    result = {}
    for name, (size, kind, digest) in sorted(ASSETS.items()):
        row = file_receipt(root / name)
        require(row["bytes"] == size and row[kind] == digest, "Official asset differs: " + name)
        result[name] = row
    return result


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
    args = parser.parse_args()
    require(sys.version_info[:2] == (3, 12) and sys.flags.isolated,
            "Use the pinned isolated CPython 3.12 interpreter")
    source = args.source.absolute()
    output = args.output.absolute()
    receipt = args.receipt.absolute()
    require(not output.exists() and not output.is_symlink(), "Converted output must be new")
    require(not receipt.exists() and not receipt.is_symlink(), "Receipt must be new")
    require(source.resolve() == source and output.parent.resolve() == output.parent,
            "Model paths must have ordinary resolved parents")
    require(not output.is_relative_to(source) and not source.is_relative_to(output),
            "Converted output must be separate from the official checkpoint")
    require(not receipt.is_relative_to(source) and not receipt.is_relative_to(output),
            "Receipt must be separate from input and converted model")
    receipt.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    report = {"status": "RUNNING", "upstream_repository": "facebook/m2m100_418M",
              "upstream_revision": REVISION, "conversion": "NOT_RUN",
              "inference": "NOT_RUN", "source": str(source), "output": str(output)}
    try:
        report["inputs_before"] = verify_assets(source)
        config = json.loads((source / "config.json").read_text(encoding="utf-8"))
        require(config.get("model_type") == "m2m_100" and
                config.get("architectures") == ["M2M100ForConditionalGeneration"] and
                "auto_map" not in config and config.get("max_position_embeddings") == 1024,
                "Official checkpoint architecture contract changed")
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
        import transformers
        from ctranslate2.converters import TransformersConverter
        from transformers import M2M100ForConditionalGeneration, M2M100Tokenizer

        require(torch.__version__ == VERSIONS["torch"] and torch.version.cuda is None,
                "Conversion must use the pinned stock CPU Torch build")
        torch.set_num_threads(2)
        torch.set_num_interop_threads(1)
        origins = {}
        prefix = Path(sys.prefix).resolve()
        for name, expected in SOURCE_HASHES.items():
            module = sys.modules[name]
            path = Path(module.__file__).resolve()
            require(path.is_relative_to(prefix), "Framework escaped the isolated prefix: " + name)
            row = file_receipt(path)
            require(row["sha256"] == expected, "Reviewed framework source differs: " + name)
            origins[name] = {"path": str(path), **row}
        report["framework_origins"] = origins
        report["versions"] = {name: metadata.version(name) for name in VERSIONS}
        loads = []

        class SafeLocalConverter(TransformersConverter):
            def load_model(self, model_class, model_name_or_path, **kwargs):
                require(model_class is M2M100ForConditionalGeneration and
                        Path(model_name_or_path).resolve() == source,
                        "Unexpected upstream model loader or path")
                kwargs.update(weights_only=True, local_files_only=True,
                              trust_remote_code=False, use_safetensors=False,
                              dtype=torch.float32)
                loads.append({"kind": "model", "class": model_class.__name__,
                              "weights_only": True, "local_files_only": True,
                              "trust_remote_code": False, "use_safetensors": False,
                              "dtype": "float32"})
                return super().load_model(model_class, model_name_or_path, **kwargs)

            def load_tokenizer(self, tokenizer_class, model_name_or_path, **kwargs):
                require(Path(model_name_or_path).resolve() == source,
                        "Unexpected tokenizer path")
                kwargs.update(local_files_only=True, trust_remote_code=False, use_fast=False)
                tokenizer = super().load_tokenizer(tokenizer_class, model_name_or_path, **kwargs)
                require(type(tokenizer) is M2M100Tokenizer, "Unexpected tokenizer class")
                for language in ("en", "uk"):
                    require(tokenizer.get_lang_token(language) == "__" + language + "__",
                            "M2M language token contract changed")
                loads.append({"kind": "tokenizer", "class": type(tokenizer).__name__,
                              "local_files_only": True, "trust_remote_code": False,
                              "use_fast": False})
                return tokenizer

        converter = SafeLocalConverter(str(source), trust_remote_code=False)
        report["conversion"] = "RUNNING"
        converted = converter.convert(str(output), quantization="int8", force=False)
        require(Path(converted).resolve() == output and
                [row["kind"] for row in loads] == ["model", "tokenizer"],
                "Stock conversion did not use both explicit local loading hooks")
        require(ctranslate2.contains_model(str(output)), "Converted model is not recognized")
        files = {p.name: file_receipt(p) for p in sorted(output.iterdir())}
        require("model.bin" in files and "config.json" in files and
                1 < len(files) <= 16 and sum(x["bytes"] for x in files.values()) < 3 * 1024**3,
                "Unexpected converted output inventory")
        report["inputs_after"] = verify_assets(source)
        require(report["inputs_after"] == report["inputs_before"], "Official checkpoint changed")
        report.update(status="PASS", conversion="PASS", quantization="int8",
                      loading=loads, converted_files=files,
                      scope="Stock local conversion only; translation quality not evaluated")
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
