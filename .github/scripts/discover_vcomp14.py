"""Passively inventory one exact official vcomp14 archive; never install or load it."""
from __future__ import annotations

import argparse
from hashlib import sha256
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import resource
import shutil
import stat
import struct
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import time
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zipfile import ZIP_STORED, ZipFile

PACKAGE = "vcomp14"
VERSION = "14.52.37029"
BUILD = "h54d7a3b_45"
# Exact official publisher record observed in run 47102358459; no latest fallback.
ARCHIVE_BYTES = 166858
ARCHIVE_SHA256 = "8307d1893da5f6b56bac3c8068e775c08875f3569a97ab9219d33eb3c4015d36"
FILENAME = f"{PACKAGE}-{VERSION}-{BUILD}.conda"
BASENAME = "win-64/" + FILENAME
METADATA_URL = "https://api.anaconda.org/package/conda-forge/vcomp14"
ARCHIVE_URL = "https://conda.anaconda.org/conda-forge/" + BASENAME
MAX_METADATA = 16 * 1024**2
MAX_ARCHIVE = 32 * 1024**2
MAX_TAR = 64 * 1024**2
MAX_MEMBER = 16 * 1024**2
SOURCE_RECIPE = "f917afca0d9f285b9bae8b1c80442d823364f8a4"
SOURCE_REPACK = "928ec97bfeaf3236a3aedad6489dd63a4a13891c"


def require(value, message):
    if not value:
        raise ValueError(message)


class OfficialRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, url):
        target = urlsplit(url)
        require(target.scheme == "https" and target.hostname in
                {"api.anaconda.org", "conda.anaconda.org"} and not target.username
                and not target.password and not target.fragment and target.port in (None, 443),
                "An official source redirected outside its permitted HTTPS origin.")
        return super().redirect_request(request, fp, code, message, headers, url)


def download(url, limit, deadline):
    require(time.monotonic() < deadline, "The source discovery deadline expired.")
    request = Request(url, headers={"User-Agent": "Resonance-source-inventory/1",
                                   "Accept-Encoding": "identity"})
    with build_opener(OfficialRedirect()).open(request, timeout=25) as response:
        require(response.status == 200, "The official source did not return HTTP 200.")
        size = response.headers.get("Content-Length")
        if size is not None:
            require(size.isdecimal() and int(size) <= limit, "The official response exceeds its allowance.")
        chunks, count = [], 0
        while True:
            require(time.monotonic() < deadline, "The source discovery deadline expired.")
            block = response.read(min(256 * 1024, limit + 1 - count))
            if not block:
                break
            count += len(block)
            require(count <= limit, "The official response exceeds its allowance.")
            chunks.append(block)
    return b"".join(chunks)


def exact_distribution(metadata):
    require(type(metadata) is dict and metadata.get("name") == PACKAGE,
            "The publisher metadata identifies a different package.")
    if "full_name" in metadata:
        require(metadata["full_name"] == "conda-forge/vcomp14", "Unexpected publisher namespace.")
    rows = metadata.get("files")
    require(type(rows) is list and len(rows) <= 50000, "The publisher file list is absent or unbounded.")
    selected = [row for row in rows if type(row) is dict and row.get("basename") == BASENAME]
    require(len(selected) == 1, "The exact requested win-64/version/build archive is not uniquely published.")
    row = selected[0]
    attrs = row.get("attrs", {})
    require(row.get("version") == VERSION and row.get("type") == "conda"
            and type(attrs) is dict and attrs.get("subdir") == "win-64"
            and attrs.get("build") == BUILD and attrs.get("build_number") == 45,
            "The exact filename disagrees with its publisher version/build/architecture.")
    size, digest = row.get("size"), row.get("sha256")
    require(type(size) is int and 0 < size <= MAX_ARCHIVE
            and type(digest) is str and re.fullmatch("[0-9a-f]{64}", digest),
            "The official archive has no bounded size and exact SHA256.")
    require(size == ARCHIVE_BYTES and digest == ARCHIVE_SHA256,
            "The official archive differs from its independently observed exact size/SHA256.")
    return {"basename": BASENAME, "size": size, "sha256": digest,
            "version": VERSION, "build": BUILD, "subdir": "win-64"}


