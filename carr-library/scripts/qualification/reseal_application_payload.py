"""Reseal only the two reviewed application modules in a recovered full bundle.

This build-only helper consumes an already source-verified successor wheel and
the original immutable accepted payload. It copies all other payload files
byte-for-byte into a new private staging directory and uses the unchanged
original maintenance verifier before and after staging. It installs nothing.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from zipfile import ZipFile

ORIGINAL_APP = "6556e370c7b179161148c03ee74c375ccdf99be5"
ORIGINAL_TREE = "9e9e9ff2c419461e5584fe6059311dcd2d69f464"
ORIGINAL_MANIFEST_SHA256 = "c1a697090db3ec0171033c8f80de9cbeb71591ae44d2d093d3ff185826c15c69"
ORIGINAL_WHEEL_SHA256 = "ee44a9eb3221c7f13b0c2c7cc37b5cbd5eb463ab140319063c6bc97c40880ba2"
APPLICATION_FILES = frozenset((
    "carr_library/assistant/translation.py",
    "carr_library/assistant/translation_state.py",
))
MAX_WHEEL = 64 * 1024 * 1024
MAX_UNPACKED = 128 * 1024 * 1024
MAX_METADATA = 8 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate metadata key.")
        result[key] = value
    return result


def decoded(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                      parse_constant=lambda value: (_ for _ in ()).throw(
                          ValueError("Non-finite metadata.")))


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True,
                       allow_nan=False) + "\n").encode("utf-8")


def read_regular(path, maximum, maintenance):
    path = Path(path)
    maintenance.plain(path)
    with path.open("rb") as stream:
        raw = stream.read(maximum + 1)
    require(len(raw) <= maximum, "The input exceeds its exact byte allowance.")
    return raw


def wheel_files(raw):
    # Full path/type/RECORD/source admission is supplied by the unchanged
    # source_wheel verifier. This second view only compares admitted bytes.
    with ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        require(len(entries) <= 10000
                and sum(item.file_size for item in entries) <= MAX_UNPACKED,
                "The source-verified wheel exceeds its comparison allowance.")
        result = {}
        for item in entries:
            if item.is_dir():
                continue
            require(item.filename not in result and item.orig_filename == item.filename,
                    "The source-verified wheel contains an ambiguous member.")
            result[item.filename] = archive.read(item)
    return result


def compare_wheels(old_raw, new_raw):
    old, new = wheel_files(old_raw), wheel_files(new_raw)
    require(old.keys() == new.keys(), "The successor wheel changes its file inventory.")
    records = [name for name in old if name.endswith(".dist-info/RECORD")]
    require(len(records) == 1, "The exact application RECORD is required.")
    changes = {name for name in old if old[name] != new[name]}
    require(changes == APPLICATION_FILES | {records[0]},
            "The successor changes more than the two reviewed package modules and RECORD.")
    return {
        "members": len(old),
        "changed": sorted(changes),
        "unchanged_members": len(old) - len(changes),
        "changed_files": {
            name: {"before_sha256": digest(old[name]), "after_sha256": digest(new[name]),
                   "before_bytes": len(old[name]), "after_bytes": len(new[name])}
            for name in sorted(changes)
        },
    }


def successor_lock(raw, original_proof, successor_proof):
    require(len(raw) <= 1024 * 1024, "The existing installation lock is too large.")
    old_line = (original_proof["project_name"] + "==" + original_proof["project_version"]
                + " --hash=sha256:" + original_proof["wheel_sha256"]).encode("ascii")
    new_line = (successor_proof["project_name"] + "==" + successor_proof["project_version"]
                + " --hash=sha256:" + successor_proof["wheel_sha256"]).encode("ascii")
    require(raw.splitlines().count(old_line) == 1 and old_line != new_line,
            "The original application lock line is absent or ambiguous.")
    # Include LF in the match to avoid changing a prefix of another lock entry.
    require(raw.count(old_line + b"\n") == 1, "The admitted lock must use its original LF lines.")
    changed = raw.replace(old_line + b"\n", new_line + b"\n", 1)
    require(changed.replace(new_line + b"\n", old_line + b"\n", 1) == raw,
            "The lock change is not reversible.")
    return changed


def reseal(payload, wheel, repository, successor_commit, successor_tree,
           qualified_wheel_sha256, output, *, maintenance, source_wheel, publish):
    """Return a newly sealed payload identity, with original receipts unchanged.

    The caller admits this helper and all supplied modules against exact Git
    blobs, binds the successor to the actual translation qualification, and
    invokes the original installer compiler/lifecycle after this returns.
    """
    payload, wheel = Path(payload).absolute(), Path(wheel).absolute()
    repository, output = Path(repository).absolute(), Path(output).absolute()
    maintenance.plain(payload, directory=True)
    maintenance.plain(output.parent, directory=True)
    require(not os.path.lexists(output) and not output.is_relative_to(payload)
            and not payload.is_relative_to(output),
            "The successor payload needs a new separate destination.")
    require(not wheel.is_relative_to(payload) and not wheel.is_relative_to(output),
            "The qualified successor wheel must remain outside both payloads.")
    require(re.fullmatch("[0-9a-f]{40}", successor_commit) is not None
            and re.fullmatch("[0-9a-f]{40}", successor_tree) is not None
            and successor_commit != ORIGINAL_APP,
            "A distinct exact successor source identity is required.")
    require(re.fullmatch("[0-9a-f]{64}", qualified_wheel_sha256) is not None,
            "The actual qualified whole-wheel SHA256 is required.")

    original = maintenance.bundle(payload, ORIGINAL_MANIFEST_SHA256)
    require(original.get("source_commit") == ORIGINAL_APP
            and original.get("source_tree") == ORIGINAL_TREE,
            "The original bundle source identity differs.")
    original_raw = read_regular(payload / "bundle-manifest.json", MAX_METADATA, maintenance)
    require(digest(original_raw) == ORIGINAL_MANIFEST_SHA256
            and decoded(original_raw) == original, "The original manifest changed.")
    wheel_names = [name for name in original["files"]
                   if name.startswith("wheelhouse/universal_research_library-")
                   and name.endswith(".whl")]
    require(len(wheel_names) == 1, "Exactly one original application wheel is required.")
    wheel_name = wheel_names[0]
    require(wheel.name == Path(wheel_name).name, "The successor wheel name changed.")

    old_proof = source_wheel.verify_application_wheel(
        payload / wheel_name, repository, ORIGINAL_APP)
    new_proof = source_wheel.verify_application_wheel(wheel, repository, successor_commit)
    require(old_proof["wheel_sha256"] == ORIGINAL_WHEEL_SHA256
            == original["files"][wheel_name]
            and old_proof["source_commit"] == ORIGINAL_APP
            and old_proof["source_tree"] == ORIGINAL_TREE,
            "The original application source proof differs.")
    require(new_proof["wheel_sha256"] == qualified_wheel_sha256
            and new_proof["source_commit"] == successor_commit
            and new_proof["source_tree"] == successor_tree,
            "The actual qualified successor source/wheel proof differs.")
    unchanged_proof = ("project_name", "project_version", "payload_files", "required_runtime_files")
    require(all(old_proof[key] == new_proof[key] for key in unchanged_proof),
            "The successor changes the package identity or source inventory.")
    proof_raw = read_regular(payload / "application-source.json", MAX_METADATA, maintenance)
    require(digest(proof_raw) == original["files"]["application-source.json"]
            and decoded(proof_raw) == old_proof, "The original sealed source proof differs.")

    old_wheel = read_regular(payload / wheel_name, MAX_WHEEL, maintenance)
    new_wheel = read_regular(wheel, MAX_WHEEL, maintenance)
    require(digest(old_wheel) == old_proof["wheel_sha256"]
            and digest(new_wheel) == new_proof["wheel_sha256"],
            "A source-verified wheel changed before comparison.")
    wheel_delta = compare_wheels(old_wheel, new_wheel)
    lock_raw = read_regular(payload / "install.lock", 1024 * 1024, maintenance)
    require(digest(lock_raw) == original["files"]["install.lock"],
            "The original lock changed before resealing.")
    replacements = {
        wheel_name: new_wheel,
        "application-source.json": encoded(new_proof),
        "install.lock": successor_lock(lock_raw, old_proof, new_proof),
    }
    successor = deepcopy(original)
    successor["source_commit"], successor["source_tree"] = successor_commit, successor_tree
    for name, raw in replacements.items():
        require(name in successor["files"], "A replacement is outside the sealed payload.")
        successor["files"][name] = digest(raw)
    successor_raw = encoded(successor)
    require(len(successor_raw) <= MAX_METADATA, "The successor manifest exceeds its allowance.")
    successor_sha = digest(successor_raw)
    changed = {name for name in original["files"]
               if original["files"][name] != successor["files"][name]}
    require(changed == replacements.keys(), "The declared payload delta differs.")
    require({key: value for key, value in successor.items()
             if key not in ("source_commit", "source_tree", "files")} ==
            {key: value for key, value in original.items()
             if key not in ("source_commit", "source_tree", "files")},
            "The successor changes a bundled component flag or format.")
    required_space = sum((payload / name).stat().st_size for name in original["files"])
    require(shutil.disk_usage(output.parent).free >= required_space + 1024 ** 3,
            "Insufficient free space for a separate successor payload.")

    with tempfile.TemporaryDirectory(prefix="resonance-successor-", dir=output.parent) as scratch:
        staged = Path(scratch) / "payload"
        staged.mkdir()
        for name, expected in original["files"].items():
            maintenance.relative(name)
            target = staged / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if name in replacements:
                with target.open("xb") as stream:
                    stream.write(replacements[name])
            else:
                maintenance.plain(payload / name)
                # Retain timestamps used by the unchanged runtime's sealed bytecode.
                shutil.copy2(payload / name, target)
            require(maintenance.sha(target) == successor["files"][name],
                    "A staged payload file differs from its admitted identity.")
        with (staged / "bundle-manifest.json").open("xb") as stream:
            stream.write(successor_raw)
        require(maintenance.bundle(staged, successor_sha) == successor,
                "The complete successor payload failed original admission.")
        require(maintenance.bundle(payload, ORIGINAL_MANIFEST_SHA256) == original,
                "The original payload changed while building the successor.")
        require(read_regular(payload / "bundle-manifest.json", MAX_METADATA, maintenance)
                == original_raw and digest(read_regular(wheel, MAX_WHEEL, maintenance))
                == qualified_wheel_sha256, "An original input changed during resealing.")
        # The caller supplies the original publish_directory_no_replace wrapper.
        publish(staged, output)
    require(maintenance.bundle(output, successor_sha) == successor,
            "The published successor payload changed.")
    return {
        "schema": "resonance-reviewed-application-successor-payload/1",
        "status": "RESEALED_NOT_INSTALLED",
        "original_source_commit": ORIGINAL_APP,
        "original_source_tree": ORIGINAL_TREE,
        "original_manifest_sha256": ORIGINAL_MANIFEST_SHA256,
        "source_commit": successor_commit, "source_tree": successor_tree,
        "manifest_sha256": successor_sha, "source_wheel": new_proof,
        "qualified_wheel_sha256": qualified_wheel_sha256,
        "wheel_delta": wheel_delta,
        "changed_payload_files": sorted(changed),
        "unchanged_payload_files": len(original["files"]) - len(changed),
        "all_other_payload_files_byte_identical": True,
        "original_payload_unchanged": True,
        "installed_venv_or_mutable_data_copied": False,
        "native_installation": "NOT_RUN",
        "nvda": "NOT_RUN",
        "inherited_acceptance_relabelled": False,
    }
