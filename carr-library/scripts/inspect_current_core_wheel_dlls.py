"""Read two exact Windows wheels and one public GitHub JSON response.

No wheel is installed or imported. PE tables are parsed as inert bytes. This
diagnostic does not qualify Windows loading, redistribution, or the application.
"""
from __future__ import annotations

import argparse
import base64
from contextlib import contextmanager
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import struct
import sys
import tempfile
import time
from urllib.parse import urlsplit
import zipfile

PRODUCT = "c3df7ef157cc132f607ffe2fec68a2432aa13457"
PRODUCT_TREE = "87e9c778072aaed72f059cf93aa20d9ac0d64310"
BRANCH = "verification/current-core-wheel-cp311-metadata-20261205"
REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
ARTIFACT_URL = "https://api.github.com/repos/Oleksii-debug/AudioTacticalFPS/actions/artifacts/15928722405"
ARTIFACT_HEAD = "48ad16d569e5378dd4fc6da8fd788e3268f9b042"
ARTIFACT_NAME = "composed-source-windows-2022-" + ARTIFACT_HEAD + "-1"
ARTIFACT_SHA256 = "f63cd819fb84f1fa7922b5b7e539b0fae578faa38a811c7c899549dae4d0c3c3"
MIB = 1024 * 1024
TIME_LIMIT = 600
CHUNK = 65536
WHEELS = (
    ("wxpython", "4.2.4", "wxpython-4.2.4-cp311-cp311-win_amd64.whl",
     "f48fe7b9f22c7733a06b5901559b5b7e4835fa852cbef0f620ffd0a0030aaf73"),
    ("onnxruntime", "1.32.0", "onnxruntime-1.32.0-cp311-cp311-win_amd64.whl",
     "d7e0c45cc5f456ad7805e6dd256a7662736cda9c2fd17becae194eb3c2f6df72"),
)
SOURCE_INPUTS = {
    "packaging/windows-semantic-cp311.lock": "1179b719c5e61dd8098ffe353d3160ddc5599b8e",
    "packaging/windows-semantic-sbom.cdx.json": "5ff64eb6788fc059cad5b2b23559f2582414423b",
    "src/carr_library/__init__.py": "e1c00d8eef35e3406c7bf4240adea8fd61a2793f",
    "src/carr_library/audio/__init__.py": "fa4f87daacff1691f322fa3f67ea92bf0983dd50",
    "src/carr_library/audio/capture_process.py": "08e8d3dcb4bcbaabbd29edae96ba1940fdc1c0b3",
    "src/carr_library/audio/capture_types.py": "a94b63e644f800b80b0cb507d52377c8416052bb",
    "src/carr_library/audio/windows_job.py": "64953a31f6949c9f85ff5a2c6426f6126715e473",
    "src/carr_library/audio/cleanup.py": "6fff2a942e87792341d556002a0837ceaeba3f8d",
}
ORIGINALS = {
    "wxpython.pypi.json": 4 * MIB,
    "onnxruntime.pypi.json": 4 * MIB,
    "github-artifact.json": MIB,
    "github-artifact.headers.txt": 65536,
    "wheel-inventory.json": 8 * MIB,
}


def require(value, message):
    if not value:
        raise ValueError(message)


def fingerprint(raw):
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
            "git_blob": hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()}


def unique(pairs):
    result = {}
    for name, value in pairs:
        require(name not in result, "Duplicate JSON key.")
        result[name] = value
    return result


