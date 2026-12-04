"""Admit the two original long source fixtures with the stock Marian tokenizers.

No model/translator is loaded and no translation call is made. The exact original
generic 4500-character splitter and both sixty-repetition source strings are
selected from the fixed application sources; every resulting byte span remains.
"""
import argparse
import ast
import hashlib
import importlib.metadata as metadata
import importlib.util
import json
import os
from pathlib import Path
import stat
import sys

APP = "9bb3a812678d4b58001db98bd7d06fcdfa0ae983"
CORE = "3d10587b9feaa13724e6adb8b817332221fd36f2"
CONTRACT = "2b1761c99bad1a1a6e50820af23270432dcdf8cac17fe635f90d751da9aa8317"
TOKENIZER_SOURCE = "e0ec7547cd7c839738c7fa51e3526025f3a101939a2d74d10e03903d0ace9115"
PINNED = {
    "carr-library/scripts/res09_local_runtime_probe.py": "48dfc841f65baae52cedc31f51641d00eeddbe2f",
    "carr-library/src/carr_library/assistant/translation_state.py": "140f2d78305add67cf2c1d3efbbad012766c2bf3",
    "carr-library/src/carr_library/assistant/models.py": "a7ca04dd22ed13df3776f7c5283443a36b36285d",
}


def require(value, message):
    if not value:
        raise RuntimeError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def source(path, expected_blob):
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and not path.is_symlink() and path.resolve(strict=True) == path
            and 0 < before.st_size <= 1024**2, "Exact ordinary public source required.")
    raw = path.read_bytes()
    require(hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() == expected_blob,
            "The original public source changed.")
    after = path.lstat()
    require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
            == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns), "Public source changed while read.")
    return raw, {"bytes": len(raw), "sha256": digest(raw), "git_blob": expected_blob}


def select_nodes(raw, *, functions=(), assignments=()):
    tree = ast.parse(raw.decode("utf-8"))
    found, nodes = set(), []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in functions:
            name = node.name
        elif (isinstance(node, ast.Assign) and len(node.targets) == 1
              and isinstance(node.targets[0], ast.Name) and node.targets[0].id in assignments):
            name = node.targets[0].id
        else:
            continue
        require(name not in found, "Duplicate selected original source definition.")
        found.add(name)
        nodes.append(node)
    require(found == set(functions) | set(assignments), "Complete original pure source definitions required.")
    return nodes


def original_sources(application):
    namespace = {"__name__": "_fixed_original_long_sources"}
    receipts = {}
    for relative, expected in PINNED.items():
        raw, receipts[relative] = source(application / relative, expected)
        if relative.endswith("res09_local_runtime_probe.py"):
            selected = select_nodes(raw, assignments=("FIXTURES",))
        elif relative.endswith("translation_state.py"):
            selected = select_nodes(raw, functions=("split_text",), assignments=("MAX_SOURCE_CHARACTERS",))
        else:
            selected = select_nodes(raw, functions=("text",))
        exec(compile(ast.Module(body=selected, type_ignores=[]), relative, "exec"), namespace)
    fixtures = namespace["FIXTURES"]
    require(set(fixtures) == {"en", "uk"} and all(type(row) is tuple and len(row) == 2 for row in fixtures.values()),
            "Original long source fixture inventory differs.")
    require(namespace["MAX_SOURCE_CHARACTERS"] == 2000000
            and namespace["split_text"].__defaults__ == (4500,), "Original generic splitter settings differ.")
    return {language: row[1] for language, row in fixtures.items()}, namespace["split_text"], receipts


