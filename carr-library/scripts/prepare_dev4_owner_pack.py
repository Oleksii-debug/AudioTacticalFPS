"""Materialize the exact supplied dev4 as a private, ready-to-select local engine.

No archive code or native executable runs here. Original files remain byte exact.
The separate installed consumer must pass before this pack may be delivered.
"""
from __future__ import annotations
import argparse
from copy import deepcopy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import time
import zipfile

APP = "f07e394bbcdb731d62d7df84d6f918a5e4bef162"
TREE = "f00a52ed397723c3234d51fd11d5e1a6d393b731"
HERE = "carr-library/scripts/prepare_dev4_owner_pack.py"
FULL = "carr-library/scripts/inspect_dev4_owner_runtime.py"
FULL_BLOB = "a0045da6f45ac9238d20220a2f42c4ca03e0d1ef"
MANIFEST = "local-model.json"
PROVENANCE = "resonance-provenance/original-input.json"
GUIDES = ("START_VOICES_UK.txt", "START_VOICES_EN.txt")
COMPANION = "carr-library/packaging/dev4_dll_directory_companion.py"
COMPANION_BLOB = "6f0a54b709dd84ccd72f0f8ece5eb5b64cfa7bf4"
EXECUTION_MODE = "ORIGINAL_DEV4_WITH_DLL_DIRECTORY_COMPANION"
ORIGINAL_BOOTSTRAP_SOURCES = {
    "nvda_worker.py": {"bytes":20606,
        "sha256":"69462fb7ac8b35fb2f20f77de6b2efa7a11390d710dafb4e9bc99fb7148ab935"},
    "windows_runtime.py": {"bytes":1474,
        "sha256":"d9bb4282c8a19a9e81ebe9c877fac3365572a39c1629d78c83f1b7a0483d8752"},
}
SECONDS = 1800
MAX_ENTRIES = 40960
MAX_BYTES = 3 * 1024**3
MAX_ZIP_BYTES = 1900000000
STAGE = "source"

_full_path = Path(__file__).resolve().with_name("inspect_dev4_owner_runtime.py")
_full_raw = _full_path.read_bytes()
if hashlib.sha1(b"blob " + str(len(_full_raw)).encode() + b"\0" + _full_raw).hexdigest() != FULL_BLOB:
    raise SystemExit("The exact original metadata inspector changed.")
_spec = importlib.util.spec_from_file_location("dev4_owner_original_metadata", _full_path)
full = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(full)
base = full.base
require = base.require
Refused = base.Refused


def active(deadline):
    require(time.monotonic() < deadline, "pack_deadline")


def local(path, *, exists=True):
    path = Path(path).absolute()
    require(".." not in path.parts, "local_path")
    for entry in (path, *path.parents):
        if os.path.lexists(entry):
            row = entry.lstat()
            require(not stat.S_ISLNK(row.st_mode)
                    and not getattr(row, "st_file_attributes", 0) & 0x400, "linked_path")
    require(not exists or path.exists(), "missing_path")
    return path


def ordinary(path):
    path = local(path)
    row = path.lstat()
    require(stat.S_ISREG(row.st_mode) and row.st_nlink == 1, "ordinary_file")
    return row


def digest(path, deadline):
    ordinary(path)
    return full.sha_file(Path(path), deadline)


def source(root, commit):
    records = full.source(root, commit)
    require(base.APPLICATION == "52d8e377992ac68c86cf598cdc3f69d15e66c726"
            and base.INPUT_APPLICATION != base.APPLICATION, "historical_input_inspection_scope")
    for relative in (HERE, COMPANION, *("carr-library/packaging/" + name for name in GUIDES)):
        raw = (root / relative).read_bytes()
        require(raw == base.git(root, "show", commit + ":" + relative), "committed_source")
        records[relative] = hashlib.sha256(raw).hexdigest()
    require(Path(__file__).resolve(strict=True) == root / HERE, "source_location")
    return records


def checked_name(value):
    row = zipfile.ZipInfo(value)
    require(base.ordinary_member(row) == value and not row.is_dir(), "pack_name")
    return value


