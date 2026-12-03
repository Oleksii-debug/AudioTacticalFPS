"""Read original supplied dev4 runtime metadata; never execute an archive member."""
from __future__ import annotations

import argparse
import ast
import ctypes
from ctypes import wintypes
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import struct
import sys
import tempfile
import time
import zipfile

BASE_BLOB = "5bf7d1ba60e7fdbfc772112676713bceb186d7b6"
BASE_PATH = Path(__file__).resolve().with_name("inspect_dev4_owner_metadata.py")
_base_raw = BASE_PATH.read_bytes()
if hashlib.sha1(b"blob " + str(len(_base_raw)).encode("ascii") + b"\0" + _base_raw).hexdigest() != BASE_BLOB:
    raise SystemExit("The admitted metadata helper differs.")
_spec = importlib.util.spec_from_file_location("admitted_dev4_metadata_base", BASE_PATH)
base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(base)
Refused, require = base.Refused, base.require

PART_BYTES = 441805937
ADDON_BYTES = 1767223748
ADDON_SHA = "b80f0f2a428ba097b37437ccfd028ce41630b73fd92c5cfa9539da1b08a1b90e"
ADDON_MEMBERS = 10220
PARTS = (
    (828203484, "dordiai-core-0.13.1-dev.4-backup-001.zip", "df784b0a8d65ca598dfaa5faf6c8fe118fe9dddef6bfb75b757ecf413ce453ea"),
    (828202001, "dordiai-core-0.13.1-dev.4-backup-002.zip", "cec5b88d4cab27cfc6456b5b4bfe52a313f87e173cc719bd50e1bc03314dc11c"),
    (828198919, "dordiai-core-0.13.1-dev.4-backup-003.zip", "b28854f1d0884c629f6fb5692c944deb31e1b9c559a240f34a7091a059ed9f86"),
    (828200417, "dordiai-core-0.13.1-dev.4-backup-004.zip", "15b80d60e8cd8a7783b1695c34bc9ea1abbf3a1eff26f557e14966dd9cc83a30"),
)
ADMITTED = {"release": dict(base.ADMITTED["release"]), "files": dict(base.ADMITTED["files"])}
for _index, (_id, _name, _sha) in enumerate(PARTS, 1):
    ADMITTED["files"]["part" + str(_index)] = {
        "id": _id, "name": _name, "bytes": 441806133, "sha256": _sha}
MAX_EXPANDED = 3 * 1024**3
MAX_MEMBER = 2 * 1024**3
MAX_SELECTED = 64 * 1024**2
MAX_JSON = 32 * 1024**2
SECONDS = 1800
STAGE = "source"


def source(root, commit):
    records = base.source(root, commit)
    own = Path(__file__).resolve(strict=True)
    require(own.is_relative_to(root), "source_root")
    relative = own.relative_to(root).as_posix()
    raw = own.read_bytes()
    require(raw == base.git(root, "show", commit + ":" + relative), "source_bytes")
    require(BASE_PATH.read_bytes() == _base_raw and base.blob(_base_raw) == BASE_BLOB, "base_changed")
    records[relative] = hashlib.sha256(raw).hexdigest()
    return records


def sha_file(path, deadline):
    digest, count = hashlib.sha256(), 0
    def identity(row):
        return (row.st_dev, row.st_ino, row.st_size, row.st_mtime_ns, row.st_ctime_ns)
    before = path.stat()
    with path.open("rb") as incoming:
        opened = os.fstat(incoming.fileno())
        require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) ==
                (opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns), "file_identity")
        while chunk := incoming.read(1024**2):
            require(time.monotonic() < deadline, "inspection_deadline")
            count += len(chunk)
            digest.update(chunk)
        require(identity(os.fstat(incoming.fileno())) == identity(opened), "file_descriptor_changed")
    require(identity(path.stat()) == identity(before) and count == before.st_size, "file_changed")
    return digest.hexdigest(), count


