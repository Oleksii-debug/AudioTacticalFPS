#!/usr/bin/env python3
"""Build an explicit AudioCraft inference profile from exact upstream Git bytes.

This tool never executes upstream setup.py, installs dependencies, downloads
models, or changes the MusicGen worker. Its differently named wheel preserves
the entire pinned audiocraft package and original MIT notice. The sole omitted
upstream requirement is PESQ, which belongs to deferred training metrics.
Actual worker import and inference without PESQ require separate native gates.
"""
from __future__ import annotations

import argparse
import ast
import base64
import csv
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import unicodedata
import zipfile


UPSTREAM_REVISION = "896ec7c47f5e5d1e5aa1e4b260c4405328bf009d"
UPSTREAM_VERSION = "1.4.0a2"
DISTRIBUTION_NAME = "carr-audiocraft-inference"
DISTRIBUTION_VERSION = "1.4.0a2+resonance.896ec7c47f5e"
DIST_INFO = f"carr_audiocraft_inference-{DISTRIBUTION_VERSION}.dist-info"
WHEEL_FILENAME = f"carr_audiocraft_inference-{DISTRIBUTION_VERSION}-py3-none-any.whl"
PROFILE_FILENAME = "carr-inference-profile.json"
MAX_PACKAGE_FILES = 512
MAX_BLOB_BYTES = 2 * 1024 * 1024
MAX_TOTAL_BYTES = 16 * 1024 * 1024
_OBJECT = re.compile(r"[0-9a-f]{40}\Z")
_DEVICE = re.compile(r"(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?\Z", re.I)


def _git(source, *arguments, allow_absent=False):
    executable = shutil.which("git")
    if executable is None:
        raise ValueError("Git is required to read the exact committed source.")
    environment = dict(os.environ)
    environment.update(GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1",
                       GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                       GIT_NO_REPLACE_OBJECTS="1")
    result = subprocess.run([executable, "--no-replace-objects", "-C", str(source), *arguments],
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, env=environment, timeout=30, check=False)
    if result.returncode not in ((0, 1) if allow_absent else (0,)):
        raise ValueError("Cannot read the required immutable upstream Git object.")
    if len(result.stdout) > MAX_TOTAL_BYTES or len(result.stderr) > 64 * 1024:
        raise ValueError("Git output exceeds the bounded source inventory.")
    return result.stdout


def _object(value):
    text = value.decode("ascii").strip()
    if not _OBJECT.fullmatch(text):
        raise ValueError("An exact SHA-1 Git object identity is required.")
    return text


def _blob(source, identity):
    if not _OBJECT.fullmatch(identity):
        raise ValueError("Invalid source blob identity.")
    size = int(_git(source, "cat-file", "-s", identity))
    if not 0 <= size <= MAX_BLOB_BYTES:
        raise ValueError("A source blob exceeds the review boundary.")
    data = _git(source, "cat-file", "blob", identity)
    actual = hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest()
    if len(data) != size or actual != identity:
        raise ValueError("Committed source bytes do not match their Git blob.")
    return data


def _path(name):
    parts = name.split("/")
    if (not name or PurePosixPath(name).is_absolute() or any(character in name for character in '\\:<>"|?*')
            or any(ord(character) < 32 or ord(character) == 127 for character in name)
            or any(part in ("", ".", "..") or part.endswith((" ", "."))
                   or _DEVICE.fullmatch(part) for part in parts)):
        raise ValueError("The upstream package contains a nonportable archive path.")
    return unicodedata.normalize("NFC", name).casefold()


def _requirements(text):
    requirements = [line.split("#", 1)[0].strip() for line in text.splitlines()]
    requirements = [line for line in requirements if line]
    if requirements.count("pesq") != 1:
        raise ValueError("The reviewed requirements must contain exactly one literal PESQ entry.")
    selected = [line for line in requirements if line != "pesq"]
    if any(not re.fullmatch(r"[A-Za-z0-9_.<>=!, -]+", line) for line in selected):
        raise ValueError("The pinned dependency syntax changed; review the profile again.")
    return selected


def _version(data):
    values = []
    for node in ast.parse(data.decode("utf-8")).body:
        if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name)
                and target.id == "__version__" for target in node.targets):
            values.append(ast.literal_eval(node.value))
    if values != [UPSTREAM_VERSION]:
        raise ValueError("The pinned upstream package version changed.")