def inventory(root, deadline):
    root = local(root)
    require(root.is_dir(), "pack_directory")
    rows = {}
    seen = set()
    total = 0
    for path in sorted(root.rglob("*")):
        active(deadline)
        local(path)
        if path.is_dir():
            continue
        name = checked_name(path.relative_to(root).as_posix())
        require(name.casefold() not in seen and len(rows) < MAX_ENTRIES, "pack_inventory")
        seen.add(name.casefold())
        checksum, size = digest(path, deadline)
        total += size
        require(total <= MAX_BYTES, "expanded_pack_bound")
        rows[name] = {"bytes": size, "sha256": checksum}
    return rows


def extract_original(archive_path, target, observed, candidate, deadline):
    target = local(target, exists=False)
    require(not os.path.lexists(target), "destination_exists")
    require(observed["candidate_all_required_file_hashes_match"] is True, "original_unverified")
    prefix = observed["archive_prefix"]
    required = candidate["files"]
    records = observed["files"]
    mapped = {row["path"][len(prefix):]: row for row in records if row["path"].startswith(prefix)}
    require(set(mapped) == set(required) and len(mapped) == full.ADDON_MEMBERS, "original_complete_set")
    target.mkdir()
    with zipfile.ZipFile(archive_path) as archive:
        rows = archive.infolist()
        require(len(rows) == full.ADDON_MEMBERS, "original_geometry")
        for row in rows:
            active(deadline)
            name = base.ordinary_member(row)
            require(not row.is_dir() and name.startswith(prefix), "original_layout")
            relative = checked_name(name[len(prefix):])
            expected = mapped[relative]
            require(row.file_size == expected["bytes"] and expected["sha256"] == required[relative],
                    "original_member_identity")
            path = target / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            checksum, count = hashlib.sha256(), 0
            with archive.open(row) as incoming, path.open("xb") as outgoing:
                while chunk := incoming.read(1024**2):
                    active(deadline)
                    count += len(chunk)
                    require(count <= row.file_size, "original_member_overflow")
                    checksum.update(chunk)
                    require(outgoing.write(chunk) == len(chunk), "short_write")
                outgoing.flush()
                os.fsync(outgoing.fileno())
            require(count == expected["bytes"] and checksum.hexdigest() == expected["sha256"],
                    "original_extracted_hash")
    actual = inventory(target, deadline)
    require(actual == {name: {"bytes": row["bytes"], "sha256": row["sha256"]}
                       for name, row in mapped.items()}, "original_extraction_changed")
    return actual


def reviewed_original_manifest(candidate, observed, original_files, *, authorize_execution=False):
    """Bind this owner's existing execution request to the exact retained dev4."""
    require(authorize_execution is True, "explicit_owner_execution_required")
    require(type(candidate) is dict and candidate.get("engine") == "dordiai-voices"
            and candidate.get("license_accepted") is True
            and type(candidate.get("trusted_weights", False)) is bool, "existing_acceptance_required")
    candidate_sha = hashlib.sha256(base.encoded(candidate)).hexdigest()
    require(observed.get("candidate_manifest_sha256") == candidate_sha
            and observed.get("candidate_required_files") == full.ADDON_MEMBERS
            and observed.get("candidate_all_required_file_hashes_match") is True
            and observed.get("candidate_settings") == candidate.get("settings")
            and len(original_files) == full.ADDON_MEMBERS
            and set(original_files) == set(candidate["files"])
            and all(pin["sha256"] == candidate["files"][name] for name, pin in original_files.items()),
            "exact_original_review_required")
    reviewed = deepcopy(candidate)
    reviewed["trusted_weights"] = True
    require({key:value for key,value in reviewed.items() if key != "trusted_weights"} ==
            {key:value for key,value in candidate.items() if key != "trusted_weights"},
            "runtime_review_changed_other_fields")
    review = {"status":"ADMITTED_FOR_OWNER_EXECUTION",
        "authorization":"CONTINUING_OWNER_REQUEST_FOR_ORIGINAL_DEV4_NATIVE_QUALIFICATION",
        "owner_instruction_blob":"fde67652f7e7c53c9fbf4374f285c017393e14ef",
        "candidate_manifest_sha256":candidate_sha,
        "original_trusted_weights_present":"trusted_weights" in candidate,
        "original_trusted_weights":candidate.get("trusted_weights", False),
        "generated_manifest_trusted_weights":True,
        "original_addon_sha256":full.ADDON_SHA,"original_addon_bytes":full.ADDON_BYTES,
        "original_files":full.ADDON_MEMBERS,"original_file_bytes_unchanged":True,
        "license_acceptance_changed":False,"settings_changed":False,"native_acceptance":"PENDING"}
    return reviewed, review


