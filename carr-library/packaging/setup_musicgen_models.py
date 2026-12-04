"""Explicit MusicGen model setup using the installed Resonance controller.

Copy the complete reviewed code companion into a new external directory, acquire
the six exact model assets after consent, and seal the existing application
manifest. This helper never executes the music runtime or registers a profile.
"""
from __future__ import annotations

import argparse
from email.parser import BytesParser
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import ssl
import stat
import struct
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import unicodedata
import zipfile

from carr_library.audio import model_manifest
from carr_library.audio.jobs import checked_directory, file_identity, verified_reader
from carr_library.audio.music import MUSICGEN_SOURCE
from carr_library.file_publication import publish_directory_no_replace
from carr_library.installation_lease import installed_entrypoint, plain

HERE = Path(__file__).absolute().parent
SUPPORT = HERE / "musicgen-setup"
LOCK_SHA256 = "104a6d5d6736f636503dbf4676c16e5979bbe3c4db41acdb3cf29931ecda212a"
AUDIOCRAFT_REVISION = "896ec7c47f5e5d1e5aa1e4b260c4405328bf009d"
PACKAGE_TREE = "5d0a93d140b19c73053d8ea4d22b699a7ddb8a90"
MODEL_REVISION = "4c8334b02c6ec4e8664a91979669a501ec497792"
T5_REVISION = "a9723ea7f1b39c1eae772870f3b547bf6ef7e6c1"
PROFILE_VERSION = "1.4.0a2+resonance.896ec7c47f5e"
PROFILE_PATH = ("runtime/Lib/site-packages/carr_audiocraft_inference-"
                + PROFILE_VERSION + ".dist-info/carr-inference-profile.json")
MAX_SMALL = 128 * 1024
MAX_CODE_BYTES = 12 * 1024**3
RESERVE = 512 * 1024**2
DOWNLOAD_HOSTS = frozenset(("huggingface.co", "us.aws.cdn.hf.co", "cas-bridge.xethub.hf.co"))
# Exact original wheel/member inventory from source-bound run47073894884.
# The companion and prepared runtime must retain these same reviewed lock bytes.
NATIVE_LOCK_SHA256 = "d679c6c54d218b743778c6ea2c5336c18c7dd205c31ece214de9da7e5b9668fa"
MAX_WHEEL_BYTES = 64 * 1024**2
MAX_WHEEL_EXPANDED = 256 * 1024**2
MAX_WHEEL_MEMBERS = 1024
MAX_NATIVE_FILES = 16


def _cancel(cancelled):
    if cancelled():
        raise InterruptedError("MusicGen setup cancelled.")


def _decode(raw):
    def unique(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("Duplicate setup manifest field.")
            result[key] = value
        return result
    def constant(value):
        raise ValueError("Nonfinite setup manifest value.")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=constant)


def _read(path, maximum=MAX_SMALL):
    info = plain(path)
    if info.st_nlink != 1 or not 0 < info.st_size <= maximum:
        raise ValueError("Use a bounded independent setup record.")
    with verified_reader(path) as stream:
        data = stream.read(maximum + 1)
    if len(data) != info.st_size:
        raise ValueError("The setup record changed while reading.")
    return data


def inputs():
    raw = _read(SUPPORT / "source-lock.json")
    if hashlib.sha256(raw).hexdigest() != LOCK_SHA256:
        raise ValueError("The reviewed MusicGen source lock changed.")
    lock = _decode(raw)
    if (MUSICGEN_SOURCE != AUDIOCRAFT_REVISION
            or lock["audiocraft_revision"] != AUDIOCRAFT_REVISION
            or lock["model_revision"] != MODEL_REVISION
            or lock["t5_revision"] != T5_REVISION
            or lock["schema"] != "resonance.musicgen-assets/1"):
        raise ValueError("The installed MusicGen adapter differs from this profile.")
    for name, row in lock["notices"].items():
        data = _read(SUPPORT / name)
        if len(data) != row["bytes"] or hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise ValueError("An original model license or model card changed.")
    return lock, raw


def _windows():
    if (sys.platform != "win32" or struct.calcsize("P") != 8
            or sys.version_info[:3] != (3, 11, 18)
            or not sys.flags.isolated or not sys.dont_write_bytecode):
        raise ValueError("Use the installed Windows x64 CPython 3.11.18 controller through the supplied command.")