def _source(source):
    source = source.resolve(strict=True)
    if not source.is_dir() or _object(_git(source, "rev-parse", "--verify", "HEAD")) != UPSTREAM_REVISION:
        raise ValueError("Select a checkout at the exact reviewed AudioCraft revision.")
    # A partial checkout could fetch objects while a supposedly local repack
    # reads them. Require locally available objects and disable replacement refs.
    if _git(source, "config", "--local", "--get", "extensions.partialClone", allow_absent=True).strip():
        raise ValueError("Use a complete local upstream object inventory.")
    promisor = _git(source, "config", "--local", "--get-regexp",
                    r"^remote\..*\.promisor$", allow_absent=True)
    if any(line.rsplit(None, 1)[-1].lower() == b"true" for line in promisor.splitlines()):
        raise ValueError("Promisor remotes are not accepted for a local repack.")
    tree = _object(_git(source, "rev-parse", UPSTREAM_REVISION + ":audiocraft"))
    listing = _git(source, "ls-tree", "-r", "-z", "--full-tree", UPSTREAM_REVISION, "--", "audiocraft/")
    files, blobs, portable = {}, {}, set()
    total = 0
    for item in listing.split(b"\0"):
        if not item:
            continue
        header, raw_name = item.split(b"\t", 1)
        mode, kind, raw_identity = header.split(b" ")
        name = raw_name.decode("utf-8")
        identity = _object(raw_identity)
        key = _path(name)
        if (mode not in (b"100644", b"100755") or kind != b"blob"
                or not name.startswith("audiocraft/") or key in portable):
            raise ValueError("The exact package must contain unique regular source files.")
        portable.add(key)
        data = _blob(source, identity)
        total += len(data)
        if len(files) >= MAX_PACKAGE_FILES or total > MAX_TOTAL_BYTES:
            raise ValueError("The source package exceeds the review boundary.")
        files[name], blobs[name] = data, identity
    if "audiocraft/__init__.py" not in files or "audiocraft/models/musicgen.py" not in files:
        raise ValueError("The reviewed MusicGen source package is incomplete.")
    _version(files["audiocraft/__init__.py"])
    extras = {}
    for name in ("LICENSE", "requirements.txt", "setup.py"):
        identity = _object(_git(source, "rev-parse", UPSTREAM_REVISION + ":" + name))
        extras[name] = {"data": _blob(source, identity), "git_blob": identity}
    return source, tree, files, blobs, extras


def _output(path, source):
    path = path.absolute()
    if path.name != WHEEL_FILENAME:
        raise ValueError("Use the exact inference profile wheel filename.")
    for parent in (path.parent, *path.parent.parents):
        info = parent.lstat()
        if (not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)):
            raise ValueError("Use an existing ordinary output directory without links.")
    if path.parent.resolve().is_relative_to(source):
        raise ValueError("Keep the output wheel outside the upstream source checkout.")
    if path.exists() or path.is_symlink():
        raise FileExistsError("The output wheel already exists; it will not be replaced.")
    return path


def _member(archive, name, data):
    information = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    information.create_system = 3
    information.external_attr = (stat.S_IFREG | 0o644) << 16
    information.compress_type = zipfile.ZIP_DEFLATED
    archive.writestr(information, data, compresslevel=9)


