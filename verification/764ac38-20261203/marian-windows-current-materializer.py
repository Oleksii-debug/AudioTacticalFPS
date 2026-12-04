"""Materialize the two admitted private Marian conversion assets as data only.

The original qualification bytes remain unchanged. Every ZIP member is checked
before extraction, streamed again into a new private stage, then the admitted
packager verifies both complete direction outputs and all25 original wheels.
No package, model or application from the payload is imported or executed.
"""
from __future__ import annotations
import argparse
import hashlib
import importlib.util
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import uuid
import zipfile

APP = "9bb3a812678d4b58001db98bd7d06fcdfa0ae983"
TREE = "6e1784170dfb0e4fb5fe466c847e44d818ec24fa"
REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
HERE = "carr-library/scripts/qualification/marian_pair/extract_marian_conversion.py"
BUILDER_PATH = "carr-library/packaging/build_marian_owner_kit.py"
BUILDER_BLOB = "5dea07a2e122dc25466a6ef6f0408e298d307da1"
CONVERTER = "4874a8a9788e634cccbe24accd4dba5ed1912a83"
ARCHIVE_NAME = "Resonance-Marian-EN-UK-Conversion-Inputs.zip"
QUALIFICATION_NAME = "Resonance-Marian-EN-UK-Conversion-Qualification.json"


def require(value, message):
    if not value:
        raise RuntimeError(message)


def git(root, *arguments):
    program = shutil.which("git")
    require(program is not None and Path(program).is_absolute(), "Use absolute Git.")
    raw = subprocess.check_output([str(Path(program).resolve(strict=True)), "--no-replace-objects",
                                   "-C", str(root), *arguments], timeout=30)
    require(len(raw) <= 16 * 1024**2, "Source output exceeded its bound.")
    return raw