def _inventory(root, expected, cancelled):
    actual = model_manifest._complete_inventory(root, root.parent / ".resonance-no-manifest-exclusion", cancelled=cancelled)
    if actual != set(expected):
        raise ValueError("The code companion contains missing or unlisted files.")


def _native_path(name):
    relative = model_manifest._relative(name)
    prefix = "runtime/Lib/site-packages/"
    if (not name.startswith(prefix) or relative.suffix.lower() not in (".dll", ".pyd")
            or any(part.lower().endswith((".dist-info", ".egg-info", ".data")) for part in relative.parts)):
        raise ValueError("Only reviewed native DLL/PYD files may be acquired separately.")
    return relative


def _native_names(names):
    seen, files = {}, set(names)
    for name in names:
        relative = model_manifest._relative(name)
        for depth in range(1, len(relative.parts) + 1):
            prefix = "/".join(relative.parts[:depth])
            key = unicodedata.normalize("NFC", prefix).casefold()
            previous = seen.setdefault(key, prefix)
            if previous != prefix or (depth < len(relative.parts) and prefix in files):
                raise ValueError("The native acquisition paths contain Windows aliases.")
    return files


def _wheel_url(value):
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != "https" or parsed.hostname != "files.pythonhosted.org"
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 443) or parsed.query or parsed.fragment
            or not re.fullmatch(r"/packages/[A-Za-z0-9/_.-]+\.whl", parsed.path)):
        raise ValueError("The fixed wheel download left its reviewed HTTPS origin.")
    return value


def _native_lock(raw):
    lock = _decode(raw)
    if (type(lock) is not dict or set(lock) != {"schema", "platform", "python", "distributions"}
            or lock["schema"] != "resonance.musicgen-native-acquisitions/1"
            or lock["platform"] != "win_amd64" or lock["python"] != "3.11.18"
            or type(lock["distributions"]) is not list or len(lock["distributions"]) != 3):
        raise ValueError("Choose the reviewed finite native acquisition profile.")
    names, destinations, archives, count = set(), {}, set(), 0
    for distribution in lock["distributions"]:
        if (type(distribution) is not dict
                or set(distribution) != {"name", "version", "metadata", "wheel", "members"}
                or distribution["name"] not in {"soundfile", "lameenc", "soxr"}
                or distribution["name"] in names or type(distribution["version"]) is not str
                or not re.fullmatch(r"[0-9][0-9A-Za-z.+]{0,79}", distribution["version"])):
            raise ValueError("The native distribution selection is not explicit and finite.")
        names.add(distribution["name"])
        metadata = distribution["metadata"]
        model_manifest._relative(metadata)
        if (not metadata.startswith("runtime/Lib/site-packages/")
                or metadata.count("/") != 4 or not metadata.endswith(".dist-info/METADATA")):
            raise ValueError("Keep original distribution metadata in the delivered code.")
        stem = metadata.split("/")[-2][:-len(".dist-info")]
        try:
            metadata_name, metadata_version = stem.rsplit("-", 1)
        except ValueError as error:
            raise ValueError("The selected distribution metadata path is invalid.") from error
        if (re.sub(r"[-_.]+", "-", metadata_name).lower() != distribution["name"]
                or metadata_version != distribution["version"]):
            raise ValueError("The distribution metadata path does not match its fixed version.")
        wheel = distribution["wheel"]
        if (type(wheel) is not dict or set(wheel) != {"filename", "url", "bytes", "sha256"}
                or type(wheel["filename"]) is not str
                or not re.fullmatch(r"[A-Za-z0-9_.+-]+\.whl", wheel["filename"])
                or wheel["filename"] in archives
                or type(wheel["bytes"]) is not int or not 0 < wheel["bytes"] <= MAX_WHEEL_BYTES
                or type(wheel["sha256"]) is not str
                or not re.fullmatch(r"[0-9a-f]{64}", wheel["sha256"])
                or _wheel_url(wheel["url"]).rsplit("/", 1)[-1] != wheel["filename"]):
            raise ValueError("The original wheel needs an exact URL, filename, size and digest.")
        expected_filename = distribution["name"] + "-" + distribution["version"] + (
            "-py2.py3-none-win_amd64.whl" if distribution["name"] == "soundfile"
            else "-cp311-cp311-win_amd64.whl")
        if wheel["filename"] != expected_filename:
            raise ValueError("Use the reviewed Windows x64 CPython-compatible original wheel.")
        archives.add(wheel["filename"])
        members = distribution["members"]
        if type(members) is not list or not 1 <= len(members) <= MAX_NATIVE_FILES:
            raise ValueError("Use a finite native wheel member list.")
        member_names = set()
        for member in members:
            if (type(member) is not dict or set(member) != {"member", "destination", "bytes", "sha256"}
                    or type(member["bytes"]) is not int or not 0 < member["bytes"] <= MAX_WHEEL_EXPANDED
                    or type(member["sha256"]) is not str
                    or not re.fullmatch(r"[0-9a-f]{64}", member["sha256"])):
                raise ValueError("A deferred native member needs an exact byte identity.")
            relative = _native_path(member["destination"])
            model_manifest._relative(member["member"])
            if (member["destination"] != "runtime/Lib/site-packages/" + member["member"]
                    or member["member"] in member_names or member["destination"] in destinations):
                raise ValueError("A native member has an ambiguous or relocated destination.")
            member_names.add(member["member"])
            destinations[member["destination"]] = {"bytes": member["bytes"], "sha256": member["sha256"]}
            count += 1
        _native_names(member_names)
    if (names != {"soundfile", "lameenc", "soxr"} or count > MAX_NATIVE_FILES
            or sum(row["bytes"] for row in destinations.values()) > MAX_WHEEL_EXPANDED):
        raise ValueError("The native acquisition set differs from the reviewed profile.")
    _native_names(destinations)
    return lock, destinations