def json_value(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite JSON.")))


class Window:
    def __init__(self):
        self.start = time.monotonic()
        self.end = self.start + TIME_LIMIT

    def check(self):
        require(time.monotonic() < self.end, "The original diagnostic window expired.")

    def remaining(self, cap):
        self.check()
        return min(cap, self.end - time.monotonic())


@contextmanager
def closing(resource, check, closer=None):
    first = None
    try:
        yield resource
    except BaseException as error:
        first = error
    try:
        (resource.close if closer is None else closer)()
    except BaseException as error:
        if first is None:
            first = error
    try:
        check()
    except BaseException as error:
        if first is None:
            first = error
    if first is not None:
        raise first


def stamp(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_mode)


def read_file(path, cap, check):
    check()
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and not path.is_symlink()
            and before.st_size <= cap, "Expected a bounded ordinary file.")
    with closing(path.open("rb"), check) as stream:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "File changed before reading.")
        raw = stream.read(cap + 1)
        check()
        require(len(raw) == before.st_size and stamp(path.lstat()) == stamp(before)
                and stamp(os.fstat(stream.fileno())) == stamp(before), "File changed while reading.")
    require(stamp(path.lstat()) == stamp(before), "File changed during close.")
    check()
    return raw


def write_original(root, name, raw, check):
    require(name in ORIGINALS and len(raw) <= ORIGINALS[name], "Original is outside its fixed inventory.")
    raw.decode("utf-8")
    with closing((root / name).open("xb"), check) as stream:
        require(stream.write(raw) == len(raw), "Incomplete original write.")
        stream.flush()
        os.fsync(stream.fileno())
    require(read_file(root / name, ORIGINALS[name], check) == raw, "Original readback changed.")


def source_inputs(product, check):
    rows = {}
    for name, expected in SOURCE_INPUTS.items():
        raw = read_file(product / name, MIB, check)
        rows[name] = fingerprint(raw)
        require(rows[name]["git_blob"] == expected, "The current product source input changed: " + name)
    return rows


def parse_headers(raw):
    text = raw.decode("iso-8859-1")
    require("\x00" not in text, "NUL in HTTP headers.")
    blocks = [b for b in text.replace("\r\n", "\n").split("\n\n") if b.strip()]
    require(bool(blocks), "HTTP response headers are absent.")
    lines = blocks[-1].splitlines()
    match = re.fullmatch(r"HTTP/1\.[01] ([0-9]{3})(?: .*)?", lines[0])
    require(match is not None, "An HTTP/1.x response was not observed.")
    rows = {}
    for line in lines[1:]:
        name, separator, value = line.partition(":")
        require(separator and re.fullmatch(r"[A-Za-z0-9-]+", name), "Malformed HTTP header.")
        rows.setdefault(name.lower(), []).append(value.strip())
    return {"status": int(match[1]), "content-length": rows.get("content-length", []),
            "transfer-encoding": rows.get("transfer-encoding", []),
            "content-encoding": rows.get("content-encoding", []),
            "content-type": rows.get("content-type", []),
            "original": fingerprint(raw)}


@contextmanager
def curl_input(raw, directory, check):
    """Keep genuine read-only stdin and its private inode through family closure."""
    require(type(raw) is bytes and len(raw) <= 8192, "The curl input exceeds its fixed bound.")
    check()
    writer = tempfile.NamedTemporaryFile(mode="wb", prefix="curl-config-", dir=directory, delete=False)
    path = Path(writer.name)
    owner = None
    expected = None
    def discard():
        current = path.lstat()
        require(owner is not None and stat.S_ISREG(current.st_mode) and not path.is_symlink()
                and (current.st_dev, current.st_ino) == (owner.st_dev, owner.st_ino),
                "The owned curl input path was replaced; it was not removed.")
        require(expected is None or stamp(current) == expected,
                "The owned curl input changed during close; it was not removed.")
        path.unlink()
    with closing(path, check, discard):
        with closing(writer, check):
            owner = os.fstat(writer.fileno())
            require(stat.S_ISREG(owner.st_mode) and stat.S_IMODE(owner.st_mode) == 0o600
                    and owner.st_nlink == 1, "Expected an owned 0600 regular curl input.")
            require(writer.write(raw) == len(raw), "Incomplete curl input write.")
            writer.flush()
            os.fsync(writer.fileno())
            expected = stamp(os.fstat(writer.fileno()))
        require(stamp(path.lstat()) == expected, "Curl input changed during writer close.")
        with closing(path.open("rb"), check) as stream:
            require(stream.readable() and not stream.writable()
                    and stamp(os.fstat(stream.fileno())) == expected
                    and stamp(path.lstat()) == expected, "Curl stdin is not the admitted read-only file.")
            require(stream.read(8193) == raw, "Curl input readback changed.")
            stream.seek(0)
            check()
            yield stream
            require(stamp(os.fstat(stream.fileno())) == expected
                    and stamp(path.lstat()) == expected, "Curl input changed during its owned use.")