def source_tools(args):
    root = args.qualification_root.resolve(strict=True)
    require(git(root, "rev-parse", "HEAD").decode().strip() == args.qualification_commit,
            "Qualification checkout identity changed.")
    git(root, "diff", "--exit-code", "HEAD", "--")
    identities = {}
    for path, pin in ((HERE, None), (BUILDER_PATH, BUILDER_BLOB)):
        raw = (root / path).read_bytes()
        blob = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
        require(0 < len(raw) <= 1024**2 and raw == git(root, "show", args.qualification_commit + ":" + path)
                and (pin is None or blob == pin), "Exact source-bound materializer differs.")
        identities[path] = {"blob": blob, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    require(Path(__file__).resolve(strict=True) == (root / HERE).resolve(strict=True),
            "Materializer came from another source.")
    name = "_marian_conversion_data_packager"
    require(name not in sys.modules, "The data packager name was already imported.")
    spec = importlib.util.spec_from_file_location(name, root / BUILDER_PATH)
    require(spec is not None and spec.loader is not None, "Cannot load the source-bound packager.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, identities


def admit(b, receipt_path, receipt_sha256, qualification_commit):
    require(type(receipt_sha256) is str and re.fullmatch("[0-9a-f]{64}", receipt_sha256),
            "Exact private-reader receipt identity is required.")
    raw = b.read(receipt_path)
    require(hashlib.sha256(raw).hexdigest() == receipt_sha256, "The original private-reader receipt changed.")
    receipt = b.decode(raw)
    require(receipt["schema"] == 2 and receipt["status"] == "PASS"
            and receipt["repository"] == REPOSITORY and receipt["engine"] == "marian-conversion"
            and receipt["input_provenance_application"] == receipt["consuming_application"] == APP
            and receipt["input_provenance_tree"] == receipt["consuming_application_tree"] == TREE
            and receipt["qualification_commit"] == qualification_commit
            and receipt["anonymous_draft_asset_denial"] == "PASS"
            and receipt["private_payload_execution"] == "NOT_RUN"
            and set(receipt["inputs"]) == {"archive", "conversion"},
            "The complete current private input admission is required.")
    paths = {}
    for key, expected_name in (("archive", ARCHIVE_NAME), ("conversion", QUALIFICATION_NAME)):
        row = receipt["inputs"][key]
        path = Path(row["path"]).absolute()
        b.plain(path)
        path = path.resolve(strict=True)
        require(path.name == row["name"] == expected_name, "Private input filename differs.")
        b.check_row(path, row, empty=False)
        require(row["bytes"] < 1900000000, "Private input exceeds its exact asset allowance.")
        paths[key] = path
    qualification_raw = b.read(paths["conversion"])
    qualification = b.decode(qualification_raw)
    require(qualification["schema"] == "resonance-marian-conversion-qualification/1"
            and qualification["status"] == "PASS"
            and qualification["application"] == {"repository": REPOSITORY, "commit": APP, "tree": TREE}
            and qualification["official_metadata_sha256"] == b.METADATA_SHA
            and qualification["metadata_contract"]["sha256"] == b.CONTRACT_SHA
            and qualification["apache_license"]["sha256"] == b.APACHE_SHA
            and qualification["source_gate"]["test_count"] == 72
            and qualification["source_gate"]["failed"] == qualification["source_gate"]["skipped"] == 0
            and qualification["linguistic_quality"] == "NOT_EVALUATED"
            and qualification["windows_native"] == "NOT_RUN",
            "Original conversion qualification or source admission differs.")
    converter = qualification["converter"]
    require(converter["blob"] == CONVERTER and converter["safe_weights_only"] is True
            and converter["both_directions"] == "PASS"
            and converter["original_inputs_before_after"] == "IDENTICAL"
            and converter["installed_before_after"] == "ALL_ORIGINAL_WHEEL_BYTES_IDENTICAL"
            and converter["original_long_source_tokenizer"] == "PASS_NO_INFERENCE",
            "Complete safe conversion, closure or long-source admission is missing.")
    archive = qualification["archive"]
    require(archive["file"] == ARCHIVE_NAME and archive["full_crc_hash_readback"] is True
            and archive["same_volume_closed_move"] is True,
            "The exact original closed archive qualification is required.")
    b.check_row(paths["archive"], archive, empty=False)
    require(type(archive["files"]) is list and 0 < len(archive["files"]) < 10000,
            "The complete conversion member inventory is missing.")
    expected, folded = {}, set()
    for row in archive["files"]:
        require(type(row) is dict and set(row) == {"path", "bytes", "sha256"},
                "Unexpected member identity fields.")
        name = b.relative(row["path"])
        require(name not in expected and name.casefold() not in folded
                and name.split("/", 1)[0] in {"models", "runtime-wheels", "metadata", "evidence"}
                and "/" in name, "Duplicate or foreign conversion archive member.")
        expected[name] = b.identity(row)
        folded.add(name.casefold())
    require({name.split("/", 1)[0] for name in expected} == {"models", "runtime-wheels", "metadata", "evidence"}
            and sum(row["bytes"] for row in expected.values()) < 1900000000,
            "Complete conversion roots or expanded allowance changed.")
    for name in expected:
        parts = name.split("/")
        require(not any("/".join(parts[:index]) in expected for index in range(1, len(parts))),
                "An archive file shadows a directory.")
    return receipt, qualification, paths, expected


def materialize(b, args):
    receipt, qualification, paths, expected = admit(
        b, args.input_receipt, args.input_receipt_sha256, args.qualification_commit)
    output = args.output.absolute()
    b.plain(output.parent, directory=True)
    require(not os.path.lexists(output), "Conversion output must be a new directory.")
    for path in paths.values():
        require(not path.is_relative_to(output) and not output.is_relative_to(path.parent),
                "Keep extracted data separate from original private assets.")
    needed = sum(row["bytes"] for row in expected.values()) + receipt["inputs"]["conversion"]["bytes"] + 1024**3
    free = shutil.disk_usage(output.parent).free
    require(free >= needed, "Measured conversion extraction disk reserve is insufficient.")
    source_before = {key: b.row(path) for key, path in paths.items()}
    with zipfile.ZipFile(paths["archive"]) as archive:
        b.check_archive(archive, expected)
    stage = output.with_name(output.name + ".partial-" + uuid.uuid4().hex)
    stage.mkdir()
    published = False
    try:
        with zipfile.ZipFile(paths["archive"]) as archive:
            b.check_archive(archive, expected)
            for item in archive.infolist():
                target = stage / b.relative(item.filename)
                target.parent.mkdir(parents=True, exist_ok=True)
                value, count = hashlib.sha256(), 0
                with archive.open(item) as incoming, target.open("xb") as outgoing:
                    while block := incoming.read(1024**2):
                        count += len(block)
                        require(count <= expected[item.filename]["bytes"], "Extracted conversion member grew.")
                        value.update(block)
                        outgoing.write(block)
                    outgoing.flush()
                    os.fsync(outgoing.fileno())
                require({"bytes": count, "sha256": value.hexdigest()} == expected[item.filename],
                        "Extracted conversion bytes changed.")
        require(b.inventory(stage) == expected, "Complete extracted conversion inventory differs.")
        b.copy_exact(paths["conversion"], stage / "conversion-qualification.json",
                     receipt["inputs"]["conversion"])
        complete = dict(expected)
        complete["conversion-qualification.json"] = b.identity(receipt["inputs"]["conversion"], empty=False)
        require(b.inventory(stage) == complete, "Original qualification copy differs.")
        admitted = b.admitted_conversion(stage, receipt["inputs"]["conversion"]["sha256"])
        require({key: b.row(path) for key, path in paths.items()} == source_before
                and hashlib.sha256(b.read(args.input_receipt)).hexdigest() == args.input_receipt_sha256,
                "Original private assets or reader receipt changed.")
        require(not os.path.lexists(output), "A concurrent conversion destination appeared.")
        os.rename(stage, output)
        published = True
        require(b.inventory(output) == complete
                and b.admitted_conversion(output, receipt["inputs"]["conversion"]["sha256"]) == admitted,
                "The complete published conversion directory differs.")
        return {"schema": "resonance-marian-conversion-materialization/1", "status": "PASS",
                "application_commit": APP, "application_tree": TREE,
                "qualification_commit": args.qualification_commit,
                "input_reader_sha256": args.input_receipt_sha256,
                "input_contract_sha256": receipt["input_contract_sha256"],
                "input_provenance_application": APP, "input_provenance_tree": TREE,
                "input_assets": receipt["inputs"], "original_assets_unchanged": True,
                "output": str(output), "files": complete,
                "conversion_provenance_sha256": receipt["inputs"]["conversion"]["sha256"],
                "admitted_conversion": admitted, "archive_full_crc_hash_before_after": True,
                "actual_free_bytes": free, "required_free_bytes": needed,
                "payload_execution": "NOT_RUN", "linguistic_quality": "NOT_EVALUATED"}
    finally:
        if not published and stage.exists():
            shutil.rmtree(stage)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("qualification-root", "input-receipt", "output", "receipt"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("qualification-commit", "input-receipt-sha256"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args()
    require(sys.platform == "win32" and sys.flags.isolated and sys.dont_write_bytecode,
            "Use an isolated Windows data-only materializer.")
    require(not any(os.environ.get(name) for name in ("GH_TOKEN", "GITHUB_TOKEN", "HF_TOKEN")),
            "The data-only materializer must not receive transfer credentials.")
    args.receipt = args.receipt.absolute()
    require(not os.path.lexists(args.receipt), "Materialization receipt must be new.")
    b, sources = source_tools(args)
    result = {"schema": "resonance-marian-conversion-materialization/1", "status": "FAIL",
              "sources_before": sources, "payload_execution": "NOT_RUN"}
    started = time.monotonic()
    try:
        result.update(materialize(b, args))
        _, after = source_tools(args)
        require(after == sources, "Materializer or exact packager source changed.")
        result["sources_after"] = after
    except BaseException as error:
        result["status"] = "FAIL"
        result["error_type"] = type(error).__name__
        result["error"] = str(error) if type(error) is RuntimeError else "Finite data-only materialization failed."
        raise
    finally:
        result["elapsed_seconds"] = round(time.monotonic() - started, 3)
        b.write(args.receipt, b.encoded(result))


if __name__ == "__main__":
    main()