def analyze(tokenizer, original, splitter, core):
    fragments = splitter(original)
    require(len(original) > 4500 and len(fragments) >= 2
            and "".join(fragments) == original, "Original long source lost a generic fragment.")
    rows = []
    for index, fragment in enumerate(fragments):
        require(0 < len(fragment) <= 4500, "Generic wire fragment exceeds the unchanged boundary.")
        prepared = core.prepared_segments(tokenizer, fragment)
        require("".join(piece for piece, _ in prepared) == fragment,
                "Tokenizer preflight changed an original wire span.")
        units = [{"characters": len(piece), "sha256": digest(piece.encode("utf-8")),
                  "input_tokens": None if tokens is None else len(tokens)}
                 for piece, tokens in prepared]
        token_counts = [len(tokens) for _, tokens in prepared if tokens is not None]
        require(token_counts and all(1 < count <= 512 for count in token_counts),
                "A stock-tokenized source unit exceeds the model allowance.")
        rows.append({"index": index, "characters": len(fragment),
                     "source_sha256": digest(fragment.encode("utf-8")), "segments": units,
                     "segment_count": len(token_counts), "max_input_tokens": max(token_counts),
                     "roundtrip_equal": True, "truncation": False})
    return {"source_characters": len(original), "source_sha256": digest(original.encode("utf-8")),
            "generic_fragments": rows, "generic_fragment_count": len(rows),
            "segment_count": sum(row["segment_count"] for row in rows),
            "max_input_tokens": max(row["max_input_tokens"] for row in rows),
            "complete_raw_roundtrip": True, "model_calls": 0, "truncation": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--application", type=Path, required=True)
    parser.add_argument("--core", type=Path, required=True)
    parser.add_argument("--converted-pair", type=Path, required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.platform == "linux"
            and sys.version_info[:3] == (3, 12, 16), "Use the pinned isolated converter runtime.")
    application = args.application.resolve(strict=True)
    require(not args.receipt.exists(), "Long-source receipt must be new.")
    report = {"schema": "resonance-marian-original-long-tokenizer-admission/1",
              "status": "FAIL", "application": APP, "model_calls": 0, "directions": {}}
    try:
        fixtures, splitter, report["original_sources"] = original_sources(application)
        core_raw, report["core_source"] = source(args.core.resolve(strict=True), CORE)
        core_spec = importlib.util.spec_from_file_location("_fixed_marian_long_core", args.core)
        core = importlib.util.module_from_spec(core_spec)
        core_spec.loader.exec_module(core)
        contract_raw = args.contract.read_bytes()
        require(digest(contract_raw) == CONTRACT, "Exact admitted pair contract required.")
        contract = json.loads(contract_raw)
        report["metadata_contract_sha256"] = CONTRACT
        for name, value in {"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
                            "HF_HUB_DISABLE_TELEMETRY": "1", "USE_TORCH": "0",
                            "USE_TF": "0", "USE_FLAX": "0", "TOKENIZERS_PARALLELISM": "false"}.items():
            os.environ[name] = value
        from transformers import MarianTokenizer
        from sacremoses import MosesPunctNormalizer
        for name, version in {"transformers": "4.57.6", "sacremoses": "0.1.1",
                              "sentencepiece": "0.2.3"}.items():
            require(metadata.version(name) == version, "Stock tokenizer runtime version differs.")
        module = sys.modules[MarianTokenizer.__module__]
        path = Path(module.__file__).resolve(strict=True)
        require(path.is_relative_to(Path(sys.prefix).resolve(strict=True))
                and digest(path.read_bytes()) == TOKENIZER_SOURCE, "Stock tokenizer source differs.")
        for direction in ("en-uk", "uk-en"):
            source_language, target_language = direction.split("-")
            tokenizer_root = (args.converted_pair / direction / "tokenizer").resolve(strict=True)
            expected = contract["models"][direction]["files"]
            require({item.name for item in tokenizer_root.iterdir()} == set(expected) - {"pytorch_model.bin"},
                    "Complete delivered tokenizer set differs.")
            input_rows = {}
            for name in sorted(set(expected) - {"pytorch_model.bin"}):
                path = tokenizer_root / name
                info = path.lstat()
                raw = path.read_bytes()
                require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and not path.is_symlink()
                        and expected[name] == {"bytes": len(raw), "kind": "sha256", "digest": digest(raw)},
                        "Delivered tokenizer bytes differ from the original.")
                input_rows[name] = {"bytes": len(raw), "sha256": digest(raw)}
            tokenizer = MarianTokenizer.from_pretrained(str(tokenizer_root), local_files_only=True,
                trust_remote_code=False, source_lang=source_language, target_lang=target_language)
            require(type(tokenizer) is MarianTokenizer and tokenizer.model_max_length == 512
                    and type(getattr(tokenizer.punc_normalizer, "__self__", None)) is MosesPunctNormalizer,
                    "Actual stock bilingual tokenizer identity differs.")
            report["directions"][direction] = analyze(tokenizer, fixtures[source_language], splitter, core)
            report["directions"][direction]["tokenizer_inputs"] = input_rows
            for name, row in input_rows.items():
                require(digest((tokenizer_root / name).read_bytes()) == row["sha256"],
                        "Tokenizer changed during actual long-source preflight.")
        require("torch" not in sys.modules and "ctranslate2" not in sys.modules,
                "This tokenizer admission must not load a model framework.")
        require(source(args.core.resolve(strict=True), CORE)[0] == core_raw
                and original_sources(application)[2] == report["original_sources"]
                and args.contract.read_bytes() == contract_raw, "Admission inputs changed.")
        report["status"] = "PASS"
    except BaseException as error:
        report["error_type"] = type(error).__name__
        report["error"] = str(error) if type(error) is RuntimeError else "Original long-source admission failed."
        raise
    finally:
        with args.receipt.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False)
            stream.write("\n")


if __name__ == "__main__":
    main()