def curl_get(capture, curl, url, destination, cap, window, commands, *, token=None):
    """Existing owned family plus curl's total timeout bounds all HTTP framing."""
    window.check()
    parsed = urlsplit(url)
    require(parsed.scheme == "https" and not parsed.username and not parsed.password
            and parsed.port in (None, 443) and not parsed.query and not parsed.fragment,
            "Expected a fixed HTTPS input.")
    require(parsed.hostname in {"pypi.org", "files.pythonhosted.org", "api.github.com"},
            "Unexpected input host.")
    require(token is None or url == ARTIFACT_URL, "Authentication is limited to one public JSON URL.")
    header_path = destination.with_name(destination.name + ".headers")
    limit = window.remaining(120 if cap == 128 * MIB else 45)
    require(limit >= 1, "Insufficient time remains to start a bounded HTTP request.")
    command = [str(curl), "--disable", "--config", "-", "--http1.1",
               "--proto", "=https", "--max-redirs", "0", "--retry", "0",
               "--proxy", "", "--noproxy", "*", "--connect-timeout", "10",
               "--max-time", f"{limit:.3f}", "--max-filesize", str(cap),
               "--silent", "--show-error", "--request", "GET",
               "--header", "Accept-Encoding: identity", "--header",
               "Accept: application/json" if parsed.hostname != "files.pythonhosted.org"
               else "Accept: application/octet-stream",
               "--dump-header", str(header_path), "--output", str(destination), url]
    configuration = ""
    if token is not None:
        require(isinstance(token, str) and 1 <= len(token) <= 4096
                and re.fullmatch(r"[A-Za-z0-9_.-]+", token), "The job token is absent or malformed.")
        configuration = 'header = "Authorization: Bearer ' + token + '"\n'
    env = {name: value for name, value in os.environ.items()
           if not any(part in name.upper() for part in ("TOKEN", "SECRET", "CREDENTIAL"))
           and name.upper() not in {"SSLKEYLOGFILE", "CURL_HOME", "CURL_CA_BUNDLE", "SSL_CERT_FILE", "SSL_CERT_DIR"}}
    record = {"url": url, "authenticated": token is not None, "http": "1.1",
              "limit_seconds": limit, "output_cap": cap}
    commands.append(record)
    process = None
    first = None
    with curl_input(configuration.encode("ascii"), destination.parent, window.check) as incoming, \
            closing(tempfile.TemporaryFile(), window.check) as stdout, \
            closing(tempfile.TemporaryFile(), window.check) as stderr:
        try:
            process = capture.start_owned_process(command, cwd=str(destination.parent), env=env,
                stdin_file=incoming, stdout=stdout, stderr=stderr)
            record["pid"] = process.pid
            while process.poll() is None:
                window.check()
                for path, maximum in ((destination, cap), (header_path, 65536)):
                    if path.exists():
                        require(path.stat().st_size <= maximum, "HTTP original exceeded its cap.")
                require(os.fstat(stdout.fileno()).st_size <= 8192
                        and os.fstat(stderr.fileno()).st_size <= 8192, "curl diagnostics exceeded their cap.")
                time.sleep(.02)
            record["exit_code"] = process.wait()
            require(record["exit_code"] == 0, "The bounded HTTP child failed.")
            window.check()
        except BaseException as error:
            first = error
        if process is not None:
            try:
                capture.stop_owned_process(process)
                require(getattr(process, "_carr_family_quiescent", False),
                        "The HTTP process family did not positively settle.")
                record["family_settled"] = True
            except BaseException as error:
                if first is None:
                    first = error
        for stream, name in ((stdout, "stdout"), (stderr, "stderr")):
            try:
                stream.seek(0)
                raw = stream.read(8193)
                require(len(raw) <= 8192, "curl diagnostics exceeded their cap.")
                record[name] = fingerprint(raw)
            except BaseException as error:
                if first is None:
                    first = error
        if first is not None:
            raise first
    headers = read_file(header_path, 65536, window.check)
    selected = parse_headers(headers)
    record["response"] = selected
    body = read_file(destination, cap, window.check)
    record["body"] = fingerprint(body)
    return body, headers