def native_inputs():
    raw = _read(SUPPORT / "native-acquisitions.json")
    if hashlib.sha256(raw).hexdigest() != NATIVE_LOCK_SHA256:
        raise ValueError("The reviewed native acquisition lock changed.")
    lock, deferred = _native_lock(raw)
    return lock, raw, deferred


def _metadata(raw, distribution):
    metadata = BytesParser().parsebytes(raw)
    names, versions = metadata.get_all("Name", []), metadata.get_all("Version", [])
    if (len(names) != 1 or len(versions) != 1
            or re.sub(r"[-_.]+", "-", names[0]).lower() != distribution["name"]
            or versions[0] != distribution["version"]):
        raise ValueError("The native wheel version differs from the qualified runtime.")


def _acquisitions(companion, root, files, *, installed=False):
    marker = companion / ("model-setup/native-acquisitions.json" if installed else "native-acquisitions.json")
    if not os.path.lexists(marker):
        return None
    lock, raw, deferred = native_inputs()
    if _read(marker) != raw:
        raise ValueError("The companion native acquisition marker differs from the reviewed source.")
    for name, row in deferred.items():
        if files.get(name) != row:
            raise ValueError("The deferred native file differs from the original complete code receipt.")
    for distribution in lock["distributions"]:
        name = distribution["metadata"]
        row = files.get(name)
        if row is None or name in deferred:
            raise ValueError("Retain the qualified distribution metadata in the code companion.")
        data = _read(root / name, 1024**2)
        if len(data) != row["bytes"] or hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise ValueError("The qualified distribution metadata changed.")
        _metadata(data, distribution)
    return {"lock": lock, "raw": raw, "files": deferred}


