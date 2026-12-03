"""Collect exact original OmniVoice binary reproducibility diagnostics; never execute build inputs."""
from __future__ import annotations
import hashlib
import importlib.metadata
import importlib.util
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
RUN = 47138039602
JOB = 144365845844
ARTIFACT = 15743785236
SOURCE = "b37fdf23cc872857edff88ffb48814896d9dab56"
BRANCH = "verification/res02-omnivoice-cpu-source-20261203"
PRODUCT = "4fb660975d74a13e4d20b484bfb60d2715fb83b4"
ARCHIVE_SHA256 = "a83e1774a182431421730496ff446bbdfa2df32ed0ebee418777f823fed1a299"
ARCHIVE_BYTES = 4718489
ARTIFACT_NAME = "res02-omnivoice-cpu-observations-" + SOURCE
PREFIX = "omnivoice-cpu-observations/"
DEADLINE = time.monotonic() + 180

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, newurl):
        return None

def require(condition, message):
    if not condition:
        raise ValueError(message)

def read_bounded(response, maximum):
    data = bytearray()
    while True:
        require(time.monotonic() < DEADLINE, "Original archive read exceeded its deadline.")
        part = response.read(min(65536, maximum + 1 - len(data)))
        if not part:
            return bytes(data)
        data.extend(part)
        require(len(data) <= maximum, "Original archive response exceeded its byte bound.")

def open_api(path, *, archive=False):
    token = os.environ["GH_READ_TOKEN"]
    request = urllib.request.Request("https://api.github.com/repos/" + REPOSITORY + path,
        headers={"Authorization": "Bearer " + token,
                 "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28"})
    opener = urllib.request.build_opener(NoRedirect)
    try:
        response = opener.open(request, timeout=25)
    except urllib.error.HTTPError as error:
        if not archive or error.code not in (301, 302, 303, 307, 308):
            raise
        location = error.headers.get("Location", "")
        error.close()
        parsed = urllib.parse.urlsplit(location)
        host = (parsed.hostname or "").lower()
        require(parsed.scheme == "https" and not parsed.username and not parsed.password
                and parsed.port in (None, 443)
                and (host.endswith(".blob.core.windows.net")
                     or host.endswith(".actions.githubusercontent.com")),
                "The original archive redirect is outside the admitted artifact hosts.")
        # The repository token is never copied to the signed artifact URL.
        with opener.open(urllib.request.Request(location), timeout=25) as body:
            return read_bounded(body, ARCHIVE_BYTES)
    with response:
        return read_bounded(response, ARCHIVE_BYTES if archive else 131072)

def original_run():
    run = json.loads(open_api("/actions/runs/" + str(RUN)))
    require(run["id"] == RUN and run["head_sha"] == SOURCE
            and run["head_branch"] == BRANCH and run["run_attempt"] == 1
            and run["event"] == "push" and run["status"] == "completed"
            and run["conclusion"] == "failure"
            and run["path"] == ".github/workflows/res02-omnivoice-cpu-source.yml"
            and run["repository"]["full_name"] == REPOSITORY,
            "The original completed producer run identity changed.")
    return {key: run[key] for key in
            ("id", "head_sha", "head_branch", "run_attempt", "event", "status", "conclusion", "path")}

PE_PARSER_BLOB = "a39cddb573a60a4a635d11c543240203e66944dd"
MAX_RANGES = 64
MAX_PATH_STRINGS = 128
TEXT_FILES = ("pe-observation.json", "artifact-created.json", "native-abi.json",
              "abi-layout.json", "toolchain.cmake", "zig-rules.cmake",
              "compile_commands.json", "CMakeCache.txt", "build.ninja")
