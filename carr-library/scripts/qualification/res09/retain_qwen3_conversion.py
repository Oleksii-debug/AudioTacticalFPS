"""Retain stock-converted Qwen3 shards as private, explicitly unqualified inputs."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import sys

INPUT_BLOB = "11a5f5076f458813138895a463f3c5464fcd7ccc"
CHILD_BLOB = "fc363f607ee9b095769b7e0c596d2f0fc4822c3f"
APPLICATION = "545fafb5bdb7664cef545ca67518c6fd0289a4a3"
APPLICATION_TREE = "2883f67fe235361de7d3245857f780fce3e34548"


def require(value, message):
    if not value:
        raise RuntimeError(message)


def load_inputs():
    path = Path(__file__).with_name("prepare_qwen3_conversion.py")
    raw = path.read_bytes()
    require(not path.is_symlink() and hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() == INPUT_BLOB,
            "The admitted data auditor changed.")
    spec = importlib.util.spec_from_file_location("_qwen3_pack_inputs", path)
    value = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = value
    spec.loader.exec_module(value)
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--owner-receipt", type=Path, required=True)
    parser.add_argument("--child-receipt", type=Path, required=True)
    parser.add_argument("--converted", type=Path, required=True)
    parser.add_argument("--official-model", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    args = parser.parse_args()
    data = load_inputs()
    require(not args.output.exists() and not args.receipt.exists(), "Private retention outputs must be new.")
    require(re.fullmatch("[0-9a-f]{40}", args.qualification_commit), "Wrong qualification identity.")
    metadata, assets, wheels, _ = data.records(args.metadata, data.METADATA_SHA256)
    require(data.regular(args.owner_receipt).st_size < 1024**2
            and data.regular(args.child_receipt).st_size < 64 * 1024**2, "Conversion receipt is oversized.")
    owner = data.decode(args.owner_receipt.read_bytes())
    child = data.decode(args.child_receipt.read_bytes())
    require(owner["status"] == child["status"] == "PASS_STOCK_CONVERSION"
            and owner["mode"] == child["mode"] == "convert" and owner["cleanup_settled"] is True
            and owner["child_returncode"] == 0 and owner["child_blob"] == CHILD_BLOB
            and owner["input_auditor_blob"] == INPUT_BLOB
            and owner["child_receipt_sha256"] == data.digest(args.child_receipt),
            "The exact owned stock conversion did not complete.")
    require(child["metadata_sha256"] == data.METADATA_SHA256 and child["model"] == data.ALIAS
            and child["source_before"] == child["source_after"]
            and child["source_before"]["commit"] == data.UPSTREAM
            and len(child["source_before"]["files"]) == 1358
            and child["installed_before"] == child["installed_after"]
            and child["installed_before"]["wheel_count"] == 27,
            "Stock source or converter environment identity was not retained.")
    result = child["conversion"]
    require(result["output_type"] == "Q8_0" and result["hook_restoration"] is True
            and result["official_inputs_before"] == result["official_inputs_after"]
            and result["native_load"] == "NOT_RUN", "Unexpected conversion scope.")
    rows = result["files"]
    require(3 <= len(rows) <= 8 and len({row["file"] for row in rows}) == len(rows)
            and {p.name for p in args.converted.iterdir()} == {row["file"] for row in rows},
            "Changed complete converted shard set.")
    for row in rows:
        name = data.filename(row["file"])
        path = args.converted / name
        require(0 < row["bytes"] <= 1900000000 and data.regular(path).st_size == row["bytes"]
                and data.digest(path) == row["sha256"], "A measured converted shard changed.")
    require(sum(row["bytes"] for row in rows) == result["bytes"], "Changed aggregate converted bytes.")
    official = data.verify_model(args.official_model, assets)
    require(official == result["official_inputs_after"], "Official input inventory changed before retention.")
    args.output.mkdir()
    output_files = []
    for row in rows:
        path = args.converted / row["file"]
        destination = args.output / row["file"]
        require(not destination.exists(), "Private shard destination exists.")
        path.rename(destination)
        require(data.regular(destination).st_size == row["bytes"] and data.digest(destination) == row["sha256"],
                "Moved private shard bytes changed.")
        output_files.append({"file": destination.name, "name": destination.name,
                             "bytes": row["bytes"], "sha256": row["sha256"]})
    require(not list(args.converted.iterdir()), "Unexpected file left in the owned converted directory.")
    for source_name, output_name in (("LICENSE", "QWEN3_LICENSE.txt"), ("README.md", "QWEN3_MODEL_CARD.md")):
        source = args.official_model / source_name
        target = args.output / output_name
        with source.open("rb") as incoming, target.open("xb") as out:
            shutil.copyfileobj(incoming, out, 1024**2)
        output_files.append({"file": output_name, "name": output_name, "bytes": data.regular(target).st_size,
                             "sha256": data.digest(target)})
        require(output_files[-1]["sha256"] == next(row["sha256"] for row in assets if row["path"] == source_name),
                "Original model license/card changed.")
    provenance = {
        "schema": "resonance-qwen3-converted-owner-inputs/1",
        "status": "CONVERTED_INPUTS_PENDING_NATIVE_QUALIFICATION",
        "application_commit": APPLICATION, "application_tree": APPLICATION_TREE,
        "qualification_commit": args.qualification_commit,
        "model": {"repository": data.MODEL, "revision": data.REVISION, "alias": data.ALIAS,
                  "license": "Apache-2.0", "format": "GGUF Q8_0", "files": rows,
                  "entry": result["model_entry"]},
        "conversion": {"upstream": "ggml-org/llama.cpp", "revision": data.UPSTREAM,
                       "source_inventory": child["source_before"],
                       "original_model_assets": assets, "original_model_inputs_unchanged": True,
                       "conversion_wheels": wheels, "metadata_sha256": data.METADATA_SHA256,
                       "framework_preflight": child["framework_preflight"],
                       "elapsed_seconds": child["elapsed_seconds"], "peak_rss_bytes": child["peak_rss_bytes"],
                       "owned_cleanup": True, "native_network_denials": child["network"]},
        "owner_receipt_sha256": data.digest(args.owner_receipt),
        "child_receipt_sha256": data.digest(args.child_receipt),
        "windows_native64": "NOT_RUN", "linguistic_quality": "NOT_REVIEWED",
        "user_ready_installation": "NOT_YET_QUALIFIED", "qwen2_5_identity_changed": False,
    }
    target = args.output / "qwen3-converted-inputs.json"
    data.write_json(target, provenance)
    output_files.append({"file": target.name, "name": target.name, "bytes": data.regular(target).st_size,
                         "sha256": data.digest(target)})
    manifest = {"schema": 1, "application_commit": APPLICATION, "files": output_files}
    data.write_json(args.output / "private-handoff-manifest.json", manifest)
    data.write_json(args.receipt, {"schema": "resonance-qwen3-converted-retention/1",
        "status": "PRIVATE_INPUTS_READY_FOR_NATIVE_QUALIFICATION", "application_commit": APPLICATION,
        "qualification_commit": args.qualification_commit, "files": output_files,
        "manifest_sha256": data.digest(args.output / "private-handoff-manifest.json"),
        "method": "same-filesystem move after owned converter exit; no second GGUF copy",
        "native_or_quality_pass": False})


if __name__ == "__main__":
    main()