def ordinary_name(name, *, directory=False):
    require(type(name) is str and 0 < len(name) <= 512, "Invalid archive member name.")
    if directory:
        name = name.rstrip("/")
    parts = name.split("/")
    require(name and not name.startswith("/") and "\\" not in name
            and all(part not in ("", ".", "..") and not part.endswith((" ", "."))
                    and ":" not in part and not any(ord(c) < 32 for c in part) for part in parts)
            and PurePosixPath(name).as_posix() == name,
            "An archive member has traversal, absolute or aliased syntax.")
    return name


def expand_zstd(raw, root, name):
    # The workflow already executes this exact hosted-image binary. PATH may
    # prefer another installed zstd; never select that unrelated executable.
    executable = Path("/usr/bin/zstd")
    info = executable.stat()
    require(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022
            and os.access(executable, os.X_OK),
            "The fixed hosted /usr/bin/zstd must be an ordinary root-owned executable.")
    target = root / name
    def bounds():
        resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_TAR, MAX_TAR))
        resource.setrlimit(resource.RLIMIT_CPU, (30, 30))
    with target.open("xb") as stream:
        process = subprocess.run([str(executable), "--decompress", "--stdout", "--quiet"],
            input=raw, stdout=stream, stderr=subprocess.PIPE, timeout=45, preexec_fn=bounds)
    require(process.returncode == 0, "Passive zstd decoding failed: " +
            process.stderr[-2048:].decode("utf-8", errors="replace"))
    require(target.stat().st_size <= MAX_TAR, "The decoded tar exceeds its allowance.")
    return target


def inventory_archive(raw, report):
    stem = FILENAME[:-6]
    expected = {"metadata.json", "info-" + stem + ".tar.zst", "pkg-" + stem + ".tar.zst"}
    inventory, retained, seen, total = {}, {}, set(), 0
    with TemporaryDirectory(prefix="resonance-vcomp-source-") as directory:
        root = Path(directory)
        with ZipFile(io.BytesIO(raw)) as archive:
            entries = archive.infolist()
            require(len(entries) == 3 and {item.filename for item in entries} == expected,
                    "The original conda container must contain exactly its three format-v2 entries.")
            for item in entries:
                require(item.filename == item.orig_filename and not item.is_dir()
                        and item.compress_type == ZIP_STORED and not item.flag_bits & 1
                        and 0 <= item.file_size <= MAX_ARCHIVE
                        and stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG),
                        "The conda container contains a nonordinary or oversized entry.")
            metadata = archive.read("metadata.json")
            require(len(metadata) <= 16384 and json.loads(metadata).get("conda_pkg_format_version") == 2,
                    "The conda container version is not exactly format 2.")
            for component in ("info", "pkg"):
                name = component + "-" + stem + ".tar.zst"
                tar_path = expand_zstd(archive.read(name), root, component + ".tar")
                with tarfile.open(tar_path, mode="r:") as source:
                    count = 0
                    for member in source:
                        count += 1
                        require(count <= 512, "The tar member count exceeds its allowance.")
                        relative = ordinary_name(member.name, directory=member.isdir())
                        require(member.isdir() or member.isfile(), "Links and special archive members are refused.")
                        if member.isdir():
                            continue
                        require(relative.casefold() not in seen and not member.linkname,
                                "The archive contains duplicate, case-aliased or linked files.")
                        seen.add(relative.casefold())
                        require(len(seen) <= 256, "The total original file count exceeds its allowance.")
                        require(0 <= member.size <= MAX_MEMBER, "An original member exceeds its allowance.")
                        total += member.size
                        require(total <= MAX_TAR, "The original files exceed the aggregate allowance.")
                        with source.extractfile(member) as stream:
                            content = stream.read(member.size + 1)
                        require(len(content) == member.size, "An original tar member was truncated.")
                        inventory[relative] = {"bytes": len(content), "sha256": sha256(content).hexdigest(),
                                               "component": component}
                        if (relative in {"info/index.json", "info/about.json"}
                                or relative.casefold().endswith(".dll")):
                            retained[relative] = content
        for name in seen:
            require(not any("/".join(name.split("/")[:n]) in seen
                            for n in range(1, len(name.split("/")))), "A file/directory alias is present.")
    report["original_files"] = inventory
    report["original_file_bytes"] = total
    index = json.loads(retained["info/index.json"])
    require(index.get("name") == PACKAGE and index.get("version") == VERSION
            and index.get("build") == BUILD and index.get("build_number") == 45
            and index.get("subdir") == "win-64", "The original package index differs from its publisher identity.")
    report["original_index"] = {key: index[key] for key in
        ("name", "version", "build", "build_number", "subdir", "license", "license_family", "depends")
        if key in index}
    require(len(json.dumps(report["original_index"])) <= 16384, "The original index is too large to report.")
    about = json.loads(retained.get("info/about.json", b"{}"))
    report["original_license_metadata"] = {key: about[key] for key in
        ("license", "license_family", "license_file", "home", "summary") if key in about}
    require(len(json.dumps(report["original_license_metadata"])) <= 16384,
            "The original license metadata is too large to report.")
    licenses = {name: entry for name, entry in inventory.items() if name.startswith("info/licenses/")}
    require(licenses, "The original package includes no retained license files.")
    report["original_license_files"] = licenses
    dlls = {name: content for name, content in retained.items() if name.casefold().endswith(".dll")}
    require(set(dlls) == {"Library/bin/vcomp140.dll", "vcomp140.dll"},
            "The original archive's DLL inventory is not the exact two expected OpenMP copies.")
    require(dlls["Library/bin/vcomp140.dll"] == dlls["vcomp140.dll"],
            "The original runtime DLL copies differ.")
    report["dlls"] = {name: {**inventory[name], **pe_version(content)}
                       for name, content in dlls.items()}


