#!/usr/bin/env python3
"""Assemble a local MusicGen code companion from actual Windows qualification.

No runtime/model/helper from an input directory is executed. No models, ZIP,
network transfer, signing, or redistribution approval is produced. The ordinary
setup helper obtains its six exact assets only after separate user consent.
An expected manifest hash binds readback to a previously reviewed envelope;
self-consistent input receipts alone do not authenticate an unknown builder.
"""
from __future__ import annotations

import argparse
from email.parser import BytesParser, Parser
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import stat
import sys
import tarfile
import tempfile
import unicodedata
import urllib.parse

# This is a source build tool. These are its own reviewed first-party helpers,
# never modules from the supplied native runtime or companion.
HERE = Path(__file__).absolute().parent
SOURCE = HERE.parent
for directory in (SOURCE / "bootstrap", SOURCE / "src"):
    sys.path.insert(0, str(directory))

from carr_library.audio import model_manifest
from carr_library.audio.capture_process import run_process, wait_for_cleanup
from carr_library.audio.capture_types import AudioBudget, AudioCleanupPending
from carr_library.audio.jobs import checked_directory, file_identity, verified_reader
from carr_library.file_publication import publish_directory_no_replace
from carr_library.installation_lease import plain

MIB = 1024**2
GIB = 1024**3
SCHEMA = "resonance.musicgen-companion/2"
MANIFEST = "companion-manifest.json"
MAX_CODE = 8 * GIB
MAX_SOURCE = 128 * MIB
MAX_EVIDENCE = 64 * MIB
MAX_BLOB = 8 * MIB
MAX_FILES = model_manifest.MAX_MODEL_FILES + 128
MAX_TOTAL = MAX_CODE + MAX_SOURCE + MAX_EVIDENCE + 16 * MIB
REVISION = "896ec7c47f5e5d1e5aa1e4b260c4405328bf009d"
PACKAGE_TREE = "5d0a93d140b19c73053d8ea4d22b699a7ddb8a90"
MODEL = "4c8334b02c6ec4e8664a91979669a501ec497792"
T5 = "a9723ea7f1b39c1eae772870f3b547bf6ef7e6c1"
VERSION = "1.4.0a2+resonance.896ec7c47f5e"
PROFILE = ("runtime/Lib/site-packages/carr_audiocraft_inference-" + VERSION
           + ".dist-info/carr-inference-profile.json")
LOCK_HASH = "104a6d5d6736f636503dbf4676c16e5979bbe3c4db41acdb3cf29931ecda212a"
FIRST_PARTY = ("audio/music.py", "audio/model_manifest.py", "audio/engines.py", "audio/ffmpeg.py")
SOURCE_CONTRACTS = {"preparer-contracts.txt": 21, "inference-wheel-contracts.txt": 12,
                    "source-sdk-contracts.txt": 12, "controller-contracts.txt": 15}
REQUIRED_EVIDENCE = frozenset((
    "tested-commit.txt", "tested-tree.txt", "runtime-code.json",
    "code-before-assets.txt", "code-after-render.txt", "inference-profile.txt",
    "real-worker-import.txt", "actual-windows-inference.json",
    "runtime-provenance.json", "source-sdk.json",
    "firewall-before.json", "firewall-active.json", "firewall-cleanup.json",
    *SOURCE_CONTRACTS))
OPTIONAL_EVIDENCE = frozenset(("runtime-prepare.txt", "ffmpeg.json", "ffmpeg-prepare.txt",
    "assets.txt", "manifest.txt", "render.txt", "sdk-log-inventory.json", "scope.json"))
# Finite reviewed setup graph; future helper changes require explicit review.
SETUP_BLOBS = {
    "setup_musicgen_models.py": "4cf8932531fab87f0cd7cd00450e3da230f59373",
    "SetupMusicGenModels.cmd": "0d97195d228f3ec2ddbb18898637e3b312f5d2f8",
    "musicgen-setup/APACHE_2_LICENSE.txt": "d645695673349e3947e8e5ae42332d0ac3164cd7",
    "musicgen-setup/AUDIOCRAFT_LICENSE.txt": "b93be90515ccd0b9daedaa589e42bf5929693f1f",
    "musicgen-setup/MUSICGEN_MODEL_CARD.md": "68e81d4467008d597f1e17105b37adff78c8218c",
    "musicgen-setup/MUSICGEN_WEIGHTS_LICENSE.txt": "108b5f002fc31efe11d881de2cd05329ebe8cc37",
    "musicgen-setup/START_UK.txt": "461189254b430a6775ec9bf9cd4bb232528a099e",
    "musicgen-setup/T5_MODEL_CARD.md": "2755fa1d9acc6875e8ce66e7f92eca34593d2679",
    "musicgen-setup/source-lock.json": "a18621cfc5131be99e3a30d8e7ffcc3f72386420",
    "musicgen-setup/native-acquisitions.json": "75aa639241c08507c93daf448477364563c91c0b",
}
BOUNDARIES = {
    "payload": "CODE_AND_SOURCE_WITH_EXPLICIT_NATIVE_ACQUISITION",
    "native_acquisition": "SELECTED_ORIGINAL_WHEEL_MEMBERS_AFTER_EXPLICIT_CONSENT",
    "models": "NOT_INCLUDED",
    "model_acquisition": "SEPARATE_EXPLICIT_CONSENT",
    "qualification": "OBSERVED_RECEIPTS_NOT_BUILDER_AUTHENTICATION",
    "redistribution_rights": "SEPARATE_REVIEW_REQUIRED",
    "installed_desktop": "NOT_ESTABLISHED_BY_THIS_PACKAGE",
    "listening_and_long_form": "NOT_ESTABLISHED_BY_THIS_PACKAGE",
}


def _cancel(cancelled):
    if cancelled():
        raise InterruptedError("MusicGen companion assembly cancelled.")


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _row(data):
    return {"bytes": len(data), "sha256": _hash(data)}


def _object(value):
    if type(value) is not str or re.fullmatch(r"[0-9a-f]{40}", value) is None:
        raise ValueError("Use a complete lowercase Git object identity.")
    return value


def _digest(value):
    if type(value) is not str or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise ValueError("Use a complete lowercase SHA256 identity.")
    return value


def _decode(raw):
    def unique(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("Duplicate companion metadata field.")
            result[key] = value
        return result
    def constant(value):
        raise ValueError("Nonfinite companion metadata value.")
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique, parse_constant=constant)