FIXED_MEMBERS = {PREFIX + "qualification.json"} | {
    PREFIX + label + "-receipt.json" for label in ("build-a", "build-b")} | {
    PREFIX + label + "/" + name for label in ("build-a", "build-b")
    for name in (*TEXT_FILES, "libomnivoice.dll")}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def load_pe_parser():
    path = Path(__file__).with_name("res02_omnivoice_cpu_pe.py")
    source = path.read_bytes()
    require(hashlib.sha1(b"blob " + str(len(source)).encode("ascii") + b"\0" + source).hexdigest()
            == PE_PARSER_BLOB, "The reviewed non-executing PE parser source changed.")
    spec = importlib.util.spec_from_file_location("_original_omnivoice_pe", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, dict(path=path.name, blob=PE_PARSER_BLOB, sha256=digest(source))


def pe_regions(raw, image):
    # The unchanged parser has already validated all PE/section physical bounds.
    pe = struct.unpack_from("<I", raw, 0x3c)[0]
    section_count = struct.unpack_from("<H", raw, pe + 6)[0]
    optional_size = struct.unpack_from("<H", raw, pe + 20)[0]
    optional = pe + 24
    header_size = struct.unpack_from("<I", raw, optional + 60)[0]
    rows = []
    for index in range(section_count):
        offset = optional + optional_size + 40 * index
        name = raw[offset:offset + 8].split(b"\0", 1)[0].decode("ascii", "backslashreplace")
        virtual_size, rva, size, physical = struct.unpack_from("<IIII", raw, offset + 8)
        rows.append(dict(name=name, rva=rva, virtual_bytes=virtual_size,
                         offset=physical, bytes=size, sha256=digest(raw[physical:physical + size])))

    def mapped(address, count):
        require(type(count) is int and 0 < count <= len(raw), "Invalid observed debug extent.")
        if address < header_size and address + count <= header_size:
            return address
        for row in rows:
            delta = address - row["rva"]
            if 0 <= delta and delta + count <= row["bytes"]:
                return row["offset"] + delta
        raise ValueError("An original PE debug range has no complete file bytes.")

    debug_rva, debug_bytes = struct.unpack_from("<II", raw, optional + 112 + 6 * 8)
    require(bool(debug_rva) == bool(debug_bytes), "Incomplete original debug directory.")
    debug = []
    if debug_rva:
        require(debug_bytes % 28 == 0 and debug_bytes // 28 <= 64,
                "Original debug directory exceeds the bounded observer.")
        start = mapped(debug_rva, debug_bytes)
        for offset in range(start, start + debug_bytes, 28):
            flags, stamp, major, minor, kind, size, address, pointer = struct.unpack_from("<IIHHIIII", raw, offset)
            require(0 <= size <= 4 * 1024**2 and 0 <= pointer <= len(raw)
                    and pointer + size <= len(raw), "Original debug payload exceeds its bound.")
            if size and address:
                require(mapped(address, size) == pointer, "Debug RVA and file pointer disagree.")
            payload = raw[pointer:pointer + size]
            row = dict(directory_offset=offset, characteristics=flags, timestamp=stamp,
                       major=major, minor=minor, type=kind, offset=pointer, bytes=size,
                       sha256=digest(payload), prefix_hex=payload[:64].hex())
            if kind == 2 and payload.startswith(b"RSDS") and len(payload) >= 25:
                path = payload[24:].split(b"\0", 1)[0]
                require(len(path) <= 4096 and b"\0" in payload[24:],
                        "Original CodeView path exceeds its bound or is unterminated.")
                row["codeview"] = dict(signature="RSDS", guid_hex=payload[4:20].hex(),
                    age=struct.unpack_from("<I", payload, 20)[0], path_bytes=len(path),
                    path_sha256=digest(path), path_utf8=path.decode("utf-8", "backslashreplace"))
            debug.append(row)
    end = max([header_size] + [row["offset"] + row["bytes"] for row in rows])
    return dict(headers=dict(offset=0, bytes=header_size, sha256=digest(raw[:header_size])),
                timestamp=dict(offset=pe + 8, value=image["timestamp"]),
                checksum=dict(offset=optional + 64, value=struct.unpack_from("<I", raw, optional + 64)[0]),
                sections=rows, debug=debug,
                overlay=dict(offset=end, bytes=len(raw) - end, sha256=digest(raw[end:])))


def path_strings(raw):
    result, total = [], 0
    hints = ("build-a", "build-b", "omnivoice-cpu", ".pdb", ".zig-cache", "/source/", "\\source\\")
    for encoding, pattern in (("ascii", rb"[\x20-\x7e]{4,}"),
                              ("utf-16-le", rb"(?:[\x20-\x7e]\x00){4,}")):
        for match in re.finditer(pattern, raw):
            payload = match.group(0)
            text = payload.decode(encoding)
            lower = text.lower()
            if not any(hint in lower for hint in hints) and not re.search(r"[A-Za-z]:[\\/]", text):
                continue
            total += 1
            if len(result) < MAX_PATH_STRINGS:
                result.append(dict(offset=match.start(), encoding=encoding, bytes=len(payload),
                    sha256=digest(payload), text=text[:1024], text_truncated=len(text) > 1024))
    return dict(matches=total, reported=result, omitted=total - len(result), maximum=MAX_PATH_STRINGS)


def binary_differences(left, right):
    # Every raw byte remains in the equality check. These observations do not
    # normalize timestamps, paths, debug records or any other mismatch.
    ranges, total_ranges, differing = [], 0, 0
    limit = max(len(left), len(right))
    start = None

    def remember(begin, end):
        nonlocal total_ranges
        total_ranges += 1
        if len(ranges) < MAX_RANGES:
            a, b = left[begin:end], right[begin:end]
            ranges.append(dict(offset=begin, end=end, bytes=end - begin,
                a_bytes=len(a), b_bytes=len(b), a_sha256=digest(a), b_sha256=digest(b),
                a_prefix_hex=a[:64].hex(), b_prefix_hex=b[:64].hex()))

    for index in range(limit):
        if index % (1024 * 1024) == 0:
            require(time.monotonic() < DEADLINE, "Binary observation exceeded its deadline.")
        different = index >= len(left) or index >= len(right) or left[index] != right[index]
        if different:
            differing += 1
            if start is None:
                start = index
        elif start is not None:
            remember(start, index)
            start = None
    if start is not None:
        remember(start, limit)
    return dict(equal=left == right, a_bytes=len(left), b_bytes=len(right),
                a_sha256=digest(left), b_sha256=digest(right), differing_byte_positions=differing,
                range_count=total_ranges, ranges=ranges,
                omitted_ranges=total_ranges - len(ranges), maximum_ranges=MAX_RANGES)


def original_json(payloads, relative):
    return json.loads(payloads[PREFIX + relative].decode("utf-8"))


def main():
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
            "Use the isolated no-bytecode UTF-8 controller.")
    require(os.environ.get("GITHUB_REPOSITORY") == REPOSITORY, "Wrong repository.")
    for name in ("universal-research-library", "carr-library"):
        require(not list(importlib.metadata.distributions(name=name)),
                "The application must remain uninstalled.")
    evidence = Path(os.environ["RUNNER_TEMP"]) / "original-omnivoice-configure-diagnostics"
    evidence.mkdir(exist_ok=False)
    report = dict(schema=1, status="FAIL", source_run=RUN, source_job=JOB,
        source_artifact=ARTIFACT, source_commit=SOURCE, python=sys.version,
        collector_commit=os.environ["GITHUB_SHA"], application_build="NOT_RUN",
        application_install="NOT_RUN", third_party_build="NOT_REPEATED",
        native_execution="NOT_RUN", model_inference="NOT_RUN",
        original_equality_requirement="UNCHANGED_RAW_BINARY_EQUALITY")
    first = None
    try:
        before = original_run()
        job = json.loads(open_api("/actions/jobs/" + str(JOB)))
        require(job["id"] == JOB and job["run_id"] == RUN
                and job["head_sha"] == SOURCE and job["status"] == "completed"
                and job["conclusion"] == "failure"
                and job["name"] == "Third-party CPU build and native ABI only",
                "The exact original native producer job changed.")
        metadata = json.loads(open_api("/actions/artifacts/" + str(ARTIFACT)))
        run = metadata["workflow_run"]
        require(metadata["id"] == ARTIFACT and metadata["name"] == ARTIFACT_NAME
                and metadata["size_in_bytes"] == ARCHIVE_BYTES
                and metadata["digest"] == "sha256:" + ARCHIVE_SHA256
                and metadata["expired"] is False
                and run["id"] == RUN and run["head_sha"] == SOURCE
                and run["head_branch"] == BRANCH,
                "The exact retained failed-producer artifact changed.")
        raw = open_api("/actions/artifacts/" + str(ARTIFACT) + "/zip", archive=True)
        require(len(raw) == ARCHIVE_BYTES and digest(raw) == ARCHIVE_SHA256,
                "The downloaded original ZIP differs from its recorded identity.")
        report["archive"] = dict(bytes=len(raw), sha256=digest(raw),
                                downloaded_and_hashed=True, metadata=metadata)
        inventory, payloads = [], {}
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entries = archive.infolist()
            require(1 <= len(entries) <= 512
                    and sum(item.file_size for item in entries) <= 32 * 1024**2,
                    "The original ZIP inventory exceeds its bound.")
            names = set()
            for item in entries:
                require(time.monotonic() < DEADLINE, "Original ZIP validation exceeded its deadline.")
                name = PurePosixPath(item.filename)
                mode = item.external_attr >> 16
                require(item.filename.casefold() not in names and not name.is_absolute()
                        and 1 <= len(name.parts) <= 8
                        and all(part not in ("", ".", "..") and ":" not in part
                                and not part.endswith((" ", ".")) for part in name.parts)
                        and "\\" not in item.filename and "\x00" not in item.filename
                        and not item.flag_bits & 1 and not stat.S_ISLNK(mode),
                        "Unexpected original ZIP member identity.")
                names.add(item.filename.casefold())
                require(not item.is_dir() and 0 <= item.file_size <= 16 * 1024**2,
                        "Original ZIP must contain bounded plain file observations.")
                payload = archive.read(item)
                require(len(payload) == item.file_size, "Original member size changed.")
                inventory.append(dict(path=item.filename, bytes=len(payload),
                    sha256=digest(payload), crc_verified=True))
                if item.filename in FIXED_MEMBERS or (
                        item.filename.startswith(PREFIX + "commands/")
                        and re.fullmatch(r"\d{2}-build-[ab]-(?:layout|native-abi)\.(?:json|stdout\.log|stderr\.log)",
                                         name.name)):
                    maximum = 16 * 1024**2 if item.filename in FIXED_MEMBERS else 4 * 1024**2
                    require(len(payload) <= maximum, "Original selected diagnostic is oversized: " + item.filename)
                    payloads[item.filename] = payload
        qualification = original_json(payloads, "qualification.json")
        require(qualification["kind"] == "res02-omnivoice-third-party-cpu-producer"
                and qualification["status"] == "FAIL"
                and qualification["source"]["control"]["commit"] == SOURCE
                and qualification["source"]["product"]["commit"] == PRODUCT
                and qualification["model_inference"] == "NOT_RUN"
                and qualification["application_build_install"] == "NOT_RUN"
                and qualification["binary_reproducibility"] == "MISMATCH"
                and qualification["error"] ==
                    "ValueError: The two independently located runtime binaries differ; both are retained."
                and [row["name"] for row in qualification["builds"]] == ["build-a", "build-b"],
                "Original failed qualification does not identify this reproducibility boundary.")
        rows = qualification["commands"]
        require(rows and all(row["status"] == "PASS" and type(row["exit_code"]) is int
                             and row["exit_code"] == 0 for row in rows)
                and rows[-1]["label"] == "build-b-native-abi",
                "The original two-build native command sequence did not complete successfully.")
        required = set(FIXED_MEMBERS)
        commands = []
        for label in ("build-a-layout", "build-a-native-abi", "build-b-layout", "build-b-native-abi"):
            matching = [row for row in rows if row["label"] == label]
            require(len(matching) == 1, "The exact original native command is ambiguous.")
            command = matching[0]
            stdout, stderr = command["stdout"], command["stderr"]
            require(re.fullmatch(r"\d{2}-" + label + r"\.stdout\.log", stdout)
                    and stderr == stdout.replace(".stdout.log", ".stderr.log"),
                    "The original successful command diagnostic paths changed.")
            receipt = stdout.replace(".stdout.log", ".json")
            selected = {PREFIX + "commands/" + name for name in (stdout, stderr, receipt)}
            required.update(selected)
            require(selected <= set(payloads)
                    and original_json(payloads, "commands/" + receipt) == command,
                    "Original command receipt differs from the original qualification.")
            commands.append(command)
        require(set(payloads) == required, "The exact original diagnostic member set is incomplete.")
        parser, parser_identity = load_pe_parser()
        report["reviewed_pe_parser"] = parser_identity
        observations, binaries = [], []
        for index, label in enumerate(("build-a", "build-b")):
            receipt = original_json(payloads, label + "-receipt.json")
            created = original_json(payloads, label + "/artifact-created.json")
            image = original_json(payloads, label + "/pe-observation.json")
            layout = original_json(payloads, label + "/abi-layout.json")
            native = original_json(payloads, label + "/native-abi.json")
            binary = payloads[PREFIX + label + "/libomnivoice.dll"]
            observed = parser.inspect_bytes(binary, "libomnivoice.dll", exports=True)
            parser.require_runtime(observed)
            identity = dict(bytes=len(binary), sha256=digest(binary))
            require(receipt == qualification["builds"][index]
                    and receipt["artifact"] == identity
                    and created == dict(status="CREATED_NOT_VALIDATED", **identity)
                    and image == observed == receipt["image"] == native["runtime"]
                    and native == receipt["native"] and native["result"] == "NATIVE_ABI_PASS"
                    and native["layout"] == layout
                    and native["version"] == qualification["source_lock"]["upstream"]["version"],
                    "Original receipts do not match the actual retained DLL bytes and native ABI.")
            for suffix, actual in (("layout", layout), ("native-abi", native)):
                command = next(row for row in commands if row["label"] == label + "-" + suffix)
                require(original_json(payloads, "commands/" + command["stdout"]) == actual,
                        "Original native stdout differs from its retained observed receipt.")
            observations.append(dict(build=label, artifact=identity, image=observed,
                regions=pe_regions(binary, observed), path_strings=path_strings(binary),
                native_result=native["result"], native_version=native["version"],
                layout_sha256=digest(payloads[PREFIX + label + "/abi-layout.json"]),
                native_sha256=digest(payloads[PREFIX + label + "/native-abi.json"])))
            binaries.append(binary)
        differences = binary_differences(*binaries)
        require(not differences["equal"] and differences["a_sha256"] != differences["b_sha256"],
                "The original claimed binary mismatch is not present in its retained bytes.")
        comparison = dict(schema=1, kind="original-omnivoice-binary-comparison",
            source_run=RUN, source_commit=SOURCE, artifact_sha256=ARCHIVE_SHA256,
            observations=observations, differences=differences,
            normalization="NOT_PERFORMED", original_producer_status="FAIL",
            reproducibility_admission="REFUSED", native_execution="NOT_RUN")
        encoded = json.dumps(comparison, ensure_ascii=True, indent=2) + "\n"
        require(len(encoded.encode("utf-8")) <= 2 * 1024**2, "Binary diagnostic output exceeds its bound.")
        (evidence / "binary-comparison.json").write_text(encoded, encoding="utf-8")
        print("ORIGINAL_OMNIVOICE_BINARY_COMPARISON " + json.dumps(comparison, ensure_ascii=True), flush=True)
        report["members"] = inventory
        report["original_successful_native_commands"] = commands
        report["original_rejection"] = qualification["error"]
        report["original_status"] = qualification["status"]
        report["binary_comparison"] = dict(bytes=len(encoded.encode("utf-8")), sha256=digest(encoded.encode("utf-8")))
        text_budget = 8 * 1024**2
        for path in sorted(payloads):
            payload = payloads[path]
            relative = PurePosixPath(path).relative_to(PurePosixPath(PREFIX))
            destination = evidence.joinpath(*relative.parts)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(payload)
            frame = dict(path=path, bytes=len(payload), sha256=digest(payload), crc_verified=True)
            if relative.suffix != ".dll" and len(payload) <= min(2 * 1024**2, text_budget):
                frame.update(decoding="utf-8-sig", text=payload.decode("utf-8-sig"))
                text_budget -= len(payload)
            else:
                frame["text_status"] = "NOT_PRINTED_BINARY_OR_OVER_CONSOLE_BOUND"
            print("ORIGINAL_OMNIVOICE_DIAGNOSTIC " + json.dumps(frame, ensure_ascii=True), flush=True)
        after = original_run()
        require(after == before, "The original run attempt changed during collection.")
        require(json.loads(open_api("/actions/artifacts/" + str(ARTIFACT))) == metadata,
                "The exact retained artifact metadata changed during collection.")
        report["run_before"] = before
        report["run_after"] = after
        report["status"] = "COLLECTED"
    except BaseException as error:
        first = error
        report["error_type"] = type(error).__name__
        report["error"] = str(error)[:4096]
    finally:
        try:
            (evidence / "collection.json").write_text(
                json.dumps(report, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")
            print("ORIGINAL_OMNIVOICE_COLLECTION " + json.dumps(report, ensure_ascii=True), flush=True)
        except BaseException as error:
            if first is None:
                first = error
            else:
                first.add_note("Preserving original collection failure after diagnostic error: " + repr(error))
    if first is not None:
        raise first
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
