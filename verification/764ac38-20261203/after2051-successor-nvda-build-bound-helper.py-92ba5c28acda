"""Observe the exact retained standard Setup through native keyboard and NVDA.

No installer is built, patched, signed or substituted here. The input is the
already lifecycle-tested private Setup plus its complete retained qualification
archive. The wizard's bundled language is English; the private pinned NVDA
profile is Ukrainian. Generated speech is not physical audio or human approval.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
from hashlib import sha1, sha256
import io
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import runpy
import stat
import sys
import time
import traceback
from types import SimpleNamespace
import zipfile

APP_COMMIT = "6556e370c7b179161148c03ee74c375ccdf99be5"
APP_TREE = "9e9e9ff2c419461e5584fe6059311dcd2d69f464"
REBUILT_WRAPPER = {
    "commit": "030553b7baaf6b2f406d3257d034176e1e0a588a",
    "tree": "f996bff9cd0cd50d530cf0d78b0700e111b0c303",
    "parent": "86ea7a00f2f1d8f923ff3fc0e7d965d6dc6dba6f",
    "manifest_sha256": "c1a697090db3ec0171033c8f80de9cbeb71591ae44d2d093d3ff185826c15c69",
    "template": {
        "path": "carr-library/packaging/windows_installer/setup.iss.in",
        "base_blob": "4b8ad93718e4e04e088478648247552ca1969ac8",
        "git_blob": "ec76a937afaf5b8288e93e556de9bcdf6bf22da3",
        "bytes": 12117,
        "sha256": "bcd8f927f88bf1f0d5d2bf2c1cb11a84d3ddc00ee5fa585a157239de76d14bf3",
        "added_lines": 6
    },
    "original_release": {
        "id": 468746270,
        "asset_count": 5,
        "container_commit": "576c60ad86bae377cf5645908ad18e2c86aa72b8",
        "tag": "resonance-owner-47258194135-1-31b7f68e"
    },
    "original_assets": {
        "setup": {
            "id": 830705444,
            "name": "ResonanceSetup-6556e370c7b1.exe",
            "bytes": 898966510,
            "sha256": "54f0b6fa8837568c436b2b6d2a6f23fa1b78c405396469f758ccfe391dfa8212"
        },
        "qualification": {
            "id": 830707440,
            "name": "ResonanceSetup-Qualification-6556e370c7b1.zip",
            "bytes": 707262,
            "sha256": "7cb14e0eff5fa2a19d9d1f3d86cff77401411aee03606739307e1010b8e86b69"
        },
        "sources": {
            "id": 830706798,
            "name": "Universal-Research-Library-Sources-6556e370c7b1.zip",
            "bytes": 311594934,
            "sha256": "65ae1363e5f264887121f64ac7d64e659a720fd96678c5a6bd9fc89e857ce243"
        }
    }
}
TARGET_APP = "48f08eea2b57d42e83d45493fda24c9df9db3898"
TARGET_TREE = "9cc9e4fdd5bf4fc45bc0c988042891531b76edeb"
SUCCESSOR_BUILD = {
    "commit": "dff6ebaf23b7406f56289f3f6660dbefad13df4c",
    "tree": "255171ae4600bd1ad547b9abbfd8b4068fb5e4bc",
    "helper": {
        "path": "carr-library/scripts/rebuild_application_successor_setup.py",
        "blob": "eaf208be01540bc4557b9fa898148dd7fbadb699",
    },
}
SUCCESSOR_PACKAGE_FILES = {
    "carr-library/src/carr_library/assistant/translation.py":
        "732563c8c34108cd33702894375cf8c27c5001a5",
    "carr-library/src/carr_library/assistant/translation_state.py":
        "29c1fdbca9fde300d9b2f850a4dc3a4cd0e63cef",
}

ADMISSION = "carr-library/scripts/qualify_setup_nvda_installed_identity.py"
ADMISSION_BLOB = "09f5183b17831999103db472617bca8ebb149a7d"
PINNED = {
    "scripts/windows_installed_nvda_smoke.py": "b522f8f3aead468577110d6cba392d27e1a5fc67",
    "scripts/windows_standard_installer_smoke.py": "f7ad5d260eb4c30809cbcb536094c13cc7b4c023",
    "scripts/retain_standard_setup.py": "6b47aa300106252ddb693b04cd9560151d440c9e",
    "tests/ui/nvda_capture_plugin.py": "81461ceb09294396ce7ccbc39954719a38c2ab31",
    "packaging/windows_installer/setup.iss.in": "4b8ad93718e4e04e088478648247552ca1969ac8",
    "packaging/windows_installer/toolchain.lock.json": "5092ad9c032b5b497f00b841295263a997534f9c",
}
WINDOW_OBSERVER = "carr-library/scripts/qualification/setup_nvda_window_capture.py"
WINDOW_OBSERVER_BLOB = "20733328fb80a8e8b2cff86b55e74c390aeaaedf"
SYSTEM_TEST_SYNTH = "carr-library/scripts/qualification/setup_nvda_speech_spy.py"
SYSTEM_TEST_SYNTH_BLOB = "994865f480671d1037ff8e2526063e5df74592a3"
WIZARD_SYNTH_MODULE = "speechSpySynthDriver"
WIZARD_SYNTH = "SpeechSpySynthDriver"
MAX_EVIDENCE = 130 * 1024 * 1024
MAX_MEMBER = 32 * 1024 * 1024
MAX_EVENTS = 8 * 1024 * 1024
MAX_PROCESS_LOG = 16 * 1024 * 1024
QUERY_SECONDS = 10
INSTALL_SECONDS = 1200
RUN_SECONDS = 2400
PROGRESS = "Installing the verified offline runtime; waiting for owned processes when needed."
REQUIRED_OBSERVATIONS = (
    "cancel-button", "cancel-default-no", "cancel-message", "cancel-yes",
    "destination-page", "destination", "next", "ready-page", "ready-summary",
    "back", "destination-return", "next-return", "install", "install-progress",
    "finished-page", "finish",
)


def require(value, message):
    if not value:
        raise AssertionError(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON evidence key.")
        result[key] = value
    return result


def blob(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def save(path, value):
    raw = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    require(len(raw) <= MAX_EVENTS, "The qualification result exceeds its bound.")
    with Path(path).open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def file_hash(path, maximum):
    path = Path(path)
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and not path.is_symlink() and not (getattr(before, "st_file_attributes", 0) & 0x400)
            and 0 < before.st_size <= maximum, "Use one ordinary bounded input file.")
    value = sha256()
    with path.open("rb") as stream:
        remaining = before.st_size
        while remaining:
            block = stream.read(min(1024 * 1024, remaining))
            require(block, "An input shortened while hashing.")
            value.update(block)
            remaining -= len(block)
        require(not stream.read(1), "An input grew beyond its declared bound.")
    after = path.lstat()
    require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) ==
            (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns), "An input changed while hashing.")
    return value.hexdigest(), before.st_size


def ordinary_member(info):
    name = info.filename
    parts = name.split("/")
    require(info.orig_filename == name and name and "\\" not in name and ":" not in name
            and not PurePosixPath(name).is_absolute() and all(p not in ("", ".", "..") for p in parts)
            and not info.is_dir() and not (info.flag_bits & 1)
            and stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG)
            and info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
            and 0 <= info.file_size <= MAX_MEMBER, "Unsafe or oversized retained evidence member.")
    return name


def retained_inputs(args, retention):
    require(file_hash(args.setup, 1900 * 1024 * 1024) == (args.setup_sha256, args.setup_bytes),
            "The retained compiled Setup does not match its exact private asset pin.")
    require(file_hash(args.qualification, MAX_EVIDENCE) ==
            (args.qualification_sha256, args.qualification_bytes),
            "The original qualification archive differs from its private asset pin.")
    records, metadata = {}, {}
    selected = {
        "setup-owner-qualification.json", "setup-build.json", "bundle-manifest.json",
        "toolchain-receipt.json", "gates/ci-results/standard-installer/result.json",
        "delivery/application-installation-qualification.json",
    }
    with zipfile.ZipFile(args.qualification) as archive:
        rows = archive.infolist()
        require(1 < len(rows) <= 4096 and sum(row.file_size for row in rows) <= MAX_EVIDENCE,
                "Retained evidence inventory exceeds its bound.")
        aliases = set()
        for info in rows:
            name = ordinary_member(info)
            require(name.casefold() not in aliases, "Duplicate retained evidence path.")
            aliases.add(name.casefold())
            digest, count, kept = sha256(), 0, bytearray()
            with archive.open(info) as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    count += len(block)
                    require(count <= info.file_size, "Retained evidence expanded beyond its declared size.")
                    digest.update(block)
                    if name in selected:
                        kept.extend(block)
            require(count == info.file_size, "Retained evidence is truncated.")
            records[name] = {"bytes": count, "sha256": digest.hexdigest()}
            if name in selected:
                metadata[name] = bytes(kept)
    require(set(metadata) == selected, "The original Setup binding is incomplete.")
    decode = lambda name: json.loads(metadata[name], object_pairs_hook=unique)
    receipt = decode("setup-owner-qualification.json")
    require(set(records) == set(receipt["evidence"]) | {"setup-owner-qualification.json"}
            and all(records[name] == row for name, row in receipt["evidence"].items()),
            "The complete original retained evidence no longer matches its manifest.")
    require(receipt.get("schema") == 1 and receipt.get("status") == "PASS"
            and receipt.get("source_commit") == APP_COMMIT and receipt.get("source_tree") == APP_TREE
            and receipt.get("installer_nvda_verified") is False
            and receipt.get("authenticode_verified") is False
            and receipt.get("human_nvda_acceptance") == "NOT_RUN"
            and receipt.get("audio_listening") == "NOT_RUN",
            "Keep the exact original private Setup scope and source binding.")
    setup = receipt["setup"]
    require(setup == {"name": args.setup.name, "bytes": args.setup_bytes, "sha256": args.setup_sha256}
            and args.setup.name == "ResonanceSetup-" + APP_COMMIT[:12] + ".exe",
            "The retained executable name, size or digest differs.")
    build = decode("setup-build.json")
    lifecycle = decode("gates/ci-results/standard-installer/result.json")
    manifest = decode("bundle-manifest.json")
    delivery = decode("delivery/application-installation-qualification.json")
    manifest_hash = sha256(metadata["bundle-manifest.json"]).hexdigest()
    retention["validate_bindings"](build, lifecycle, delivery, manifest, receipt["source_wheel"],
                                  APP_COMMIT, APP_TREE, manifest_hash)
    require(receipt["original_lifecycle"] == lifecycle
            and receipt["complete_bundle_manifest_sha256"] == manifest_hash
            and receipt["source_wheel"]["required_runtime_files"] == 475
            and receipt["source_wheel"]["payload_files"] == 547,
            "Original lifecycle or measured application payload differs.")
    tool = decode("toolchain-receipt.json")
    require(tool == build["toolchain"] and tool.get("version") == "6.7.4"
            and tool.get("archive_sha256") == "a549929319f9120716677c685535ca4671e4b937b5fdc87e2585f32d8eb30e8c"
            and tool.get("upstream_signature") == "Valid" and tool.get("publisher") == "Pyrsys B.V.",
            "The compiled Setup is not bound to the accepted original Inno toolchain.")
    return {"original": receipt, "archive_inventory": records, "build": build,
            "bundle_manifest_sha256": manifest_hash}


def rebuilt_retained_inputs(args, retention):
    """Add exact wrapper lineage after all unchanged compiled-CORE/lifecycle guards."""
    retained = retained_inputs(args, retention)
    expected = REBUILT_WRAPPER
    required_members = {
        "wrapper/source-authority.json", "wrapper/core-recovery.json", "wrapper/setup.iss.in",
        "bundle-manifest.json", "ResonanceSetup.iss",
        "original/" + expected["original_assets"]["qualification"]["name"],
    }
    require(required_members <= set(retained["archive_inventory"]),
            "The rebuilt wrapper authority is incomplete.")
    selected = {}
    with zipfile.ZipFile(args.qualification) as archive:
        for name in required_members:
            info = archive.getinfo(name)
            require(ordinary_member(info) == name, "A rebuilt wrapper member changed its path.")
            raw = archive.read(info)
            require({"bytes": len(raw), "sha256": sha256(raw).hexdigest()} ==
                    retained["archive_inventory"][name],
                    "The rebuilt wrapper authority changed after legacy admission.")
            selected[name] = raw
    require(file_hash(args.qualification, MAX_EVIDENCE) ==
            (args.qualification_sha256, args.qualification_bytes),
            "The rebuilt qualification changed after its complete admission.")
    receipt = retained["original"]
    wrapper = json.loads(selected["wrapper/source-authority.json"], object_pairs_hook=unique)
    require(type(wrapper) is dict and receipt.get("wrapper_source") == wrapper
            and set(wrapper) == {
                "schema", "repository", "wrapper_commit", "wrapper_tree", "qualification_parent",
                "payload_commit", "payload_tree", "payload_manifest_sha256", "template",
                "consumed_sources", "original_release", "original_assets", "original_full_application_run",
                "original_acceptance", "source_wheel_proof", "actual_current_acceptance", "installer_nvda"},
            "The rebuilt source receipt and complete wrapper authority disagree.")
    require(wrapper["schema"] == "resonance-visible-progress-wrapper-source/1"
            and wrapper["repository"] == "Oleksii-debug/AudioTacticalFPS"
            and wrapper["wrapper_commit"] == expected["commit"]
            and wrapper["wrapper_tree"] == expected["tree"]
            and wrapper["qualification_parent"] == expected["parent"]
            and wrapper["payload_commit"] == APP_COMMIT and wrapper["payload_tree"] == APP_TREE
            and wrapper["payload_manifest_sha256"] == expected["manifest_sha256"]
            and wrapper["original_release"] == expected["original_release"]
            and wrapper["original_assets"] == expected["original_assets"]
            and wrapper["original_full_application_run"] == 47258194135,
            "The exact rebuilt wrapper or original CORE provenance differs.")
    require(wrapper["template"] == expected["template"]
            and len(selected["wrapper/setup.iss.in"]) == expected["template"]["bytes"]
            and sha256(selected["wrapper/setup.iss.in"]).hexdigest() == expected["template"]["sha256"]
            and blob(selected["wrapper/setup.iss.in"]) == expected["template"]["git_blob"]
            and retained["archive_inventory"]["ResonanceSetup.iss"]["sha256"] ==
                retained["build"]["template_sha256"],
            "The actual compiled wrapper template differs from its six-line source correction.")
    sources = wrapper["consumed_sources"]
    require(type(sources) is dict and len(sources) == 651
            and len({name.casefold() for name in sources}) == len(sources),
            "The full consumed wrapper source inventory differs.")
    for name, row in sources.items():
        require(type(name) is str and name.startswith((
                    "carr-library/src/carr_library/", "carr-library/packaging/"))
                and "\\" not in name and ":" not in name and "\0" not in name
                and PurePosixPath(name).as_posix() == name
                and all(part not in ("", ".", "..") for part in name.split("/"))
                and type(row) is dict and set(row) == {"git_blob", "bytes", "sha256"}
                and type(row["bytes"]) is int and row["bytes"] >= 0
                and type(row["git_blob"]) is str and re.fullmatch("[0-9a-f]{40}", row["git_blob"])
                and type(row["sha256"]) is str and re.fullmatch("[0-9a-f]{64}", row["sha256"]),
                "A consumed wrapper source row is invalid.")
    require(sources.get(expected["template"]["path"]) ==
            {name: expected["template"][name] for name in ("git_blob", "bytes", "sha256")},
            "The consumed template is not the reviewed source.")
    original_qualification = expected["original_assets"]["qualification"]
    original_raw = selected["original/" + original_qualification["name"]]
    require((len(original_raw), sha256(original_raw).hexdigest()) ==
            (original_qualification["bytes"], original_qualification["sha256"]),
            "The nested original qualification differs from its exact retained asset.")
    with zipfile.ZipFile(io.BytesIO(original_raw)) as original_archive:
        info = original_archive.getinfo("setup-owner-qualification.json")
        require(ordinary_member(info) == "setup-owner-qualification.json",
                "The original proof member is not ordinary bounded data.")
        original = json.loads(original_archive.read(info), object_pairs_hook=unique)
    require(original.get("source_commit") == APP_COMMIT and original.get("source_tree") == APP_TREE
            and original.get("status") == "PASS"
            and original.get("setup") ==
                {name: expected["original_assets"]["setup"][name] for name in ("name", "bytes", "sha256")}
            and original.get("complete_bundle_manifest_sha256") == expected["manifest_sha256"]
            and original.get("source_wheel") == receipt["source_wheel"]
            and original.get("corresponding_sources") ==
                {name: expected["original_assets"]["sources"][name] for name in ("name", "bytes", "sha256")}
            and receipt["setup"]["sha256"] != expected["original_assets"]["setup"]["sha256"],
            "The original CORE proof or distinct rebuilt executable was relabelled.")
    manifest = json.loads(selected["bundle-manifest.json"], object_pairs_hook=unique)
    require(sha256(selected["bundle-manifest.json"]).hexdigest() == expected["manifest_sha256"]
            == retained["bundle_manifest_sha256"],
            "The rebuilt wrapper contains another complete CORE manifest.")
    require(type(manifest) is dict and type(manifest.get("files")) is dict and manifest["files"],
            "The original manifest has no complete sealed file inventory.")
    recovery = json.loads(selected["wrapper/core-recovery.json"], object_pairs_hook=unique)
    require(type(recovery) is dict and type(recovery.get("sealed_files")) is int
            and recovery.get("every_sealed_payload_file_reverified") is True
            and recovery.get("installed_venv_and_mutable_data_copied") is False
            and recovery.get("payload_bytes_rebuilt") is False,
            "The original payload recovery scope must remain exact.")
    require(recovery == {
        "schema": 1, "status": "PASS",
        "original_setup": expected["original_assets"]["setup"],
        "original_qualification": original_qualification,
        "application_commit": APP_COMMIT, "application_tree": APP_TREE,
        "manifest_sha256": expected["manifest_sha256"], "sealed_files": len(manifest["files"]),
        "every_sealed_payload_file_reverified": True,
        "installed_venv_and_mutable_data_copied": False, "payload_bytes_rebuilt": False,
        "original_owned_uninstall": "PASS"},
        "The complete unchanged CORE capture or owned original uninstall was not proved.")
    require(wrapper["installer_nvda"] == "PENDING_SEPARATE_FULL16"
            and receipt.get("full_application_native_generated_speech") == "ORIGINAL_PASS"
            and receipt.get("full_application_semantic_inference") == "ORIGINAL_PASS"
            and wrapper["original_acceptance"] ==
                "Preserved original CORE acceptance; no new full application test claim."
            and wrapper["source_wheel_proof"] ==
                "Original source proof carried by exact whole-wheel SHA256 and complete sealed manifest equality."
            and wrapper["actual_current_acceptance"] ==
                "Current unchanged install/repair/uninstall lifecycle passed.",
            "Preserve original application proof and separate current wrapper/NVDA scope.")
    corresponding = receipt["corresponding_sources"]
    source_name = "Resonance-Sources-" + APP_COMMIT[:12] + "-setup-" + expected["commit"][:12] + ".zip"
    source_members = corresponding.get("members", {})
    require(corresponding.get("name") == source_name and set(source_members) == {
                "core/" + expected["original_assets"]["sources"]["name"], "wrapper-source.zip",
                "wrapper-source-authority.json", "SOURCE_IDENTITIES.txt"}
            and source_members["core/" + expected["original_assets"]["sources"]["name"]] ==
                {name: expected["original_assets"]["sources"][name] for name in ("bytes", "sha256")}
            and source_members["wrapper-source-authority.json"] ==
                retained["archive_inventory"]["wrapper/source-authority.json"],
            "The separate original CORE and corrected wrapper source capsule differs.")
    return {**retained, "wrapper_admission": {
        "status": "PASS", "wrapper_commit": expected["commit"], "wrapper_tree": expected["tree"],
        "payload_commit": APP_COMMIT, "payload_tree": APP_TREE,
        "payload_manifest_sha256": expected["manifest_sha256"],
        "template": expected["template"], "original_full_application_run": 47258194135,
        "original_core_proof": "UNCHANGED_RETAINED_BYTES",
        "current_wrapper_lifecycle": "PASS", "visible_nvda": "NOT_RUN_BY_INPUT_ADMISSION",
        "source_capsule": "DECLARED_BOUND_METADATA_ONLY; binary capsule is a separate private asset"}}



def successor_tools(args, shared):
    """Admit the target source separately from the unchanged installed driver."""
    helper = SUCCESSOR_BUILD["helper"]
    raw = shared["committed"](args.qualification_root, args.qualification_commit, helper["path"])
    require(blob(raw) == helper["blob"], "The reviewed successor receipt validator changed.")
    successor = runpy.run_path(str(args.qualification_root / helper["path"]),
                               run_name="_setup_nvda_successor_admission")
    require(successor["APP"] == TARGET_APP and successor["APP_TREE"] == TARGET_TREE
            and successor["ORIGINAL_APP"] == APP_COMMIT and successor["ORIGINAL_TREE"] == APP_TREE,
            "The successor validator confused the installed driver and target identities.")
    target = args.successor_root.resolve(strict=True)
    require(shared["git"](target, "rev-parse", "HEAD").decode().strip() == TARGET_APP
            and shared["git"](target, "rev-parse", "HEAD^{tree}").decode().strip() == TARGET_TREE,
            "The successor source checkout is not the exact target application.")
    shared["git"](target, "diff", "--exit-code", "HEAD", "--")
    leaves = {}
    for record in shared["git"](target, "ls-tree", "-r", "-z", "--full-tree", "HEAD").split(b"\0"):
        if not record:
            continue
        metadata, name = record.split(b"\t", 1)
        mode, kind, identity = metadata.decode("ascii").split()
        name = name.decode("utf-8")
        require(name not in leaves, "The successor tree has a duplicate source path.")
        leaves[name] = (mode, kind, identity)
    require(len(leaves) == 3259, "The complete target source inventory differs.")
    prefixes = ("carr-library/src/carr_library/", "carr-library/packaging/")
    current = {}
    for name, row in leaves.items():
        if not name.startswith(prefixes):
            continue
        require(row[:2] == ("100644", "blob") and re.fullmatch("[0-9a-f]{40}", row[2])
                and "\\" not in name and ":" not in name and "\0" not in name
                and all(part not in ("", ".", "..") for part in name.split("/")),
                "An actual target source member is not ordinary data.")
        path = target / name
        for parent in path.parents:
            info = parent.lstat()
            require(stat.S_ISDIR(info.st_mode) and not stat.S_ISLNK(info.st_mode)
                    and not getattr(info, "st_file_attributes", 0) & 0x400,
                    "A target source parent is a link or reparse point.")
            if parent == target:
                break
        info = path.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and not path.is_symlink()
                and not getattr(info, "st_file_attributes", 0) & 0x400
                and 0 <= info.st_size <= MAX_MEMBER, "A target source file is not bounded ordinary data.")
        data = path.read_bytes()
        after = path.lstat()
        require(len(data) == info.st_size
                and (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns) ==
                    (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
                and blob(data) == row[2], "A target source changed during exact admission.")
        current[name] = {"git_blob": row[2], "bytes": len(data), "sha256": sha256(data).hexdigest()}
    require(len(current) == 651 and all(current[name]["git_blob"] == identity
            for name, identity in SUCCESSOR_PACKAGE_FILES.items())
            and current[REBUILT_WRAPPER["template"]["path"]]["git_blob"] ==
                REBUILT_WRAPPER["template"]["git_blob"],
            "The complete target runtime/packaging or reviewed changes differ.")
    original = {}
    for name in SUCCESSOR_PACKAGE_FILES:
        data = shared["committed"](args.source_root.parent, APP_COMMIT, name)
        original[name] = {"git_blob": blob(data), "bytes": len(data), "sha256": sha256(data).hexdigest()}
    return successor, {"target_sources": current, "original_package_sources": original}


def successor_archive(value, selected):
    """Read every retained byte and CRC; keep only the named bounded metadata."""
    records, metadata = {}, {}
    with zipfile.ZipFile(value) as archive:
        rows = archive.infolist()
        require(1 < len(rows) <= 4096 and sum(row.file_size for row in rows) <= MAX_EVIDENCE,
                "Successor evidence inventory exceeds its bound.")
        aliases = set()
        for info in rows:
            name = ordinary_member(info)
            require(name.casefold() not in aliases, "Duplicate successor evidence path.")
            aliases.add(name.casefold())
            digest, count, kept = sha256(), 0, bytearray()
            with archive.open(info) as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    count += len(block)
                    require(count <= info.file_size, "Successor evidence expanded beyond its declared size.")
                    digest.update(block)
                    if name in selected:
                        kept.extend(block)
            require(count == info.file_size, "Successor evidence is truncated.")
            records[name] = {"bytes": count, "sha256": digest.hexdigest()}
            if name in selected:
                metadata[name] = bytes(kept)
    require(set(metadata) == selected, "The complete successor input authority is missing.")
    return records, metadata


def successor_retained_inputs(args, retention, successor, checked_sources):
    """Admit a current target lifecycle and preserve old full gates as historical."""
    expected = SUCCESSOR_BUILD
    require(all(type(expected[key]) is str and re.fullmatch("[0-9a-f]{40}", expected[key])
                for key in ("commit", "tree")),
            "The actual successor build identity is not bound.")
    require(file_hash(args.setup, 1900 * 1024 * 1024) == (args.setup_sha256, args.setup_bytes)
            and args.setup.name == "ResonanceSetup-" + TARGET_APP[:12] + ".exe",
            "The exact successor compiled Setup identity differs.")
    require(file_hash(args.qualification, MAX_EVIDENCE) ==
            (args.qualification_sha256, args.qualification_bytes),
            "The successor qualification differs from its actual private asset.")
    original_assets = REBUILT_WRAPPER["original_assets"]
    original_name = "original/" + original_assets["qualification"]["name"]
    selected = {
        "setup-owner-qualification.json", "setup-build.json", "bundle-manifest.json",
        "application-source.json", "toolchain-receipt.json", "ResonanceSetup.iss",
        "gates/ci-results/standard-installer/result.json",
        "successor/source-authority.json", "successor/recovery.json",
        "successor/reseal.json", "successor/qualified-windows-wheel.json",
        "original/application-installation-qualification.json", original_name,
    }
    records, metadata = successor_archive(args.qualification, selected)
    decode = lambda name: json.loads(metadata[name], object_pairs_hook=unique)
    receipt = decode("setup-owner-qualification.json")
    require(type(receipt) is dict and type(receipt.get("evidence")) is dict
            and set(records) == set(receipt["evidence"]) | {"setup-owner-qualification.json"}
            and all(records[name] == row for name, row in receipt["evidence"].items()),
            "The complete successor retained evidence differs from its manifest.")
    require(receipt.get("schema") == successor["SETUP_SCHEMA"]
            and receipt.get("status") == successor["SETUP_STATUS"]
            and receipt.get("source_commit") == TARGET_APP and receipt.get("source_tree") == TARGET_TREE
            and receipt.get("driver_source_commit") == APP_COMMIT
            and receipt.get("driver_source_tree") == APP_TREE
            and receipt.get("qualification_commit") == expected["commit"]
            and receipt.get("qualification_tree") == expected["tree"],
            "The target Setup, build source and historical driver identities differ.")
    require(receipt.get("release_status") == "unsigned-private-candidate"
            and receipt.get("authenticode_verified") is False
            and receipt.get("installer_nvda_verified") is False
            and receipt.get("human_nvda_acceptance") == "NOT_RUN"
            and receipt.get("audio_listening") == "NOT_RUN"
            and receipt.get("unprivileged_account_qualification") == "NOT_RUN"
            and receipt.get("installer_native_network_trace") == "NOT_RUN"
            and receipt.get("inherited_acceptance_relabelled") is False
            and receipt.get("translation_acceptance") == "REQUIRED_SEPARATELY_BEFORE_FINAL_DELIVERY",
            "Keep current native lifecycle, inherited gates, translation and NVDA scope distinct.")
    require(receipt.get("setup") ==
            {"name": args.setup.name, "bytes": args.setup_bytes, "sha256": args.setup_sha256},
            "The actual target executable disagrees with its retained receipt.")
    build = decode("setup-build.json")
    lifecycle = decode("gates/ci-results/standard-installer/result.json")
    manifest = decode("bundle-manifest.json")
    proof = decode("application-source.json")
    resealed = decode("successor/reseal.json")
    authority = decode("successor/source-authority.json")
    recovery = decode("successor/recovery.json")
    wheel = decode("successor/qualified-windows-wheel.json")
    manifest_hash = sha256(metadata["bundle-manifest.json"]).hexdigest()
    successor["validate_successor"](build, lifecycle, manifest, proof, resealed,
                                    SimpleNamespace(LIFECYCLE=retention["LIFECYCLE"]))
    require(receipt.get("complete_bundle_manifest_sha256") == manifest_hash
                == build["bundle_manifest_sha256"] == resealed["manifest_sha256"]
            and receipt.get("source_wheel") == proof and receipt.get("reseal") == resealed
            and receipt.get("current_native_lifecycle") == lifecycle
            and receipt.get("source_authority") == authority
            and build.get("setup_bytes") == args.setup_bytes
            and build.get("setup_sha256") == args.setup_sha256
            and proof.get("required_runtime_files") == 475 and proof.get("payload_files") == 547
            and manifest["files"]["application-source.json"] ==
                sha256(metadata["application-source.json"]).hexdigest(),
            "The actual current archive, wheel proof, manifest and installed lifecycle disagree.")
    require(wheel.get("schema") == successor["SOURCE_SCHEMA"] and wheel.get("status") == "PASS"
            and wheel.get("stage") == "INSTALLED_CORE_SOURCE_IDENTITY_PASS"
            and wheel.get("application_commit") == TARGET_APP
            and wheel.get("application_tree") == TARGET_TREE
            and wheel.get("source_proof") == proof
            and wheel["wheel"]["sha256"] == proof["wheel_sha256"]
            and type(wheel["wheel"]["bytes"]) is int and 0 < wheel["wheel"]["bytes"] <= 64 * 1024**2,
            "The current installed Windows wheel authority differs.")
    wheel_name = next(name for name in manifest["files"]
                      if name.startswith("wheelhouse/universal_research_library-") and name.endswith(".whl"))
    require(Path(wheel_name).name == wheel["wheel"]["name"],
            "The current retained Windows wheel name differs.")
    require(authority == {
        "schema": "resonance-reviewed-application-successor-build-source/1",
        "repository": "Oleksii-debug/AudioTacticalFPS",
        "source_commit": TARGET_APP, "source_tree": TARGET_TREE,
        "qualification_commit": expected["commit"], "qualification_tree": expected["tree"],
        "original_source_commit": APP_COMMIT, "original_source_tree": APP_TREE,
        "original_manifest_sha256": REBUILT_WRAPPER["manifest_sha256"],
        "manifest_sha256": manifest_hash, "original_full_application_run": 47258194135,
        "original_full_application_qualification": "PRESERVED_ORIGINAL_ONLY",
        "current_native_lifecycle": "PASS",
        "current_translation_quality": "SEPARATE_ACCEPTANCE_REQUIRED",
        "current_visible_nvda": "PENDING_SEPARATE_FULL16",
        "reviewed_runtime_source_changes": {
            **SUCCESSOR_PACKAGE_FILES,
            REBUILT_WRAPPER["template"]["path"]: REBUILT_WRAPPER["template"]["git_blob"]},
        "consumed_sources": checked_sources["target_sources"],
        "reseal_helper": {"path": "carr-library/scripts/qualification/reseal_application_payload.py",
                          "blob": "7458e54e101a45017adcc6d3a57291e5bf4c3e56"},
        "qualified_windows_wheel_receipt_sha256":
            sha256(metadata["successor/qualified-windows-wheel.json"]).hexdigest(),
        "inherited_acceptance_relabelled": False},
        "The complete source authority differs from the exact target checkout or build.")
    require(recovery.get("schema") == "resonance-successor-original-payload-recovery/1"
            and recovery.get("status") == "PASS"
            and recovery.get("original_source_commit") == APP_COMMIT
            and recovery.get("original_source_tree") == APP_TREE
            and recovery.get("manifest_sha256") == REBUILT_WRAPPER["manifest_sha256"]
            and recovery.get("sealed_files") == 4418
            and recovery.get("original_assets") == original_assets
            and recovery.get("original_owned_uninstall") == "PASS"
            and recovery.get("every_sealed_payload_file_reverified") is True
            and recovery.get("installed_venv_and_mutable_data_copied") is False
            and recovery.get("copied_sources") == checked_sources["target_sources"]
            and type(recovery.get("driver_before")) is dict
            and recovery["driver_before"] == recovery.get("driver_after")
            and recovery["driver_before"].get("commit") == APP_COMMIT
            and recovery["driver_before"].get("tree") == APP_TREE
            and recovery["driver_before"].get("installed_python_files") == 475
            and recovery["driver_before"].get("installed_wheel_members") == 563
            and recovery["driver_before"].get("wheel_archive_members") == 564,
            "The original payload recovery, driver closure or complete source copy differs.")
    tool = decode("toolchain-receipt.json")
    require(tool == build["toolchain"] and tool.get("version") == "6.7.4"
            and tool.get("archive_sha256") == "a549929319f9120716677c685535ca4671e4b937b5fdc87e2585f32d8eb30e8c"
            and tool.get("upstream_signature") == "Valid" and tool.get("publisher") == "Pyrsys B.V."
            and records["ResonanceSetup.iss"]["sha256"] == build.get("template_sha256"),
            "The current compiled Inno toolchain or generated template differs.")
    require(type(build.get("maintenance_sha256")) is dict and build["maintenance_sha256"],
            "The actual compiled maintenance identity is missing.")
    for name, checksum in build["maintenance_sha256"].items():
        require(type(name) is str and re.fullmatch("[A-Za-z0-9_.-]+", name)
                and records.get("maintenance/" + name, {}).get("sha256") == checksum,
                "A current retained maintenance helper differs.")

    historical_raw = metadata[original_name]
    historical_asset = original_assets["qualification"]
    require((len(historical_raw), sha256(historical_raw).hexdigest()) ==
            (historical_asset["bytes"], historical_asset["sha256"]),
            "The nested historical original qualification is not the immutable accepted asset.")
    old_selected = {
        "setup-owner-qualification.json", "setup-build.json", "bundle-manifest.json",
        "gates/ci-results/standard-installer/result.json",
        "delivery/application-installation-qualification.json",
    }
    old_records, old_metadata = successor_archive(io.BytesIO(historical_raw), old_selected)
    old_decode = lambda name: json.loads(old_metadata[name], object_pairs_hook=unique)
    historical = old_decode("setup-owner-qualification.json")
    require(historical.get("schema") == 1 and historical.get("status") == "PASS"
            and historical.get("source_commit") == APP_COMMIT and historical.get("source_tree") == APP_TREE
            and set(old_records) == set(historical["evidence"]) | {"setup-owner-qualification.json"}
            and all(old_records[name] == row for name, row in historical["evidence"].items())
            and historical["setup"] ==
                {key: original_assets["setup"][key] for key in ("name", "bytes", "sha256")}
            and historical["corresponding_sources"] ==
                {key: original_assets["sources"][key] for key in ("name", "bytes", "sha256")},
            "The historical full proof has been relabelled or its complete inventory changed.")
    old_manifest = old_decode("bundle-manifest.json")
    old_hash = sha256(old_metadata["bundle-manifest.json"]).hexdigest()
    require(old_hash == REBUILT_WRAPPER["manifest_sha256"]
            == historical.get("complete_bundle_manifest_sha256")
            and old_hash != manifest_hash
            and metadata["original/application-installation-qualification.json"] ==
                old_metadata["delivery/application-installation-qualification.json"],
            "The preserved original manifest or full application evidence changed.")
    retention["validate_bindings"](
        old_decode("setup-build.json"),
        old_decode("gates/ci-results/standard-installer/result.json"),
        old_decode("delivery/application-installation-qualification.json"),
        old_manifest, historical["source_wheel"], APP_COMMIT, APP_TREE, old_hash)
    require(receipt.get("original_full_application") == {
        "source_commit": APP_COMMIT, "source_tree": APP_TREE, "manifest_sha256": old_hash,
        "run": 47258194135, "qualification_asset": historical_asset,
        "evidence_scope": "PRESERVED_ORIGINAL_NOT_REEXECUTED_OR_RELABELLED"},
        "Historical full application acceptance cannot stand in for current target acceptance.")
    old_files, new_files = old_manifest["files"], manifest["files"]
    require(set(old_files) == set(new_files) and len(new_files) == 4418
            and {name for name in old_files if old_files[name] != new_files[name]} ==
                {wheel_name, "application-source.json", "install.lock"}
            and {key: value for key, value in manifest.items()
                 if key not in ("source_commit", "source_tree", "files")} ==
                {key: value for key, value in old_manifest.items()
                 if key not in ("source_commit", "source_tree", "files")}
            and all(proof.get(key) == historical["source_wheel"].get(key)
                    for key in ("project_name", "project_version", "payload_files", "required_runtime_files"))
            and proof["wheel_sha256"] != historical["source_wheel"]["wheel_sha256"],
            "The independently rederived current payload delta is not exactly three files.")
    delta = resealed.get("wheel_delta", {})
    package_names = {name.removeprefix("carr-library/src/") for name in SUCCESSOR_PACKAGE_FILES}
    changed = delta.get("changed")
    require(type(changed) is list and len(changed) == len(set(changed)) == 3
            and package_names < set(changed)
            and len([name for name in changed if name.endswith(".dist-info/RECORD")]) == 1
            and delta.get("members") == 564 and delta.get("unchanged_members") == 561
            and type(delta.get("changed_files")) is dict and set(delta["changed_files"]) == set(changed),
            "The current source wheel changes more than the two reviewed modules and RECORD.")
    for name in SUCCESSOR_PACKAGE_FILES:
        prior, current = checked_sources["original_package_sources"][name], checked_sources["target_sources"][name]
        row = delta["changed_files"][name.removeprefix("carr-library/src/")]
        require(row == {"before_sha256": prior["sha256"], "after_sha256": current["sha256"],
                        "before_bytes": prior["bytes"], "after_bytes": current["bytes"]},
                "The current wheel's two package deltas do not match the exact source checkouts.")
    corresponding = receipt.get("corresponding_sources", {})
    source_members = corresponding.get("members", {})
    source_name = "Resonance-Sources-" + TARGET_APP[:12] + "-setup-" + expected["commit"][:12] + ".zip"
    require(corresponding.get("name") == source_name
            and type(corresponding.get("bytes")) is int and 0 < corresponding["bytes"] <= 512 * 1024**2
            and type(corresponding.get("sha256")) is str
            and re.fullmatch("[0-9a-f]{64}", corresponding["sha256"])
            and set(source_members) == {
                "original/" + original_assets["sources"]["name"], "successor-application.zip",
                "successor-qualification.zip", "successor-source-authority.json", "SOURCE_IDENTITIES.txt"}
            and source_members["original/" + original_assets["sources"]["name"]] ==
                {key: original_assets["sources"][key] for key in ("bytes", "sha256")}
            and source_members["successor-source-authority.json"] ==
                records["successor/source-authority.json"],
            "The separate current application/build and original third-party source capsule differs.")
    for row in source_members.values():
        require(type(row) is dict and set(row) == {"bytes", "sha256"}
                and type(row["bytes"]) is int and 0 < row["bytes"] <= 512 * 1024**2
                and type(row["sha256"]) is str and re.fullmatch("[0-9a-f]{64}", row["sha256"]),
                "An actual corresponding-source member identity is invalid.")
    require(file_hash(args.qualification, MAX_EVIDENCE) ==
            (args.qualification_sha256, args.qualification_bytes)
            and file_hash(args.setup, 1900 * 1024 * 1024) == (args.setup_sha256, args.setup_bytes),
            "The admitted current target assets changed while their evidence was inspected.")
    return {"current": receipt, "archive_inventory": records, "build": build,
            "bundle_manifest_sha256": manifest_hash, "successor_admission": {
                "status": "PASS", "target_application_commit": TARGET_APP, "target_application_tree": TARGET_TREE,
                "build_commit": expected["commit"], "build_tree": expected["tree"],
                "driver_source_commit": APP_COMMIT, "driver_source_tree": APP_TREE,
                "current_manifest_sha256": manifest_hash, "original_manifest_sha256": old_hash,
                "current_native_lifecycle": "PASS", "current_source_wheel": proof,
                "actual_current_translation": "SEPARATE_ACCEPTANCE_REQUIRED",
                "historical_full_application": "IMMUTABLE_ORIGINAL_ONLY_NOT_REEXECUTED",
                "visible_nvda": "NOT_RUN_BY_INPUT_ADMISSION",
                "source_capsule": "DECLARED_BOUND_METADATA_ONLY; binary capsule is a separate private asset"}}


def load_tools(args):
    admission = args.qualification_root / ADMISSION
    require(blob(admission.read_bytes()) == ADMISSION_BLOB, "The installed driver admission changed.")
    shared = runpy.run_path(str(admission), run_name="setup_nvda_installed_admission")
    shared["source_identity"](args)
    shared["committed"](args.qualification_root, args.qualification_commit,
                        Path(__file__).resolve().relative_to(args.qualification_root).as_posix())
    for relative, expected in PINNED.items():
        raw = shared["committed"](args.source_root.parent, APP_COMMIT, "carr-library/" + relative)
        require(blob(raw) == expected, "An existing native or retention helper changed.")
    before = shared["installed_identity"](args)
    nvda = runpy.run_path(str(args.source_root / "scripts/windows_installed_nvda_smoke.py"))
    standard = runpy.run_path(str(args.source_root / "scripts/windows_standard_installer_smoke.py"))
    retention = runpy.run_path(str(args.source_root / "scripts/retain_standard_setup.py"))
    return shared, nvda, standard, retention, before


def input_names(raw):
    prefix = "Input: kb(desktop):"
    return [line[len(prefix):].strip().casefold()
            for line in raw.decode("utf-8", "replace").split("\n")[:-1] if line.startswith(prefix)]


def event_rows(path):
    if not path.exists():
        return []
    require(path.stat().st_size <= MAX_EVENTS, "NVDA observer output exceeds its bound.")
    raw = path.read_bytes()
    require(len(raw) <= MAX_EVENTS, "NVDA observer output exceeds its bound.")
    rows = [json.loads(line, object_pairs_hook=unique) for line in raw.split(b"\n")[:-1] if line]
    require(all(type(row) is dict and row.get("sequence") == index + 1
                for index, row in enumerate(rows)), "NVDA observer sequence is incomplete or reordered.")
    return rows


def wizard_configuration(base):
    """Derive only the disposable wizard profile; portable preparation stays exact."""
    before = "\tsynth = silence\r\n"
    scratchpad = "\tenableScratchpadDir = False\r\n"
    require(type(base) is str and base.count(before) == 1 and base.count(scratchpad) == 1
            and WIZARD_SYNTH_MODULE not in base, "The original dedicated NVDA profile changed.")
    return base.replace(before, "\tsynth = " + WIZARD_SYNTH_MODULE + "\r\n").replace(
        scratchpad, "\tenableScratchpadDir = True\r\n")


def synth_preflight(rows, *, nvda_pid):
    """Require an actual completed stock index from this exact NVDA test-synth session."""
    def current(row):
        return (type(row) is dict and row.get("pid") == nvda_pid
                and row.get("synth") == WIZARD_SYNTH
                and type(row.get("sequence")) is int and row["sequence"] > 0
                and type(row.get("monotonic")) in (int, float)
                and math.isfinite(row["monotonic"]) and row["monotonic"] >= 0)
    sent = {}
    for row in rows:
        if not current(row):
            continue
        if row.get("kind") == "synth_speech":
            indexes = row.get("indexes")
            if type(indexes) is list and all(type(index) is int and 1 <= index <= 9999 for index in indexes):
                for index in indexes:
                    sent[index] = row
        elif row.get("kind") == "synth_index":
            index = row.get("index")
            if type(index) is not int or not 1 <= index <= 9999:
                continue
            before = sent.get(index)
            if (before is not None and before["sequence"] < row["sequence"]
                    and before["monotonic"] <= row["monotonic"]):
                return {"sent": before, "completed": row}
    return {}


def speech_match(rows, *, nvda_pid, setup_pid, hwnd, required, role=None, name=None):
    selected = [row for row in rows if row.get("kind") == "generated_speech"
                and row.get("pid") == nvda_pid and row.get("synth") == WIZARD_SYNTH
                and row.get("focus", {}).get("process_id") == setup_pid
                and (hwnd is None or row.get("focus", {}).get("window_handle") == hwnd)
                and (role is None or row.get("focus", {}).get("role") == role)
                and (name is None or row.get("focus", {}).get("name") == name)]
    text = " ".join(row.get("text", "") for row in selected)
    return selected if all(part.casefold() in text.casefold() for part in required) else []


def caption(text):
    return text.replace("&&", "\0").replace("&", "").replace("\0", "&").strip()


def required_complete(observations):
    require(tuple(row.get("key") for row in observations) == REQUIRED_OBSERVATIONS,
            "The complete actual wizard observation sequence did not finish.")
    require(all(row.get("native_foreground") == "PASS" and row.get("owned_process") == "PASS"
                and row.get("generated_speech") for row in observations),
            "Every wizard observation requires its own native ownership and real NVDA speech.")


def window_speech_match(rows, *, nvda_pid, setup_pid, root, required):
    """Bind NVDA+B to its actual foreground object, independently of child focus."""
    selected = [row for row in rows if row.get("kind") == "generated_speech"
                and row.get("pid") == nvda_pid and row.get("synth") == WIZARD_SYNTH
                and type(row.get("foreground")) is dict
                and row["foreground"].get("process_id") == setup_pid
                and row["foreground"].get("window_handle") == root]
    text = " ".join(row.get("text", "") for row in selected)
    return selected if all(part.casefold() in text.casefold() for part in required) else []


def window_metadata_ready(rows, *, nvda_pid, setup_pid, root):
    selected = [row for row in rows if row.get("pid") == nvda_pid
                and type(row.get("foreground")) is dict]
    if not selected:
        return False
    latest = selected[-1]["foreground"]
    return latest.get("process_id") == setup_pid and latest.get("window_handle") == root


class Native:
    """Read native HWND/focus state; send no window-message actions."""
    def __init__(self, child):
        self.child, self.handles = child, {}
        self.api = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        signatures = {
            "EnumWindows": ([self.callback, wintypes.LPARAM], wintypes.BOOL),
            "EnumChildWindows": ([wintypes.HWND, self.callback, wintypes.LPARAM], wintypes.BOOL),
            "GetWindowThreadProcessId": ([wintypes.HWND, ctypes.POINTER(wintypes.DWORD)], wintypes.DWORD),
            "GetForegroundWindow": ([], wintypes.HWND),
            "GetAncestor": ([wintypes.HWND, wintypes.UINT], wintypes.HWND),
            "GetClassNameW": ([wintypes.HWND, wintypes.LPWSTR, ctypes.c_int], ctypes.c_int),
            "GetWindowTextW": ([wintypes.HWND, wintypes.LPWSTR, ctypes.c_int], ctypes.c_int),
            "IsWindowVisible": ([wintypes.HWND], wintypes.BOOL),
            "IsWindowEnabled": ([wintypes.HWND], wintypes.BOOL),
            "IsWindow": ([wintypes.HWND], wintypes.BOOL),
            "SetForegroundWindow": ([wintypes.HWND], wintypes.BOOL),
            "GetWindowLongPtrW": ([wintypes.HWND, ctypes.c_int], ctypes.c_ssize_t),
            "SendMessageTimeoutW": ([wintypes.HWND, wintypes.UINT, ctypes.c_size_t,
                                     ctypes.c_ssize_t, wintypes.UINT, wintypes.UINT,
                                     ctypes.POINTER(ctypes.c_size_t)], ctypes.c_ssize_t),
        }
        for name, (arguments, result) in signatures.items():
            function = getattr(self.api, name)
            function.argtypes, function.restype = arguments, result
        for name, arguments, result in (
            ("OpenProcess", [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE),
            ("CloseHandle", [wintypes.HANDLE], wintypes.BOOL),
            ("IsProcessInJob", [wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)], wintypes.BOOL),
            ("GetExitCodeProcess", [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL),
        ):
            function = getattr(self.kernel, name)
            function.argtypes, function.restype = arguments, result
        class GUI(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD),
                        ("hwndActive", wintypes.HWND), ("hwndFocus", wintypes.HWND),
                        ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND),
                        ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND),
                        ("rcCaret", wintypes.RECT)]
        self.GUI = GUI
        self.api.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GUI)]
        self.api.GetGUIThreadInfo.restype = wintypes.BOOL

    def pid(self, hwnd):
        value = wintypes.DWORD()
        thread = self.api.GetWindowThreadProcessId(hwnd, ctypes.byref(value))
        require(thread and value.value, "The native window lost its process identity.")
        return value.value

    def owned(self, hwnd):
        pid = self.pid(hwnd)
        if pid not in self.handles:
            handle = self.kernel.OpenProcess(0x1000, False, pid)
            require(bool(handle), "The actual wizard process could not be retained.")
            self.handles[pid] = handle
        member, code = wintypes.BOOL(), wintypes.DWORD()
        require(self.child._job and self.kernel.IsProcessInJob(self.handles[pid], self.child._job,
                    ctypes.byref(member)) and member.value,
                "The native window is outside the exact owned Setup job.")
        require(self.kernel.GetExitCodeProcess(self.handles[pid], ctypes.byref(code))
                and code.value == 259 and self.pid(hwnd) == pid,
                "The retained native process is not alive.")
        return pid

    def close(self):
        for pid, handle in tuple(self.handles.items()):
            require(self.kernel.CloseHandle(handle), "A retained native process handle did not close.")
            del self.handles[pid]

    def name(self, hwnd):
        result = ctypes.create_unicode_buffer(256)
        require(self.api.GetClassNameW(hwnd, result, len(result)), "Native class name is unavailable.")
        return result.value

    def text(self, hwnd):
        result = ctypes.create_unicode_buffer(32768)
        kind = self.name(hwnd)
        if "Edit" in kind or "Memo" in kind:
            count = ctypes.c_size_t()
            require(self.api.SendMessageTimeoutW(hwnd, 13, len(result),
                    ctypes.cast(result, ctypes.c_void_p).value, 2, 1000, ctypes.byref(count)),
                    "The native text control did not answer its bounded read-only query.")
            require(count.value < len(result) - 1, "Native text exceeds the observation bound.")
        else:
            size = self.api.GetWindowTextW(hwnd, result, len(result))
            require(size < len(result) - 1, "Native caption exceeds the observation bound.")
        return result.value

    def selection(self, hwnd):
        self.owned(hwnd)
        value = ctypes.c_size_t()
        require(self.api.SendMessageTimeoutW(hwnd, 0xB0, 0, 0, 2, 1000, ctypes.byref(value)),
                "The native summary did not answer its bounded read-only selection query.")
        require(value.value < 0xFFFFFFFF, "Native selection exceeds the bounded text representation.")
        start, end = value.value & 0xFFFF, value.value >> 16
        require(start <= end, "Native selection positions are invalid.")
        return start, end

    def foreground(self, root):
        require(int(self.api.GetForegroundWindow() or 0) == root, "The wizard lost native foreground.")
        return self.owned(root)

    def focus(self, root):
        self.foreground(root)
        owner = wintypes.DWORD()
        thread = self.api.GetWindowThreadProcessId(root, ctypes.byref(owner))
        value = self.GUI()
        value.cbSize = ctypes.sizeof(value)
        require(self.api.GetGUIThreadInfo(thread, ctypes.byref(value)) and value.hwndFocus,
                "The owned wizard has no native keyboard focus.")
        hwnd = int(value.hwndFocus)
        require(int(self.api.GetAncestor(hwnd, 2) or 0) == root, "Keyboard focus belongs to another window.")
        self.owned(hwnd)
        return hwnd

    def roots(self):
        values, errors = [], []
        @self.callback
        def collect(hwnd, _):
            try:
                if self.api.IsWindowVisible(hwnd):
                    pid = self.pid(hwnd)
                    if pid in self.child._process_ids():
                        self.owned(hwnd)
                        values.append(int(hwnd))
                require(len(values) <= 32, "Too many owned native windows.")
                return True
            except BaseException as error:
                errors.append(error)
                return False
        completed = self.api.EnumWindows(collect, 0)
        if errors:
            raise errors[0]
        require(completed, "Native top-level enumeration failed.")
        return values

    def controls(self, root, *, classes=None):
        self.owned(root)
        values, errors = [], []
        visited = 0
        @self.callback
        def collect(hwnd, _):
            nonlocal visited
            try:
                visited += 1
                require(visited <= 512, "The wizard native control inventory exceeds its bound.")
                if self.api.IsWindowVisible(hwnd):
                    values.append(int(hwnd))
                return True
            except BaseException as error:
                errors.append(error)
                return False
        self.api.EnumChildWindows(root, collect, 0)
        if errors:
            raise errors[0]
        result = []
        for hwnd in values:
            pid, kind = self.owned(hwnd), self.name(hwnd)
            if classes is not None and kind not in classes:
                continue
            result.append({"hwnd": hwnd, "pid": pid, "class": kind,
                           "text": self.text(hwnd), "enabled": bool(self.api.IsWindowEnabled(hwnd)),
                           "style": int(self.api.GetWindowLongPtrW(hwnd, -16))})
        return result

    def exit_confirmation(self, root):
        # The owned Setup process also exposes non-dialog application windows.
        # Admit the actual question before attempting foreground or keyboard input.
        self.owned(root)
        if not self.api.IsWindowEnabled(root) or caption(self.text(root)) != "Exit Setup":
            return False
        rows = self.controls(root)
        yes = [row for row in rows if row["class"].endswith("Button")
               and caption(row["text"]) == "Yes"]
        no = [row for row in rows if row["class"].endswith("Button")
              and caption(row["text"]) == "No"]
        message = any("Setup is not complete." in row["text"] and "Exit Setup?" in row["text"]
                      for row in rows if not row["class"].endswith("Button"))
        return (len(yes) == len(no) == 1 and yes[0]["enabled"] and no[0]["enabled"] and message)

    def control(self, root, predicate):
        values = [row for row in self.controls(root) if predicate(row)]
        require(len(values) == 1, "The expected native control is absent or ambiguous.")
        return values[0]


class Observer:
    def __init__(self, native, child, nvda_child, nvda_tools, work, profile, report, pump, simulator, deadline):
        self.native, self.child, self.nvda_child = native, child, nvda_child
        self.nvda_tools, self.work, self.profile = nvda_tools, work, profile
        self.report, self.pump, self.simulator = report, pump, simulator
        self.log, self.events = work / "nvda.log", profile / "resonance-speech.jsonl"
        self.deadline, self.last_query = deadline, 0

    def live(self):
        require(time.monotonic() < self.deadline, "The bounded wizard qualification timed out.")
        require(self.nvda_child.poll() is None, "Owned NVDA exited before the observation finished.")
        self.nvda_tools["read_log"](self.log)
        event_rows(self.events)
        for path in self.work.glob("*-process.log"):
            require(path.stat().st_size <= MAX_PROCESS_LOG, "An owned process exceeded its log bound.")
        self.pump()

    def wait(self, predicate, seconds, message):
        deadline = min(self.deadline, time.monotonic() + seconds)
        while True:
            self.live()
            value = predicate()
            if value:
                return value
            require(time.monotonic() < deadline, message)
            time.sleep(.025)

    def key(self, root, key):
        self.native.foreground(root)
        require(self.simulator.Char(key), "Windows refused the native keyboard action.")

    def query(self, root, key, required, *, hwnd=None, role=None, name=None, window=False):
        if window:
            require(hwnd is None and role is None and name is None,
                    "A window query cannot substitute for a focused control query.")
            return self.window_query(root, key, required)
        import wx
        self.native.foreground(root)
        if hwnd is None:
            hwnd = self.native.focus(root)
        require(self.native.focus(root) == hwnd, "The target lacks actual native keyboard focus.")
        def focus_ready():
            self.native.foreground(root)
            require(self.native.focus(root) == hwnd, "Native focus changed before the NVDA query.")
            setup_pid = self.native.owned(root)
            rows = [row for row in event_rows(self.events)
                    if row.get("kind") == "focus" and row.get("pid") == self.nvda_child.pid]
            if not rows:
                return False
            latest = rows[-1]
            return (time.monotonic() - self.last_query >= .9
                    and latest.get("process_id") == setup_pid
                    and latest.get("window_handle") == hwnd
                    and "FOCUSED" in latest.get("states", ()))
        self.wait(focus_ready, 2, "The prior NVDA query or exact native focus did not settle.")
        start_log = len(self.nvda_tools["read_log"](self.log))
        start_events = len(event_rows(self.events))
        gesture = "nvda+b" if window else "nvda+tab"
        require(self.simulator.KeyDown(wx.WXK_INSERT), "Insert key-down was refused.")
        try:
            require(self.simulator.Char(ord("B") if window else wx.WXK_TAB), "NVDA query was refused.")
        finally:
            require(self.simulator.KeyUp(wx.WXK_INSERT), "Insert key-up was refused.")
        self.last_query = time.monotonic()
        pid = self.native.owned(root)
        def spoken():
            self.native.foreground(root)
            if hwnd is not None:
                require(self.native.focus(root) == hwnd, "Focus changed during the NVDA query.")
            raw = self.nvda_tools["read_log"](self.log)
            names = input_names(raw[start_log:])
            require(not names or names == [gesture], "NVDA received a different native query.")
            if names != [gesture]:
                return False
            events = event_rows(self.events)
            rows = speech_match(events[start_events:], nvda_pid=self.nvda_child.pid,
                                setup_pid=pid, hwnd=hwnd, required=required, role=role, name=name)
            return ({"rows": rows, "log_end": len(raw), "events_end": len(events)}
                    if rows else False)
        observed = self.wait(spoken, QUERY_SECONDS, "NVDA did not read the exact owned wizard state: " + key)
        self.report["observations"].append({"key": key, "root": root, "hwnd": hwnd,
            "setup_pid": pid, "nvda_pid": self.nvda_child.pid, "gesture": gesture,
            "required": list(required), "role": role, "name": name, "native_foreground": "PASS",
            "owned_process": "PASS", "log_start": start_log,
            "log_end": observed["log_end"], "events_start": start_events,
            "events_end": observed["events_end"], "generated_speech": observed["rows"]})

    def tab_to(self, root, predicate):
        import wx
        target = self.native.control(root, predicate)
        require(target["enabled"] and target["style"] & 0x10000,
                "The target is not an enabled native Tab stop.")
        seen = set()
        for _ in range(64):
            current = self.native.focus(root)
            if current == target["hwnd"]:
                return target
            require(current not in seen, "Native Tab traversal completed without reaching the target.")
            seen.add(current)
            self.key(root, wx.WXK_TAB)
            self.wait(lambda: self.native.focus(root) != current, 5, "Native Tab did not move focus.")
        raise AssertionError("Native Tab traversal exceeded its finite bound.")

    def select_readonly_summary(self, root, memo):
        import wx
        hwnd, original = memo["hwnd"], memo["text"]
        units = len(original.encode("utf-16-le")) // 2
        require(0 < len(original) < 512 and units < 65536,
                "The fixed summary exceeds NVDA's complete selected-text reporting bound.")
        start_log = len(self.nvda_tools["read_log"](self.log))
        expected = []
        def exact_memo():
            self.native.foreground(root)
            require(self.native.focus(root) == hwnd, "The readonly summary lost native keyboard focus.")
            current = self.native.control(root, lambda row: row["hwnd"] == hwnd)
            require(current["class"] == "TNewMemo" and current["enabled"]
                    and current["style"] & 0x800 and current["text"] == original,
                    "The exact readonly summary changed during native selection.")
            return self.native.selection(hwnd)
        exact_memo()
        for key, modifiers, gesture, selection in (
                (wx.WXK_HOME, wx.MOD_CONTROL, "control+home", (0, 0)),
                (wx.WXK_END, wx.MOD_CONTROL | wx.MOD_SHIFT, "control+shift+end", (0, units))):
            exact_memo()
            expected.append(gesture)
            try:
                require(self.simulator.Char(key, modifiers), "Windows refused native summary selection.")
            finally:
                try:
                    if modifiers & wx.MOD_SHIFT:
                        require(self.simulator.KeyUp(wx.WXK_SHIFT),
                                "Native summary Shift release was refused.")
                finally:
                    require(self.simulator.KeyUp(wx.WXK_CONTROL),
                            "Native summary Control release was refused.")
            def selected():
                positions = exact_memo()
                names = input_names(self.nvda_tools["read_log"](self.log)[start_log:])
                require(names == expected[:len(names)],
                        "NVDA received a different native summary selection action.")
                return names == expected and positions == selection
            self.wait(selected, 2, "The exact native summary selection did not settle.")
        require(exact_memo() == (0, units), "The complete native summary is not selected.")
        self.report["readonly_summary_selection"] = {
            "root": root, "hwnd": hwnd, "setup_pid": self.native.owned(hwnd),
            "role": "EDITABLETEXT", "readonly": True, "text_unchanged": True,
            "text_sha256": sha256(original.encode("utf-8")).hexdigest(),
            "characters": len(original), "utf16_units": units, "selection": [0, units],
            "native_preparation": expected, "log_start": start_log,
            "log_end": len(self.nvda_tools["read_log"](self.log)),
        }

    def button(self, root, label, key):
        target = self.tab_to(root, lambda row: row["class"].endswith("Button")
                             and caption(row["text"]) == label)
        self.query(root, key, (label,), hwnd=target["hwnd"], role="BUTTON", name=label)
        return target


    def window_query(self, root, key, required):
        import wx
        self.native.foreground(root)
        pid = self.native.owned(root)
        def ready():
            self.native.foreground(root)
            require(self.native.owned(root) == pid, "The owned foreground window changed.")
            return (time.monotonic() - self.last_query >= .9
                    and window_metadata_ready(event_rows(self.events),
                        nvda_pid=self.nvda_child.pid, setup_pid=pid, root=root))
        self.wait(ready, 2, "The prior NVDA query or exact foreground metadata did not settle.")
        start_log = len(self.nvda_tools["read_log"](self.log))
        start_events = len(event_rows(self.events))
        require(self.simulator.KeyDown(wx.WXK_INSERT), "Insert key-down was refused.")
        try:
            require(self.simulator.Char(ord("B")), "NVDA query was refused.")
        finally:
            require(self.simulator.KeyUp(wx.WXK_INSERT), "Insert key-up was refused.")
        self.last_query = time.monotonic()
        def spoken():
            self.native.foreground(root)
            require(self.native.owned(root) == pid, "The owned foreground window changed during its query.")
            raw = self.nvda_tools["read_log"](self.log)
            names = input_names(raw[start_log:])
            require(not names or names == ["nvda+b"], "NVDA received a different native query.")
            if names != ["nvda+b"]:
                return False
            events = event_rows(self.events)
            rows = window_speech_match(events[start_events:],
                nvda_pid=self.nvda_child.pid, setup_pid=pid, root=root, required=required)
            return ({"rows": rows, "log_end": len(raw), "events_end": len(events)}
                    if rows else False)
        observed = self.wait(spoken, QUERY_SECONDS, "NVDA did not read the exact owned wizard state: " + key)
        self.report["observations"].append({"key": key, "root": root, "hwnd": root,
            "target": "foreground_window", "setup_pid": pid, "nvda_pid": self.nvda_child.pid,
            "gesture": "nvda+b", "required": list(required), "role": None, "name": None,
            "native_foreground": "PASS", "owned_process": "PASS", "log_start": start_log,
            "log_end": observed["log_end"], "events_start": start_events,
            "events_end": observed["events_end"], "generated_speech": observed["rows"]})

    def root(self, *, wizard, seconds=30):
        def find():
            values = [hwnd for hwnd in self.native.roots()
                      if (self.native.name(hwnd) == "TWizardForm") == wizard
                      and (wizard or self.native.exit_confirmation(hwnd))]
            if len(values) > 1:
                raise AssertionError("Native wizard ownership is ambiguous.")
            return values[0] if values else None
        root = self.wait(find, seconds, "The expected owned native wizard did not appear.")
        selected = self.report.setdefault("native_root_selections", [])
        require(len(selected) < 4, "The fixed wizard root sequence exceeds its bound.")
        selected.append({"wizard": wizard, "hwnd": root, "class": self.native.name(root),
                         "title": self.native.text(root), "setup_pid": self.native.owned(root),
                         "foreground_before": int(self.native.api.GetForegroundWindow() or 0)})
        require(int(self.native.api.GetForegroundWindow() or 0) == root
                or self.native.api.SetForegroundWindow(root), "Windows refused owned wizard foreground.")
        self.wait(lambda: int(self.native.api.GetForegroundWindow() or 0) == root, 5,
                  "The owned wizard did not receive foreground.")
        return root

    def directory(self, root):
        import wx
        def path_rows():
            return [row for row in self.native.controls(root) if row["class"] == "TNewPathEdit"]
        if not path_rows():
            next_button = self.tab_to(root, lambda row: row["class"].endswith("Button")
                                      and caption(row["text"]) == "Next")
            self.key(root, wx.WXK_SPACE)
            self.wait(path_rows, 10, "The real directory page did not open.")
        require(len(path_rows()) == 1, "The destination field is ambiguous.")


@contextmanager
def setup_process(setup, target, work, label, standard):
    from carr_library.audio.windows_job import JobProcess
    from carr_library.audio.capture_types import AudioCleanupPending
    environment = {key: value for key, value in os.environ.items()
                   if key.upper() not in ("GH_TOKEN", "GITHUB_TOKEN", "PYTHONPATH", "PYTHONHOME",
                                           "SSLKEYLOGFILE", "FFREPORT")}
    environment.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", PIP_NO_INDEX="1",
                       HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", DO_NOT_TRACK="1")
    with (work / (label + "-process.log")).open("xb") as output:
        try:
            child = JobProcess([str(setup), "/SP-", "/NORESTART", "/DIR=" + str(target),
                                "/LOG=" + str(work / (label + "-setup.log"))],
                               cwd=work, env=environment, stdin_pipe=False, stdout=output, stderr=output)
        except AudioCleanupPending as error:
            standard["wait_cleanup_owner"](error.cleanup_owner)
            raise
        native = None
        try:
            native = Native(child)
            yield child, native
        finally:
            try:
                standard["stop_owned_process"](child)
            finally:
                if native is not None:
                    native.close()


def assert_uninstalled(target, standard):
    require(standard["registry"]() is None and not (target / "app").exists()
            and not (target / "maintenance").exists(), "The isolated native installation remains registered.")
    shortcuts = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Resonance"
    require(not shortcuts.exists() or not any(shortcuts.iterdir()), "Owned shortcuts remain after uninstall.")


def verify_observations(report, raw, rows):
    required_complete(report["observations"])
    previous_log = previous_event = 0
    for item in report["observations"]:
        a, b = item["log_start"], item["log_end"]
        c, d = item["events_start"], item["events_end"]
        require(type(a) is int and type(b) is int and previous_log <= a < b <= len(raw)
                and type(c) is int and type(d) is int and previous_event <= c < d <= len(rows),
                "Observation ranges overlap or escape the retained original logs.")
        require(input_names(raw[a:b]) == [item["gesture"]], "Retained NVDA query evidence differs.")
        if item.get("target") == "foreground_window":
            require(item["gesture"] == "nvda+b" and item["hwnd"] == item["root"]
                    and item["role"] is None and item["name"] is None,
                    "The retained window query target differs.")
            actual = window_speech_match(rows[c:d], nvda_pid=item["nvda_pid"],
                setup_pid=item["setup_pid"], root=item["root"], required=item["required"])
        else:
            require(item.get("target") is None, "An unknown retained speech target was supplied.")
            actual = speech_match(rows[c:d], nvda_pid=item["nvda_pid"], setup_pid=item["setup_pid"],
                                  hwnd=item["hwnd"], required=item["required"], role=item["role"], name=item["name"])
        require(actual and actual == item["generated_speech"], "Retained actual NVDA speech differs.")
        previous_log, previous_event = b, d


def run_native(args, shared, nvda, standard, retained, before):
    import wx
    require(wx.Platform == "__WXMSW__", "Actual Windows wx native input is required.")
    require(not os.environ.get("GITHUB_TOKEN") and not os.environ.get("GH_TOKEN"),
            "Remove API credentials before starting native children.")
    require(standard["registry"]() is None, "An existing installation must remain untouched.")
    shortcuts = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Resonance"
    require(not os.path.lexists(shortcuts), "An existing Start-menu folder must remain untouched.")
    nvda["refuse_existing_nvda"]()
    work, prepared = nvda["prepared"](SimpleNamespace(work_dir=args.work_dir, source_commit=APP_COMMIT),
                                      {"manifest_sha256": before["manifest_sha256"]}, args.bundle)
    profile = work / "wizard-profile"
    profile.mkdir()
    plugin = profile / "scratchpad/globalPlugins/resonanceAcceptance.py"
    plugin.parent.mkdir(parents=True)
    observer = shared["committed"](args.qualification_root, args.qualification_commit, WINDOW_OBSERVER)
    require(blob(observer) == WINDOW_OBSERVER_BLOB, "The exact window observation source changed.")
    plugin.write_bytes(observer)
    synth_source = shared["committed"](args.qualification_root, args.qualification_commit, SYSTEM_TEST_SYNTH)
    require(blob(synth_source) == SYSTEM_TEST_SYNTH_BLOB, "The exact upstream system-test synth changed.")
    synth_path = profile / ("scratchpad/synthDrivers/" + WIZARD_SYNTH_MODULE + ".py")
    synth_path.parent.mkdir(parents=True)
    synth_path.write_bytes(synth_source)
    configuration = wizard_configuration(nvda["PROFILE"])
    (profile / "nvda.ini").write_bytes(configuration.encode("utf-8"))
    target = args.work_dir.parent / "Resonance wizard Україна Ω"
    require(not os.path.lexists(target), "The native installation directory must be new.")
    report = {"schema": 1, "status": "FAIL", "source_commit": TARGET_APP, "source_tree": TARGET_TREE,
              "driver_source_commit": APP_COMMIT, "driver_source_tree": APP_TREE,
              "qualification_commit": args.qualification_commit,
              "setup": retained["current"]["setup"], "input_archive_sha256": args.qualification_sha256,
              "current_retention_scope": retained["current"], "driver_installed": before,
              "successor_admission": retained["successor_admission"],
              "wizard_ui_language": "en (only bundled installer language)", "nvda_ui_language": "uk",
              "synthesizer": WIZARD_SYNTH, "speech_scope": "GENERATED-SPEECH_INTEGRATION",
              "observations": [], "authenticode_verified": False,
              "human_nvda_acceptance": "NOT_RUN", "audio_listening": "NOT_RUN",
              "physical_keyboard": "NOT_RUN", "braille": "NOT_RUN",
              "windows_shell_or_smartscreen": "NOT_RUN",
              "launch_method": "Direct owned execution of the exact retained Setup",
              "installer_network_trace": "NOT_RUN", "unprivileged_account_qualification": "NOT_RUN"}
    application = wx.App(False)
    simulator = wx.UIActionSimulator()
    def pump():
        # Pinned Phoenix4.2.4's own pre-MainLoop fixture uses this exact
        # temporary event-loop activation while yielding native events.
        loop = application.GetTraits().CreateEventLoop()
        active = wx.EventLoopActivator(loop)
        loop.YieldFor(wx.EVT_CATEGORY_ALL)
    command = [str(work / "portable/nvda.exe"), *[value for value in
               nvda["nvda_arguments"](profile, work / "nvda.log") if value != "--disable-addons"]]
    report["observer"] = {"git_blob": WINDOW_OBSERVER_BLOB,
                          "base_git_blob": PINNED["tests/ui/nvda_capture_plugin.py"],
                          "purpose": "Read-only pinned focus/foreground/generated-speech and actual index-completion observer in an empty private scratchpad"}
    report["system_test_synth"] = {
        "git_blob": SYSTEM_TEST_SYNTH_BLOB, "qualification_path": SYSTEM_TEST_SYNTH,
        "upstream_repository": "nvaccess/nvda",
        "upstream_commit": "4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42",
        "upstream_path": "tests/system/libraries/SystemTestSpy/speechSpySynthDriver.py",
        "module": WIZARD_SYNTH_MODULE, "name": WIZARD_SYNTH, "copied_path": str(synth_path.resolve()),
        "source_unchanged": True, "scope": "GENERATED-SPEECH_INTEGRATION",
        "voice_playback": "NOT_RUN", "audio_endpoint_required": False,
    }
    installed = False
    run_deadline = time.monotonic() + RUN_SECONDS
    try:
        with nvda["owned"](command, work, work / "nvda-process.log") as screen_reader:
            deadline = time.monotonic() + 55
            events = profile / "resonance-speech.jsonl"
            while True:
                require(screen_reader.poll() is None and time.monotonic() < deadline,
                        "Owned pinned NVDA did not become ready with a genuine stock index completion.")
                rows = [row for row in event_rows(events) if row.get("kind") == "ready"]
                if rows:
                    require(len(rows) == 1 and rows[0]["nvda_version"] == nvda["NVDA"]["version"]
                            and rows[0]["pid"] == screen_reader.pid and rows[0]["synth"] == WIZARD_SYNTH
                            and rows[0].get("synth_module") == "synthDrivers." + WIZARD_SYNTH_MODULE
                            and Path(rows[0]["synth_path"]).resolve() == synth_path.resolve()
                            and rows[0].get("index_notifications") is True
                            and rows[0].get("done_notifications") is True
                            and Path(rows[0]["executable_path"]).resolve() == (work / "portable/nvda.exe").resolve()
                            and Path(rows[0]["config_path"]).resolve() == profile.resolve()
                            and Path(rows[0]["observer_path"]).resolve() == plugin.resolve(),
                            "The live NVDA observer has a different identity.")
                    report["nvda_ready"] = rows[0]
                    completed = synth_preflight(event_rows(events), nvda_pid=screen_reader.pid)
                    if completed:
                        report["synth_preflight"] = completed
                        break
                pump()
                time.sleep(.025)
            def observer(child, native):
                return Observer(native, child, screen_reader, nvda, work, profile, report,
                                pump, simulator, run_deadline)
            with setup_process(args.setup, target, work, "cancel", standard) as (child, native):
                watch = observer(child, native)
                root = watch.root(wizard=True)
                watch.button(root, "Cancel", "cancel-button")
                watch.key(root, wx.WXK_ESCAPE)
                dialog = watch.root(wizard=False, seconds=10)
                no = native.control(dialog, lambda row: row["class"].endswith("Button")
                                    and caption(row["text"]) == "No")
                require(native.focus(dialog) == no["hwnd"] and no["enabled"],
                        "Exit confirmation did not default to the harmless No button.")
                watch.query(dialog, "cancel-default-no", ("No",), hwnd=no["hwnd"], role="BUTTON", name="No")
                watch.query(dialog, "cancel-message", ("Setup is not complete", "Exit Setup"), window=True)
                watch.key(dialog, wx.WXK_RETURN)
                watch.wait(lambda: not native.api.IsWindow(dialog), 10, "Default No did not preserve the wizard.")
                require(child.poll() is None and native.api.IsWindow(root),
                        "Default No unexpectedly ended Setup.")
                watch.wait(lambda: int(native.api.GetForegroundWindow() or 0) == root, 5,
                           "The wizard did not regain foreground after No.")
                watch.key(root, wx.WXK_ESCAPE)
                dialog = watch.root(wizard=False, seconds=10)
                watch.button(dialog, "Yes", "cancel-yes")
                watch.key(dialog, wx.WXK_SPACE)
                standard["wait_owned_tree"](child, deadline=time.monotonic() + 30)
                require(child.wait(timeout=1) == 2, "Native pre-install cancellation did not return Inno code2.")
            require(not target.exists(), "Cancelled Setup created a program directory.")
            assert_uninstalled(target, standard)
            report["native_default_no_and_cancel"] = "PASS"
            with setup_process(args.setup, target, work, "install", standard) as (child, native):
                watch = observer(child, native)
                root = watch.root(wizard=True)
                watch.directory(root)
                watch.query(root, "destination-page", ("Select Destination Location", "Resonance"), window=True)
                path = watch.tab_to(root, lambda row: row["class"] == "TNewPathEdit")
                require(path["text"] == str(target) and not (path["style"] & 0x800),
                        "The actual editable destination does not match the owned Unicode path.")
                watch.query(root, "destination", (str(target),), hwnd=path["hwnd"], role="EDITABLETEXT")
                watch.button(root, "Next", "next")
                watch.key(root, wx.WXK_SPACE)
                watch.wait(lambda: any(caption(row["text"]) == "Install" for row in native.controls(root)), 10,
                           "The real Ready to Install page did not open.")
                watch.query(root, "ready-page", ("Ready to Install", str(target)), window=True)
                memo = watch.tab_to(root, lambda row: row["class"] == "TNewMemo")
                require(memo["style"] & 0x800 and str(target) in memo["text"],
                        "The real read-only installation summary changed.")
                watch.select_readonly_summary(root, memo)
                watch.query(root, "ready-summary", (str(target),), hwnd=memo["hwnd"], role="EDITABLETEXT")
                watch.button(root, "Back", "back")
                watch.key(root, wx.WXK_SPACE)
                watch.wait(lambda: any(row["class"] == "TNewPathEdit" for row in native.controls(root)), 10,
                           "Native Back did not return to the destination page.")
                path = watch.tab_to(root, lambda row: row["class"] == "TNewPathEdit")
                require(path["text"] == str(target), "Native Back changed the destination.")
                watch.query(root, "destination-return", (str(target),), hwnd=path["hwnd"], role="EDITABLETEXT")
                watch.button(root, "Next", "next-return")
                watch.key(root, wx.WXK_SPACE)
                watch.wait(lambda: any(caption(row["text"]) == "Install" for row in native.controls(root)), 10,
                           "The Ready page did not reopen.")
                watch.button(root, "Install", "install")
                watch.key(root, wx.WXK_SPACE)
                install_deadline = time.monotonic() + INSTALL_SECONDS
                watch.wait(lambda: any(PROGRESS in row["text"] for row in
                                       native.controls(root, classes=("TNewStaticText",))),
                           INSTALL_SECONDS, "The original offline-runtime progress caption never appeared.")
                watch.query(root, "install-progress", (PROGRESS,), window=True)
                watch.wait(lambda: any(caption(row["text"]) == "Finish" and row["enabled"]
                                       for row in native.controls(root, classes=("TNewButton",))),
                           max(.001, install_deadline - time.monotonic()),
                           "The real offline installer did not reach Finish within its original1200s bound.")
                watch.query(root, "finished-page", ("Completing the Resonance Setup Wizard",
                                                    "Setup has finished installing Resonance"), window=True)
                watch.button(root, "Finish", "finish")
                watch.key(root, wx.WXK_SPACE)
                standard["wait_owned_tree"](child, deadline=time.monotonic() + 30)
                require(child.wait(timeout=1) == 0, "Visible native Setup did not finish successfully.")
            installed = True
            verify_observations(report, nvda["read_log"](work / "nvda.log"), event_rows(events))
            require(synth_preflight(event_rows(events), nvda_pid=screen_reader.pid) == report["synth_preflight"],
                    "The original live synth preflight no longer rederives from retained events.")
            registered = standard["registry"]()
            require(registered and Path(registered["InstallLocation"]).resolve() == target.resolve()
                    and registered["NoModify"] == 0, "The visible wizard did not register this exact installation.")
            require(file_hash(target / "maintenance/ResonanceSetup.exe", 1900 * 1024 * 1024) ==
                    (args.setup_sha256, args.setup_bytes), "The installed cached Setup differs from the input.")
            require(sha256((target / "app/bundle-manifest.json").read_bytes()).hexdigest() ==
                    retained["bundle_manifest_sha256"], "The wizard installed another sealed bundle.")
            standard["inspect_shortcuts"](target, work)
            launcher = target / "app/ResearchLibrary.exe"
            for option, name in (("--check-installation", "installed-check"), ("--self-test", "installed-selftest")):
                standard["owned_process"]([launcher, option], cwd=work,
                                          log=work / (name + "-process.log"), timeout=300)
            report["actual_visible_install"] = "PASS"
            report["installed_native_identity_and_selftest"] = "PASS"
        nvda["refuse_existing_nvda"]()
        require(synth_path.read_bytes() == synth_source and blob(plugin.read_bytes()) == WINDOW_OBSERVER_BLOB,
                "The exact disposable upstream synth or passive observer changed.")
        require((profile / "nvda.ini").read_bytes() == configuration.encode("utf-8"),
                "The dedicated NVDA configuration changed.")
        require(nvda["inventory"](work / "portable") == prepared["portable_files"],
                "The pinned portable NVDA payload changed.")
        require(shared["installed_identity"](args) == before, "The separate installed driver changed.")
        require(file_hash(args.setup, 1900 * 1024 * 1024) == (args.setup_sha256, args.setup_bytes),
                "The original retained Setup was modified.")
        report.update(status="PASS", installer_nvda_generated_speech="PASS",
                      installer_native_keyboard="PASS", owned_nvda_cleanup="PASS")
    except BaseException as error:
        report.update(status="FAIL", error_type=type(error).__name__, error=str(error),
                      traceback=traceback.format_exc())
        raise
    finally:
        try:
            registered = standard["registry"]()
            if registered is not None:
                require(Path(registered["InstallLocation"]).resolve() == target.resolve(),
                        "Cleanup refuses a registration outside this owned installation.")
                uninstall = target / "unins000.exe"
                require(uninstall.is_file(), "The owned installer did not provide its native uninstaller.")
                standard["owned_process"]([uninstall, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-",
                    "/LOG=" + str(work / "uninstall-setup.log")], cwd=work,
                    log=work / "uninstall-process.log", timeout=300)
            assert_uninstalled(target, standard)
            report["native_uninstall_cleanup"] = "PASS"
        except BaseException as error:
            report["status"] = "FAIL"
            report["cleanup_error"] = type(error).__name__ + ": " + str(error)
            raise
        finally:
            # The observer creates no wx window. Phoenix's own fixture releases
            # the application object; wx.App has no window Destroy() contract.
            application.ProcessPendingEvents()
            require(not wx.GetTopLevelWindows(), "The observer retained an unexpected wx window.")
            del application
            save(args.report, report)
    require(installed, "The visible installation was not completed.")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare-nvda", "run"))
    for name in ("source-root", "successor-root", "qualification-root", "bundle", "source-proof",
                 "setup", "qualification", "work-dir", "report"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    parser.add_argument("--source-proof-sha256", required=True)
    parser.add_argument("--setup-sha256", required=True)
    parser.add_argument("--setup-bytes", type=int, required=True)
    parser.add_argument("--qualification-sha256", required=True)
    parser.add_argument("--qualification-bytes", type=int, required=True)
    parser.add_argument("--nvda-installer", type=Path)
    args = parser.parse_args(argv)
    require(sys.platform == "win32", "This gate requires actual Windows; it cannot skip.")
    for name in ("source_root", "successor_root", "qualification_root", "bundle", "source_proof", "setup", "qualification"):
        setattr(args, name, getattr(args, name).resolve(strict=True))
    args.work_dir, args.report = args.work_dir.absolute(), args.report.absolute()
    require(not args.report.exists(), "Use an exclusive new report path.")
    shared, nvda, standard, retention, before = load_tools(args)
    successor, checked_sources = successor_tools(args, shared)
    retained = successor_retained_inputs(args, retention, successor, checked_sources)
    from carr_library.native_runtime import activate_bundled_runtime
    native_handle = activate_bundled_runtime()
    require(native_handle is not None, "The verified native driver runtime is required.")
    if args.mode == "prepare-nvda":
        require(args.nvda_installer is not None, "Preparation requires the pinned local NVDA installer.")
        report = {"manifest_sha256": before["manifest_sha256"], "source_commit": APP_COMMIT,
                  "target_application_commit": TARGET_APP, "target_application_tree": TARGET_TREE,
                  "nvda": dict(nvda["NVDA"]), "driver_installed": before}
        nvda["prepare"](SimpleNamespace(installer=args.nvda_installer, work_dir=args.work_dir,
                                       source_commit=APP_COMMIT), report, args.bundle)
        require(shared["installed_identity"](args) == before, "NVDA preparation changed the driver.")
        save(args.report, report)
    else:
        report = run_native(args, shared, nvda, standard, retained, before)
    print(json.dumps({"status": report["status"], "source_commit": report["source_commit"],
                      "target_application_commit": TARGET_APP, "driver_source_commit": APP_COMMIT,
                      "report": args.report.name, "new_manual_acceptance": "NOT_RUN"}, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        traceback.print_exc()
        raise SystemExit(1)