def _json(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def _read(path, maximum=16 * MIB):
    path = model_manifest.local_path(path)
    before = plain(path)
    if before.st_nlink != 1 or not 0 <= before.st_size <= maximum:
        raise ValueError("Use a bounded independent regular input file.")
    with verified_reader(path, expected_identity=file_identity(before)) as source:
        raw = source.read(maximum + 1)
    if len(raw) != before.st_size or plain(path).st_nlink != 1:
        raise ValueError("An input changed during its verified read.")
    return raw


def _names(names):
    seen, files = {}, set(names)
    for name in names:
        path = model_manifest._relative(name)
        for depth in range(1, len(path.parts) + 1):
            prefix = "/".join(path.parts[:depth])
            key = unicodedata.normalize("NFC", prefix).casefold()
            previous = seen.setdefault(key, prefix)
            if previous != prefix or (depth < len(path.parts) and prefix in files):
                raise ValueError("The payload contains Windows aliases or a file/directory collision.")
    return files


def _rows(files, *, maximum=MAX_TOTAL, count=MAX_FILES):
    if type(files) is not dict or not 1 <= len(files) <= count:
        raise ValueError("A finite complete file inventory is required.")
    _names(files)
    total = 0
    for row in files.values():
        if (type(row) is not dict or set(row) != {"bytes", "sha256"}
                or type(row["bytes"]) is not int or row["bytes"] < 0):
            raise ValueError("Invalid file inventory identity.")
        _digest(row["sha256"])
        total += row["bytes"]
        if total > maximum:
            raise ValueError("The payload exceeds its explicit byte allowance.")
    return total


def _native_plan(raw, code):
    """Admit only the explicit, source-bound acquisition profile.

    The original complete code receipt remains authoritative. This parser never
    infers a partial profile from missing files or chooses an upstream version.
    """
    lock = _decode(raw)
    if (type(lock) is not dict or set(lock) != {
            "schema", "platform", "python", "distributions"}
            or lock["schema"] != "resonance.musicgen-native-acquisitions/1"
            or lock["platform"] != "win_amd64" or lock["python"] != "3.11.18"):
        raise ValueError("Unsupported explicit native acquisition profile.")
    distributions = lock["distributions"]
    if type(distributions) is not list or len(distributions) != 3:
        raise ValueError("The acquisition profile requires its three reviewed distributions.")
    base = "runtime/Lib/site-packages/"
    names, metadata_paths, archives, destinations, summaries = set(), set(), set(), {}, []
    for distribution in distributions:
        if (type(distribution) is not dict or set(distribution) != {
                "name", "version", "metadata", "wheel", "members"}):
            raise ValueError("Incomplete native distribution identity.")
        name, version = distribution["name"], distribution["version"]
        if (type(name) is not str or name not in {"soundfile", "lameenc", "soxr"} or name in names
                or type(version) is not str
                or re.fullmatch(r"[0-9][0-9A-Za-z.+]{0,79}", version) is None):
            raise ValueError("Only the three explicit upstream distribution identities are admitted.")
        names.add(name)
        metadata = distribution["metadata"]
        model_manifest._relative(metadata)
        relative = metadata[len(base):].split("/") if metadata.startswith(base) else ()
        if (len(relative) != 2 or not relative[0].endswith(".dist-info")
                or relative[1] != "METADATA" or metadata not in code
                or metadata in metadata_paths):
            raise ValueError("Native acquisition must retain its original installed metadata.")
        metadata_paths.add(metadata)
        stem = relative[0][:-len(".dist-info")]
        metadata_name, separator, metadata_version = stem.rpartition("-")
        if (not separator or re.sub(r"[-_.]+", "-", metadata_name).lower() != name
                or metadata_version != version):
            raise ValueError("The retained metadata path differs from the fixed distribution version.")
        wheel = distribution["wheel"]
        if (type(wheel) is not dict or set(wheel) != {"filename", "url", "bytes", "sha256"}
                or type(wheel["filename"]) is not str
                or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]{1,240}\.whl", wheel["filename"]) is None
                or wheel["filename"] in archives
                or type(wheel["bytes"]) is not int or not 1 <= wheel["bytes"] <= 64 * MIB
                or type(wheel["url"]) is not str):
            raise ValueError("A finite exact original wheel identity is required.")
        tag = "py2.py3-none-win_amd64" if name == "soundfile" else "cp311-cp311-win_amd64"
        if wheel["filename"] != name + "-" + version + "-" + tag + ".whl":
            raise ValueError("The exact original wheel ABI/platform differs from this Windows runtime.")
        archives.add(wheel["filename"])
        _digest(wheel["sha256"])
        url = urllib.parse.urlsplit(wheel["url"])
        if (url.scheme != "https" or url.netloc != "files.pythonhosted.org"
                or url.query or url.fragment or not url.path.startswith("/packages/")
                or url.path.rsplit("/", 1)[-1] != wheel["filename"]):
            raise ValueError("Native acquisition must use the exact original public wheel URL.")
        members = distribution["members"]
        if type(members) is not list or not 1 <= len(members) <= 16:
            raise ValueError("Only a finite selected native member set may be acquired.")
        archive_names, expanded = [], 0
        for member in members:
            if type(member) is not dict or set(member) != {
                    "member", "destination", "bytes", "sha256"}:
                raise ValueError("Incomplete selected native member identity.")
            source, destination = member["member"], member["destination"]
            source_path = model_manifest._relative(source)
            destination_path = model_manifest._relative(destination)
            archive_names.append(source)
            if (source_path.suffix.lower() not in {".dll", ".pyd"}
                    or destination_path.suffix.lower() not in {".dll", ".pyd"}
                    or destination != base + source
                    or any(part.lower().endswith((".dist-info", ".egg-info", ".data")) for part in destination_path.parts)
                    or destination in destinations):
                raise ValueError("Only explicit regular DLL/PYD payloads may be deferred.")
            row = {k: member[k] for k in ("bytes", "sha256")}
            _rows({destination: row}, maximum=256 * MIB, count=1)
            expanded += row["bytes"]
            if expanded > 256 * MIB:
                raise ValueError("The selected native members exceed the bounded original wheel expansion.")
            if row["bytes"] == 0 or code.get(destination) != row:
                raise ValueError("A deferred native member differs from the original complete code receipt.")
            destinations[destination] = row
        if len(set(archive_names)) != len(archive_names):
            raise ValueError("A selected native wheel member is repeated.")
        _names(archive_names)
        summaries.append({"name": name, "version": version,
                          "wheel_sha256": wheel["sha256"]})
    if names != {"soundfile", "lameenc", "soxr"} or not 1 <= len(destinations) <= 16:
        raise ValueError("The explicit native acquisition set is incomplete or exceeds its bound.")
    _names(destinations)
    _rows(destinations, maximum=256 * MIB, count=16)
    return {"lock": lock, "deferred": destinations,
            "receipt": {"sha256": _hash(raw),
                "distributions": sorted(summaries, key=lambda row: row["name"]),
                "deferred_files": len(destinations),
                "deferred_bytes": sum(row["bytes"] for row in destinations.values())}}