def _code(companion, lock, cancelled, *, installed=False):
    companion = checked_directory(companion)
    root = companion if installed else checked_directory(companion / "code")
    receipt = companion / "model-setup/runtime-code.json" if installed else companion / "runtime-code.json"
    raw = _read(receipt, model_manifest.MAX_MODEL_MANIFEST_BYTES)
    record = _decode(raw)
    if (not isinstance(record, dict) or record.get("schema") != "resonance.musicgen-code/1"
            or record.get("platform") != "win_amd64" or record.get("python") != "3.11.18"
            or record.get("audiocraft_revision") != AUDIOCRAFT_REVISION
            or not isinstance(record.get("source_commit"), str)
            or not re.fullmatch(r"[0-9a-f]{40}", record["source_commit"])):
        raise ValueError("Choose the reviewed Windows MusicGen code companion.")
    files = record.get("files")
    if (not isinstance(files, dict) or not 2 <= len(files) <= model_manifest.MAX_MODEL_FILES - 32
            or "runtime/python.exe" not in files or PROFILE_PATH not in files):
        raise ValueError("The code companion has no complete supported interpreter/profile.")
    seen, total = set(), 0
    model_paths = {row["destination"] for row in lock["assets"]}
    for name, row in files.items():
        model_manifest._relative(name)
        folded = name.casefold()
        if (folded in seen or name in model_paths or name == "local-model.json"
                or name.startswith("model-setup/")
                or not isinstance(row, dict) or set(row) != {"bytes", "sha256"}
                or type(row["bytes"]) is not int or row["bytes"] < 0
                or not isinstance(row["sha256"], str)
                or not re.fullmatch(r"[0-9a-f]{64}", row["sha256"])):
            raise ValueError("The code inventory is invalid or includes model payloads.")
        seen.add(folded)
        total += row["bytes"]
        if total > MAX_CODE_BYTES:
            raise ValueError("The code companion exceeds its explicit byte allowance.")
    acquisition = _acquisitions(companion, root, files, installed=installed)
    if not installed:
        expected = set(files) - (set(acquisition["files"]) if acquisition is not None else set())
        _inventory(root, expected, cancelled)
    profile_raw = _read(root / PROFILE_PATH)
    if hashlib.sha256(profile_raw).hexdigest() != files[PROFILE_PATH]["sha256"]:
        raise ValueError("The inference profile differs from the complete code inventory.")
    profile = _decode(profile_raw)
    if (profile.get("schema") != "resonance.audiocraft-inference-profile/1"
            or profile.get("source_revision") != AUDIOCRAFT_REVISION
            or profile.get("source_package_tree") != PACKAGE_TREE
            or profile.get("distribution") != {"name": "carr-audiocraft-inference", "version": PROFILE_VERSION}
            or profile.get("omitted_requirements") != ["pesq"]
            or profile.get("package_source_modified") is not False):
        raise ValueError("The runtime does not contain the reviewed explicit inference profile.")
    return root, record, raw, acquisition


def _output(value, companion):
    path = Path(value)
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("Choose an absolute local destination without parent traversal.")
    path = model_manifest.local_path(path, must_exist=False)
    companion = model_manifest.local_path(companion)
    prefix = Path(sys.prefix)
    installed = model_manifest.local_path(prefix.parent if prefix.name == ".venv" else prefix)
    if (path.is_relative_to(companion) or companion.is_relative_to(path)
            or path.is_relative_to(installed) or installed.is_relative_to(path)):
        raise ValueError("Keep the model destination separate from the code companion and application.")
    if os.path.lexists(path):
        raise FileExistsError("The model destination already exists. Use Verify or choose a new folder.")
    return path


def _copy(source, destination, row, cancelled):
    _cancel(cancelled)
    source = model_manifest.local_path(source)
    before = plain(source)
    if before.st_nlink != 1 or before.st_size != row["bytes"]:
        raise ValueError("A source file differs from the exact independent-file inventory.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    digest, count = hashlib.sha256(), 0
    with verified_reader(source, expected_identity=file_identity(before)) as incoming, destination.open("xb") as outgoing:
        for block in iter(lambda: incoming.read(1024 * 1024), b""):
            _cancel(cancelled)
            count += len(block)
            if count > row["bytes"]:
                raise ValueError("A source file exceeded its reviewed size.")
            digest.update(block)
            outgoing.write(block)
        outgoing.flush()
        os.fsync(outgoing.fileno())
    if count != row["bytes"] or digest.hexdigest() != row["sha256"] or plain(source).st_nlink != 1:
        raise ValueError("A source file failed its exact byte identity check.")
    _cancel(cancelled)


def _url(value):
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != "https" or parsed.hostname not in DOWNLOAD_HOSTS
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 443) or parsed.fragment):
        raise ValueError("The fixed model download left its reviewed HTTPS hosts.")
    return value


class _Redirects(urllib.request.HTTPRedirectHandler):
    max_redirections, max_repeats = 4, 2

    def redirect_request(self, request, fp, code, message, headers, newurl):
        _url(newurl)
        return super().redirect_request(request, fp, code, message, headers, newurl)


