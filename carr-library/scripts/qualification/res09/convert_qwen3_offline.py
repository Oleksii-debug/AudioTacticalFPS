"""Run exact stock b6000 Qwen3 Q8 conversion inside a native offline namespace.

The same child first proves the Torch2.2.1/NumPy1.26 ABI on small in-memory
tensors. Conversion uses only the thirteen pinned official local data files,
stock safetensors loading, stock Qwen3Model, and stock GGUF quantization/writing.
"""
from __future__ import annotations

import argparse
import errno
import hashlib
import importlib.util
import importlib.machinery
import inspect
import json
import logging
import os
from pathlib import Path
import resource
import runpy
import shutil
import socket
import stat
import subprocess
import sys
import time
import types

UPSTREAM = "4762ad7316dcdec20016ab5985fb46a27902204d"
CONVERTER_BLOB = "2c51b6c42d4c595f779ad22140abd73526af7956"
INPUT_HELPER_BLOB = "11a5f5076f458813138895a463f3c5464fcd7ccc"
METADATA_SHA256 = "3d4b41b8f96529b40ca2a0abe077ac2353d10be76c18681d33ba5f548cfed1f7"
ALIAS = "qwen3-4b-instruct-2507-q8_0"
MAX_PART = 1900000000
SPLIT_TENSORS_BYTES = 1600000000


def require(value, message):
    if not value:
        raise RuntimeError(message)


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def load_input_helper():
    path = Path(__file__).with_name("prepare_qwen3_conversion.py")
    require(path.is_file() and not path.is_symlink() and git_blob(path.read_bytes()) == INPUT_HELPER_BLOB,
            "The strict stdlib input auditor changed.")
    spec = importlib.util.spec_from_file_location("_qwen3_conversion_inputs", path)
    value = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = value
    spec.loader.exec_module(value)
    return value


def git(root, *args):
    return subprocess.check_output(["/usr/bin/git", "--no-replace-objects", "-C", str(root), *args], timeout=30)


