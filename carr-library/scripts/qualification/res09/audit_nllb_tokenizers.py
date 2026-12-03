"""Inspect exact stock NLLB tokenizer behavior without acquiring or loading model weights.

The unchanged sixty-four synthetic cases are observations, not quality passes.
No source text, translated output, decoder setting or application code is changed.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import argparse
import hashlib
import json
import os
import runpy
import subprocess
import sys
import time
from types import SimpleNamespace

PINNED = {
    "scripts/qualification/res09/prepare_nllb600.py": "8a075085c551839fac9ca601ad697108ca79064e",
    "scripts/qualification/res09/convert_nllb600.py": "bae51987a1860f426726011dc901d6e678f40159",
    "scripts/res09_madlad_diagnostic.py": "7c8db119d9e9b072a5a731880341d04e6f77cae4",
    "scripts/res09_quality_cases.py": "d77768b0b158f978cb94d514e5902cb31966c126",
}
FRAMEWORK = {
    "transformers.models.nllb.tokenization_nllb": "9c721fe66ac8ea00c4ba0b332953b0a41de658f1396b529c0452b6a914eb83e1",
    "transformers.models.nllb.tokenization_nllb_fast": "b93d9002d83fba920427d5ba94a9038bb1031ceaab074f28507e8e4c635a826e",
}
MODEL_BYTES = 22196044
TOTAL_BYTES = 288250551
LANGUAGES = {"en": "eng_Latn", "uk": "ukr_Cyrl"}


def require(value, message):
    if not value:
        raise RuntimeError(message)


def write(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def git_hash(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def source_identity(root, commit):
    require(len(commit) == 40 and all(c in "0123456789abcdef" for c in commit),
            "Exact qualification commit required")
    require(subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"],
                                    text=True, timeout=10).strip() == commit,
            "Qualification checkout changed")
    project = root / "carr-library"
    selected = dict(PINNED)
    own = Path(__file__).resolve(strict=True)
    require(own == project / "scripts/qualification/res09/audit_nllb_tokenizers.py",
            "Unexpected tokenizer audit location")
    selected[str(own.relative_to(project))] = subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", "HEAD:carr-library/" + str(own.relative_to(project))],
        text=True, timeout=10).strip()
    result = {}
    for relative, expected in selected.items():
        path = project / relative
        require(path.resolve(strict=True).is_relative_to(project) and not path.is_symlink(),
                "Qualification source escaped its checkout")
        raw = path.read_bytes()
        require(git_hash(raw) == expected, "Qualification source differs: " + relative)
        result[relative] = {"git_blob": expected, "sha256": hashlib.sha256(raw).hexdigest()}
    return result


def tokenizer_assets(root, converter):
    expected = {name: row for name, row in converter["ASSETS"].items()
                if name != "pytorch_model.bin"}
    require(len(expected) == 7 and sum(row[0] for row in expected.values()) == MODEL_BYTES,
            "Tokenizer-only asset inventory changed")
    require(root.is_dir() and not root.is_symlink()
            and {p.name for p in root.iterdir()} == set(expected),
            "Unexpected tokenizer payload; model weights are forbidden")
    found = {}
    for name, (size, authority, digest) in sorted(expected.items()):
        row = converter["file_receipt"](root / name)
        require(row["bytes"] == size and row[authority] == digest,
                "Pinned tokenizer asset differs: " + name)
        found[name] = row
    return found


def acquire(stage, evidence, prepare, converter, rows):
    require(not stage.exists() and not stage.is_symlink(), "Acquisition stage must be new")
    stage.mkdir(parents=True)
    for name in ("tokenizer", "wheels"):
        (stage / name).mkdir()
    selected = [(dict(row, authority="sha256", digest=row["sha256"]),
                 stage / "wheels" / row["filename"]) for row in rows]
    for name, (size, authority, digest) in sorted(converter["ASSETS"].items()):
        if name == "pytorch_model.bin":
            continue
        selected.append(({
            "filename": name, "bytes": size, "authority": authority, "digest": digest,
            "url": "https://huggingface.co/facebook/nllb-200-distilled-600M/resolve/"
                   + converter["REVISION"] + "/" + name,
        }, stage / "tokenizer" / name))
    require(len(selected) == 34 and sum(r["bytes"] for r, _ in selected) == TOTAL_BYTES,
            "Tokenizer-only complete input geometry differs")
    deadline = time.monotonic() + 600
    with ThreadPoolExecutor(max_workers=2) as pool:
        measured = list(pool.map(lambda item: prepare["fetch"](*item, deadline), selected))
    tokenizer_assets(stage / "tokenizer", converter)
    lock = "".join(f"{r['name']}=={r['version']} --hash=sha256:{r['sha256']}\n"
                   for r in sorted(rows, key=lambda r: r["name"]))
    (stage / "offline.lock").write_text(lock, encoding="utf-8")
    result = {"status": "PINNED_TOKENIZER_INPUTS_PASS", "files": measured,
              "files_count": 34, "bytes": TOTAL_BYTES, "model_weights_acquired": False,
              "model_loading": "NOT_RUN", "conversion": "NOT_RUN", "inference": "NOT_RUN"}
    write(evidence / "tokenizer-acquisition.json", result)
    print(json.dumps({k: v for k, v in result.items() if k != "files"}), flush=True)


def audit(stage, evidence, prepare, converter, rows, project, host_netns):
    require(host_netns and os.readlink("/proc/self/ns/net") != host_netns,
            "Tokenizer observation requires its separate offline network namespace")
    offline = converter["verify_offline"]()
    before = prepare["installed"](SimpleNamespace(wheels=stage / "wheels"), rows)
    inputs_before = tokenizer_assets(stage / "tokenizer", converter)
    write(evidence / "runtime-before.json", before)
    for key, value in {
        "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
        "HF_HUB_DISABLE_TELEMETRY": "1", "TOKENIZERS_PARALLELISM": "false",
        "USE_TORCH": "1", "USE_TF": "0", "USE_FLAX": "0",
    }.items():
        os.environ[key] = value
    from transformers import NllbTokenizer, NllbTokenizerFast

    prefix = Path(sys.prefix).resolve(strict=True)
    origins = {}
    for name, expected in FRAMEWORK.items():
        path = Path(sys.modules[name].__file__).resolve(strict=True)
        require(path.is_relative_to(prefix), "Tokenizer module escaped its installed prefix")
        entry = converter["file_receipt"](path)
        require(entry["sha256"] == expected, "Pinned tokenizer source changed")
        origins[name] = {"path": str(path), **entry}
    slow = NllbTokenizer.from_pretrained(str(stage / "tokenizer"), local_files_only=True,
                                        trust_remote_code=False, legacy_behaviour=False)
    fast = NllbTokenizerFast.from_pretrained(str(stage / "tokenizer"), local_files_only=True,
                                            trust_remote_code=False, legacy_behaviour=False)
    require(type(slow) is NllbTokenizer and type(fast) is NllbTokenizerFast
            and slow.legacy_behaviour is False and fast.legacy_behaviour is False,
            "Unexpected tokenizer implementation or legacy mode")
    corpus = runpy.run_path(str(project / "scripts/res09_quality_cases.py"))["CASES"]
    gateway = runpy.run_path(str(project / "scripts/res09_madlad_diagnostic.py"))
    require(len(corpus) == 32 and [r[0] for r in corpus] == [f"Q{i:03d}" for i in range(1, 33)],
            "Frozen corpus inventory differs")

    def observe(text, language):
        result = {}
        for label, tokenizer in (("slow", slow), ("fast", fast)):
            tokenizer.src_lang = LANGUAGES[language]
            encoded = tokenizer(text, add_special_tokens=True, truncation=False,
                                return_offsets_mapping=True) if label == "fast" else tokenizer(
                                    text, add_special_tokens=True, truncation=False)
            ids = encoded["input_ids"]
            require(ids[0] == tokenizer.convert_tokens_to_ids(LANGUAGES[language])
                    and ids[-1] == tokenizer.eos_token_id,
                    "Official source language prefix/EOS contract differs")
            result[label] = {
                "ids": ids, "tokens": tokenizer.convert_ids_to_tokens(ids),
                "unknown_positions": [i for i, value in enumerate(ids) if value == tokenizer.unk_token_id],
                "roundtrip_with_specials": tokenizer.decode(ids, skip_special_tokens=False,
                                                           clean_up_tokenization_spaces=False),
                "roundtrip_skip_specials_diagnostic_only": tokenizer.decode(
                    ids, skip_special_tokens=True, clean_up_tokenization_spaces=False),
            }
            if label == "fast":
                result[label]["offset_mapping"] = encoded["offset_mapping"]
        normalizer = fast.backend_tokenizer.normalizer
        result.update(same_ids=result["slow"]["ids"] == result["fast"]["ids"],
                      sentencepiece_normalized=slow.sp_model.Normalize(text),
                      fast_normalized=text if normalizer is None else normalizer.normalize_str(text))
        result["whole_case_gateway_segments"] = [
            {"literal": literal, "text": fragment}
            for literal, fragment in gateway["segments"](text)]
        require("".join(row["text"] for row in result["whole_case_gateway_segments"]) == text,
                "Diagnostic segmentation changed a source character")
        return result

    observations = []
    for language, field in (("en", 1), ("uk", 2)):
        for case in corpus:
            text = case[field]
            observations.append({"id": case[0], "source_language": language, "source": text,
                                 "source_sha256": hashlib.sha256(text.encode()).hexdigest(),
                                 "observation": observe(text, language)})
    punctuation = []
    for language, samples in (
        ("en", ('"draft"', "\u201cdraft\u201d", "\u00abdraft\u00bb", "'draft'")),
        ("uk", ('"чернетка"', "\u201cчернетка\u201d", "\u00abчернетка\u00bb", "'чернетка'")),
    ):
        for text in samples:
            punctuation.append({"source_language": language, "source": text,
                                "scope": "Separate tokenizer diagnostic; not corpus substitution",
                                "observation": observe(text, language)})
    after = prepare["installed"](SimpleNamespace(wheels=stage / "wheels"), rows)
    inputs_after = tokenizer_assets(stage / "tokenizer", converter)
    require(before == after and inputs_before == inputs_after,
            "Installed runtime or tokenizer inputs changed while observed")
    write(evidence / "runtime-after.json", after)
    result = {
        "status": "TOKENIZER_OBSERVATION_COMPLETE", "model_loading": "NOT_RUN",
        "model_weights_acquired": False, "conversion": "NOT_RUN", "inference": "NOT_RUN",
        "translation_quality": "NOT_REASSESSED", "source_text_mutated": False,
        "application_requests": "Whole-case diagnostic only; protected application spans are not reconstructed here",
        "offline": offline, "origins": origins, "tokenizer_inputs": inputs_before,
        "runtime_before_after": "EXACT", "tokenizer_inputs_before_after": "EXACT",
        "case_count": 64, "separate_punctuation_samples": 8,
        "same_ids_cases": sum(r["observation"]["same_ids"] for r in observations),
        "unknown_cases": {label: [
            r["source_language"] + "-" + r["id"] for r in observations
            if r["observation"][label]["unknown_positions"]] for label in ("slow", "fast")},
        "cases": observations, "punctuation": punctuation,
    }
    write(evidence / "tokenizer-observations.json", result)
    print("TOKENIZER_OBSERVATIONS_JSON_BEGIN", flush=True)
    print(json.dumps(result, ensure_ascii=True, separators=(",", ":")), flush=True)
    print("TOKENIZER_OBSERVATIONS_JSON_END", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("acquire", "audit"))
    parser.add_argument("--qualification-root", type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    parser.add_argument("--stage", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--host-netns")
    args = parser.parse_args()
    require(sys.version_info[:3] == (3, 12, 16) and sys.flags.isolated,
            "Use exact isolated CPython3.12.16")
    root = args.qualification_root.resolve(strict=True)
    stage, evidence = args.stage.absolute(), args.evidence.absolute()
    require(not stage.is_relative_to(root) and not evidence.is_relative_to(root)
            and not evidence.is_relative_to(stage) and not stage.is_relative_to(evidence),
            "Inputs, evidence and qualification source must be separate")
    before = source_identity(root, args.qualification_commit)
    project = root / "carr-library"
    helper = project / "scripts/qualification/res09"
    prepare = runpy.run_path(str(helper / "prepare_nllb600.py"))
    converter = runpy.run_path(str(helper / "convert_nllb600.py"))
    rows = prepare["records"](helper / "conversion-input-wheels.lock",
                              helper / "conversion-input-metadata.json")
    evidence.mkdir(parents=True, exist_ok=True)
    if args.mode == "acquire":
        acquire(stage, evidence, prepare, converter, rows)
    else:
        audit(stage, evidence, prepare, converter, rows, project, args.host_netns)
    require(source_identity(root, args.qualification_commit) == before,
            "Qualification source changed while running")
    write(evidence / (args.mode + "-source-binding.json"),
          {"status": "EXACT", "qualification_commit": args.qualification_commit, "files": before})


if __name__ == "__main__":
    main()