def _native_metadata(root, code, plan):
    """Check retained metadata bytes without loading installed distributions."""
    normalize = lambda value: re.sub(r"[-_.]+", "-", value).lower()
    for distribution in plan["lock"]["distributions"]:
        path = distribution["metadata"]
        raw = _read(root / path, MIB)
        if _row(raw) != code[path]:
            raise ValueError("The original native distribution metadata changed.")
        metadata = BytesParser().parsebytes(raw)
        names, versions = metadata.get_all("Name", []), metadata.get_all("Version", [])
        if (len(names) != 1 or len(versions) != 1
                or normalize(names[0]) != distribution["name"]
                or versions[0] != distribution["version"]):
            raise ValueError("The exact wheel and original installed distribution disagree.")


def _verify_deferred_originals(root, plan, cancelled):
    """Omitting a copy must not omit current qualified-byte verification."""
    for name, row in sorted(plan["deferred"].items()):
        _cancel(cancelled)
        digest, size = model_manifest._digest_snapshot(root / name, cancelled=cancelled,
            max_bytes=row["bytes"], expected_root=root, require_unlinked=True)
        if row != {"bytes": size, "sha256": digest}:
            raise ValueError("An omitted native source changed from its qualified bytes.")
    _cancel(cancelled)


def _inventory(root, cancelled):
    # The sentinel is outside root: no actual payload file can disappear.
    return model_manifest._complete_inventory(root, root.parent / ".musicgen-envelope-sentinel",
                                               cancelled=cancelled)


def _copy(source, destination, row, cancelled):
    _cancel(cancelled)
    source = model_manifest.local_path(source)
    before = plain(source)
    if before.st_nlink != 1 or before.st_size != row["bytes"]:
        raise ValueError("A code source differs from its independent-file receipt.")
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    count, digest = 0, hashlib.sha256()
    with verified_reader(source, expected_identity=file_identity(before)) as incoming, destination.open("xb") as outgoing:
        for block in iter(lambda: incoming.read(MIB), b""):
            _cancel(cancelled)
            count += len(block)
            if count > row["bytes"]:
                raise ValueError("A code source grew during copying.")
            digest.update(block)
            outgoing.write(block)
        outgoing.flush()
        os.fsync(outgoing.fileno())
    if count != row["bytes"] or digest.hexdigest() != row["sha256"] or plain(source).st_nlink != 1:
        raise ValueError("A code source changed from its qualified bytes.")
    _cancel(cancelled)