def source_identity(root, data):
    root = root.resolve(strict=True)
    require(git(root, "rev-parse", "HEAD").decode().strip() == UPSTREAM, "Wrong stock converter revision.")
    require(not git(root, "status", "--porcelain", "--untracked-files=all"), "Changed or unlisted converter source.")
    rows = git(root, "ls-tree", "-rz", "--full-tree", UPSTREAM).split(b"\0")
    result = []
    for row in rows:
        if not row:
            continue
        head, raw_path = row.split(b"\t", 1)
        mode, kind, oid = head.decode("ascii").split()
        relative = raw_path.decode("utf-8")
        path = Path(relative)
        require(kind == "blob" and mode in ("100644", "100755") and not path.is_absolute()
                and ".." not in path.parts, "Unexpected upstream source member.")
        target = root / path
        data.regular(target)
        raw = target.read_bytes()
        require(git_blob(raw) == oid, "A complete stock source member changed.")
        result.append({"path": relative, "mode": mode, "git_blob": oid,
                       "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()})
    require(len(result) == 1358 and len({row["path"] for row in result}) == 1358,
            "Incomplete stock b6000 source inventory.")
    require(next(row["git_blob"] for row in result if row["path"] == "convert_hf_to_gguf.py") == CONVERTER_BLOB,
            "Wrong stock converter program.")
    return {"commit": UPSTREAM, "files": result}


def offline(host_netns):
    require(sys.platform == "linux" and sys.version_info[:3] == (3, 12, 16)
            and sys.flags.isolated and sys.dont_write_bytecode, "Use exact isolated Linux CPython3.12.16.")
    own = os.readlink("/proc/self/ns/net")
    require(own != host_netns and socket.if_nameindex() == [(1, "lo")],
            "Conversion must run in a distinct native namespace with loopback only.")
    result = []
    for family, address in ((socket.AF_INET, ("198.51.100.1", 9)),
                            (socket.AF_INET6, ("2001:db8::1", 9, 0, 0))):
        with socket.socket(family, socket.SOCK_STREAM) as stream:
            stream.settimeout(1)
            try:
                stream.connect(address)
            except OSError as error:
                require(error.errno in (errno.ENETUNREACH, errno.EHOSTUNREACH, errno.EADDRNOTAVAIL),
                        "Native egress denial did not prove the private namespace.")
                result.append({"family": family.name, "errno": error.errno, "blocked": True})
            else:
                raise RuntimeError("Native external network unexpectedly connected.")
    require(os.environ.get("HF_HUB_OFFLINE") == "1" and os.environ.get("TRANSFORMERS_OFFLINE") == "1"
            and "NO_LOCAL_GGUF" not in os.environ, "Wrong offline/in-tree framework environment.")
    return {"host_netns": host_netns, "own_netns": own, "interfaces": socket.if_nameindex(),
            "native_external_connects": result}


def audited_origin(path, prefix, installed, data):
    path = Path(path).resolve(strict=True)
    require(path.is_relative_to(prefix), "Native origin escaped the installed prefix.")
    expected = installed.get(path.relative_to(prefix).as_posix())
    require(expected is not None and data.regular(path).st_size == expected["bytes"]
            and data.digest(path) == expected["sha256"], "Native origin is not an audited original wheel member.")
    return {"path": str(path), "sha256": expected["sha256"]}


def native_module_origin(name, module, prefix, installed, data):
    """Admit only live children registered by the already audited torch._C."""
    require(isinstance(module, types.ModuleType), "Fileless runtime object is not a module.")
    chain, current_name, current = [], name, module
    while "." in current_name:
        parent_name, _, leaf = current_name.rpartition(".")
        parent = sys.modules.get(parent_name)
        require(isinstance(parent, types.ModuleType) and vars(parent).get(leaf) is current
                and sys.modules.get(current_name) is current,
                "Fileless native child is not directly registered by its actual parent.")
        chain.append(current_name)
        filename = vars(parent).get("__file__")
        if filename is not None:
            require(parent_name == "torch._C" and isinstance(filename, str)
                    and any(filename.endswith(suffix) for suffix in importlib.machinery.EXTENSION_SUFFIXES),
                    "Fileless child has no exact native-extension owner.")
            result = audited_origin(filename, prefix, installed, data)
            result.update(native_extension_parent=parent_name, registered_chain=chain)
            return result
        current_name, current = parent_name, parent
    raise RuntimeError("Unadmitted fileless runtime module.")


def vf_module_origin(module, prefix, installed, data):
    """Torch2.2.1's explicit Python proxy for its native VariableFunctions."""
    torch = sys.modules.get("torch")
    native = sys.modules.get("torch._C")
    require(isinstance(torch, types.ModuleType) and isinstance(native, types.ModuleType)
            and vars(torch).get("_C") is native and vars(torch).get("_VF") is module
            and sys.modules.get("torch._VF") is module and isinstance(module, types.ModuleType),
            "The exact Torch VF proxy is not registered by its real parents.")
    cls = type(module)
    require(cls.__name__ == "VFModule" and cls.__module__ == "torch._VF"
            and vars(module).get("vf") is vars(native).get("_VariableFunctions")
            and vars(native).get("_VariableFunctions") is not None,
            "The Torch VF proxy differs from its native function owner.")
    torch_file = vars(torch).get("__file__")
    require(isinstance(torch_file, str), "Torch package origin is missing.")
    source = Path(torch_file).resolve(strict=True).parent / "_VF.py"
    source_record = audited_origin(source, prefix, installed, data)
    for name in ("__init__", "__getattr__"):
        method = vars(cls).get(name)
        require(isinstance(method, types.FunctionType) and method.__module__ == "torch._VF"
                and Path(method.__code__.co_filename).resolve(strict=True) == source
                and method.__globals__.get("torch") is torch,
                "The exact VF proxy method source or native binding changed.")
    filename = vars(native).get("__file__")
    require(isinstance(filename, str)
            and any(filename.endswith(suffix) for suffix in importlib.machinery.EXTENSION_SUFFIXES),
            "The VF function owner is not the audited native extension.")
    return {"python_proxy": "torch._VF.VFModule", "source": source_record,
            "native_extension": audited_origin(filename, prefix, installed, data)}


def backend_proxy_origin(name, module, prefix, installed, data):
    """Admit only the three observed stock Torch2.2.1 backend module proxies."""
    classes = {"torch.backends.cudnn": "CudnnModule",
               "torch.backends.mkldnn": "MkldnnModule",
               "torch.backends.quantized": "QuantizedEngine"}
    require(name in classes and isinstance(module, types.ModuleType), "Unadmitted backend proxy.")
    torch, parent, native = (sys.modules.get(key) for key in ("torch", "torch.backends", "torch._C"))
    leaf = name.rsplit(".", 1)[1]
    require(all(isinstance(value, types.ModuleType) for value in (torch, parent, native))
            and vars(torch).get("backends") is parent and vars(torch).get("_C") is native
            and vars(parent).get(leaf) is module and sys.modules.get(name) is module,
            "The backend proxy is not directly registered by its exact parents.")
    original = vars(module).get("m")
    cls = type(module)
    require(isinstance(original, types.ModuleType) and original is not module
            and vars(original).get("__name__") == name and vars(original).get("torch") is torch
            and cls.__module__ == name and cls.__name__ == classes[name]
            and vars(original).get(classes[name]) is cls,
            "The backend proxy does not wrap its original source module and class.")
    torch_file = vars(torch).get("__file__")
    require(isinstance(torch_file, str), "The exact Torch package origin is missing.")
    package = Path(torch_file).resolve(strict=True).parent
    source = package / "backends" / leaf / "__init__.py"
    require(isinstance(vars(original).get("__file__"), str)
            and Path(vars(original)["__file__"]).resolve(strict=True) == source,
            "The wrapped backend module source path changed.")
    source_record = audited_origin(source, prefix, installed, data)
    def method(owner, member, file, namespace, declared_module):
        value = vars(owner).get(member)
        require(isinstance(value, types.FunctionType) and value.__module__ == declared_module
                and Path(value.__code__.co_filename).resolve(strict=True) == file
                and value.__globals__ is namespace,
                "A backend proxy method source or globals changed.")
    method(cls, "__init__", source, vars(original), name)
    base_record = None
    if leaf == "quantized":
        require(cls.__bases__ == (types.ModuleType,), "The quantized proxy base class changed.")
        method(cls, "__getattr__", source, vars(original), name)
    else:
        base = vars(parent).get("PropModule")
        require(isinstance(base, type) and base.__module__ == "torch.backends"
                and base.__name__ == "PropModule" and base.__bases__ == (types.ModuleType,)
                and cls.__bases__ == (base,) and vars(original).get("PropModule") is base,
                "The exact shared backend proxy base changed.")
        base_source = package / "backends/__init__.py"
        require(isinstance(vars(parent).get("__file__"), str)
                and Path(vars(parent)["__file__"]).resolve(strict=True) == base_source,
                "The shared backend proxy source path changed.")
        base_record = audited_origin(base_source, prefix, installed, data)
        method(base, "__init__", base_source, vars(parent), "torch.backends")
        method(base, "__getattr__", base_source, vars(parent), "torch.backends")
    filename = vars(native).get("__file__")
    require(isinstance(filename, str)
            and any(filename.endswith(suffix) for suffix in importlib.machinery.EXTENSION_SUFFIXES),
            "The backend proxy native owner is not an audited extension.")
    return {"python_proxy": name + "." + classes[name], "source": source_record,
            "shared_proxy_source": base_record, "wrapped_module": name,
            "native_extension": audited_origin(filename, prefix, installed, data)}


def fileless_metadata(data, installed_inventory):
    """Bounded inert stock-module metadata; this never grants origin admission."""
    expected = {"torch", "numpy", "transformers", "safetensors", "tokenizers", "sentencepiece",
                "huggingface_hub", "jinja2", "yaml", "tqdm", "packaging", "regex", "fsspec",
                "sympy", "networkx", "requests", "certifi", "urllib3", "charset_normalizer", "idna", "filelock"}
    prefix = Path(sys.prefix).resolve(strict=True)
    installed = {Path(item["path"]).as_posix(): item for item in installed_inventory["installed_files"]}
    files, rows = {}, []
    def text(value):
        require(isinstance(value, str) and len(value) <= 512, "Module metadata string exceeds its bound.")
        return value
    def source_file(value):
        if not isinstance(value, str) or not value:
            return None
        path = Path(value).resolve(strict=True)
        if not path.is_relative_to(prefix):
            return "OUTSIDE_INSTALLED_PREFIX"
        key = path.relative_to(prefix).as_posix()
        if key not in files:
            require(len(files) < 128, "Module metadata file inventory exceeds its bound.")
            observed = {"path": str(path), "bytes": data.regular(path).st_size, "sha256": data.digest(path)}
            original = installed.get(key)
            observed["original_wheel"] = original
            observed["matches_original_wheel"] = (original is not None
                and observed["bytes"] == original["bytes"] and observed["sha256"] == original["sha256"])
            files[key] = observed
        return key
    for name, module in sorted(sys.modules.items()):
        top = name.split(".")[0]
        if top not in expected and top != "gguf" and not name.startswith("google.protobuf"):
            continue
        if not isinstance(module, types.ModuleType) or vars(module).get("__file__"):
            continue
        require(len(rows) < 256, "Module metadata inventory exceeds its bound.")
        cls = type(module)
        row = {"name": text(name), "type_module": text(cls.__module__),
               "type_name": text(cls.__qualname__), "registered": sys.modules.get(name) is module,
               "namespace_paths": [], "parents": [], "methods": {}}
        for value in vars(module).get("__path__", ()):
            require(len(row["namespace_paths"]) < 16, "Namespace metadata exceeds its bound.")
            path = Path(value).resolve(strict=True)
            row["namespace_paths"].append(str(path) if path.is_relative_to(prefix) else "OUTSIDE_INSTALLED_PREFIX")
        class_module = sys.modules.get(cls.__module__)
        row["class_module_file"] = source_file(vars(class_module).get("__file__")) if isinstance(class_module, types.ModuleType) else None
        for member in ("__init__", "__getattr__"):
            method = vars(cls).get(member)
            if isinstance(method, types.FunctionType):
                row["methods"][member] = {"module": text(method.__module__),
                    "source_file": source_file(method.__code__.co_filename),
                    "line": method.__code__.co_firstlineno}
        current_name, current = name, module
        for _ in range(8):
            if "." not in current_name:
                break
            parent_name, _, leaf = current_name.rpartition(".")
            parent = sys.modules.get(parent_name)
            is_module = isinstance(parent, types.ModuleType)
            row["parents"].append({"name": text(parent_name), "module": is_module,
                "direct_binding": is_module and vars(parent).get(leaf) is current,
                "current_registered": sys.modules.get(current_name) is current,
                "file": source_file(vars(parent).get("__file__")) if is_module else None})
            if not is_module:
                break
            current_name, current = parent_name, parent
        rows.append(row)
    value = {"scope": "DIAGNOSTIC_METADATA_ONLY_NO_ADMISSION", "rows": rows, "files": files}
    require(len(json.dumps(value, ensure_ascii=True).encode("ascii")) <= 256 * 1024,
            "Complete module metadata exceeds its bound.")
    return value


def origins(upstream, data, installed_inventory):
    expected = {"torch", "numpy", "transformers", "safetensors", "tokenizers", "sentencepiece",
                "huggingface_hub", "jinja2", "yaml", "tqdm", "packaging", "regex", "fsspec",
                "sympy", "networkx", "requests", "certifi", "urllib3", "charset_normalizer", "idna", "filelock"}
    prefix, gguf_root = Path(sys.prefix).resolve(strict=True), upstream / "gguf-py"
    installed = {Path(item["path"]).as_posix(): item for item in installed_inventory["installed_files"]}
    result = {}
    for name, module in sorted(sys.modules.items()):
        top = name.split(".")[0]
        if top not in expected and top != "gguf" and not name.startswith("google.protobuf"):
            continue
        allowed_root = gguf_root if top == "gguf" else prefix
        if name == "torch._VF":
            result[name] = vf_module_origin(module, prefix, installed, data)
            continue
        if name in ("torch.backends.cudnn", "torch.backends.mkldnn", "torch.backends.quantized"):
            result[name] = backend_proxy_origin(name, module, prefix, installed, data)
            continue
        path = vars(module).get("__file__")
        if path:
            location = Path(path).resolve(strict=True)
            require(location.is_relative_to(allowed_root), "Source-shadowed conversion import: " + name)
            result[name] = {"path": str(location), "sha256": data.digest(location)}
        else:
            paths = [Path(item).resolve(strict=True) for item in vars(module).get("__path__", ())]
            if paths:
                require(all(item.is_relative_to(allowed_root) for item in paths),
                        "Source-shadowed conversion namespace: " + name)
                result[name] = {"namespace_paths": [str(item) for item in paths]}
            else:
                result[name] = native_module_origin(name, module, prefix, installed, data)
    return result


def frameworks(upstream):
    import numpy as np
    import torch
    import transformers
    require(np.__version__ == "1.26.4" and torch.__version__ == "2.2.1+cpu"
            and transformers.__version__ == "4.57.6" and torch.version.cuda is None,
            "Wrong converter framework versions or backend.")
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    namespace = runpy.run_path(str(upstream / "convert_hf_to_gguf.py"), run_name="_stock_qwen3_converter")
    gguf = namespace["gguf"]
    require(namespace["ModelBase"].from_model_architecture("Qwen3ForCausalLM") is namespace["Qwen3Model"],
            "The stock converter did not select its Qwen3 implementation.")
    sample = np.array([[1.25, -2.5], [0.0, 4.0]], dtype=np.float32)
    actual = torch.from_numpy(sample).to(dtype=torch.bfloat16).to(dtype=torch.float32).numpy()
    require(np.array_equal(actual, sample), "Torch/NumPy BF16-to-F32 host ABI round-trip failed.")
    values = np.linspace(-1, 1, 64, dtype=np.float32).reshape(2, 32)
    packed = gguf.quants.quantize(torch.from_numpy(values).numpy(), gguf.GGMLQuantizationType.Q8_0)
    unpacked = gguf.quants.dequantize(packed, gguf.GGMLQuantizationType.Q8_0)
    require(np.allclose(unpacked, values, atol=.01, rtol=0), "Stock Q8 NumPy conversion round-trip failed.")
    return namespace, {"torch": torch.__version__, "numpy": np.__version__,
                       "transformers": transformers.__version__, "torch_cuda": torch.version.cuda,
                       "threads": torch.get_num_threads(), "interop_threads": torch.get_num_interop_threads(),
                       "tensor_numpy_from_numpy_bf16_float32": "PASS", "stock_q8_round_trip": "PASS"}


def model_config(root, metadata, data):
    config = data.decode((root / "config.json").read_bytes())
    require(config == metadata["model"]["config"], "Official config bytes/values changed.")
    require(config["architectures"] == ["Qwen3ForCausalLM"] and config["model_type"] == "qwen3"
            and not config.get("auto_map"), "Only the fixed stock Qwen3 architecture is admitted.")
    index = data.decode((root / "model.safetensors.index.json").read_bytes())
    require(len(index["weight_map"]) == metadata["model"]["safetensors_tensor_count"] == 398
            and set(index["weight_map"].values()) == set(data.WEIGHTS),
            "The complete official safetensors map changed.")
    return config


def converted_outputs(output, namespace, metadata, data):
    import re
    gguf = namespace["gguf"]
    paths = sorted(output.iterdir())
    require(3 <= len(paths) <= 8 and all(path.is_file() for path in paths), "Unexpected Q8 output set.")
    pattern = re.compile(re.escape(ALIAS) + r"-([0-9]{5})-of-([0-9]{5})\.gguf")
    all_tensors, rows, total = set(), [], 0
    for ordinal, path in enumerate(paths, 1):
        match = pattern.fullmatch(path.name)
        info = data.regular(path)
        require(match and int(match[1]) == ordinal and int(match[2]) == len(paths)
                and 0 < info.st_size <= MAX_PART, "Unsafe or oversized native GGUF shard.")
        reader = gguf.GGUFReader(path)
        def field(name):
            value = reader.get_field(name)
            require(value is not None, "Missing converted GGUF field: " + name)
            return value.contents()
        if ordinal == 1:
            require(field("general.architecture") == "qwen3"
                    and field("general.file_type") == int(gguf.LlamaFileType.MOSTLY_Q8_0)
                    and field("qwen3.block_count") == 36
                    and field("qwen3.embedding_length") == 2560
                    and field("qwen3.attention.head_count") == 32
                    and field("qwen3.attention.head_count_kv") == 8
                    and field("tokenizer.ggml.model") == "gpt2"
                    and field("tokenizer.ggml.eos_token_id") == 151645
                    and field("tokenizer.ggml.add_bos_token") is False
                    and field("tokenizer.chat_template") == metadata["model"]["tokenizer_config"]["chat_template"],
                    "Converted native architecture/tokenizer/template differs from official inputs.")
            vocab = field("tokenizer.ggml.tokens")
            require(len(vocab) == 151936 and vocab[151644] == "<|im_start|>" and vocab[151645] == "<|im_end|>",
                    "Converted tokenizer control IDs differ.")
        else:
            require(set(reader.fields) == {"GGUF.version", "GGUF.tensor_count", "GGUF.kv_count",
                    "split.no", "split.count", "split.tensors.count"},
                    "A later stock split contains unexpected metadata.")
        require(field("split.no") == ordinal - 1 and field("split.count") == len(paths),
                "Converted native split identity differs.")
        tensor_rows = []
        for tensor in reader.tensors:
            require(tensor.name not in all_tensors, "Duplicate converted tensor across shards.")
            all_tensors.add(tensor.name)
            require(tensor.tensor_type in (gguf.GGMLQuantizationType.Q8_0, gguf.GGMLQuantizationType.F32),
                    "The direct stock Q8 conversion introduced another tensor type.")
            tensor_rows.append({"name": tensor.name, "type": tensor.tensor_type.name,
                                "shape": [int(value) for value in tensor.shape], "bytes": int(tensor.n_bytes)})
        rows.append({"file": path.name, "bytes": info.st_size, "sha256": data.digest(path),
                     "split_index": ordinal - 1, "split_count": len(paths),
                     "declared_total_tensors": field("split.tensors.count"), "tensors": tensor_rows})
        total += info.st_size
        del reader
    require(4_000_000_000 < total < 6 * 1024**3
            and all(row["declared_total_tensors"] == len(all_tensors) for row in rows),
            "Incomplete converted tensor count or unreasonable Q8 geometry.")
    return {"files": rows, "bytes": total, "tensor_count": len(all_tensors),
            "model_entry": rows[0]["file"], "upstream_input_tensor_count": 398,
            "native_load": "NOT_RUN", "quality": "NOT_REVIEWED"}


def convert(args, namespace, metadata, assets, data):
    import torch
    from transformers import AutoTokenizer
    require(args.inputs and args.output and not args.output.exists(), "Conversion needs fixed inputs and a NEW output.")
    args.inputs = args.inputs.resolve(strict=True)
    before = data.verify_model(args.inputs, assets)
    config = model_config(args.inputs, metadata, data)
    require(shutil.disk_usage(args.output.parent).free >= 7 * 1024**3,
            "Insufficient measured free space for bounded Q8 output and reserve.")
    args.output.mkdir()
    original_tokenizer = AutoTokenizer.__dict__["from_pretrained"]
    delegate = AutoTokenizer.from_pretrained
    original_load = torch.load
    calls = []
    def tokenizer(cls, path, *positional, **kwargs):
        require(not positional and Path(path).resolve(strict=True) == args.inputs
                and not kwargs.get("trust_remote_code"), "Unexpected stock tokenizer request.")
        kwargs["trust_remote_code"] = False
        kwargs["local_files_only"] = True
        calls.append({"path": str(args.inputs), "trust_remote_code": False, "local_files_only": True})
        return delegate(path, **kwargs)
    def no_pickle(*_args, **_kwargs):
        raise RuntimeError("Pickled weights are forbidden on this official safetensors route.")
    try:
        AutoTokenizer.from_pretrained = classmethod(tokenizer)
        torch.load = no_pickle
        with torch.inference_mode():
            model = namespace["Qwen3Model"](
                args.inputs, namespace["gguf"].LlamaFileType.MOSTLY_Q8_0, args.output / (ALIAS + ".gguf"),
                eager=False, use_temp_file=False, hparams=config, model_name="Qwen3-4B-Instruct-2507",
                split_max_size=SPLIT_TENSORS_BYTES, remote_hf_model_id=None)
            require(model.is_safetensors and model.lazy and model.remote_hf_model_id is None
                    and set(model.part_names) == set(data.WEIGHTS), "Stock converter left the local safetensors route.")
            model.write()
    finally:
        AutoTokenizer.from_pretrained = original_tokenizer
        torch.load = original_load
    require(AutoTokenizer.__dict__["from_pretrained"] is original_tokenizer and torch.load is original_load,
            "Conversion hooks were not restored.")
    require(len(calls) == 1, "Unexpected stock tokenizer call count.")
    result = converted_outputs(args.output, namespace, metadata, data)
    after = data.verify_model(args.inputs, assets)
    require(after == before, "Official source data changed during conversion.")
    result.update(official_inputs_before=before, official_inputs_after=after, tokenizer_calls=calls,
                  hook_restoration=True, stock_method="Qwen3Model.write", lazy=True,
                  output_type="Q8_0", pickle_loads="FORBIDDEN", split_tensor_bytes=SPLIT_TENSORS_BYTES)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("preflight", "convert"))
    parser.add_argument("--upstream", type=Path, required=True)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--wheels", type=Path, required=True)
    parser.add_argument("--host-netns", required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--inputs", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    require(not args.receipt.exists(), "Conversion receipt must be new.")
    data = load_input_helper()
    report = {"schema": "resonance-qwen3-stock-conversion/1", "status": "FAIL", "mode": args.mode,
              "model": ALIAS, "metadata_sha256": METADATA_SHA256, "native": "NOT_RUN",
              "quality": "NOT_REVIEWED", "owner_delivery": "NOT_RUN"}
    started = time.monotonic()
    try:
        report["network"] = offline(args.host_netns)
        args.upstream = args.upstream.resolve(strict=True)
        report["source_before"] = source_identity(args.upstream, data)
        metadata, assets, wheels, _ = data.records(args.metadata, METADATA_SHA256)
        args.metadata_sha256 = METADATA_SHA256
        report["installed_before"] = data.audit(args, wheels)
        namespace, report["framework_preflight"] = frameworks(args.upstream)
        report["fileless_module_metadata"] = fileless_metadata(data, report["installed_before"])
        print(json.dumps({"stock_fileless_module_metadata": report["fileless_module_metadata"]}, ensure_ascii=True), flush=True)
        report["loaded_origins_before"] = origins(args.upstream, data, report["installed_before"])
        if args.mode == "convert":
            report["conversion"] = convert(args, namespace, metadata, assets, data)
        else:
            require(args.inputs is None and args.output is None, "Preflight never acquires or opens model weights.")
        report["loaded_origins_after"] = origins(args.upstream, data, report["installed_before"])
        report["installed_after"] = data.audit(args, wheels)
        report["source_after"] = source_identity(args.upstream, data)
        require(report["installed_before"] == report["installed_after"]
                and report["source_before"] == report["source_after"], "Conversion source/runtime changed.")
        report["status"] = "PASS_STOCK_CONVERSION" if args.mode == "convert" else "PASS_ABI_AND_OFFLINE_SOURCE_PREFLIGHT"
    except BaseException as error:
        report["error"] = type(error).__name__ + ": " + str(error)
        raise
    finally:
        report["elapsed_seconds"] = time.monotonic() - started
        report["peak_rss_bytes"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
        data.write_json(args.receipt, report)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
