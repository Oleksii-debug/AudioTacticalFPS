"""Bind actual two-direction conversion and retain one complete private input ZIP."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess
import sys
import zipfile

APP = "9bb3a812678d4b58001db98bd7d06fcdfa0ae983"
APP_TREE = "6e1784170dfb0e4fb5fe466c847e44d818ec24fa"
INPUTS = "6efbaa5bf4c022c6440db6a0b19d6adf4df074c4"
CONVERTER = "4874a8a9788e634cccbe24accd4dba5ed1912a83"
CORE = "3d10587b9feaa13724e6adb8b817332221fd36f2"
ABI = "5f9d450d14ba8bdb723a1628168d5cf44e9ce90e"
LONG = "2a7f078672bc7bbc48bb736616ac7fcbd6139374"
OWNER = "6e9c2387572a99c9ac219f2583733471ceb17265"
BOOTSTRAP = "face0b8695b00551051d5a84f2e891c667ca4357"
METADATA = "74d8c75ea818301a5260ef7ecb4a46ebcdf0144f58c7fb68e4e1f654d61fe166"
CONTRACT = "2b1761c99bad1a1a6e50820af23270432dcdf8cac17fe635f90d751da9aa8317"
APACHE = "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"
ZIP_NAME = "Resonance-Marian-EN-UK-Conversion-Inputs.zip"
QUALIFICATION_NAME = "Resonance-Marian-EN-UK-Conversion-Qualification.json"
EXPECTED_TESTS = {"runtime": 26, "inputs": 16, "long-sources": 4, "owner": 2, "binder": 4, "publisher": 13}


def require(value, message):
    if not value:
        raise RuntimeError(message)


def file_row(path):
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and not path.is_symlink() and not getattr(before, "st_file_attributes", 0) & 0x400,
            "Expected one ordinary retained file.")
    digest, count = hashlib.sha256(), 0
    with path.open("rb") as stream:
        identity = lambda item: (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns)
        require(identity(os.fstat(stream.fileno())) == identity(before), "File changed before retention.")
        while block := stream.read(1024**2):
            digest.update(block)
            count += len(block)
        require(identity(os.fstat(stream.fileno())) == identity(before)
                == identity(path.lstat()), "File changed during retention.")
    require(count == before.st_size, "Retained file length changed.")
    return {"bytes": count, "sha256": digest.hexdigest()}


def load_json(path):
    row = file_row(path)
    require(0 < row["bytes"] <= 32 * 1024**2, "Retained JSON outside its allowance.")
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "Duplicate retained JSON key.")
            result[key] = value
        return result
    value = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite retained JSON.")))
    require(file_row(path) == row, "Retained JSON changed while parsed.")
    return value, row


def load_helper(filename, expected):
    path = Path(__file__).with_name(filename)
    raw = path.read_bytes()
    require(hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() == expected,
            "Retained helper source differs.")
    spec = importlib.util.spec_from_file_location("_retained_" + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def owner_gate(owner, child, child_identity, *, mode, direction, child_blob, limit):
    require(owner["schema"] == "resonance-marian-conversion-owner/1"
            and owner["status"] == "PASS" and owner["mode"] == mode
            and owner["direction"] == direction and owner["cleanup_settled"] is True
            and type(owner["owned_pid"]) is int and owner["owned_pid"] > 0
            and type(owner["owned_uid"]) is int and owner["owned_uid"] > 0
            and owner["host_netns"] != owner["native_netns"]
            and owner["child_returncode"] == 0 and type(owner["child_returncode"]) is int
            and owner["limit_seconds"] == limit
            and owner["child_blob"] == child_blob and owner["input_auditor_blob"] == INPUTS
            and owner["child_receipt_sha256"] == child_identity["sha256"],
            "Owned native child did not settle its exact execution.")
    expected = "PASS_ABI_AND_OFFLINE_SOURCE_PREFLIGHT" if mode == "preflight" else "PASS"
    require(child["status"] == owner["child_status"] == expected
            and type(owner["elapsed_seconds"]) in (int, float) and 0 < owner["elapsed_seconds"] <= limit + 15,
            "Actual child verdict or bound differs.")
    return True


def audit_sources(qualification, expected_commit, gate):
    def git(*arguments):
        return subprocess.check_output(["git", "--no-replace-objects", "-C", str(qualification), *arguments],
                                       timeout=30).decode().strip()
    require(git("rev-parse", "HEAD") == expected_commit, "Qualifier commit changed.")
    require(not git("diff", "--name-only", "HEAD", "--"), "Tracked qualifier files changed.")
    require(gate["status"] == "PASS" and gate["tests"] == EXPECTED_TESTS
            and gate["test_count"] == sum(EXPECTED_TESTS.values())
            and gate["failed"] == gate["skipped"] == 0
            and gate["source_before"] == gate["source_after"], "Complete exact source gate required.")
    before = gate["source_before"]
    for relative, expected in before.items():
        path = qualification / relative
        raw = path.read_bytes()
        actual = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                  "git_blob": hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()}
        require(actual == expected and actual["git_blob"] == git("rev-parse", "HEAD:" + relative),
                "Admitted source changed during conversion.")
    return before


def direction_gate(converter, direction, path, receipt, contract_identity, apache_identity, original):
    fixed = converter.MODELS[direction]
    require(receipt["status"] == receipt["conversion"] == "PASS"
            and receipt["direction"] == direction
            and receipt["upstream_repository"] == fixed["repository"]
            and receipt["upstream_revision"] == fixed["revision"]
            and receipt["metadata_contract"] == contract_identity
            and receipt["apache_license"] == apache_identity
            and receipt["inputs_before"] == receipt["inputs_after"] == original
            and receipt["quantization"] == "int8" and receipt["versions"] == converter.VERSIONS,
            "Actual stock conversion or original input identity differs.")
    require(receipt["loading"] == [
        {"kind": "model", "class": "MarianMTModel", "weights_only": True, "local_files_only": True,
         "trust_remote_code": False, "use_safetensors": False, "dtype": "float32"},
        {"kind": "tokenizer", "class": "MarianTokenizer", "local_files_only": True,
         "trust_remote_code": False, "use_fast": False, "source_lang": direction.split("-")[0],
         "target_lang": direction.split("-")[1], "normalizer": "sacremoses/0.1.1"}],
        "The stock safe-loader/tokenizer recipe differs.")
    require(set(receipt["framework_origins"]) == set(converter.SOURCE_HASHES)
            and all(receipt["framework_origins"][name]["sha256"] == expected
                    for name, expected in converter.SOURCE_HASHES.items()),
            "Actual framework source pins differ.")
    files = converter.delivery_inventory(path)
    require(files == receipt["delivered_files"], "Complete converted direction changed.")
    converted = {name.removeprefix("ct2/"): row for name, row in files.items() if name.startswith("ct2/")}
    require(converted == receipt["converted_files"], "Converted CT2 subset differs.")
    for name in converter.TOKENIZER_FILES:
        require(files["tokenizer/" + name] == original[name], "Original tokenizer/card bytes changed.")
    require(files["notices/APACHE-2.0.txt"] == apache_identity
            and files["notices/MODEL-CARD.md"] == original["README.md"], "Retained model license/card differs.")
    require(receipt["generation_equivalence"] == "NOT_CLAIMED"
            and receipt["quality"] == "NOT_EVALUATED", "Conversion must not invent a quality verdict.")
    return files


def ordinary_files(root):
    require(root.is_dir() and not root.is_symlink() and root.resolve(strict=True) == root,
            "Retained directory must be canonical and ordinary.")
    result = {}
    for directory, names, files in os.walk(root, followlinks=False):
        parent = Path(directory)
        require(parent.resolve(strict=True) == parent and not parent.is_symlink(),
                "Retained directory changed.")
        for name in names:
            path = parent / name
            require(path.is_dir() and not path.is_symlink() and path.resolve(strict=True) == path,
                    "Retained subtree contains a linked directory.")
        for name in files:
            path = parent / name
            result[path.relative_to(root).as_posix()] = (path, file_row(path))
    return result


def archive_files(output, selected):
    for name in selected:
        path = PurePosixPath(name)
        require(type(name) is str and not path.is_absolute() and path.parts
                and path.as_posix() == name and all(part not in ("", ".", "..") for part in path.parts)
                and "\\" not in name and ":" not in name and not any(ord(character) < 32 for character in name),
                "Unsafe retained ZIP member path.")
    require(selected and len(selected) < 10000
            and sum(row["bytes"] for _, row in selected.values()) < 1900000000,
            "Complete conversion handoff exceeds its fixed allowance.")
    require(shutil.disk_usage(output.parent).free >= sum(row["bytes"] for _, row in selected.values()) + 1024**3,
            "Insufficient measured space for the sealed handoff.")
    partial = output.with_name(output.name + ".partial")
    with zipfile.ZipFile(partial, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for name, (path, expected) in sorted(selected.items()):
            require(file_row(path) == expected, "Source changed before ZIP retention.")
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            with path.open("rb") as incoming, archive.open(info, "w", force_zip64=True) as outgoing:
                shutil.copyfileobj(incoming, outgoing, 1024**2)
            require(file_row(path) == expected, "Source changed during ZIP retention.")
    before = file_row(partial)
    require(before["bytes"] < 1900000000, "Sealed ZIP exceeds the private asset allowance.")
    with zipfile.ZipFile(partial) as archive:
        require(archive.namelist() == sorted(selected), "Sealed ZIP member inventory changed.")
        for info in archive.infolist():
            value, count = hashlib.sha256(), 0
            with archive.open(info) as stream:
                while block := stream.read(1024**2):
                    count += len(block)
                    value.update(block)
            require({"bytes": count, "sha256": value.hexdigest()} == selected[info.filename][1],
                    "Sealed ZIP member CRC/hash differs from the admitted bytes.")
    require(file_row(partial) == before, "Sealed ZIP changed during complete readback.")
    os.link(partial, output)
    partial.unlink()
    require(file_row(output) == before, "Closed same-volume retained ZIP changed.")
    return {"file": output.name, **before,
            "files": [{"path": name, **row} for name, (_, row) in sorted(selected.items())],
            "full_crc_hash_readback": True, "same_volume_closed_move": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--application", type=Path, required=True)
    parser.add_argument("--qualification", type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    root, application, qualification = (getattr(args, name).resolve(strict=True)
                                        for name in ("root", "application", "qualification"))
    require(not args.output.exists() and not args.receipt.exists(), "Handoff paths must be new.")
    inputs = load_helper("prepare_marian_inputs.py", INPUTS)
    converter = load_helper("convert_marian_pair_safely.py", CONVERTER)
    helper_root = Path(__file__).resolve(strict=True).parent
    def git(*arguments):
        return subprocess.check_output(["git", "--no-replace-objects", "-C", str(application), *arguments],
                                       timeout=30).decode().strip()
    require(git("rev-parse", "HEAD") == APP and git("rev-parse", "HEAD^{tree}") == APP_TREE
            and not git("diff", "--name-only", "HEAD", "--"), "Actual application source changed.")
    metadata, assets, closures, _ = inputs.records(helper_root / "marian-input-metadata.json", METADATA)
    contract, contract_identity = converter.load_contract(helper_root / "marian-official-inputs.json", CONTRACT)
    apache_identity = converter.license_receipt(helper_root / "APACHE-2.0.txt", APACHE)
    evidence = root / "evidence"
    source_gate, _ = load_json(evidence / "source-contracts.json")
    sources = audit_sources(qualification, args.qualification_commit, source_gate)
    receipts = {}
    for label, mode, direction, child_blob, limit in (
            ("abi", "preflight", None, ABI, 600),
            ("conversion-en-uk", "convert", "en-uk", CONVERTER, 1800),
            ("conversion-uk-en", "convert", "uk-en", CONVERTER, 1800),
            ("long-sources", "long-sources", None, LONG, 180)):
        child, child_row = load_json(evidence / (label + ".json"))
        owner, owner_row = load_json(evidence / (label + "-owner.json"))
        owner_gate(owner, child, child_row, mode=mode, direction=direction, child_blob=child_blob, limit=limit)
        log_row = file_row(evidence / (label + ".log"))
        require(log_row == owner["log"], "Settled original child log identity differs.")
        receipts[label] = {"child": child, "child_file": child_row, "owner": owner, "owner_file": owner_row,
                           "settled_log": log_row}
    abi = receipts["abi"]["child"]
    require(abi["installed_before"] == abi["installed_after"]
            and abi["installed_before"]["status"] == "ALL_ORIGINAL_WHEEL_BYTES_MATCH"
            and abi["weights_only"] is True, "Original safe CPU ABI gate differs.")
    after, after_row = load_json(evidence / "installed-after.json")
    require(after["status"] == "ALL_ORIGINAL_WHEEL_BYTES_MATCH"
            and all(after[key] == abi["installed_before"][key] for key in abi["installed_before"]),
            "Original converter packages changed during both conversions.")
    inputs.verify_model(root / "official-models", assets)
    directions = {}
    for direction in ("en-uk", "uk-en"):
        original = converter.verify_assets(root / "official-models" / direction,
                                           contract["models"][direction]["files"])
        directions[direction] = direction_gate(converter, direction, root / "converted" / direction,
            receipts["conversion-" + direction]["child"], contract_identity, apache_identity, original)
    long = receipts["long-sources"]["child"]
    require(long["schema"] == "resonance-marian-original-long-tokenizer-admission/1"
            and long["application"] == APP and long["model_calls"] == 0
            and set(long["directions"]) == {"en-uk", "uk-en"}
            and long["metadata_contract_sha256"] == CONTRACT
            and long["core_source"]["git_blob"] == CORE, "Original long-source tokenizer gate differs.")
    for direction, row in long["directions"].items():
        require(row["complete_raw_roundtrip"] is True and row["truncation"] is False
                and row["model_calls"] == 0 and row["generic_fragment_count"] >= 2
                and row["source_characters"] > 4500 and row["max_input_tokens"] <= 512
                and all(fragment["roundtrip_equal"] is True and fragment["truncation"] is False
                        and fragment["max_input_tokens"] <= 512 for fragment in row["generic_fragments"]),
                "Original long source was not wholly token-admitted.")
    for target in ("conversion", "runtime"):
        report, _ = load_json(evidence / (target + "-wheel-audit.json"))
        require(report["status"] == "COMPLETE_WHEEL_RECORD_AND_DEPENDENCY_PASS"
                and report["phase"] == target and report["wheel_count"] == len(closures[target])
                and report["dependency_closure"]["status"] == "EXACT_CLOSURE_PASS",
                "The complete wheel closure did not pass before model imports.")
    runtime = root / "runtime-wheels"
    require({path.name for path in runtime.iterdir()} == {row["filename"] for row in closures["runtime"]},
            "Complete runtime wheel input inventory differs.")
    for row in closures["runtime"]:
        require(file_row(runtime / row["filename"]) == {"bytes": row["bytes"], "sha256": row["sha256"]},
                "Original runtime wheel changed.")
    selected = {}
    for prefix, folder in (("models", root / "converted"), ("runtime-wheels", runtime), ("evidence", evidence)):
        for relative, entry in ordinary_files(folder).items():
            require(not relative.endswith(".partial"), "Incomplete evidence cannot enter a success handoff.")
            selected[prefix + "/" + relative] = entry
    for name in ("marian-input-metadata.json", "marian-official-inputs.json",
                 "marian-conversion-wheels.lock", "marian-runtime-wheels.lock", "APACHE-2.0.txt"):
        path = helper_root / name
        selected["metadata/" + name] = (path, file_row(path))
    args.output.mkdir()
    archive = archive_files(args.output / ZIP_NAME, selected)
    qualification_report = {
        "schema": "resonance-marian-conversion-qualification/1", "status": "PASS",
        "application": {"repository": "Oleksii-debug/AudioTacticalFPS", "commit": APP, "tree": APP_TREE},
        "qualification_commit": args.qualification_commit, "archive": archive,
        "official_metadata_sha256": METADATA, "metadata_contract": contract_identity,
        "apache_license": apache_identity, "model_pair": {key: list(value) for key, value in inputs.MODELS.items()},
        "source_gate": {"tests": EXPECTED_TESTS, "test_count": sum(EXPECTED_TESTS.values()),
                        "failed": 0, "skipped": 0, "sources": sources},
        "converter": {"blob": CONVERTER, "owner": OWNER, "bootstrap": BOOTSTRAP,
                      "safe_weights_only": True, "both_directions": "PASS",
                      "original_inputs_before_after": "IDENTICAL",
                      "installed_before_after": "ALL_ORIGINAL_WHEEL_BYTES_IDENTICAL",
                      "original_long_source_tokenizer": "PASS_NO_INFERENCE"},
        "receipt_files": {key: {"child": value["child_file"], "owner": value["owner_file"],
                               "settled_log": value["settled_log"]} for key, value in receipts.items()},
        "direction_files": directions, "runtime_wheels": closures["runtime"],
        "linguistic_quality": "NOT_EVALUATED", "windows_native": "NOT_RUN",
        "purpose": "Exact original conversion inputs for unchanged installed full64 qualification",
    }
    inputs.write_json(args.output / QUALIFICATION_NAME, qualification_report)
    require(file_row(args.output / ZIP_NAME) == {key: archive[key] for key in ("bytes", "sha256")},
            "Final handoff archive changed.")
    audit_sources(qualification, args.qualification_commit, source_gate)
    assets = [{"file": name, "name": name, **file_row(args.output / name)}
              for name in (ZIP_NAME, QUALIFICATION_NAME)]
    inputs.write_json(args.output / "private-handoff-manifest.json",
                      {"schema": 1, "application_commit": APP, "files": assets})
    inputs.write_json(args.receipt, {"schema": "resonance-marian-private-input-binding/1", "status": "PASS",
        "application_commit": APP, "qualification_commit": args.qualification_commit,
        "assets": assets, "members": len(archive["files"]),
        "archive_member_bytes": sum(row["bytes"] for row in archive["files"]),
        "conversion": "PASS", "linguistic_quality": "NOT_EVALUATED", "windows_native": "NOT_RUN"})


if __name__ == "__main__":
    main()