def pe_version(data):
    """Read the PE32+ RT_VERSION resource without loading original code."""
    def unpack(fmt, offset):
        size = struct.calcsize(fmt)
        require(type(offset) is int and 0 <= offset <= len(data) - size, "Truncated PE structure.")
        return struct.unpack_from(fmt, data, offset)
    require(data[:2] == b"MZ", "The original DLL has no DOS header.")
    pe, = unpack("<I", 0x3C)
    require(data[pe:pe + 4] == b"PE\0\0", "The original DLL has no PE signature.")
    machine, sections, _, _, _, optional_size, flags = unpack("<HHIIIHH", pe + 4)
    require(machine == 0x8664 and flags & 0x2000 and 1 <= sections <= 96,
            "The original member is not an AMD64 DLL.")
    optional = pe + 24
    magic, = unpack("<H", optional)
    require(magic == 0x20B and optional_size >= 136, "The original DLL is not PE32+.")
    directories, = unpack("<I", optional + 108)
    require(directories >= 3, "The original DLL lacks its resource directory.")
    resource_rva, resource_size = unpack("<II", optional + 128)
    require(resource_rva and 16 <= resource_size <= MAX_MEMBER, "Unbounded or absent PE resources.")
    section_rows = []
    for number in range(sections):
        at = optional + optional_size + number * 40
        _, virtual_address, raw_size, raw_offset = unpack("<IIII", at + 8)
        require(raw_offset + raw_size <= len(data), "A PE section exceeds original bytes.")
        section_rows.append((virtual_address, raw_size, raw_offset))
    def offset(rva, size):
        matches = [raw + rva - start for start, length, raw in section_rows
                   if start <= rva and rva + size <= start + length]
        require(len(matches) == 1, "A PE resource maps outside a unique original section.")
        return matches[0]
    base = offset(resource_rva, resource_size)
    def resource_offset(relative, size):
        require(0 <= relative and relative + size <= resource_size, "A resource reference escaped its directory.")
        return base + relative
    def entries(relative):
        at = resource_offset(relative, 16)
        named, ids = unpack("<HH", at + 12)
        require(named + ids <= 1024, "A PE resource directory exceeds its count.")
        resource_offset(relative + 16, (named + ids) * 8)
        return [unpack("<II", at + 16 + n * 8) for n in range(named + ids)]
    types = [child for name, child in entries(0) if name == 16]
    require(len(types) == 1 and types[0] & 0x80000000, "A unique RT_VERSION directory is required.")
    values = []
    for _, name_dir in entries(types[0] & 0x7FFFFFFF):
        require(name_dir & 0x80000000, "Invalid version-name directory.")
        for _, leaf in entries(name_dir & 0x7FFFFFFF):
            require(not leaf & 0x80000000, "Invalid version-language leaf.")
            at = resource_offset(leaf, 16)
            rva, size, _, reserved = unpack("<IIII", at)
            require(reserved == 0 and 6 <= size <= 65536 and resource_rva <= rva
                    and rva + size <= resource_rva + resource_size, "Unbounded version value.")
            block = data[offset(rva, size):offset(rva, size) + size]
            length, value_length, kind = struct.unpack_from("<HHH", block)
            key = "VS_VERSION_INFO".encode("utf-16le") + b"\0\0"
            position = (6 + len(key) + 3) & ~3
            require(block[6:6 + len(key)] == key and kind == 0 and value_length == 52
                    and position + 52 <= length <= len(block), "Invalid VS_VERSION_INFO.")
            fixed = struct.unpack_from("<13I", block, position)
            require(fixed[0] == 0xFEEF04BD and fixed[1] == 0x10000 and fixed[9] == 2,
                    "The original version value is not VS_FIXEDFILEINFO for a DLL.")
            version = (fixed[2] >> 16, fixed[2] & 65535, fixed[3] >> 16, fixed[3] & 65535)
            product = (fixed[4] >> 16, fixed[4] & 65535, fixed[5] >> 16, fixed[5] & 65535)
            values.append((version, product))
            require(len(values) <= 16, "Too many version resources.")
    require(values and len(set(values)) == 1, "Localized version resources disagree.")
    version, product = values[0]
    return {"machine": "AMD64", "machine_hex": "0x8664", "format": "PE32+",
            "file_version": ".".join(map(str, version)), "product_version": ".".join(map(str, product)),
            "version_resources": len(values), "loaded_or_executed": False}