def wheel_row(metadata, spec):
    package, version, filename, digest = spec
    value = json_value(metadata)
    require(value["info"]["name"].lower().replace("-", "_") == package
            and value["info"]["version"] == version, "PyPI version identity changed.")
    rows = [row for row in value["urls"] if row.get("filename") == filename]
    require(len(rows) == 1, "The exact cp311 Windows wheel is not unique.")
    row = rows[0]
    require(row["digests"]["sha256"] == digest and row["packagetype"] == "bdist_wheel"
            and row["python_version"] == {"wxpython": "cp311", "onnxruntime": "py3"}[package]
            and row.get("yanked") is False
            and type(row["size"]) is int and 0 < row["size"] <= 128 * MIB,
            "The wheel does not match the immutable current SBOM.")
    url = urlsplit(row["url"])
    require(url.scheme == "https" and url.hostname == "files.pythonhosted.org"
            and not url.username and not url.password and url.port in (None, 443)
            and not url.query and not url.fragment and url.path.startswith("/packages/")
            and url.path.rsplit("/", 1)[-1] == filename, "Unexpected exact-wheel URL.")
    return {"name": package, "version": version, "filename": filename,
            "sha256": digest, "bytes": row["size"], "url": row["url"]}


def pe_imports(data):
    """Minimal DOS/COFF/section/import-table reading; no loader or execution."""
    require(64 <= len(data) <= 128 * MIB and data[:2] == b"MZ", "Invalid bounded PE image.")
    def unpack(fmt, offset):
        size = struct.calcsize("<" + fmt)
        require(0 <= offset <= len(data) - size, "Truncated PE field.")
        return struct.unpack_from("<" + fmt, data, offset)
    pe = unpack("I", 0x3c)[0]
    require(pe >= 64 and data[pe:pe + 4] == b"PE\0\0", "Invalid PE signature.")
    machine, count, _, _, _, optional_size, _ = unpack("HHIIIHH", pe + 4)
    optional = pe + 24
    magic = unpack("H", optional)[0]
    require(magic in (0x10b, 0x20b) and 1 <= count <= 96, "Unsupported PE header.")
    directory_offset = 112 if magic == 0x20b else 96
    require(optional_size >= directory_offset and optional + optional_size + count * 40 <= len(data),
            "Truncated PE headers.")
    image_base = unpack("Q" if magic == 0x20b else "I", optional + (24 if magic == 0x20b else 28))[0]
    directories = unpack("I", optional + directory_offset - 4)[0]
    require(0 <= directories <= min(16, (optional_size - directory_offset) // 8),
            "PE data-directory dimensions differ.")
    headers = unpack("I", optional + 60)[0]
    require(optional + optional_size + count * 40 <= headers <= len(data), "Invalid PE header range.")
    sections = []
    for index in range(count):
        virtual_size, rva, raw_size, offset = unpack("IIII", optional + optional_size + index * 40 + 8)
        span = max(virtual_size, raw_size)
        require(rva + span <= 1 << 32 and (not raw_size or
                headers <= offset <= len(data) - raw_size), "Invalid PE section range.")
        for old_rva, old_span, old_offset, old_size in sections:
            require(not (span and old_span and rva < old_rva + old_span and old_rva < rva + span),
                    "Overlapping PE virtual sections.")
            require(not (raw_size and old_size and offset < old_offset + old_size and old_offset < offset + raw_size),
                    "Overlapping PE file sections.")
        sections.append((rva, span, offset, raw_size))

    def physical(rva, size):
        require(rva > 0 and size > 0, "Invalid PE address.")
        if rva < headers and rva + size <= headers:
            return rva
        for base, _, offset, raw_size in sections:
            if base <= rva and rva - base + size <= raw_size:
                return offset + rva - base
        raise ValueError("PE address is outside its file-backed sections.")

    def name_at(rva):
        output = bytearray()
        for offset in range(256):
            char = data[physical(rva + offset, 1)]
            if char == 0:
                require(bool(output), "Empty imported DLL name.")
                return output.decode("ascii")
            require(32 <= char < 127 and char not in (47, 92), "Invalid imported DLL name.")
            output.append(char)
        raise ValueError("Unterminated imported DLL name.")

    def imports(directory, delayed=False):
        if directory >= directories:
            return []
        rva, size = unpack("II", optional + directory_offset + directory * 8)
        require(bool(rva) == bool(size), "Incomplete import data directory.")
        if not rva:
            return []
        width = 32 if delayed else 20
        require(width <= size <= len(data), "Import table is outside the bounded image.")
        start = physical(rva, size)
        result = []
        for index in range(min(size // width, 1024)):
            row = unpack("I" * (width // 4), start + index * width)
            if not any(row):
                return result
            if delayed:
                require(row[0] in (0, 1), "Unsupported delay-import attributes.")
                name_rva = row[1] if row[0] else row[1] - image_base
            else:
                name_rva = row[3]
            result.append(name_at(name_rva))
        raise ValueError("Import table has no bounded terminator.")
    return {"machine": hex(machine), "format": "PE32+" if magic == 0x20b else "PE32",
            "imports": imports(1), "delay_imports": imports(13, delayed=True)}


def wheel_inventory(raw, expected, check, observations):
    require(len(raw) == expected["bytes"] and hashlib.sha256(raw).hexdigest() == expected["sha256"],
            "Exact wheel size or SHA256 changed.")
    result = {"input": expected, "files": [], "pe_images": [], "bundled_msvc": []}
    observations.append(result)
    with closing(zipfile.ZipFile(io.BytesIO(raw)), check) as archive:
        entries = archive.infolist()
        require(0 < len(entries) <= 4096 and not archive.comment, "Wheel ZIP inventory is outside its bound.")
        names = set()
        expanded = 0
        for entry in entries:
            check()
            parts = PurePosixPath(entry.filename).parts
            require(entry.filename and entry.filename not in names and not entry.filename.startswith("/")
                    and "\\" not in entry.filename and "\x00" not in entry.filename
                    and ":" not in entry.filename and all(p not in ("", ".", "..") for p in parts),
                    "Unsafe or duplicate wheel member.")
            names.add(entry.filename)
            mode = entry.external_attr >> 16
            require(not stat.S_ISLNK(mode) and stat.S_IFMT(mode) in (0, stat.S_IFREG, stat.S_IFDIR)
                    and not entry.flag_bits & 1 and entry.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                    "Unsupported wheel member type or compression.")
            expanded += entry.file_size
            require(0 <= entry.file_size <= 128 * MIB and expanded <= 512 * MIB, "Wheel expansion exceeded its bound.")
            native = not entry.is_dir() and Path(entry.filename).suffix.lower() in (".dll", ".pyd", ".exe")
            chunks = [] if native else None
            size = 0
            digest = hashlib.sha256()
            with closing(archive.open(entry), check) as stream:
                while True:
                    block = stream.read(CHUNK)
                    if not block:
                        break
                    size += len(block)
                    require(size <= entry.file_size, "ZIP member exceeded its declared size.")
                    digest.update(block)
                    if native:
                        chunks.append(block)
                    check()
            require(size == entry.file_size, "Incomplete ZIP member.")
            row = {"name": entry.filename, "bytes": size, "sha256": digest.hexdigest(),
                   "crc32": f"{entry.CRC:08x}", "directory": entry.is_dir()}
            result["files"].append(row)
            if re.fullmatch(r"(?:msvcp|vcruntime)[A-Za-z0-9_.-]*\.dll", Path(entry.filename).name, re.I):
                result["bundled_msvc"].append(row)
            if native:
                result["pe_images"].append({"name": entry.filename, **pe_imports(b"".join(chunks))})
        result["all_member_crc_checked"] = True
        result["expanded_bytes"] = expanded
    check()
    return result


def emit_originals(output, check):
    rows = []
    for name, cap in ORIGINALS.items():
        path = output / name
        if not path.exists():
            continue
        raw = read_file(path, cap, check)
        raw.decode("utf-8")
        row = {"name": name, **fingerprint(raw)}
        print("WHEEL_DLL_ORIGINAL " + json.dumps(row, sort_keys=True), flush=True)
        for offset in range(0, len(raw), 6144):
            block = raw[offset:offset + 6144]
            print("WHEEL_DLL_CHUNK " + json.dumps({"name": name, "offset": offset,
                  "bytes": len(block), "base64": base64.b64encode(block).decode("ascii")}, sort_keys=True), flush=True)
            check()
        rows.append(row)
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    window = Window()
    require(sys.platform == "linux" and sys.version_info[:3] == (3, 11, 18),
            "The diagnostic uses exact Linux CPython 3.11.18.")
    product, output = args.product.resolve(), args.output.resolve()
    require(not output.exists() and not output.is_relative_to(product), "Use a new external evidence folder.")
    output.mkdir(parents=True)
    before = source_inputs(product, window.check)
    require(not any(name == "carr_library" or name.startswith("carr_library.") for name in sys.modules),
            "Application source was imported before exact admission.")
    sys.path.insert(0, str(product / "src"))
    from carr_library.audio import capture_process as capture
    curl = Path("/usr/bin/curl")
    curl_identity = fingerprint(read_file(curl, 16 * MIB, window.check))
    token = os.environ.pop("DIAGNOSTIC_GITHUB_TOKEN", None)
    report = {"schema": "resonance-current-core-wheel-dll-inventory/1",
              "scope": "TWO_PINNED_WHEELS_AND_ONE_PUBLIC_HTTP_JSON_ONLY",
              "status": "INCOMPLETE", "product": {"commit": PRODUCT, "tree": PRODUCT_TREE},
              "source_inputs_before": before, "curl": curl_identity, "commands": [], "wheels": [],
              "execution": {name: os.environ.get(name) for name in
                            ("GITHUB_REPOSITORY", "GITHUB_SHA", "GITHUB_REF", "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT")},
              "windows_loading": "NOT_RUN", "package_installation": "NOT_RUN",
              "application_model_execution": "NOT_RUN",
              "other_wheels_and_system_dll_inventory": "NOT_OBSERVED"}
    first = None
    try:
        require(report["execution"]["GITHUB_REPOSITORY"] == REPOSITORY
                and report["execution"]["GITHUB_REF"] == "refs/heads/" + BRANCH,
                "The exact diagnostic execution scope differs.")
        require(token is not None, "The authenticated public API observation requires the job token.")
        sbom = json_value(read_file(product / "packaging/windows-semantic-sbom.cdx.json", MIB, window.check))
        temporary = tempfile.TemporaryDirectory(prefix="current-two-wheel-static-")
        with closing(temporary, window.check, temporary.cleanup):
            work = Path(temporary.name)
            body, headers = curl_get(capture, curl, ARTIFACT_URL, work / "github-artifact.json",
                                      MIB, window, report["commands"], token=token)
            write_original(output, "github-artifact.headers.txt", headers, window.check)
            write_original(output, "github-artifact.json", body, window.check)
            artifact = json_value(body)
            require(parse_headers(headers)["status"] == 200, "The public artifact did not return HTTP 200.")
            require(artifact["id"] == 15928722405 and artifact["name"] == ARTIFACT_NAME
                    and artifact["size_in_bytes"] == 429435 and artifact["digest"] == "sha256:" + ARTIFACT_SHA256
                    and artifact["workflow_run"]["id"] == 47507085127
                    and artifact["workflow_run"]["head_sha"] == ARTIFACT_HEAD,
                    "The public artifact metadata owner or immutable identity differs.")
            report["public_artifact_observation"] = {
                "url": ARTIFACT_URL, "body": fingerprint(body), "headers": parse_headers(headers),
                "id": artifact["id"], "name": artifact["name"], "workflow_run": artifact["workflow_run"],
                "artifact_bytes": artifact["size_in_bytes"], "artifact_digest": artifact["digest"],
                "artifact_download": "NOT_REQUESTED"}
            for spec in WHEELS:
                package, version, _, expected_hash = spec
                components = [v for v in sbom["components"] if v["name"].lower() == package]
                require(len(components) == 1 and components[0]["version"] == version
                        and components[0]["hashes"] == [{"alg": "SHA-256", "content": expected_hash}],
                        "The current product SBOM authority changed.")
                metadata, headers = curl_get(capture, curl, f"https://pypi.org/pypi/{package}/{version}/json",
                    work / (package + ".json"), 4 * MIB, window, report["commands"])
                write_original(output, package + ".pypi.json", metadata, window.check)
                json_value(metadata)
                require(parse_headers(headers)["status"] == 200, "The fixed PyPI version did not return HTTP 200.")
                row = wheel_row(metadata, spec)
                raw, headers = curl_get(capture, curl, row["url"], work / row["filename"], 128 * MIB,
                                  window, report["commands"])
                require(parse_headers(headers)["status"] == 200, "The fixed wheel did not return HTTP 200.")
                wheel_inventory(raw, row, window.check, report["wheels"])

        report["source_inputs_after"] = source_inputs(product, window.check)
        require(report["source_inputs_after"] == before, "Source inputs changed during inspection.")
        require(fingerprint(read_file(curl, 16 * MIB, window.check)) == curl_identity, "HTTP tool bytes changed.")
        supplied = sorted({Path(row["name"]).name.lower() for wheel in report["wheels"]
                           for row in wheel["files"] if not row["directory"]})
        needed = sorted({name.lower() for wheel in report["wheels"] for pe in wheel["pe_images"]
                         for name in pe["imports"] + pe["delay_imports"]
                         if re.match(r"(?:msvcp|vcruntime)", name, re.I)})
        report["msvc_import_names"] = needed
        report["not_supplied_within_these_two_wheels"] = [name for name in needed if name not in supplied]
        report["status"] = "STATIC_INVENTORY_COMPLETE_NOT_WINDOWS_EXECUTION"
    except BaseException as error:
        first = error
        report["status"] = "FAILED_WITH_RETAINED_OBSERVATIONS"
        report["error_type"] = type(error).__name__
    retention_end = time.monotonic() + 60
    def retention_check():
        require(time.monotonic() < retention_end, "Bounded failure-original retention expired.")
    try:
        report["original_retention"] = {"maximum_seconds": 60, "extends_success_window": False}
        raw = (json.dumps(report, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode("utf-8")
        write_original(output, "wheel-inventory.json", raw, retention_check)
        rows = emit_originals(output, retention_check)
        print("WHEEL_DLL_DIAGNOSTIC_END " + json.dumps({"status": report["status"], "originals": rows},
                                                    sort_keys=True), flush=True)
        window.check()
    except BaseException as error:
        if first is None:
            first = error
    if first is not None:
        raise first
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