def reviewed_bootstrap_companion(candidate, original_files, raw, *, authorize_execution=False):
    """Route only the generated manifest through the exact added DLL companion."""
    require(authorize_execution is True and candidate.get("trusted_weights") is True
            and candidate.get("license_accepted") is True, "explicit_companion_execution_required")
    require(type(raw) is bytes and hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
            == COMPANION_BLOB, "companion_source_changed")
    settings = candidate.get("settings")
    require(type(settings) is dict and settings.get("protocol") == "nvda-worker-jsonl-pcm24k-v1"
            and type(settings.get("worker")) is str, "original_worker_route")
    worker = checked_name(settings["worker"])
    require(Path(worker).name == "nvda_worker.py", "original_worker_name")
    bootstrap = Path(worker).with_name("windows_runtime.py").as_posix()
    added = Path(worker).with_name("resonance_dev4_worker.py").as_posix()
    require(added.casefold() not in {name.casefold() for name in original_files}
            and len(original_files) == full.ADDON_MEMBERS
            and set(candidate["files"]) == set(original_files)
            and all(candidate["files"][name] == pin["sha256"] for name, pin in original_files.items()),
            "companion_original_inventory")
    pins = {}
    for name, relative in (("nvda_worker.py", worker), ("windows_runtime.py", bootstrap)):
        pin = ORIGINAL_BOOTSTRAP_SOURCES[name]
        require(original_files.get(relative) == pin and candidate["files"].get(relative) == pin["sha256"],
                "exact_original_bootstrap_required")
        pins[relative] = dict(pin)
    result = deepcopy(candidate)
    result["settings"]["worker"] = added
    original_settings = deepcopy(result["settings"])
    original_settings["worker"] = worker
    require(original_settings == settings and
            {key:value for key,value in result.items() if key != "settings"} ==
            {key:value for key,value in candidate.items() if key != "settings"},
            "companion_changed_other_fields")
    review = {"schema":"resonance-dev4-dll-directory-companion/1",
        "execution_mode":EXECUTION_MODE, "status":"EXACT_ADDITIONAL_COMPANION_BOUND",
        "original_source_commit":"041d51d84467b6774637fefce6249a978e4aa215",
        "original_source_blobs":{"nvda_worker.py":"15063b06dd0cfbc953de77aeeba4d21c52259fed",
                                 "windows_runtime.py":"c3d338e7a2444bfb3f12043318e5a53f85c3605c"},
        "original_source_pins":pins, "original_worker":worker, "added_worker":added,
        "source_git_blob":COMPANION_BLOB, "source_sha256":hashlib.sha256(raw).hexdigest(),
        "source_bytes":len(raw), "replaced_symbol":"windows_runtime.reset_inherited_dll_directory",
        "verification":"GetDllDirectoryW_buffer_value", "settings_changed":["worker"],
        "original_file_bytes_unchanged":True, "model_weights_changed":False,
        "native_acceptance":"PENDING"}
    return result, review


def extend_manifest(candidate, extra):
    require(type(candidate) is dict and candidate.get("engine") == "dordiai-voices"
            and type(candidate.get("files")) is dict and type(extra) is dict, "manifest_type")
    result = deepcopy(candidate)
    for name, checksum in extra.items():
        checked_name(name)
        require(name not in result["files"] and name.casefold() not in
                {key.casefold() for key in result["files"]}, "manifest_extra_collision")
        require(type(checksum) is str and len(checksum) == 64
                and all(c in "0123456789abcdef" for c in checksum), "manifest_extra_digest")
        result["files"][name] = checksum
    require({key: value for key, value in result.items() if key != "files"} ==
            {key: value for key, value in candidate.items() if key != "files"}, "manifest_settings_changed")
    return result