def _write(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open("xb") as target:
        target.write(data)
        target.flush()
        os.fsync(target.fileno())


class GitSource:
    """Read only already-local immutable objects; never fetch or change refs."""
    def __init__(self, source, *, cancelled=lambda: False):
        self.root = checked_directory(model_manifest.local_path(source))
        self.cancelled = cancelled
        executable = shutil.which("git")
        if executable is None:
            raise ValueError("Git is required for exact source preservation.")
        self.git = str(Path(executable).resolve(strict=True))
        self.environment = {k: v for k, v in os.environ.items()
                            if not k.upper().startswith("GIT_")}
        self.environment.update(GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1",
            GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_NO_REPLACE_OBJECTS="1")
        if self.run("config", "--local", "--get", "extensions.partialClone", absent=True).strip():
            raise ValueError("Use a complete locally available source object inventory.")
        promisor = self.run("config", "--includes", "--bool", "--get-regexp", r"^remote\..*\.promisor$", absent=True)
        if any(line.rsplit(None, 1)[-1].lower() == b"true" for line in promisor.splitlines()):
            raise ValueError("Promisor fetching is not allowed during local assembly.")
        if self.run("config", "--includes", "--get-regexp", r"^tar\..*\.command$", absent=True).strip():
            raise ValueError("Custom Git archive commands cannot execute during source preservation.")

    def run(self, *arguments, absent=False, watch=()):
        _cancel(self.cancelled)
        try:
            result = run_process([self.git, "--no-replace-objects", "-C", str(self.root),
                                  *map(str, arguments)], cwd=self.root, env=self.environment,
                budget=AudioBudget(timeout=60, max_log_bytes=16 * MIB,
                                   max_output_bytes=MAX_SOURCE),
                watch=watch, owned_tree=True, allow_failure=True, cancelled=self.cancelled)
        except AudioCleanupPending as error:
            # Keep all owning staging scopes until the process family is quiet.
            wait_for_cleanup(error)
            if isinstance(error.__cause__, (KeyboardInterrupt, SystemExit)):
                raise error.__cause__
            raise
        if result.returncode not in ((0, 1) if absent else (0,)):
            raise ValueError("An exact required local Git object could not be read.")
        return result.stdout

    def tree(self, commit):
        commit = _object(commit)
        if self.run("cat-file", "-t", commit).strip() != b"commit":
            raise ValueError("The selected source identity is not a commit.")
        return _object(self.run("rev-parse", commit + "^{tree}").decode("ascii").strip())

    def files(self, commit):
        self.tree(commit)
        raw = self.run("ls-tree", "-r", "-z", "--full-tree", commit)
        result = {}
        for item in raw.split(b"\0"):
            if not item:
                continue
            header, encoded = item.split(b"\t", 1)
            mode, kind, identity = header.split(b" ")
            name = encoded.decode("utf-8")
            if mode not in (b"100644", b"100755") or kind != b"blob" or name in result:
                raise ValueError("The source archive requires unique regular committed files.")
            result[name] = {"mode": mode.decode("ascii"),
                            "git_blob": _object(identity.decode("ascii"))}
            if len(result) > 10000:
                raise ValueError("The source archive exceeds its file allowance.")
        if not result:
            raise ValueError("The selected source tree is empty.")
        _names(result)
        return result

    def blob(self, identity):
        identity = _object(identity)
        size = int(self.run("cat-file", "-s", identity))
        if not 0 <= size <= MAX_BLOB:
            raise ValueError("The selected source blob exceeds its byte allowance.")
        raw = self.run("cat-file", "blob", identity)
        observed = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
        if len(raw) != size or observed != identity:
            raise ValueError("The source blob failed immutable object readback.")
        return raw

    def archive(self, commit, destination, listing):
        self.run("archive", "--format=tar", "--prefix=Resonance-source/",
                 "--output=" + str(destination), commit, watch=(destination.parent,))
        return verify_source_archive(destination, listing, commit, cancelled=self.cancelled)


def verify_source_archive(path, listing, commit, *, cancelled=lambda: False):
    """Read TAR members without extraction; prove every committed source byte."""
    path = model_manifest.local_path(path)
    before = plain(path)
    if before.st_nlink != 1 or not 0 < before.st_size <= MAX_SOURCE:
        raise ValueError("The source archive exceeds its independent-file allowance.")
    expected_dirs = {"Resonance-source"}
    for name in listing:
        parts = name.split("/")
        expected_dirs.update("Resonance-source/" + "/".join(parts[:i]) for i in range(1, len(parts)))
    seen, directories, total = set(), set(), 0
    with verified_reader(path, expected_identity=file_identity(before)) as stream, tarfile.open(fileobj=stream, mode="r:") as archive:
        if archive.pax_headers.get("comment") != commit:
            raise ValueError("The source TAR has no exact commit binding.")
        for member in archive:
            _cancel(cancelled)
            if member.isdir():
                name = member.name.rstrip("/")
                if name not in expected_dirs or name in directories:
                    raise ValueError("Unexpected or duplicate source directory.")
                directories.add(name)
                continue
            if not member.isfile() or not member.name.startswith("Resonance-source/"):
                raise ValueError("Source TAR members must be regular committed files.")
            name = member.name[len("Resonance-source/"):]
            if name not in listing or name in seen or not 0 <= member.size <= MAX_BLOB:
                raise ValueError("Unexpected, duplicate or oversized source member.")
            mode = listing[name]["mode"]
            if bool(member.mode & 0o111) != (mode == "100755"):
                raise ValueError("The source executable mode changed.")
            total += member.size
            if total > MAX_SOURCE:
                raise ValueError("Expanded source exceeds its byte allowance.")
            digest = hashlib.sha1(b"blob " + str(member.size).encode("ascii") + b"\0")
            with archive.extractfile(member) as incoming:
                remaining = member.size
                while remaining:
                    _cancel(cancelled)
                    block = incoming.read(min(MIB, remaining))
                    if not block:
                        raise ValueError("The source TAR is truncated.")
                    digest.update(block)
                    remaining -= len(block)
            if digest.hexdigest() != listing[name]["git_blob"]:
                raise ValueError("The source archive differs from the exact Git object.")
            seen.add(name)
    if seen != set(listing):
        raise ValueError("The source archive is incomplete.")
    digest, size = model_manifest._digest_snapshot(path, cancelled=cancelled,
        max_bytes=MAX_SOURCE, require_unlinked=True)
    return {"bytes": size, "sha256": digest, "files": len(seen), "source_bytes": total}


def _json_line(raw, field, expected):
    found = []
    for line in raw.decode("utf-8-sig").splitlines():
        line = line.strip()
        if line.startswith("{"):
            row = _decode(line.encode("utf-8"))
            if type(row) is dict and row.get(field) == expected:
                found.append(row)
    if len(found) != 1:
        raise ValueError("Expected one complete " + expected + " receipt.")
    return found[0]


def _read_evidence(directory):
    directory = checked_directory(model_manifest.local_path(directory))
    result, total = {}, 0
    for name in sorted(REQUIRED_EVIDENCE | OPTIONAL_EVIDENCE):
        path = directory / name
        if name not in REQUIRED_EVIDENCE and not os.path.lexists(path):
            continue
        raw = _read(path)
        raw.decode("utf-8-sig")  # Evidence only, no arbitrary binary payload.
        total += len(raw)
        if total > MAX_EVIDENCE:
            raise ValueError("Qualification evidence exceeds its byte allowance.")
        result[name] = raw
    return result


def validate_receipts(evidence, *, source_commit, source_tree, source_hashes):
    """Bind observed evidence; never manufacture native results from source tests."""
    if not REQUIRED_EVIDENCE <= set(evidence):
        raise ValueError("Required qualification evidence is missing.")
    if (evidence["tested-commit.txt"].decode("utf-8-sig").strip() != source_commit
            or evidence["tested-tree.txt"].decode("utf-8-sig").strip() != source_tree):
        raise ValueError("Qualification ran on a different exact source tree.")
    code = _decode(evidence["runtime-code.json"])
    if (type(code) is not dict or set(code) !=
            {"schema", "source_commit", "audiocraft_revision", "platform", "python", "files"}
            or code["schema"] != "resonance.musicgen-code/1"
            or code["source_commit"] != source_commit or code["audiocraft_revision"] != REVISION
            or code["platform"] != "win_amd64" or code["python"] != "3.11.18"):
        raise ValueError("The code receipt does not describe the qualified Windows profile.")
    total = _rows(code["files"], maximum=MAX_CODE, count=model_manifest.MAX_MODEL_FILES - 32)
    if not {"runtime/python.exe", PROFILE, "windows-runtime-provenance.json"} <= set(code["files"]):
        raise ValueError("The complete interpreter and inference profile are required.")
    before = _json_line(evidence["code-before-assets.txt"], "status", "CODE_CAPTURED_BEFORE_ASSETS")
    after = _json_line(evidence["code-after-render.txt"], "status", "CODE_UNCHANGED")
    code_hash = _hash(evidence["runtime-code.json"])
    if (before.get("receipt_sha256") != code_hash or before.get("files") != len(code["files"])
            or before.get("bytes") != total or before.get("actual_musicgen_inference") != "NOT_RUN"
            or after.get("receipt_sha256") != code_hash or after.get("source_commit") != source_commit
            or after.get("checked_code_files") != len(code["files"])
            or after.get("checked_code_bytes") != total
            or after.get("native_acceptance") != "SEPARATE_RECEIPT_REQUIRED"):
        raise ValueError("The before-assets and after-render code receipts disagree.")
    profile = _json_line(evidence["inference-profile.txt"], "status", "INFERENCE_PROFILE_VERIFIED")
    if (profile.get("source_revision") != REVISION or profile.get("source_package_tree") != PACKAGE_TREE
            or profile.get("verified_original_package_files") != 135
            or profile.get("distribution") != {"name": "carr-audiocraft-inference", "version": VERSION}
            or profile.get("omitted_upstream_requirements") != ["pesq"]
            or profile.get("pesq_distribution") != "ABSENT" or profile.get("pesq_import_spec") != "ABSENT"):
        raise ValueError("The real inference-only import admission is missing.")
    imports = _json_line(evidence["real-worker-import.txt"], "stage", "audited_real_framework_imports")
    _json_line(evidence["real-worker-import.txt"], "stage", "runtime_inventory_preflight")
    required_versions = {"torch": "2.1.0+cpu", "torchaudio": "2.1.0+cpu",
        "torchvision": "0.16.0+cpu", "xformers": "0.0.22.post7", "av": "11.0.0",
        "numpy": "1.26.4", "transformers": "4.33.3"}
    if (imports.get("python") != "3.11.18" or imports.get("attention_backend") != "torch"
            or type(imports.get("versions")) is not dict
            or any(imports["versions"].get(k) != v for k, v in required_versions.items())):
        raise ValueError("The unchanged worker did not import the exact native profile.")
    native = _decode(evidence["actual-windows-inference.json"])
    required = {"status": "PASS", "actual_musicgen_inference": "PASS", "windows_inference": "PASS",
        "duration_seconds": 2, "frames": 96000, "sample_rate": 48000, "device": "cpu",
        "source_revision": REVISION, "model_revision": MODEL, "text_encoder_revision": T5,
        "code_sha256": source_hashes}
    if type(native) is not dict or any(native.get(k) != v for k, v in required.items()):
        raise ValueError("Actual Windows inference on this exact source is required.")
    if (type(native.get("peak_pcm16")) is not int or not 0 < native["peak_pcm16"] < 32768
            or type(native.get("inventory")) is not dict):
        raise ValueError("Actual nonzero unclipped PCM and complete inventory are required.")
    for name in ("integrated_lufs", "true_peak_dbfs", "loudness_range_lu"):
        if type(native.get(name)) not in (int, float) or not math.isfinite(native[name]):
            raise ValueError("The actual native loudness observations are incomplete.")
    if native["true_peak_dbfs"] >= 0:
        raise ValueError("The actual native audio exceeds the measured peak ceiling.")
    _digest(native.get("audio_sha256"))
    _digest(native["inventory"].get("manifest_sha256"))
    provenance = _decode(evidence["runtime-provenance.json"])
    if (provenance.get("schema") != "carr-musicgen-windows-runtime/1"
            or provenance.get("source_commit") != source_commit
            or provenance.get("upstream_source") != REVISION
            or provenance.get("sdk", {}).get("profile") != "source-msvc"
            or provenance["sdk"].get("source_commit") != source_commit
            or code["files"]["windows-runtime-provenance.json"] != _row(evidence["runtime-provenance.json"])):
        raise ValueError("A source-bound native runtime preparation receipt is required.")
    sdk = _decode(evidence["source-sdk.json"])
    if (sdk.get("builder", {}).get("source_commit") != source_commit
            or sdk["builder"].get("source_tree") != source_tree
            or provenance["sdk"].get("manifest_sha256") != _hash(evidence["source-sdk.json"])
            or code["files"].get("notices/ffmpeg6-sdk/ffmpeg6-msvc-sdk.json") != _row(evidence["source-sdk.json"])):
        raise ValueError("The retained FFmpeg source SDK belongs to another build.")
    before_policy = _decode(evidence["firewall-before.json"])
    active = _decode(evidence["firewall-active.json"])
    cleanup = _decode(evidence["firewall-cleanup.json"])
    profiles = before_policy.get("profiles")
    rules = active.get("rules")
    if (type(profiles) is not list or len(profiles) != 3
            or {p.get("Name") for p in profiles} != {"Domain", "Private", "Public"}
            or any(p.get("Enabled") not in ("True", "False") for p in profiles)
            or active.get("status") != "ACTIVE" or active.get("profiles_enabled") is not True
            or type(rules) is not list or len(rules) != 5
            or len({r.get("name") for r in rules}) != 5
            or any(type(r.get("program")) is not str or r.get("enabled") is not True for r in rules)
            or {PureWindowsPath(r["program"]).name.lower() for r in rules} !=
                {"python.exe", "pythonw.exe", "ffmpeg.exe", "ffprobe.exe", "ffplay.exe"}
            or any(not PureWindowsPath(r["program"]).is_absolute() or r["program"].startswith("\\\\") for r in rules)
            or cleanup.get("status") != "PASS" or cleanup.get("failures") != []
            or cleanup.get("observed_after") != rules
            or sorted(cleanup.get("restored", []), key=lambda p: p["Name"]) != sorted(profiles, key=lambda p: p["Name"])):
        raise ValueError("The observed native isolation or owned cleanup did not complete.")
    counts = {}
    for name, minimum in SOURCE_CONTRACTS.items():
        text = evidence[name].decode("utf-8-sig")
        matches = re.findall(r"(?m)^Ran (\d+) tests? in [^\r\n]+", text)
        if (len(matches) != 1 or int(matches[0]) < minimum
                or re.search(r"(?m)^OK\r?$", text) is None
                or re.search(r"(?m)^(FAILED|OK \(skipped=)|\bskipped=\d", text)):
            raise ValueError("The required source contract gate is incomplete: " + name)
        counts[name] = int(matches[0])
    return {"code": code, "native": native, "provenance": provenance, "sdk": sdk,
            "source_contract_tests": counts}


def _setup(git, commit):
    listing, selected = git.files(commit), {}
    for relative, expected in SETUP_BLOBS.items():
        path = "carr-library/packaging/" + relative
        if listing.get(path) != {"mode": "100644", "git_blob": expected}:
            raise ValueError("The explicitly reviewed setup source graph changed.")
        raw = git.blob(expected)
        destination = relative if relative.endswith(".cmd") else "tools/" + relative
        selected[destination] = raw
    selected["START_UK.txt"] = selected["tools/musicgen-setup/START_UK.txt"]
    raw = selected["tools/musicgen-setup/source-lock.json"]
    if _hash(raw) != LOCK_HASH:
        raise ValueError("The reviewed six-asset source lock changed.")
    native_raw = selected.get("tools/musicgen-setup/native-acquisitions.json")
    if native_raw is None:
        raise ValueError("The reviewed explicit native acquisition source lock is missing.")
    selected["native-acquisitions.json"] = native_raw
    return selected, _decode(raw), native_raw


def _profile(raw):
    profile = _decode(raw)
    if (profile.get("schema") != "resonance.audiocraft-inference-profile/1"
            or profile.get("source_revision") != REVISION
            or profile.get("source_package_tree") != PACKAGE_TREE
            or profile.get("distribution") != {"name": "carr-audiocraft-inference", "version": VERSION}
            or profile.get("omitted_requirements") != ["pesq"]
            or profile.get("package_source_modified") is not False):
        raise ValueError("The installed inference profile changed.")
    return profile


def _runtime_admission(root, records, lock, cancelled):
    files = records["code"]["files"]
    assets = {r["destination"]: r for r in lock["assets"]}
    refs = "hf-cache/hub/models--t5-base/refs/main"
    version = "hf-cache/hub/version.txt"
    additions = set(assets) | {refs, version, "local-model.json"}
    if (set(files) & (additions - {version})
            or any(not p.startswith(("runtime/", "notices/")) and p not in {
                "qualification-constraints.txt", "windows-build-recipe.json",
                "python-provenance.json", "windows-runtime-provenance.json", version} for p in files)):
        raise ValueError("The code receipt includes model payloads or unsupported roots.")
    if _inventory(root, cancelled) != set(files) | additions:
        raise ValueError("The current runtime has missing or unlisted files after rendering.")
    manifest_raw = _read(root / "local-model.json")
    manifest = _decode(manifest_raw)
    expected = {p: r["sha256"] for p, r in files.items()}
    expected.update({p: r["sha256"] for p, r in assets.items()})
    expected.update({refs: _hash(T5.encode("ascii")), version: _hash(b"1")})
    if (manifest.get("engine") != "musicgen" or manifest.get("revision") != MODEL
            or manifest.get("files") != expected
            or _hash(manifest_raw) != records["native"]["inventory"]["manifest_sha256"]
            or records["native"]["inventory"].get("files") != len(expected)):
        raise ValueError("The actual native inventory does not bind this complete runtime.")
    expected_bytes = sum(r["bytes"] for r in files.values())
    expected_bytes += sum(r["bytes"] for p, r in assets.items() if p not in files)
    expected_bytes += sum(len(raw) for p, raw in ((refs, T5.encode("ascii")), (version, b"1")) if p not in files)
    if records["native"]["inventory"].get("bytes") != expected_bytes:
        raise ValueError("The actual native inventory byte count differs.")
    # Models are not copied. Their qualified manifest and present sizes are
    # retained; code bytes are held and rehashed during the separate copy.
    for name, row in assets.items():
        info = plain(root / name)
        if info.st_nlink != 1 or info.st_size != row["bytes"]:
            raise ValueError("A separately qualified model asset is missing or changed in size.")
    if _read(root / refs, 128) != T5.encode("ascii") or _read(root / version, 8) != b"1":
        raise ValueError("The qualified tokenizer cache metadata changed.")
    raw = _read(root / PROFILE, MIB)
    if _row(raw) != files[PROFILE]:
        raise ValueError("The original installed profile differs from the code receipt.")
    _profile(raw)
    return manifest_raw


def _source_sdk(root, git, source_commit, source_listing, records):
    helper = SOURCE / "scripts/build_ffmpeg6_msvc_sdk.py"
    for name in ("build_ffmpeg6_msvc_sdk.py", "ffmpeg6-msvc-source.json"):
        raw = _read(SOURCE / "scripts" / name, MAX_BLOB)
        expected = source_listing["carr-library/scripts/" + name]["git_blob"]
        if hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest() != expected:
            raise ValueError("The read-only SDK verifier or source lock differs from the qualified build source.")
    spec = importlib.util.spec_from_file_location("_musicgen_companion_source_sdk", helper)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    _, report = module.verify_sdk(root / "notices/ffmpeg6-sdk",
        expected_manifest_sha256=records["provenance"]["sdk"]["manifest_sha256"])
    if report != records["sdk"]:
        raise ValueError("The retained source SDK receipt differs from actual retained bytes.")
    if records["provenance"]["recipe_sha256"] != _hash(git.blob(
            source_listing["carr-library/scripts/musicgen-windows-build.json"]["git_blob"])):
        raise ValueError("The runtime build recipe differs from its exact source.")
    for name in ("repack_audiocraft_inference.py", "prepare_musicgen_windows_runtime.py"):
        if "carr-library/scripts/" + name not in source_listing:
            raise ValueError("The exact first-party native build sources are incomplete.")


def distribution_notices(code_root, files, installed_versions):
    """Index actual metadata/notices; this is evidence, never a rights decision."""
    base = "runtime/Lib/site-packages/"
    result = []
    for name in sorted(files):
        if not name.startswith(base):
            continue
        relative = name[len(base):].split("/")
        # importlib.metadata.distributions() enumerates direct site-packages
        # distributions, not metadata bundled inside pip/setuptools vendors.
        if len(relative) != 2 or not relative[0].endswith(".dist-info") or relative[1] != "METADATA":
            continue
        prefix = name[:-len("METADATA")]
        # Core metadata is UTF-8. Parse decoded text so non-ASCII license
        # fields remain lossless strings; compat32 BytesParser returns Header
        # objects for these fields. Original METADATA bytes stay inventoried.
        metadata = Parser().parsestr(_read(code_root / name, MIB).decode("utf-8"))
        distribution, version = metadata.get("Name"), metadata.get("Version")
        if not distribution or not version:
            raise ValueError("An installed distribution has incomplete identity metadata.")
        notices = [p for p in files if p.startswith(prefix) and
                   any(word in Path(p).name.casefold() for word in ("license", "copying", "notice"))]
        result.append({"name": distribution, "version": version, "metadata": name,
            "license_fields": metadata.get_all("License", []),
            "license_expressions": metadata.get_all("License-Expression", []),
            "declared_license_files": metadata.get_all("License-File", []),
            "retained_notices": {p: files[p] for p in sorted(notices)},
            "notice_coverage": "RETAINED" if notices else "REVIEW_REQUIRED"})
    normalize = lambda value: re.sub(r"[-_.]+", "-", value).lower()
    actual = {normalize(r["name"]): r["version"] for r in result}
    if (len(actual) != len(result) or type(installed_versions) is not dict
            or actual != {normalize(k): v for k, v in installed_versions.items()}):
        raise ValueError("The retained distribution inventory differs from the actual native interpreter.")
    if {"pesq", "audiocraft"} & set(actual):
        raise ValueError("The omitted training dependency or full upstream distribution is present.")
    return {"schema": "resonance.musicgen-notice-inventory/1", "distributions": result,
            "rights_review": "SEPARATE_REVIEW_REQUIRED"}


def _manifest_shape(report):
    keys = {"schema", "source_commit", "source_tree", "setup_commit", "setup_tree",
        "source_hashes", "code_receipt_sha256", "native_receipt_sha256", "source_archive",
        "assembler", "source_contract_tests", "native_acquisitions", "boundaries", "files"}
    if type(report) is not dict or set(report) != keys or report["schema"] != SCHEMA:
        raise ValueError("Unsupported companion manifest shape.")
    for key in ("source_commit", "source_tree", "setup_commit", "setup_tree"):
        _object(report[key])
    if report["boundaries"] != BOUNDARIES or set(report["source_hashes"]) != set(FIRST_PARTY):
        raise ValueError("The companion scope or first-party identity is incomplete.")
    for value in report["source_hashes"].values():
        _digest(value)
    _digest(report["code_receipt_sha256"])
    _digest(report["native_receipt_sha256"])
    native = report["native_acquisitions"]
    if (type(native) is not dict or set(native) != {
            "sha256", "distributions", "deferred_files", "deferred_bytes"}
            or type(native["deferred_files"]) is not int or not 1 <= native["deferred_files"] <= 16
            or type(native["deferred_bytes"]) is not int or not 1 <= native["deferred_bytes"] <= 256 * MIB
            or type(native["distributions"]) is not list or len(native["distributions"]) != 3):
        raise ValueError("The explicit native acquisition envelope identity is incomplete.")
    _digest(native["sha256"])
    total = _rows(report["files"])
    if MANIFEST in report["files"]:
        raise ValueError("A manifest cannot inventory itself.")
    return total


def verify_companion(path, *, expected_manifest_sha256=None, cancelled=lambda: False):
    """Verify a complete local envelope without executing its code or models.

    Returns (ordinary Path, manifest). This proves byte consistency with the
    optional expected seal; it does not grant redistribution rights or replace
    independent review of the native receipts and resolved dependency notices.
    """
    root = checked_directory(model_manifest.local_path(path))
    raw = _read(root / MANIFEST)
    if expected_manifest_sha256 is not None and _hash(raw) != _digest(expected_manifest_sha256):
        raise ValueError("The companion seal differs from the selected exact package.")
    report = _decode(raw)
    _manifest_shape(report)
    files = report["files"]
    if _inventory(root, cancelled) != set(files) | {MANIFEST}:
        raise ValueError("The companion has missing or unlisted files.")
    for name, row in sorted(files.items()):
        _cancel(cancelled)
        digest, size = model_manifest._digest_snapshot(root / name, cancelled=cancelled,
            max_bytes=row["bytes"], expected_root=root, require_unlinked=True)
        if row != {"bytes": size, "sha256": digest}:
            raise ValueError("A sealed companion payload changed: " + name)
    evidence = {name: _read(root / "qualification" / name) for name in REQUIRED_EVIDENCE}
    admitted = validate_receipts(evidence, source_commit=report["source_commit"],
        source_tree=report["source_tree"], source_hashes=report["source_hashes"])
    if (report["code_receipt_sha256"] != _hash(evidence["runtime-code.json"])
            or report["native_receipt_sha256"] != _hash(evidence["actual-windows-inference.json"])
            or report["source_contract_tests"] != admitted["source_contract_tests"]
            or _read(root / "runtime-code.json") != evidence["runtime-code.json"]):
        raise ValueError("The envelope and its original qualification receipts disagree.")
    native_raw = _read(root / "native-acquisitions.json", MIB)
    if native_raw != _read(root / "tools/musicgen-setup/native-acquisitions.json", MIB):
        raise ValueError("The explicit acquisition marker differs from its sealed setup lock.")
    acquisition = _native_plan(native_raw, admitted["code"]["files"])
    if report["native_acquisitions"] != acquisition["receipt"]:
        raise ValueError("The envelope differs from its explicit native acquisition profile.")
    expected_code = {"code/" + p: r for p, r in admitted["code"]["files"].items()
                     if p not in acquisition["deferred"]}
    fixed = {"runtime-code.json", "native-acquisitions.json", "START_UK.txt",
        "qualification/qualified-local-model.json", "qualification/distribution-notices.json",
        "source-build/package_musicgen_companion.py", "source-build/assembly-inputs.json",
        "source-build/Resonance-source-" + report["source_commit"] + ".tar"}
    fixed.update(relative if relative.endswith(".cmd") else "tools/" + relative for relative in SETUP_BLOBS)
    fixed.update("qualification/" + name for name in REQUIRED_EVIDENCE)
    optional = {"qualification/" + name for name in OPTIONAL_EVIDENCE}
    if set(files) - optional != set(expected_code) | fixed:
        raise ValueError("The envelope contains unsupported payload roots or missing required files.")
    if {p: r for p, r in files.items() if p.startswith("code/")} != expected_code:
        raise ValueError("The delivered code differs from the original inventory minus its explicit native members.")
    lock_raw = _read(root / "tools/musicgen-setup/source-lock.json")
    if _hash(lock_raw) != LOCK_HASH:
        raise ValueError("The sealed setup source lock changed.")
    lock = _decode(lock_raw)
    forbidden = {r["destination"] for r in lock["assets"]} | {"local-model.json"}
    if forbidden & set(admitted["code"]["files"]):
        raise ValueError("Model weights cannot be included in this code companion.")
    original_manifest_raw = _read(root / "qualification/qualified-local-model.json")
    original_manifest = _decode(original_manifest_raw)
    expected_runtime = {p: r["sha256"] for p, r in admitted["code"]["files"].items()}
    expected_runtime.update({r["destination"]: r["sha256"] for r in lock["assets"]})
    expected_runtime.update({"hf-cache/hub/models--t5-base/refs/main": _hash(T5.encode("ascii")),
                             "hf-cache/hub/version.txt": _hash(b"1")})
    if (_hash(original_manifest_raw) != admitted["native"]["inventory"]["manifest_sha256"]
            or original_manifest.get("engine") != "musicgen" or original_manifest.get("revision") != MODEL
            or original_manifest.get("files") != expected_runtime):
        raise ValueError("The retained original model manifest differs from the native receipt.")
    _profile(_read(root / "code" / PROFILE, MIB))
    _native_metadata(root / "code", admitted["code"]["files"], acquisition)
    for relative, blob in SETUP_BLOBS.items():
        name = relative if relative.endswith(".cmd") else "tools/" + relative
        data = _read(root / name, MAX_BLOB)
        if hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest() != blob:
            raise ValueError("A sealed setup helper or original notice is not the reviewed Git blob.")
    if _read(root / "START_UK.txt") != _read(root / "tools/musicgen-setup/START_UK.txt"):
        raise ValueError("The opening guide differs from the reviewed setup guide.")
    archive = report["source_archive"]
    if (type(archive) is not dict or set(archive) != {"path", "bytes", "sha256", "files", "source_bytes"}
            or archive["path"] != "source-build/Resonance-source-" + report["source_commit"] + ".tar"
            or files.get(archive["path"]) != {"bytes": archive["bytes"], "sha256": archive["sha256"]}
            or type(archive["files"]) is not int or not 1 <= archive["files"] <= 10000
            or type(archive["source_bytes"]) is not int or not 0 < archive["source_bytes"] <= MAX_SOURCE):
        raise ValueError("The exact native-build source archive is missing.")
    assembler = report["assembler"]
    if (type(assembler) is not dict or set(assembler) != {"path", "sha256"}
            or assembler["path"] != "source-build/package_musicgen_companion.py"
            or files.get(assembler["path"], {}).get("sha256") != assembler["sha256"]):
        raise ValueError("The outer assembly source is missing.")
    notice = _decode(_read(root / "qualification/distribution-notices.json"))
    actual_notice = distribution_notices(root / "code", admitted["code"]["files"],
                                         admitted["native"].get("installed_versions"))
    if notice != actual_notice:
        raise ValueError("The retained dependency notice index changed.")
    return root, report


def _output(path, inputs):
    path = Path(path)
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("Use an absolute fresh output without parent traversal.")
    path = model_manifest.local_path(path, must_exist=False)
    if path.name != "MusicGen-CPU":
        raise ValueError("Use MusicGen-CPU as the new companion directory name.")
    checked_directory(path.parent)
    if os.path.lexists(path):
        raise FileExistsError("The companion destination already exists.")
    if any(path.is_relative_to(item) or item.is_relative_to(path) for item in inputs):
        raise ValueError("Keep the companion separate from its source, runtime and evidence.")
    return path


def assemble(*, runtime, evidence, source_root, source_commit, setup_commit, output,
             cancelled=lambda: False):
    _cancel(cancelled)
    runtime = checked_directory(model_manifest.local_path(runtime))
    evidence_path = checked_directory(model_manifest.local_path(evidence))
    source = checked_directory(model_manifest.local_path(source_root))
    output = _output(output, (runtime, evidence_path, source))
    git = GitSource(source, cancelled=cancelled)
    source_tree, setup_tree = git.tree(source_commit), git.tree(setup_commit)
    listing = git.files(source_commit)
    source_hashes = {name: _hash(git.blob(listing["carr-library/src/carr_library/" + name]["git_blob"]))
                     for name in FIRST_PARTY}
    setup_files, lock, native_raw = _setup(git, setup_commit)
    raw_evidence = _read_evidence(evidence_path)
    records = validate_receipts(raw_evidence, source_commit=source_commit,
        source_tree=source_tree, source_hashes=source_hashes)
    manifest_raw = _runtime_admission(runtime, records, lock, cancelled)
    _source_sdk(runtime, git, source_commit, listing, records)
    code = records["code"]["files"]
    qualified_total = _rows(code, maximum=MAX_CODE, count=model_manifest.MAX_MODEL_FILES - 32)
    acquisition = _native_plan(native_raw, code)
    _native_metadata(runtime, code, acquisition)
    _verify_deferred_originals(runtime, acquisition, cancelled)
    delivered_code = {name: row for name, row in code.items() if name not in acquisition["deferred"]}
    total = _rows(delivered_code, maximum=MAX_CODE, count=model_manifest.MAX_MODEL_FILES - 32)
    if shutil.disk_usage(output.parent).free < total + MAX_SOURCE + MAX_EVIDENCE + 512 * MIB:
        raise OSError("Insufficient free space for an independent code companion and publication reserve.")
    # All input admission precedes any metadata or output-stage writes.
    with tempfile.TemporaryDirectory(prefix=".musicgen-companion-", dir=output.parent) as temporary:
        stage = Path(temporary) / "MusicGen-CPU"
        stage.mkdir(mode=0o700)
        payload = {}
        archive_relative = "source-build/Resonance-source-" + source_commit + ".tar"
        archive_path = stage / archive_relative
        archive_path.parent.mkdir()
        archive = git.archive(source_commit, archive_path, listing)
        payload[archive_relative] = {k: archive[k] for k in ("bytes", "sha256")}
        for name, row in sorted(delivered_code.items()):
            _copy(runtime / name, stage / "code" / name, row, cancelled)
            payload["code/" + name] = dict(row)
        selected = dict(setup_files)
        selected["runtime-code.json"] = raw_evidence["runtime-code.json"]
        selected.update({"qualification/" + name: raw for name, raw in raw_evidence.items()})
        selected["qualification/qualified-local-model.json"] = manifest_raw
        selected["qualification/distribution-notices.json"] = _json(
            distribution_notices(stage / "code", code, records["native"].get("installed_versions")))
        selected["source-build/package_musicgen_companion.py"] = _read(Path(__file__).absolute(), MAX_BLOB)
        selected["source-build/assembly-inputs.json"] = _json({
            "schema": "resonance.musicgen-assembly-inputs/1", "source_commit": source_commit,
            "source_tree": source_tree, "setup_commit": setup_commit, "setup_tree": setup_tree,
            "native_preparation": "carr-library/scripts/prepare_musicgen_windows_runtime.py",
            "native_recipe": "carr-library/scripts/musicgen-windows-build.json",
            "source_sdk": "carr-library/scripts/build_ffmpeg6_msvc_sdk.py",
            "qualification": "carr-library/scripts/musicgen_qualification.py",
            "models_and_generated_audio_included": False})
        for name, data in selected.items():
            _cancel(cancelled)
            if name in payload:
                raise ValueError("An outer envelope path collides with the qualified payload.")
            _write(stage / name, data)
            payload[name] = _row(data)
        report = {"schema": SCHEMA, "source_commit": source_commit, "source_tree": source_tree,
            "setup_commit": setup_commit, "setup_tree": setup_tree, "source_hashes": source_hashes,
            "code_receipt_sha256": _hash(raw_evidence["runtime-code.json"]),
            "native_receipt_sha256": _hash(raw_evidence["actual-windows-inference.json"]),
            "source_archive": {"path": archive_relative, **archive},
            "assembler": {"path": "source-build/package_musicgen_companion.py",
                          "sha256": payload["source-build/package_musicgen_companion.py"]["sha256"]},
            "source_contract_tests": records["source_contract_tests"],
            "native_acquisitions": acquisition["receipt"],
            "boundaries": dict(BOUNDARIES), "files": payload}
        _manifest_shape(report)
        manifest_bytes = _json(report)
        if len(manifest_bytes) > 16 * MIB:
            raise ValueError("The complete outer manifest exceeds its byte allowance.")
        _write(stage / MANIFEST, manifest_bytes)
        seal = _hash(manifest_bytes)
        verify_companion(stage, expected_manifest_sha256=seal, cancelled=cancelled)
        # No raw input is silently rewritten and no existing destination replaced.
        _cancel(cancelled)
        publish_directory_no_replace(stage, output)
    return {"status": "LOCAL_COMPANION_ASSEMBLED", "path": str(output),
        "manifest_sha256": seal, "source_commit": source_commit, "source_tree": source_tree,
        "setup_commit": setup_commit, "payload_files": len(payload),
        "payload_bytes": sum(r["bytes"] for r in payload.values()),
        "total_files": len(payload) + 1,
        "total_bytes": sum(r["bytes"] for r in payload.values()) + len(manifest_bytes),
        "code_files": len(delivered_code), "code_bytes": total,
        "qualified_code_files": len(code), "qualified_code_bytes": qualified_total,
        "native_acquisitions": acquisition["receipt"], "source_archive": report["source_archive"],
        "native_receipt_sha256": report["native_receipt_sha256"],
        "redistribution_rights": "SEPARATE_REVIEW_REQUIRED", "models_included": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("runtime", "evidence", "source-root", "output", "verify"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--source-commit")
    parser.add_argument("--setup-commit")
    parser.add_argument("--manifest-sha256")
    args = parser.parse_args(argv)
    if args.verify is not None:
        if any(getattr(args, k) is not None for k in
               ("runtime", "evidence", "source_root", "source_commit", "setup_commit", "output")):
            parser.error("Verification takes only --verify and optional --manifest-sha256.")
        root, report = verify_companion(args.verify, expected_manifest_sha256=args.manifest_sha256)
        raw = _read(root / MANIFEST)
        result = {"status": "COMPLETE_ENVELOPE_VERIFIED", "manifest_sha256": _hash(raw),
            "source_commit": report["source_commit"], "setup_commit": report["setup_commit"],
            "payload_files": len(report["files"]), "payload_bytes": sum(r["bytes"] for r in report["files"].values()),
            "total_files": len(report["files"]) + 1,
            "total_bytes": sum(r["bytes"] for r in report["files"].values()) + len(raw),
            "native_acquisitions": report["native_acquisitions"],
            "redistribution_rights": "SEPARATE_REVIEW_REQUIRED"}
    else:
        if args.manifest_sha256 is not None or any(getattr(args, k) is None for k in
                ("runtime", "evidence", "source_root", "source_commit", "setup_commit", "output")):
            parser.error("Assembly requires runtime, evidence, source root/commit, setup commit and fresh output.")
        result = assemble(runtime=args.runtime, evidence=args.evidence, source_root=args.source_root,
            source_commit=args.source_commit, setup_commit=args.setup_commit, output=args.output)
    print(json.dumps(result, sort_keys=True, allow_nan=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