def append_part(path, output, whole, deadline, expected_bytes):
    with zipfile.ZipFile(path) as archive:
        rows = archive.infolist()
        require(len(rows) == 1, "part_member_count")
        row = rows[0]
        base.ordinary_member(row)
        require(not row.is_dir() and row.compress_type == zipfile.ZIP_STORED
                and row.file_size == row.compress_size == expected_bytes, "part_geometry")
        digest, count = hashlib.sha256(), 0
        with archive.open(row) as incoming:
            while chunk := incoming.read(1024**2):
                require(time.monotonic() < deadline, "inspection_deadline")
                count += len(chunk)
                require(count <= expected_bytes, "part_overflow")
                output.write(chunk)
                digest.update(chunk)
                whole.update(chunk)
        require(count == expected_bytes, "part_truncated")
        return {"member": row.filename, "bytes": count, "sha256": digest.hexdigest(),
                "crc32": row.CRC}


def candidate_documents(values):
    candidates = []
    for value in values:
        for item in (value, value.get("candidate_manifest") if type(value) is dict else None):
            if type(item) is not dict or item.get("engine") != "dordiai-voices":
                continue
            files, settings = item.get("files"), item.get("settings")
            if type(files) is not dict or type(settings) is not dict:
                continue
            require(3 <= len(files) <= 40960, "manifest_inventory_bound")
            for name, digest in files.items():
                require(type(name) is str and type(digest) is str
                        and re.fullmatch(r"[0-9a-f]{64}", digest) is not None, "manifest_file")
                row = zipfile.ZipInfo(name)
                require(base.ordinary_member(row) == name and not row.is_dir(), "manifest_path")
            require(len({name.casefold() for name in files}) == len(files), "manifest_alias")
            for field in ("python", "worker", "catalog"):
                require(type(settings.get(field)) is str and settings[field] in files,
                        "manifest_setting")
            candidates.append(item)
    require(candidates and all(item == candidates[0] for item in candidates), "candidate_identity")
    return candidates[0]