def _download(row, path, cancelled, *, on_progress=lambda received, total: None, native=False):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    validate = _wheel_url if native else _url
    redirects = _WheelRedirects() if native else _Redirects()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), redirects,
        urllib.request.HTTPSHandler(context=context))
    request = urllib.request.Request(validate(row["url"]), headers={
        "Accept-Encoding": "identity", "User-Agent": "Resonance-explicit-MusicGen-setup/1"})
    deadline, count, reported, digest = time.monotonic() + 3600, 0, 0, hashlib.sha256()
    _cancel(cancelled)
    path.parent.mkdir(parents=True, exist_ok=True)
    with opener.open(request, timeout=30) as response, path.open("xb") as output:
        validate(response.geturl())
        if response.status != 200 or response.headers.get("Content-Encoding", "identity") != "identity":
            raise ValueError("The model download is not a complete identity response.")
        length = response.headers.get("Content-Length")
        if length is not None and (not length.isdecimal() or int(length) != row["bytes"]):
            raise ValueError("The model response has a different declared size.")
        while True:
            _cancel(cancelled)
            if time.monotonic() >= deadline:
                raise TimeoutError("The model download exceeded its time allowance.")
            block = response.read1(min(1024**2, row["bytes"] - count + 1))
            if not block:
                break
            count += len(block)
            if count > row["bytes"] or shutil.disk_usage(path.parent).free < RESERVE:
                raise OSError("The model download exceeded its size or free-space allowance.")
            output.write(block)
            digest.update(block)
            if count - reported >= 32 * 1024**2 or count == row["bytes"]:
                on_progress(count, row["bytes"])
                reported = count
        output.flush()
        os.fsync(output.fileno())
    _cancel(cancelled)
    if count != row["bytes"] or digest.hexdigest() != row["sha256"]:
        raise ValueError("The model download failed its exact byte identity check.")


class _WheelRedirects(_Redirects):
    def redirect_request(self, request, fp, code, message, headers, newurl):
        _wheel_url(newurl)
        return urllib.request.HTTPRedirectHandler.redirect_request(
            self, request, fp, code, message, headers, newurl)


def _wheel_members(archive):
    entries = archive.infolist()
    if not 1 <= len(entries) <= MAX_WHEEL_MEMBERS:
        raise ValueError("The original wheel has an unsupported member count.")
    selected, directories, total, names = {}, set(), 0, set()
    for info in entries:
        name = info.filename[:-1] if info.is_dir() else info.filename
        model_manifest._relative(name)
        if name in names:
            raise ValueError("The original wheel has a duplicate member.")
        names.add(name)
        mode = stat.S_IFMT(info.external_attr >> 16)
        if (info.flag_bits & 1 or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                or mode not in ((0, stat.S_IFDIR) if info.is_dir() else (0, stat.S_IFREG))):
            raise ValueError("Use only regular unencrypted original wheel members.")
        if info.is_dir():
            if info.file_size:
                raise ValueError("A wheel directory carries an unexpected payload.")
            directories.add(name)
        else:
            total += info.file_size
            if total > MAX_WHEEL_EXPANDED or not 0 <= info.file_size <= MAX_WHEEL_EXPANDED:
                raise ValueError("The original wheel exceeds the unpacked byte allowance.")
            selected[name] = info
    _native_names(selected)
    # Directory records are admitted only as names, never extracted.
    _native_names((*selected, *(name + "/.directory-record" for name in directories)))
    if directories & set(selected):
        raise ValueError("The original wheel has a file/directory collision.")
    return selected


def _zip_bytes(archive, info, row, cancelled, *, destination=None):
    if info.file_size != row["bytes"]:
        raise ValueError("A selected wheel member differs from its pinned size.")
    digest, count, collected = hashlib.sha256(), 0, []
    output = None
    try:
        if destination is not None:
            destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            output = destination.open("xb")
        with archive.open(info, "r") as incoming:
            while True:
                _cancel(cancelled)
                block = incoming.read(min(1024**2, row["bytes"] - count + 1))
                if not block:
                    break
                count += len(block)
                if count > row["bytes"]:
                    raise ValueError("A selected wheel member exceeded its pinned size.")
                digest.update(block)
                if output is None:
                    collected.append(block)
                else:
                    output.write(block)
        if output is not None:
            output.flush()
            os.fsync(output.fileno())
    finally:
        if output is not None:
            output.close()
    if count != row["bytes"] or digest.hexdigest() != row["sha256"]:
        raise ValueError("A selected wheel member failed its original byte identity check.")
    _cancel(cancelled)
    return b"".join(collected)