def verify_archive(path, expected, deadline):
    require(0 < ordinary(path).st_size <= MAX_ZIP_BYTES, "archive_bound")
    names = set()
    with zipfile.ZipFile(path) as archive:
        rows = archive.infolist()
        require(len(rows) == len(expected) <= MAX_ENTRIES
                and sum(row.file_size for row in rows) <= MAX_BYTES, "archive_geometry")
        for row in rows:
            active(deadline)
            name = base.ordinary_member(row)
            require(not row.is_dir() and row.compress_type == zipfile.ZIP_DEFLATED
                    and name in expected and name.casefold() not in names, "archive_entry")
            names.add(name.casefold())
            pin = expected[name]
            require(row.file_size == pin["bytes"], "archive_member_size")
            checksum, count = hashlib.sha256(), 0
            with archive.open(row) as incoming:
                while chunk := incoming.read(1024**2):
                    active(deadline)
                    count += len(chunk)
                    require(count <= row.file_size, "archive_member_overflow")
                    checksum.update(chunk)
            require(count == pin["bytes"] and checksum.hexdigest() == pin["sha256"], "archive_member_hash")
    return digest(path, deadline)


def write_archive(root, target, expected, deadline):
    target = local(target, exists=False)
    require(not os.path.lexists(target), "archive_exists")
    require(inventory(root, deadline) == expected, "archive_source_changed")
    with zipfile.ZipFile(target, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6,
                         allowZip64=True) as archive:
        for name in sorted(expected):
            active(deadline)
            path = root / checked_name(name)
            require(digest(path, deadline) == (expected[name]["sha256"], expected[name]["bytes"]),
                    "archive_input_changed")
            with path.open("rb") as incoming, archive.open(name, "w", force_zip64=True) as outgoing:
                while chunk := incoming.read(1024**2):
                    active(deadline)
                    require(outgoing.write(chunk) == len(chunk), "short_write")
    require(inventory(root, deadline) == expected, "archive_source_after")
    checksum, size = verify_archive(target, expected, deadline)
    return {"path": str(target), "sha256": checksum, "bytes": size, "files": len(expected),
            "all_member_bytes_rechecked": True}


def extract_archive(archive_path, target, expected, deadline):
    target = local(target, exists=False)
    require(not os.path.lexists(target), "destination_exists")
    before = verify_archive(archive_path, expected, deadline)
    target.mkdir()
    with zipfile.ZipFile(archive_path) as archive:
        for row in archive.infolist():
            active(deadline)
            name = base.ordinary_member(row)
            path = target / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(row) as incoming, path.open("xb") as outgoing:
                while chunk := incoming.read(1024**2):
                    active(deadline)
                    require(outgoing.write(chunk) == len(chunk), "short_write")
                outgoing.flush()
                os.fsync(outgoing.fileno())
    require(inventory(target, deadline) == expected
            and digest(archive_path, deadline) == before, "extraction_changed")