def selected_sidecar(path):
    values, releases = [], []
    with zipfile.ZipFile(path) as archive:
        for row in archive.infolist():
            base.ordinary_member(row)
            if row.is_dir() or PurePosixPath(row.filename).suffix.lower() != ".json":
                continue
            require(row.file_size <= MAX_JSON, "json_bound")
            raw = archive.read(row)
            value = json.loads(raw.decode("utf-8-sig"))
            values.append(value)
            if PurePosixPath(row.filename).name == "dordiai-release.json":
                require(type(value) is dict and value.get("format_version") == 1
                        and value.get("version") == "0.13.1-dev.4", "sidecar_release")
                releases.append({"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()})
    require(len(releases) == 1, "sidecar_release_count")
    return candidate_documents(values), releases[0]


def worker_metadata(raw):
    require(len(raw) <= 1024**2, "worker_metadata_bound")
    try:
        tree = ast.parse(raw.decode("utf-8-sig"))
    except (SyntaxError, UnicodeDecodeError):
        return {"status": "HOST_GRAMMAR_UNAVAILABLE", "sha256": hashlib.sha256(raw).hexdigest(),
                "bytes": len(raw), "source_execution": "NOT_RUN"}
    functions, switches = [], set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            require(len(functions) < 512, "worker_function_bound")
            functions.append({"name": node.name, "line": node.lineno,
                              "arguments": [arg.arg for arg in node.args.args]})
        elif isinstance(node, ast.Constant) and type(node.value) is str:
            value = node.value
            if re.fullmatch(r"--[a-z][a-z0-9-]{0,63}", value):
                switches.add(value)
    return {"status": "HOST_AST_READ", "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw),
            "functions": functions, "literal_cli_switches": sorted(switches),
            "source_execution": "NOT_RUN"}


def pe_version(path):
    # Only the Windows system version API is loaded. The supplied PE is read as data.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetSystemDirectoryW.argtypes = [wintypes.LPWSTR, wintypes.UINT]
    kernel.GetSystemDirectoryW.restype = wintypes.UINT
    system = ctypes.create_unicode_buffer(32768)
    length = kernel.GetSystemDirectoryW(system, len(system))
    require(0 < length < len(system), "system_directory")
    api_path = Path(system.value) / "version.dll"
    require(api_path.is_absolute() and api_path.is_file(), "system_version_api")
    api = ctypes.WinDLL(str(api_path), use_last_error=True)
    api.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
    api.GetFileVersionInfoSizeW.restype = wintypes.DWORD
    api.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD,
                                        wintypes.DWORD, wintypes.LPVOID]
    api.GetFileVersionInfoW.restype = wintypes.BOOL
    api.VerQueryValueW.argtypes = [wintypes.LPCVOID, wintypes.LPCWSTR,
                                  ctypes.POINTER(wintypes.LPVOID), ctypes.POINTER(wintypes.UINT)]
    api.VerQueryValueW.restype = wintypes.BOOL
    ignored = wintypes.DWORD()
    size = api.GetFileVersionInfoSizeW(str(path.resolve(strict=True)), ctypes.byref(ignored))
    if not size:
        return {"status": "NO_VERSION_RESOURCE_OBSERVED", "windows_error": ctypes.get_last_error()}
    require(size <= 1024**2, "version_resource_bound")
    buffer = ctypes.create_string_buffer(size)
    require(api.GetFileVersionInfoW(str(path.resolve(strict=True)), 0, size, buffer), "version_read")
    start, end = ctypes.addressof(buffer), ctypes.addressof(buffer) + size

    def query(key, width=1):
        pointer, count = wintypes.LPVOID(), wintypes.UINT()
        if not api.VerQueryValueW(buffer, key, ctypes.byref(pointer), ctypes.byref(count)):
            return None
        require(pointer.value is not None and start <= pointer.value
                and pointer.value + count.value * width <= end, "version_pointer")
        return pointer.value, count.value

    fixed = query("\\")
    require(fixed is not None and fixed[1] >= 52, "fixed_version")
    fields = struct.unpack("<13I", ctypes.string_at(fixed[0], 52))
    require(fields[0] == 0xFEEF04BD and fields[1] == 0x10000, "version_signature")
    result = {"status": "PE_VERSION_RESOURCE_READ",
              "file_version_numeric": [fields[2] >> 16, fields[2] & 65535,
                                       fields[3] >> 16, fields[3] & 65535],
              "product_version_numeric": [fields[4] >> 16, fields[4] & 65535,
                                          fields[5] >> 16, fields[5] & 65535],
              "strings": [], "payload_execution": "NOT_RUN"}
    translation = query("\\VarFileInfo\\Translation")
    require(translation is not None and 0 < translation[1] <= 64
            and translation[1] % 4 == 0, "version_translations")
    pairs = struct.iter_unpack("<HH", ctypes.string_at(*translation))
    for language, codepage in pairs:
        for field in ("FileVersion", "ProductVersion", "OriginalFilename", "ProductName"):
            value = query("\\StringFileInfo\\%04x%04x\\" % (language, codepage) + field,
                          ctypes.sizeof(ctypes.c_wchar))
            if value is None:
                continue
            require(0 < value[1] <= 256, "version_string_bound")
            text = ctypes.wstring_at(value[0], value[1])
            require(text.endswith("\0") and "\0" not in text.rstrip("\0"), "version_string_termination")
            result["strings"].append({"language": language, "codepage": codepage,
                                      "field": field, "value": text.rstrip("\0")})
    return result


def inspect_addon(path, candidate, sidecar_release, work, deadline):
    files = candidate["files"]
    settings = candidate["settings"]
    python = PurePosixPath(settings["python"])
    pe_names = [str(python), str(python.with_name("pythonw.exe")),
                str(python.with_name("python314.dll"))]
    require(len(set(pe_names)) == 3 and all(name in files for name in pe_names), "python_pe_inventory")
    selected_names = set(pe_names + [settings["worker"], settings["catalog"]])
    native = settings.get("native_russian_process")
    if type(native) is dict:
        for field in ("executable", "config"):
            if field in native:
                require(type(native[field]) is str and native[field] in files, "native_setting")
                if field == "config":
                    selected_names.add(native[field])
    records, selected, names = [], {}, set()
    release_records = []
    with zipfile.ZipFile(path) as archive:
        rows = archive.infolist()
        require(len(rows) == ADDON_MEMBERS and
                sum(row.file_size for row in rows) <= MAX_EXPANDED, "addon_geometry")
        matches = [row.filename for row in rows if row.filename == settings["python"]
                   or row.filename.endswith("/" + settings["python"])]
        require(len(matches) == 1, "addon_root_identity")
        prefix = matches[0][:-len(settings["python"])]
        for row in rows:
            name = base.ordinary_member(row)
            require(name.casefold() not in names and 0 <= row.file_size <= MAX_MEMBER, "addon_member")
            names.add(name.casefold())
            if row.is_dir():
                continue
            relative = row.filename[len(prefix):] if row.filename.startswith(prefix) else None
            capture = relative in selected_names or PurePosixPath(row.filename).name == "dordiai-release.json"
            require(not capture or row.file_size <= MAX_JSON, "selected_metadata_bound")
            digest, count, chunks = hashlib.sha256(), 0, []
            with archive.open(row) as incoming:
                while chunk := incoming.read(1024**2):
                    require(time.monotonic() < deadline, "inspection_deadline")
                    count += len(chunk)
                    require(count <= row.file_size, "addon_member_overflow")
                    digest.update(chunk)
                    if capture:
                        chunks.append(chunk)
            require(count == row.file_size, "addon_member_bytes")
            pin = {"path": row.filename, "bytes": count, "sha256": digest.hexdigest(), "crc32": row.CRC}
            records.append(pin)
            if relative in files:
                require(digest.hexdigest() == files[relative], "candidate_member_changed")
            if capture:
                raw = b"".join(chunks)
                require(sum(len(item) for item in selected.values()) + len(raw) <= MAX_SELECTED,
                        "selected_total_bound")
                selected[row.filename] = raw
            if PurePosixPath(row.filename).name == "dordiai-release.json":
                release_records.append(pin)
    mapped = {row["path"][len(prefix):] for row in records if row["path"].startswith(prefix)}
    require(set(files) <= mapped, "candidate_members_missing")
    require(len(release_records) == 1 and
            {key: release_records[0][key] for key in ("bytes", "sha256")} == sidecar_release,
            "enclosed_release_identity")
    facts, counters, versions = [], {"nodes": 0, "facts_omitted": 0}, []
    pe = []
    metadata = work / "selected-pe-metadata"
    metadata.mkdir()
    for index, relative in enumerate(pe_names):
        raw = selected[prefix + relative]
        require(raw[:2] == b"MZ" and len(raw) >= 64, "pe_header")
        offset = struct.unpack_from("<I", raw, 60)[0]
        require(64 <= offset <= len(raw) - 26 and raw[offset:offset + 4] == b"PE\0\0"
                and struct.unpack_from("<H", raw, offset + 4)[0] == 0x8664
                and struct.unpack_from("<H", raw, offset + 24)[0] == 0x20b, "pe_amd64")
        copy = metadata / (str(index) + ".bin")
        with copy.open("xb") as output:
            output.write(raw)
            output.flush()
            os.fsync(output.fileno())
        expected = hashlib.sha256(raw).hexdigest(), len(raw)
        require(sha_file(copy, deadline) == expected, "metadata_copy_before")
        observation = pe_version(copy)
        require(sha_file(copy, deadline) == expected, "metadata_copy_after")
        pe.append({"member": prefix + relative, "sha256": expected[0], "bytes": expected[1],
                   "machine": "AMD64", "version": observation})
        for item in observation.get("strings", []):
            if item["field"] in ("ProductVersion", "FileVersion") and base.VERSION.fullmatch(item["value"]):
                versions.append({"archive": "addon", "member": prefix + relative,
                                 "version": item["value"], "classification": "PE_RESOURCE_STRING"})
    for name, raw in selected.items():
        if PurePosixPath(name).suffix.lower() == ".json":
            base.json_facts(json.loads(raw.decode("utf-8-sig")), name, "addon", facts, counters)
    worker = worker_metadata(selected[prefix + settings["worker"]])
    return {"archive": "addon", "member_count": len(rows), "files": records,
            "expanded_bytes": sum(row.file_size for row in rows),
            "member_inventory_sha256": hashlib.sha256(base.encoded(records)).hexdigest(),
            "facts": facts, "python_version_candidates": versions,
            "facts_omitted": counters["facts_omitted"], "candidate_required_files": len(files),
            "candidate_all_required_file_hashes_match": True, "candidate_settings": settings,
            "candidate_manifest_sha256": hashlib.sha256(base.encoded(candidate)).hexdigest(),
            "archive_prefix": prefix, "enclosed_release": release_records[0], "python_pe": pe,
            "worker_metadata": worker, "archive_members_executed": False,
            "selected_pe_metadata_copies": len(pe), "full_archive_extraction": False}


def main():
    global STAGE
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qualification-root", type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    args = parser.parse_args()
    require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 9)
            and sys.flags.isolated and sys.dont_write_bytecode, "isolated_host")
    require(os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("GITHUB_REPOSITORY") == base.REPOSITORY, "repository_scope")
    token = os.environ.pop("GH_TOKEN", None) or os.environ.pop("GITHUB_TOKEN", None)
    os.environ.pop("GH_TOKEN", None)
    os.environ.pop("GITHUB_TOKEN", None)
    os.environ.pop("SSLKEYLOGFILE", None)
    require(type(token) is str and len(token) >= 20, "token")
    run, attempt = os.environ.get("GITHUB_RUN_ID", ""), os.environ.get("GITHUB_RUN_ATTEMPT", "")
    require(run.isdigit() and attempt.isdigit(), "run_identity")
    root = args.qualification_root.resolve(strict=True)
    before = source(root, args.qualification_commit)
    spec = importlib.util.spec_from_file_location("reviewed_dev4_runtime_reader",
        root / "carr-library/scripts/materialize_supplied_asr_inputs.py")
    reader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reader)
    publisher = reader.tools(root, args.qualification_commit)
    api = publisher.GitHub(base.REPOSITORY, token)
    with tempfile.TemporaryDirectory(prefix="resonance-dev4-original-runtime-") as directory:
        work = Path(directory)
        require(shutil.disk_usage(work).free >= 3 * 1024**3, "runtime_metadata_capacity")
        deadline = time.monotonic() + SECONDS
        observations, materialized = [], {}
        reader.guard(api, publisher, ADMITTED)
        for key in ("tools", "integration"):
            STAGE = "acquire_" + key
            materialized[key] = reader.download(api, publisher, ADMITTED["files"][key], work, deadline)
            observations.append(base.inspect(Path(materialized[key]["path"]), key, deadline))
        candidate, sidecar_release = selected_sidecar(Path(materialized["integration"]["path"]))
        addon = work / "original-addon.zip"
        whole, parts = hashlib.sha256(), []
        with addon.open("xb") as output:
            for index in range(1, 5):
                key = "part" + str(index)
                STAGE = "acquire_" + key
                reader.guard(api, publisher, ADMITTED)
                part = reader.download(api, publisher, ADMITTED["files"][key], work, deadline)
                path = Path(part["path"])
                STAGE = "concatenate_" + key
                row = append_part(path, output, whole, deadline, PART_BYTES)
                row.update({"index": index, "input": ADMITTED["files"][key]})
                parts.append(row)
                path.unlink()
            output.flush()
            os.fsync(output.fileno())
        require(addon.stat().st_size == ADDON_BYTES and whole.hexdigest() == ADDON_SHA,
                "whole_addon_identity")
        require(sha_file(addon, deadline) == (ADDON_SHA, ADDON_BYTES), "whole_addon_reread")
        reader.guard(api, publisher, ADMITTED)
        STAGE = "inspect_original_runtime"
        observed = inspect_addon(addon, candidate, sidecar_release, work, deadline)
        observations.append(observed)
        require(sha_file(addon, deadline) == (ADDON_SHA, ADDON_BYTES), "final_addon_identity")
        require(source(root, args.qualification_commit) == before, "source_changed")
        report = {"schema": 1, "status": "EXACT_PRIVATE_DEV4_FULL_METADATA_INSPECTED",
                  "application_commit": base.APPLICATION, "input_application_commit": base.INPUT_APPLICATION,
                  "qualification_commit": args.qualification_commit,
                  "input_provenance": {"receipt": base.INPUT_RECEIPT, "release": ADMITTED["release"],
                                       "assets": ADMITTED["files"]},
                  "source_sha256": before, "archives": observations, "parts": parts,
                  "addon": {"bytes": ADDON_BYTES, "sha256": ADDON_SHA, "members": ADDON_MEMBERS},
                  "payload_execution": "NOT_RUN", "full_addon_acquisition": "EXACT_ORIGINAL_VERIFIED",
                  "private_payload_published": False, "runtime_qualification": "NOT_RUN"}
        report_path = work / "Dev4-Original-Runtime-Metadata.json"
        report_sha = base.save(report_path, report)
        manifest_path = work / "inspection-manifest.json"
        base.save(manifest_path, {"schema": 1, "application_commit": base.APPLICATION,
            "files": [{"file": report_path.name, "name": report_path.name,
                       "bytes": report_path.stat().st_size, "sha256": report_sha}]})
        files = publisher.read_manifest(work, manifest_path, base.APPLICATION)
        STAGE = "publish_private_metadata"
        with (work / "private-publication-receipt.json").open("x", encoding="utf-8") as receipt:
            def progress(value):
                receipt.seek(0)
                json.dump(value, receipt, sort_keys=True, indent=2)
                receipt.write("\n")
                receipt.truncate()
                receipt.flush()
                os.fsync(receipt.fileno())
            state = publisher.publish(api, base.APPLICATION, files, run, attempt, progress,
                                      application_repository=base.REPOSITORY)
            require(state["status"] == "PASS" and len(state["assets"]) == 1, "private_report_delivery")
            projection = base.body_projection(report, report_sha)
            projection["python_pe"] = observed["python_pe"]
            projection["candidate_settings"] = observed["candidate_settings"]
            projection["candidate_required_files"] = observed["candidate_required_files"]
            projection["candidate_all_required_file_hashes_match"] = True
            projection["worker_metadata"] = observed["worker_metadata"]
            while len(base.encoded(projection)) >= 55000 and projection["facts"]:
                projection["facts"].pop()
            projection["facts_projected"] = len(projection["facts"])
            require(len(base.encoded(projection)) < 55000, "full_body_projection_bound")
            STAGE = "private_metadata_projection"
            body_sha = base.append_private_body(api, publisher, state, projection)
            state["inspection_body_sha256"] = body_sha
            progress(state)
        require(source(root, args.qualification_commit) == before, "final_source_changed")
        print(json.dumps({"status": "PRIVATE_DEV4_FULL_METADATA_INSPECTED", "parts": 4,
            "input_archives": 6, "addon_bytes": ADDON_BYTES, "addon_members": ADDON_MEMBERS,
            "candidate_required_files": observed["candidate_required_files"],
            "python_resource_versions_observed": bool(observed["python_version_candidates"]),
            "metadata_report_sha256": report_sha, "private_body_sha256": body_sha,
            "private_release_id": state["id"], "private_assets": 1,
            "payload_execution": "NOT_RUN", "runtime_qualification": "NOT_RUN"}))


if __name__ == "__main__":
    try:
        main()
    except Refused as error:
        print(json.dumps({"status": "DEV4_RUNTIME_METADATA_FAILED", "stage": STAGE, "code": str(error)}),
              file=sys.stderr)
        raise SystemExit(1) from None
    except Exception:
        print(json.dumps({"status": "DEV4_RUNTIME_METADATA_FAILED", "stage": STAGE,
                          "code": "bounded_transport_or_metadata_error"}), file=sys.stderr)
        raise SystemExit(1) from None