def _extract_native(wheel_path, distribution, stage, code, cancelled):
    expected = distribution["wheel"]
    before = plain(wheel_path)
    if before.st_nlink != 1 or before.st_size != expected["bytes"]:
        raise ValueError("Use the exact independent original wheel.")
    with verified_reader(wheel_path, expected_identity=file_identity(before)) as incoming:
        digest, count = hashlib.sha256(), 0
        for block in iter(lambda: incoming.read(1024**2), b""):
            _cancel(cancelled)
            count += len(block)
            if count > expected["bytes"]:
                raise ValueError("The original wheel exceeded its pinned size.")
            digest.update(block)
        if count != expected["bytes"] or digest.hexdigest() != expected["sha256"]:
            raise ValueError("The original wheel failed its exact byte identity check.")
        incoming.seek(0)
        with zipfile.ZipFile(incoming) as archive:
            members = _wheel_members(archive)
            natives = {name for name in members if Path(name).suffix.lower() in (".dll", ".pyd")}
            if natives != {row["member"] for row in distribution["members"]}:
                raise ValueError("The original wheel native inventory differs from the reviewed selection.")
            metadata_name = distribution["metadata"].removeprefix("runtime/Lib/site-packages/")
            if metadata_name not in members:
                raise ValueError("The original wheel has no selected distribution metadata.")
            metadata = _zip_bytes(archive, members[metadata_name], code["files"][distribution["metadata"]], cancelled)
            _metadata(metadata, distribution)
            for row in distribution["members"]:
                _zip_bytes(archive, members[row["member"]], row, cancelled,
                           destination=stage / row["destination"])
        if plain(wheel_path).st_nlink != 1:
            raise ValueError("The original wheel became linked during verification.")
    _cancel(cancelled)


def _acquire_native(acquisition, stage, temporary, code, assets, cancelled, on_status):
    for distribution in acquisition["lock"]["distributions"]:
        _cancel(cancelled)
        row = distribution["wheel"]
        wheel_path = temporary / "native-wheels" / row["filename"]
        on_status("Нативний компонент / Native component: " + distribution["name"]
                  + " " + distribution["version"])
        try:
            if assets is None:
                _download(row, wheel_path, cancelled, native=True)
            else:
                _copy(assets / "native-wheels" / row["filename"], wheel_path, row, cancelled)
            _extract_native(wheel_path, distribution, stage, code, cancelled)
        finally:
            if wheel_path.exists():
                wheel_path.unlink()


def _expected_files(code, code_raw, lock, lock_raw, acquisition):
    expected = {name: row["sha256"] for name, row in code["files"].items()}
    expected.update({row["destination"]: row["sha256"] for row in lock["assets"]})
    expected.update({"model-setup/notices/" + name: row["sha256"] for name, row in lock["notices"].items()})
    expected["model-setup/source-lock.json"] = hashlib.sha256(lock_raw).hexdigest()
    expected["model-setup/runtime-code.json"] = hashlib.sha256(code_raw).hexdigest()
    expected["hf-cache/hub/models--t5-base/refs/main"] = hashlib.sha256(T5_REVISION.encode("ascii")).hexdigest()
    expected["hf-cache/hub/version.txt"] = hashlib.sha256(b"1").hexdigest()
    if acquisition is not None:
        expected["model-setup/native-acquisitions.json"] = hashlib.sha256(acquisition["raw"]).hexdigest()
    return expected


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if _read(path, max(MAX_SMALL, len(data))) != data:
            raise FileExistsError("An existing cache marker differs from this exact model.")
        return
    with path.open("xb") as output:
        output.write(data)
        output.flush()
        os.fsync(output.fileno())


def _manifest(files):
    return {"schema_version": 1, "engine": "musicgen", "model_id": "facebook/musicgen-small",
        "revision": MODEL_REVISION, "license": "CC-BY-NC-4.0", "files": files,
        "license_accepted": True, "trusted_weights": True, "personal_noncommercial": True,
        "settings": {"source_revision": AUDIOCRAFT_REVISION, "device": "cpu",
                     "python": "runtime/python.exe", "timeout_seconds": 3600}}


def plan(companion):
    lock, _ = inputs()
    root, code, _, acquisition = _code(companion, lock, lambda: False)
    model_bytes = sum(row["bytes"] for row in lock["assets"])
    code_bytes = sum(row["bytes"] for row in code["files"].values())
    wheels = [] if acquisition is None else acquisition["lock"]["distributions"]
    native_bytes = sum(row["wheel"]["bytes"] for row in wheels)
    wheel_space = max((row["wheel"]["bytes"] for row in wheels), default=0)
    return {"action": "PLAN_ONLY", "model": "facebook/musicgen-small", "model_revision": MODEL_REVISION,
        "download_bytes": model_bytes + native_bytes, "model_download_bytes": model_bytes,
        "native_download_bytes": native_bytes,
        "native_distributions": [{"name": row["name"], "version": row["version"]} for row in wheels],
        "code_bytes": code_bytes,
        "free_bytes_required": model_bytes + code_bytes + wheel_space + RESERVE,
        "model_license": "CC-BY-NC-4.0", "profile": "personal noncommercial / Windows x64 CPU",
        "inference": "NOT_RUN", "registered": False}