def prepare(root, commit, work, token):
    global STAGE
    before = source(root, commit)
    require(not os.path.lexists(work), "work_exists")
    work.mkdir()
    require(shutil.disk_usage(work).free >= 7 * 1024**3, "pack_capacity")
    deadline = time.monotonic() + SECONDS
    spec = importlib.util.spec_from_file_location("dev4_owner_input_reader",
        root / "carr-library/scripts/materialize_supplied_asr_inputs.py")
    reader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reader)
    publisher = reader.tools(root, commit)
    api = publisher.GitHub(base.REPOSITORY, token)
    inputs = work / "inputs"
    inputs.mkdir()
    observations, materialized = [], {}
    reader.guard(api, publisher, full.ADMITTED)
    for key in ("tools", "integration"):
        STAGE = "acquire_" + key
        materialized[key] = reader.download(api, publisher, full.ADMITTED["files"][key], inputs, deadline)
        observations.append(base.inspect(Path(materialized[key]["path"]), key, deadline))
    candidate, sidecar_release = full.selected_sidecar(Path(materialized["integration"]["path"]))
    addon = work / "original-addon.zip"
    whole, parts = hashlib.sha256(), []
    with addon.open("xb") as output:
        for index in range(1, 5):
            key = "part" + str(index)
            STAGE = "acquire_" + key
            reader.guard(api, publisher, full.ADMITTED)
            item = reader.download(api, publisher, full.ADMITTED["files"][key], inputs, deadline)
            path = Path(item["path"])
            row = full.append_part(path, output, whole, deadline, full.PART_BYTES)
            row.update(index=index, input=full.ADMITTED["files"][key])
            parts.append(row)
            path.unlink()
        output.flush()
        os.fsync(output.fileno())
    require(addon.stat().st_size == full.ADDON_BYTES and whole.hexdigest() == full.ADDON_SHA
            and full.sha_file(addon, deadline) == (full.ADDON_SHA, full.ADDON_BYTES), "whole_addon_identity")
    reader.guard(api, publisher, full.ADMITTED)
    del api, token
    STAGE = "inspect_original"
    observed = full.inspect_addon(addon, candidate, sidecar_release, work, deadline)
    require(observed["candidate_required_files"] == full.ADDON_MEMBERS
            and observed["candidate_all_required_file_hashes_match"] is True, "complete_original_manifest")
    require(len(observed["python_pe"]) == 3, "python_resource_count")
    for row in observed["python_pe"]:
        versions = [item["value"] for item in row["version"].get("strings", [])
                    if item["field"] in ("FileVersion", "ProductVersion")]
        require(row["machine"] == "AMD64" and versions and set(versions) == {"3.14.5"},
                "exact_original_python")
    base.save(work / "original-metadata.json", observed)
    original = work / "prepared-original"
    STAGE = "extract_original"
    originals = extract_original(addon, original, observed, candidate, deadline)
    # The existing owner request covers this exact runtime's native execution.
    # Admission changes only the newly added manifest, after every original byte matches.
    reviewed, execution_review = reviewed_original_manifest(candidate, observed, originals,
                                                            authorize_execution=True)
    companion_raw = (root / COMPANION).read_bytes()
    reviewed, compatibility = reviewed_bootstrap_companion(reviewed, originals, companion_raw,
                                                           authorize_execution=True)
    addon.unlink()
    companion_path = original / compatibility["added_worker"]
    with companion_path.open("xb") as stream:
        require(stream.write(companion_raw) == len(companion_raw), "short_companion_write")
        stream.flush()
        os.fsync(stream.fileno())
    extra = {compatibility["added_worker"]:compatibility["source_sha256"]}
    for name in GUIDES:
        raw = (root / "carr-library/packaging" / name).read_bytes()
        require(name not in originals, "guide_collision")
        with (original / name).open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        extra[name] = hashlib.sha256(raw).hexdigest()
    require(PROVENANCE not in originals and MANIFEST not in originals, "metadata_collision")
    (original / PROVENANCE).parent.mkdir()
    provenance = {"schema": 1, "kind": "original-private-dev4", "input_application_commit": base.INPUT_APPLICATION,
                  "consuming_application_commit": APP, "consuming_application_tree": TREE,
                  "metadata_inspection_application_commit":base.APPLICATION,
                  "qualification_commit": commit, "input_provenance": {"receipt": base.INPUT_RECEIPT,
                  "release": full.ADMITTED["release"], "assets": full.ADMITTED["files"]},
                  "addon_bytes": full.ADDON_BYTES, "addon_sha256": full.ADDON_SHA,
                  "original_files": len(originals), "original_file_bytes_unchanged": True,
                  "private_input_source": "ORIGINAL_SUPPLIED_DEV4", "nvda_addon_launcher": "NOT_RUN",
                  "runtime_review": execution_review, "runtime_compatibility": compatibility,
                  "execution_mode":EXECUTION_MODE,
                  "runtime_qualification": "PENDING_INSTALLED_CONSUMER"}
    extra[PROVENANCE] = base.save(original / PROVENANCE, provenance)
    manifest = extend_manifest(reviewed, extra)
    manifest_sha = base.save(original / MANIFEST, manifest)
    require(len(manifest["files"]) == full.ADDON_MEMBERS + len(extra), "sealed_manifest_count")
    expected = inventory(original, deadline)
    require(set(expected) == set(manifest["files"]) | {MANIFEST}
            and all(expected[name]["sha256"] == sha for name, sha in manifest["files"].items())
            and expected[MANIFEST]["sha256"] == manifest_sha, "sealed_manifest_complete")
    archive = work / "Resonance-Dordiai-Dev4-Windows.zip"
    STAGE = "seal_archive"
    archive_record = write_archive(original, archive, expected, deadline)
    extracted = work / "extracted-companion"
    extract_archive(archive, extracted, expected, deadline)
    moved = work / "moved-companion"
    require(not os.path.lexists(moved), "moved_destination_exists")
    os.rename(extracted, moved)  # Windows refuses replacement; both paths are private siblings.
    require(not extracted.exists() and inventory(moved, deadline) == expected, "moved_inventory")
    require(inventory(original, deadline) == expected, "original_staging_changed")
    shutil.rmtree(original)
    require(not original.exists() and not extracted.exists(), "staging_remains")
    require(source(root, commit) == before, "source_changed")
    receipt = {"schema": "resonance-original-dev4-owner-pack/1",
        "status": "PACK_READY_FOR_INSTALLED_QUALIFICATION", "application": {"commit": APP, "tree": TREE},
        "qualification_commit": commit, "input_application_commit": base.INPUT_APPLICATION,
        "input_provenance": provenance["input_provenance"], "source_sha256": before,
        "addon": {"bytes": full.ADDON_BYTES, "sha256": full.ADDON_SHA, "original_files": len(originals)},
        "parts": parts, "archive": archive_record, "files": expected, "original_files": originals,
        "moved": {"root": str(moved), "manifest": str(moved / MANIFEST), "manifest_sha256": manifest_sha,
                  "files": len(expected), "bytes": sum(row["bytes"] for row in expected.values())},
        "original_prepared_and_extracted_paths_absent": True,
        "original_file_bytes_unchanged": True, "python_resource_version": "3.14.5",
        "runtime_review": execution_review, "runtime_compatibility": compatibility,
        "execution_mode":EXECUTION_MODE,
        "payload_execution": "NOT_RUN", "nvda_addon_launcher": "NOT_RUN",
        "voice_reference_acquisition": "NOT_RUN", "model_overlay": "NONE"}
    receipt_sha = base.save(work / "prepared.json", receipt)
    print(json.dumps({"status": receipt["status"], "original_files": len(originals),
                      "ready_files": len(expected), "prepared_sha256": receipt_sha,
                      "payload_execution": "NOT_RUN", "model_overlay": "NONE",
                      "execution_mode":EXECUTION_MODE}))
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qualification-root", type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 9)
            and sys.flags.isolated and sys.dont_write_bytecode, "isolated_host")
    require(os.environ.get("GITHUB_REPOSITORY") == base.REPOSITORY, "repository_scope")
    token = os.environ.pop("GH_TOKEN", None) or os.environ.pop("GITHUB_TOKEN", None)
    os.environ.pop("GH_TOKEN", None)
    os.environ.pop("GITHUB_TOKEN", None)
    os.environ.pop("SSLKEYLOGFILE", None)
    require(type(token) is str and len(token) >= 20, "token")
    root = local(args.qualification_root).resolve(strict=True)
    output = local(args.output, exists=False)
    require(not output.is_relative_to(root) and not root.is_relative_to(output), "separate_output")
    prepare(root, args.qualification_commit, output, token)


if __name__ == "__main__":
    try:
        main()
    except Refused as error:
        print(json.dumps({"status": "DEV4_PACK_FAILED", "stage": STAGE, "code": str(error)}), file=sys.stderr)
        raise SystemExit(1) from None
    except Exception:
        print(json.dumps({"status": "DEV4_PACK_FAILED", "stage": STAGE, "code": "bounded_preparation_error"}),
              file=sys.stderr)
        raise SystemExit(1) from None