def self_test():
    data = bytearray(1024)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 128)
    data[128:132] = b"PE\0\0"
    struct.pack_into("<HHIIIHH", data, 132, 0x8664, 1, 0, 0, 0, 240, 0x2000)
    struct.pack_into("<H", data, 152, 0x20B)
    struct.pack_into("<I", data, 260, 16)
    struct.pack_into("<II", data, 280, 4096, 512)
    struct.pack_into("<IIII", data, 400, 512, 4096, 512, 512)
    for relative in (0, 24, 48):
        struct.pack_into("<HH", data, 512 + relative + 12, 0, 1)
    struct.pack_into("<II", data, 528, 16, 0x80000000 | 24)
    struct.pack_into("<II", data, 552, 1, 0x80000000 | 48)
    struct.pack_into("<II", data, 576, 1033, 72)
    struct.pack_into("<IIII", data, 584, 4096 + 96, 92, 0, 0)
    struct.pack_into("<HHH", data, 608, 92, 52, 0)
    data[614:646] = "VS_VERSION_INFO".encode("utf-16le") + b"\0\0"
    struct.pack_into("<13I", data, 648, 0xFEEF04BD, 0x10000, (14 << 16) | 52,
                     37029 << 16, (14 << 16) | 52, 37029 << 16, 63, 0, 0x40004, 2, 0, 0, 0)
    result = pe_version(bytes(data))
    require(result["file_version"] == "14.52.37029.0" and result["loaded_or_executed"] is False,
            "Synthetic passive PE parser regression.")
    for changed in ("machine", "signature", "resource-range", "truncated"):
        altered = bytearray(data)
        if changed == "machine":
            struct.pack_into("<H", altered, 132, 0xAA64)
        elif changed == "signature":
            struct.pack_into("<I", altered, 648, 0)
        elif changed == "resource-range":
            struct.pack_into("<I", altered, 584, 0x90000000)
        else:
            altered = altered[:200]
        try:
            pe_version(bytes(altered))
        except ValueError:
            pass
        else:
            raise AssertionError("Malformed synthetic PE accepted: " + changed)
    for name in ("../escaped", "/absolute", "Library\\bin\\vcomp140.dll", "a/./b", "a:stream"):
        try:
            ordinary_name(name)
        except ValueError:
            pass
        else:
            raise AssertionError("Unsafe member accepted: " + name)
    metadata = {"name": PACKAGE, "full_name": "conda-forge/vcomp14", "files": [{
        "basename": BASENAME, "version": VERSION, "type": "conda", "size": ARCHIVE_BYTES, "sha256": ARCHIVE_SHA256,
        "attrs": {"subdir": "win-64", "build": BUILD, "build_number": 45}}]}
    require(exact_distribution(metadata)["basename"] == BASENAME, "Exact publisher fixture rejected.")
    for field, changed in (("size", ARCHIVE_BYTES + 1), ("sha256", "a" * 64)):
        retained = metadata["files"][0][field]
        metadata["files"][0][field] = changed
        try:
            exact_distribution(metadata)
        except ValueError:
            pass
        else:
            raise AssertionError("Changed publisher archive pin was accepted: " + field)
        finally:
            metadata["files"][0][field] = retained
    metadata["files"][0]["attrs"]["build"] = "different-build"
    try:
        exact_distribution(metadata)
    except ValueError:
        pass
    else:
        raise AssertionError("A different publisher build was accepted.")
    print(json.dumps({"status": "PASS", "synthetic_parser_contracts": 14,
                      "original_dll_execution": "NOT_RUN"}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    require(sys.platform == "linux" and os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.environ.get("GITHUB_REPOSITORY") == "Oleksii-debug/AudioTacticalFPS",
            "Use the exact disposable ordinary hosted Linux source-discovery job.")
    require('VERSION_ID="24.04"' in Path("/etc/os-release").read_text(),
            "Use the ordinary Ubuntu24 image.")
    deadline = time.monotonic() + 240
    report = {"schema": "resonance-vcomp14-source-inventory/1", "status": "FAIL",
              "diagnostic_commit": os.environ["GITHUB_SHA"], "native_admission": "NOT_ADMITTED",
              "installation": "NOT_RUN", "dll_execution": "NOT_RUN", "model_acquisition": "NOT_RUN",
              "metadata_url": METADATA_URL, "archive_url": ARCHIVE_URL,
              "feedstock_recipe_blob": SOURCE_RECIPE, "feedstock_repack_blob": SOURCE_REPACK}
    try:
        raw_metadata = download(METADATA_URL, MAX_METADATA, deadline)
        report["publisher_metadata_sha256"] = sha256(raw_metadata).hexdigest()
        report["publisher_metadata_bytes"] = len(raw_metadata)
        metadata = json.loads(raw_metadata)
        report["publisher_matching_version_files"] = [{
            key: (str(row.get(key))[:1024] if key != "size" else row.get(key))
            for key in ("basename", "version", "size", "sha256")}
            for row in metadata.get("files", []) if type(row) is dict and row.get("version") == VERSION][:32]
        selected = exact_distribution(metadata)
        report["publisher_selected"] = selected
        archive = download(ARCHIVE_URL, MAX_ARCHIVE, deadline)
        require(len(archive) == selected["size"] and sha256(archive).hexdigest() == selected["sha256"],
                "Original archive bytes differ from official publisher size/SHA256.")
        report["archive_sha256"], report["archive_bytes"] = sha256(archive).hexdigest(), len(archive)
        inventory_archive(archive, report)
        report["status"] = "SOURCE_INVENTORY_VERIFIED"
    except Exception as error:
        report["error"] = (type(error).__name__ + ": " + str(error))[:4096]
        raise
    finally:
        encoded = json.dumps(report, ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False)
        if len(encoded) > 512 * 1024:
            raise RuntimeError("The bounded original source report exceeded 512 KiB.")
        print(encoded, flush=True)


if __name__ == "__main__":
    main()