def prepare(companion, output, *, accepted=False, assets=None,
            cancelled=lambda: False, on_status=lambda message: None):
    if accepted is not True:
        raise ValueError("Explicit model-license, personal noncommercial and trusted-checkpoint consent is required.")
    _windows()
    lock, lock_raw = inputs()
    code_root, code, code_raw, acquisition = _code(companion, lock, cancelled)
    output = _output(output, companion)
    assets = None if assets is None else checked_directory(assets)
    checked_directory(output.parent, create=True)
    wheel_space = max((row["wheel"]["bytes"] for row in acquisition["lock"]["distributions"]), default=0) if acquisition else 0
    required = sum(row["bytes"] for row in lock["assets"]) + sum(row["bytes"] for row in code["files"].values()) + wheel_space + RESERVE
    if shutil.disk_usage(output.parent).free < required:
        raise OSError("Insufficient free space for the complete code, models and reserve.")
    with tempfile.TemporaryDirectory(prefix=".musicgen-prepare-", dir=output.parent) as temporary:
        stage = Path(temporary) / "prepared"
        stage.mkdir(mode=0o700)
        deferred = {} if acquisition is None else acquisition["files"]
        delivered = {name: row for name, row in code["files"].items() if name not in deferred}
        for index, (name, row) in enumerate(sorted(delivered.items()), 1):
            if index == 1 or index % 256 == 0:
                on_status("Копіювання й перевірка компонентів / Copying and verifying code: " + str(index))
            _copy(code_root / name, stage / name, row, cancelled)
        _inventory(code_root, delivered, cancelled)
        if acquisition is not None:
            if (_read(Path(companion) / "native-acquisitions.json") != acquisition["raw"]
                    or native_inputs()[1] != acquisition["raw"]):
                raise ValueError("The reviewed native acquisition lock changed during setup.")
            _acquire_native(acquisition, stage, Path(temporary), code, assets, cancelled, on_status)
        _inventory(stage, code["files"], cancelled)
        if _read(Path(companion) / "runtime-code.json", model_manifest.MAX_MODEL_MANIFEST_BYTES) != code_raw:
            raise ValueError("The code receipt changed during setup.")
        _write(stage / "model-setup/runtime-code.json", code_raw)
        _write(stage / "model-setup/source-lock.json", lock_raw)
        if acquisition is not None:
            _write(stage / "model-setup/native-acquisitions.json", acquisition["raw"])
        for name, row in lock["notices"].items():
            _copy(SUPPORT / name, stage / "model-setup/notices" / name, row, cancelled)
        for index, row in enumerate(lock["assets"], 1):
            _cancel(cancelled)
            on_status("Модель / Model " + str(index) + " / " + str(len(lock["assets"])) + ": " + row["file"])
            target = stage / row["destination"]
            if assets is None:
                _download(row, target, cancelled, on_progress=lambda received, total:
                    on_status("Завантаження / Download " + str(index) + " / " + str(len(lock["assets"]))
                              + ": " + str(received * 100 // total) + "%"))
            else:
                relative = "t5/" + row["file"] if row["repository"] == "google-t5/t5-base" else row["file"]
                _copy(assets / relative, target, row, cancelled)
        _write(stage / "hf-cache/hub/models--t5-base/refs/main", T5_REVISION.encode("ascii"))
        _write(stage / "hf-cache/hub/version.txt", b"1")
        found = model_manifest._complete_inventory(stage, stage / "local-model.json", cancelled=cancelled)
        if len(found) > model_manifest.MAX_MODEL_FILES:
            raise ValueError("The complete model exceeds the application file allowance.")
        on_status("Перевірка всіх установлених файлів / Verifying every installed file")
        files = {name: model_manifest._digest_snapshot(stage / name, cancelled=cancelled,
                 expected_root=stage, require_unlinked=True)[0] for name in sorted(found)}
        if files != _expected_files(code, code_raw, lock, lock_raw, acquisition):
            raise ValueError("The prepared runtime differs from its exact original code and model receipts.")
        raw = (json.dumps(_manifest(files), sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
        if len(raw) > model_manifest.MAX_MODEL_MANIFEST_BYTES:
            raise ValueError("The complete model manifest exceeds the application allowance.")
        _write(stage / "local-model.json", raw)
        checked = model_manifest.LocalModelManifest.load(stage / "local-model.json", engine="musicgen")
        checked.verify(require_complete=True, require_unlinked=True, cancelled=cancelled)
        _cancel(cancelled)
        publish_directory_no_replace(stage, output)
    return {"status": "PREPARED", "manifest": str(output / "local-model.json"),
            "files": len(files), "inference": "NOT_RUN", "registered": False}


def verify(path):
    manifest = model_manifest.LocalModelManifest.load(path, engine="musicgen")
    if (manifest.model_id != "facebook/musicgen-small" or manifest.revision != MODEL_REVISION
            or manifest.settings != _manifest({})["settings"]):
        raise ValueError("Choose the model prepared by this exact MusicGen setup.")
    lock, raw = inputs()
    recorded = _read(manifest.root / "model-setup/source-lock.json")
    if recorded != raw:
        raise ValueError("The installed model source record differs from this profile.")
    _, code, code_raw, acquisition = _code(manifest.root, lock, lambda: False, installed=True)
    listed = dict(manifest.files)
    expected = _expected_files(code, code_raw, lock, raw, acquisition)
    if listed != expected:
        raise ValueError("The exact reviewed code, model assets or original notices differ from this manifest.")
    result = manifest.verify(require_complete=True, require_unlinked=True)
    return {"status": "VERIFIED", "manifest": str(manifest.path), "verification": result,
            "inference": "NOT_RUN", "registered": False}


def _default_root():
    base = Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
    return base / "Resonance" / "Models" / "MusicGen-Small-CPU"


@installed_entrypoint
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--companion", type=Path, required=True)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--interactive", action="store_true")
    action.add_argument("--prepare", action="store_true")
    action.add_argument("--verify", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--assets", type=Path, help="Optional exact model assets and native-wheels/ originals; no network is used.")
    parser.add_argument("--accept-personal-noncommercial", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.verify is not None:
            result = verify(args.verify)
        elif not (args.interactive or args.prepare):
            result = plan(args.companion)
        else:
            output = args.output or _default_root()
            accepted = args.accept_personal_noncommercial
            if args.interactive:
                info = plan(args.companion)
                print("MusicGen Small — локальна генерація музики / local music generation")
                print("Обсяг завантаження / Download size: " + format(info["download_bytes"] / 1024**3, ".2f") + " GiB.")
                if info["native_distributions"]:
                    print("Оригінальні нативні компоненти / Original native components: "
                          + ", ".join(row["name"] + " " + row["version"] for row in info["native_distributions"]))
                    print("Фіксовані оригінальні пакети PyPI завантажуються після цієї згоди; інший код не встановлюється.")
                    print("Exact original PyPI wheels are acquired after this consent; no other packages are installed.")
                print("Вільне місце / Free space required: " + format(info["free_bytes_required"] / 1024**3, ".2f") + " GiB.")
                print("Моделі MusicGen: CC-BY-NC-4.0. Лише особисте некомерційне використання.")
                print("Підтвердження стосується умов моделей і довіри саме до вказаних контрольних точок.")
                print("MusicGen weights: CC-BY-NC-4.0. Personal noncommercial use; accept these exact trusted checkpoints.")
                print("Ліцензії / Licenses: " + str(SUPPORT))
                value = input("Нова папка моделі / New model folder\n[" + str(output) + "]\n> ").strip()
                if value:
                    output = Path(value)
                if (output / "local-model.json").is_file():
                    result = verify(output / "local-model.json")
                    print(json.dumps(result, ensure_ascii=False, indent=2))
                    return 0
                accepted = input("Прийняти умови та встановити? / Accept and prepare? Enter YES: ").strip() == "YES"
                if not accepted:
                    print("Скасовано / Cancelled.")
                    return 0
            result = prepare(args.companion, output, accepted=accepted, assets=args.assets,
                             on_status=lambda text: print(text, flush=True))
            print("Готовий файл профілю / Ready model manifest: " + result["manifest"])
            print("У Резонансі виберіть MusicGen і цей local-model.json. / Select MusicGen and this local-model.json in Resonance.")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except EOFError:
        print("Скасовано / Cancelled.")
        return 0
    except (KeyboardInterrupt, InterruptedError):
        print("\nЗупинено / Stopped. The selected destination was not replaced.", file=sys.stderr)
        return 130
    except Exception as error:
        print("Не виконано / Not completed: " + type(error).__name__ + ": " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