def build_wheel(source, output):
    source, tree, files, blobs, extras = _source(Path(source))
    output = _output(Path(output), source)
    original_requirements = extras["requirements.txt"]["data"].decode("utf-8")
    requirements = _requirements(original_requirements)
    license_path = DIST_INFO + "/licenses/LICENSE"
    profile = {
        "schema": "resonance.audiocraft-inference-profile/1",
        "source_revision": UPSTREAM_REVISION,
        "source_package_tree": tree,
        "distribution": {"name": DISTRIBUTION_NAME, "version": DISTRIBUTION_VERSION},
        "upstream_distribution": {"name": "audiocraft", "version": UPSTREAM_VERSION},
        "scope": "MusicGen inference; training and PESQ metric entrypoints are outside this profile.",
        "original_requirements": original_requirements,
        "declared_requirements": requirements,
        "omitted_requirements": ["pesq"],
        "package_files": {name: hashlib.sha256(data).hexdigest() for name, data in sorted(files.items())},
        "package_git_blobs": dict(sorted(blobs.items())),
        "license": {"source_path": "LICENSE", "wheel_path": license_path,
                    "sha256": hashlib.sha256(extras["LICENSE"]["data"]).hexdigest(),
                    "git_blob": extras["LICENSE"]["git_blob"]},
        "original_setup_git_blob": extras["setup.py"]["git_blob"],
        "original_requirements_git_blob": extras["requirements.txt"]["git_blob"],
        "package_source_modified": False,
        "models_or_native_runtime_included": False,
        "actual_inference_by_repacker": "NOT_RUN",
    }
    payload = dict(files)
    payload[license_path] = extras["LICENSE"]["data"]
    payload[DIST_INFO + "/original-requirements.txt"] = extras["requirements.txt"]["data"]
    payload[DIST_INFO + "/" + PROFILE_FILENAME] = (json.dumps(profile, sort_keys=True,
        ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    metadata = ["Metadata-Version: 2.1", "Name: " + DISTRIBUTION_NAME,
                "Version: " + DISTRIBUTION_VERSION,
                "Summary: Explicit AudioCraft MusicGen inference profile",
                "Requires-Python: >=3.11,<3.12", "License: MIT",
                "Project-URL: Upstream source, https://github.com/facebookresearch/audiocraft/tree/" + UPSTREAM_REVISION]
    metadata.extend("Requires-Dist: " + requirement for requirement in requirements)
    metadata.extend(["", "This separately named profile retains the exact upstream audiocraft source.",
                     "Only the PESQ training-metric requirement is omitted. Models and native libraries are separate.",
                     "Use the unchanged MusicGen worker only after the required native import and inference checks.", ""])
    payload[DIST_INFO + "/METADATA"] = "\n".join(metadata).encode("utf-8")
    payload[DIST_INFO + "/WHEEL"] = ("Wheel-Version: 1.0\nGenerator: resonance-inference-profile\n"
                                      "Root-Is-Purelib: true\nTag: py3-none-any\n").encode("ascii")
    payload[DIST_INFO + "/top_level.txt"] = b"audiocraft\n"
    record_name = DIST_INFO + "/RECORD"
    record = io.StringIO(newline="")
    rows = csv.writer(record, lineterminator="\n")
    for name, data in sorted(payload.items()):
        digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode("ascii")
        rows.writerow((name, "sha256=" + digest, str(len(data))))
    rows.writerow((record_name, "", ""))
    payload[record_name] = record.getvalue().encode("utf-8")
    created = None
    try:
        with output.open("xb") as stream:
            created = os.fstat(stream.fileno())
            with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for name, data in sorted(payload.items()):
                    _member(archive, name, data)
            stream.flush()
            os.fsync(stream.fileno())
        with zipfile.ZipFile(output) as archive:
            if archive.testzip() is not None or set(archive.namelist()) != set(payload):
                raise ValueError("The generated wheel failed its complete archive verification.")
            if any(archive.read(name) != data for name, data in payload.items()):
                raise ValueError("Generated wheel bytes differ from the reviewed payload.")
        info = output.lstat()
        if (info.st_dev, info.st_ino) != (created.st_dev, created.st_ino):
            raise ValueError("The output wheel changed ownership before completion.")
        data = output.read_bytes()
    except BaseException:
        if created is not None:
            try:
                info = output.lstat()
                if (info.st_dev, info.st_ino) == (created.st_dev, created.st_ino):
                    output.unlink()
            except OSError:
                pass
        raise
    return {"source_revision": UPSTREAM_REVISION, "source_package_tree": tree,
            "wheel": str(output), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
            "distribution": profile["distribution"], "package_files": len(files),
            "omitted_requirements": ["pesq"], "source_bytes_unchanged": True,
            "actual_inference": "NOT_RUN"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="Exact complete upstream Git checkout.")
    parser.add_argument("--output", type=Path, required=True, help="New exact wheel filename in an existing directory.")
    arguments = parser.parse_args()
    print(json.dumps(build_wheel(arguments.source, arguments.output), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
