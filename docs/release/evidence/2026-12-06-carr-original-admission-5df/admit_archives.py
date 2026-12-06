"""Read the same two immutable CARR archives; no tests, builds, models or activation."""
from __future__ import annotations
import argparse
import binascii
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import traceback
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

MIB = 1024 * 1024
COMPONENTS = ("native", "linux")
SOURCE = "c12c71fd09681c7bbd650a7ba74a44b254a734e5"
SOURCE_TREE = "23b90756a4febc294f87587c64358855a7557aff"
PRODUCT_TREE = "9485d25241ac03db11f5078d2956da86d2004b50"
RUN_ID = 47629973220
ORIGINAL_COMPONENT_JOBS = {"native": 146020024148, "linux": 146020024163}
REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
REPOSITORY_ID = 1341777614
LIMITS = {"members": 256, "member_bytes": 8 * MIB, "total_bytes": 64 * MIB}
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
CASE = re.compile(r"^((?:tests|scripts)/.+?\.py::.+?)[ \t]+(PASSED|FAILED|SKIPPED|ERROR|XFAIL|XPASS)(?:[ \t]+\[[ \t]*\d+%\])?[ \t]*$")
RECEIPT = re.compile(r"^(PASS|FAIL): (.+?\.py): junit_passed=(\d+), failed=(\d+), skipped=(\d+), pytest_exit=(-?\d+), elapsed_seconds=([0-9.]+)$")
SUBTEST = re.compile(r"^=+[ \t]+(\d+) passed,[ \t]+(\d+) subtests passed\b")

def require(value, message):
    if not value:
        raise ValueError(message)

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def identity(raw):
    return {"bytes": len(raw), "sha256": sha(raw),
            "git_blob": hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()}

def dumps(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("ascii")

def decoder():
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, "duplicate JSON key")
            result[key] = value
        return result
    def finite(_):
        raise ValueError("nonfinite JSON value")
    return json.JSONDecoder(object_pairs_hook=pairs, parse_constant=finite)

def decoded(raw):
    text = raw.decode("utf-8-sig") if isinstance(raw, bytes) else raw
    return decoder().decode(text)

def stamp(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)

def read(path, limit, empty=False):
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and (empty or before.st_size > 0) and before.st_size <= limit, "bounded regular input required")
    with path.open("rb", buffering=0) as stream:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "input changed before read")
        raw = stream.read(limit + 1)
        stream.seek(0)
        require(raw == stream.read(limit + 1) and len(raw) == before.st_size
                and stamp(os.fstat(stream.fileno())) == stamp(before)
                and stamp(path.lstat()) == stamp(before), "input changed while read")
    return raw

def write(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb", buffering=0) as stream:
        require(stream.write(raw) == len(raw), "short retained write")
        stream.flush()
        os.fsync(stream.fileno())
    require(read(path, max(1, len(raw)), empty=True) == raw, "retained bytes differ")

def save(path, value):
    write(path, dumps(value))

def file_identity(path, limit):
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and 0 <= before.st_size <= limit,
            "bounded regular retained file required")
    with path.open("rb", buffering=0) as stream:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "retained file changed before hashing")
        result = stream_identity(stream, before.st_size)
        require(stamp(os.fstat(stream.fileno())) == stamp(before)
                and stamp(path.lstat()) == stamp(before), "retained file changed while hashing")
    return result

def stream_identity(stream, size):
    digest = hashlib.sha256()
    blob = hashlib.sha1(b"blob " + str(size).encode("ascii") + b"\0")
    count = 0
    while block := stream.read(MIB):
        count += len(block)
        require(count <= size, "stream exceeds declared size")
        digest.update(block)
        blob.update(block)
    require(count == size, "stream size differs")
    return {"bytes": count, "sha256": digest.hexdigest(), "git_blob": blob.hexdigest()}

def safe_name(name, directory=False):
    require(type(name) is str and 0 < len(name) <= 1024 and "\0" not in name
            and "\\" not in name and ":" not in name and not name.startswith("/"),
            "unsafe ZIP member name")
    bare = name[:-1] if directory and name.endswith("/") else name
    require(bare and PurePosixPath(bare).as_posix() == bare
            and all(part not in ("", ".", "..", ".git") for part in bare.split("/"))
            and all(ord(c) >= 32 and not 127 <= ord(c) < 160 for c in bare),
            "unsafe ZIP member components")
    return bare

def admit_zip(path, expected_bytes, expected_sha256, limits, wanted_members=()):
    """Generic read-only byte/CRC admission. Never infers any product/test outcome."""
    path = Path(path)
    require(type(expected_bytes) is int and expected_bytes > 0
            and re.fullmatch(r"[0-9a-f]{64}", expected_sha256 or ""), "invalid archive identity")
    require(set(limits) == {"members", "member_bytes", "total_bytes"}
            and all(type(v) is int and v > 0 for v in limits.values()), "invalid archive bounds")
    wanted = set(wanted_members)
    for name in wanted:
        safe_name(name)
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and before.st_size == expected_bytes, "original ZIP size or type differs")
    rows, payloads, folded, offsets = {}, {}, {}, set()
    total = files = directories = 0
    with path.open("rb", buffering=0) as stream:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "ZIP changed before read")
        archive_identity = stream_identity(stream, expected_bytes)
        require(archive_identity["sha256"] == expected_sha256, "original ZIP digest differs")
        stream.seek(0)
        with zipfile.ZipFile(stream) as archive:
            infos = archive.infolist()
            require(0 < len(infos) <= limits["members"], "ZIP member count exceeds bound")
            require(sum(info.file_size for info in infos) <= limits["total_bytes"], "ZIP expands beyond total bound")
            for info in infos:
                is_directory = info.is_dir()
                bare = safe_name(info.filename, is_directory)
                require(info.orig_filename == info.filename and bare.casefold() not in folded,
                        "duplicate, NUL-truncated or case-colliding ZIP name")
                folded[bare.casefold()] = is_directory
                require(0 <= info.header_offset < expected_bytes and info.header_offset not in offsets,
                        "duplicate or invalid ZIP header offset")
                offsets.add(info.header_offset)
                mode = stat.S_IFMT(info.external_attr >> 16)
                require(mode in ((0, stat.S_IFDIR) if is_directory else (0, stat.S_IFREG))
                        and not (info.external_attr & 0x400), "symlink or special ZIP member")
                require(not info.flag_bits & (1 | 0x40 | 0x2000)
                        and info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                        "encrypted or unsupported ZIP member")
                require(0 <= info.file_size <= limits["member_bytes"]
                        and 0 <= info.compress_size <= expected_bytes
                        and (not is_directory or info.file_size == 0), "ZIP member size differs")
                digest = hashlib.sha256()
                blob = hashlib.sha1(b"blob " + str(info.file_size).encode("ascii") + b"\0")
                crc = count = 0
                chunks = [] if info.filename in wanted and not is_directory else None
                with archive.open(info, "r") as member:
                    while block := member.read(65536):
                        count += len(block)
                        require(count <= info.file_size and count <= limits["member_bytes"], "ZIP stream exceeds bound")
                        digest.update(block)
                        blob.update(block)
                        crc = binascii.crc32(block, crc)
                        if chunks is not None:
                            chunks.append(block)
                require(count == info.file_size and crc & 0xffffffff == info.CRC, "ZIP member length or CRC differs")
                total += count
                files += int(not is_directory)
                directories += int(is_directory)
                rows[info.filename] = {"kind": "directory" if is_directory else "file",
                    "bytes": count, "sha256": digest.hexdigest(), "git_blob": blob.hexdigest(),
                    "crc32": f"{crc & 0xffffffff:08x}", "compressed_bytes": info.compress_size}
                if chunks is not None:
                    payloads[info.filename] = b"".join(chunks)
        for bare in folded:
            parts = bare.split("/")
            require(all(folded.get("/".join(parts[:i]), True) is True for i in range(1, len(parts))),
                    "ZIP file/directory prefix collision")
        require(stamp(os.fstat(stream.fileno())) == stamp(before)
                and stamp(path.lstat()) == stamp(before), "original ZIP changed during admission")
        stream.seek(0)
        require(stream_identity(stream, expected_bytes) == archive_identity, "original ZIP bytes changed")
        require(stamp(os.fstat(stream.fileno())) == stamp(before)
                and stamp(path.lstat()) == stamp(before), "original ZIP changed after final hash")
    return ({"schema": "carr.original-zip-byte-crc-admission/1",
             "status": "ORIGINAL_ZIP_BYTES_AND_CRC_ADMITTED", "archive": archive_identity,
             "members": rows, "member_count": len(rows), "file_count": files,
             "directory_count": directories, "total_uncompressed_bytes": total,
             "member_content_read_passes": 1, "product_outcome": "NOT_INFERRED"}, payloads)

def utc(value):
    require(type(value) is str, "UTC timestamp required")
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(result.tzinfo is not None and result.utcoffset().total_seconds() == 0, "timestamp is not UTC")
    return result

def check_metadata(meta, cfg, key):
    expected = cfg["artifacts"][key]
    require(meta.get("id") == expected["id"] and meta.get("name") == expected["name"]
            and meta.get("size_in_bytes") == expected["bytes"]
            and meta.get("digest") == "sha256:" + expected["sha256"]
            and meta.get("created_at") == expected["created_at"] and meta.get("expired") is False,
            "original artifact identity differs")
    expires = utc(meta.get("expires_at"))
    require(expires > datetime.now(timezone.utc) and expires > utc(meta["created_at"]), "artifact is expired")
    run = meta.get("workflow_run", {})
    require(run.get("id") == cfg["original_run_id"] and run.get("head_sha") == cfg["source_commit"]
            and run.get("head_branch") == cfg["source_branch"]
            and run.get("repository_id") == cfg["repository_id"]
            and run.get("head_repository_id") == cfg["repository_id"], "artifact run/source/repository differs")
    return {"artifact_id": meta["id"], "name": meta["name"], "bytes": meta["size_in_bytes"],
            "sha256": expected["sha256"], "created_at": meta["created_at"],
            "current_expires_at": meta["expires_at"], "previously_observed_expires_at": expected["expires_at"],
            "run_id": cfg["original_run_id"], "original_run_attempt": cfg["original_run_attempt"],
            "attempt_basis": "original selected immutable artifact and held attempt1 log/job metadata; artifacts API has no attempt field"}

def checkout_root(path):
    for candidate in (path, *path.parents):
        if candidate.is_dir() and (candidate / ".git").exists():
            return candidate
    raise ValueError("reviewed checkout root missing")

def prepare(args, cfg):
    require(not args.work.exists(), "fresh receiving area required")
    roots = {checkout_root(Path(__file__).resolve()), checkout_root(args.junit_reader)}
    require(all(not args.work.is_relative_to(root) and not root.is_relative_to(args.work) for root in roots),
            "receiving work must be outside control/assets")
    args.work.mkdir(mode=0o700, parents=True)
    private = args.work / "private"
    private.mkdir(mode=0o700)
    write(private / "control/bindings.json", read(args.bindings, MIB))
    write(private / "control/admit_archives.py", read(Path(__file__), MIB))
    reader = read(args.junit_reader, MIB)
    require(identity(reader) == cfg["junit_reader"], "unchanged JUnit reader pin differs")
    write(private / "control/res15_check_junit.py", reader)
    for key in COMPONENTS:
        wanted = cfg["expectations"][key]
        name = wanted["file"]
        require(safe_name(name) == name and "/" not in name, "expectation filename differs")
        raw = read(args.expectations_dir / name, MIB)
        require(identity(raw) == {k: wanted[k] for k in ("bytes", "sha256", "git_blob")}, "expectation pin differs")
        data = decoded(raw)
        require(data.get("schema") == "carr.same-original-expectations/1"
                and data.get("component") == key and data.get("source_commit") == SOURCE, "expectation source differs")
        write(private / "control" / name, raw)
    save(private / "prepare.json", {"status": "PINNED_READERS_AND_EXPECTATIONS_STAGED",
         "product_executions": 0, "new_original_selection": False})

def api(args, cfg):
    private = args.work / "private"
    token = os.environ.get("ACTIONS_READ_TOKEN", "")
    require(token, "read-only artifact metadata token required")
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **kw):
            return None
    client = urllib.request.build_opener(NoRedirect())
    for key in COMPONENTS:
        target = private / "api" / (key + ".json")
        request_record = private / "api" / (key + "-request.json")
        require(not target.exists() and not request_record.exists(), "artifact metadata already requested")
        url = "https://api.github.com/repos/" + REPOSITORY + "/actions/artifacts/" + str(cfg["artifacts"][key]["id"])
        save(request_record, {"method": "GET", "artifact_id": cfg["artifacts"][key]["id"],
                             "request_count": 1, "authorization_retained": False})
        request = urllib.request.Request(url, headers={"Authorization": "Bearer " + token,
                    "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
        with client.open(request, timeout=30) as response:
            require(response.status == 200, "artifact metadata response is not success")
            raw = response.read(2 * MIB + 1)
        require(len(raw) <= 2 * MIB, "artifact metadata exceeds bound")
        write(target, raw)
        save(private / "api" / (key + "-verified.json"), check_metadata(decoded(raw), cfg, key))

def expectation(args, cfg, key):
    row = cfg["expectations"][key]
    raw = read(args.work / "private/control" / row["file"], MIB)
    require(identity(raw) == {k: row[k] for k in ("bytes", "sha256", "git_blob")}, "retained expectation changed")
    return decoded(raw)

def text(raw):
    return raw.decode("utf-8-sig")

def lines(raw):
    return [ANSI.sub("", line[:-1] if line.endswith("\r") else line) for line in text(raw).split("\n")]

def objects(raw):
    value = "\n".join(lines(raw))
    result, end = [], 0
    reader = decoder()
    for match in re.finditer(r"(?m)^[ \t]*\{", value):
        start = value.index("{", match.start(), match.end())
        if start < end:
            continue
        obj, end = reader.raw_decode(value, start)
        require(type(obj) is dict, "root JSON object required")
        result.append(obj)
    return result

def node_digest(nodes, mode):
    if mode == "lf-final-newline":
        raw = ("\n".join(nodes) + "\n").encode("utf-8")
    else:
        require(mode == "json-compact-utf8", "unknown node identity encoding")
        raw = json.dumps(nodes, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return sha(raw)

def read_outcomes(raw, modules, kind, mode):
    expected = {row[0]: row for row in modules}
    nodes = {name: [] for name in expected}
    all_nodes, receipts, subtests = [], {}, []
    current = None
    for line in lines(raw):
        found = CASE.fullmatch(line)
        if found:
            node, outcome = found.groups()
            module = node.split("::", 1)[0]
            require(module in expected and outcome == "PASSED", "unexpected or nonpassing terminal case")
            nodes[module].append(node)
            all_nodes.append(node)
            current = module
        found = RECEIPT.fullmatch(line)
        if found:
            status, module, passed, failed, skipped, exit_code, elapsed = found.groups()
            require(module in expected and module not in receipts and status == "PASS"
                    and int(passed) == expected[module][1] and int(failed) == int(skipped) == int(exit_code) == 0,
                    "strict whole-module receipt differs")
            receipts[module] = {"passed": int(passed), "failed": 0, "skipped": 0, "pytest_exit": 0}
        found = SUBTEST.match(line)
        if found:
            require(current in expected, "subtest summary lacks observed parent module")
            subtests.append([current, int(found.group(1)), int(found.group(2))])
    require(len(all_nodes) == len(set(all_nodes)), "duplicate terminal node ID")
    report = []
    for module, count, digest in modules:
        require(len(nodes[module]) == count and node_digest(nodes[module], mode) == digest,
                "whole-module case identity differs")
        report.append({"module": module, "passed": count, "ordered_nodeids_sha256": digest})
    if kind == "strict":
        require(set(receipts) == set(expected), "missing strict module receipt")
    else:
        require(kind == "assistant" and not receipts, "outcome stream kind differs")
    return {"modules": report, "passed": len(all_nodes), "duplicates": 0, "failed": 0, "skipped": 0,
            "subtest_summaries": subtests, "ordered_nodeids_sha256": node_digest(all_nodes, mode)}, all_nodes

def needed_members(expected):
    names = {expected["tested_commit_file"]}
    names.update(group["file"] for group in expected["groups"])
    for probe in expected.get("probes", []):
        names.add(probe["txt"])
        if probe.get("json") is not None:
            names.add(probe["json"])
    assistant = expected.get("assistant")
    if assistant:
        names.add(assistant["summary_file"])
        for row in assistant["reports"]:
            names.update((row["json"], row["xml"]))
    for name in names:
        safe_name(name)
    return names

def check_selection(record, row, count, policy):
    require(type(record) is dict and record.get("suite") == row["module"] and record.get("status") == "PASS"
            and record.get("platform") == "linux" and record.get("collected") == count
            and record.get("selected") == count and record.get("deselected") == []
            and record.get("unexpected_skips") == [] and record.get("policy_sha256") == policy
            and record.get("source_sha256") == row["source_sha256"], "original assistant selection differs")

def check_assistant(args, cfg, expected, payloads):
    spec = expected["assistant"]
    modules = {r[0]: r for r in expected["modules"]}
    summary = decoded(payloads[spec["summary_file"]])
    selected = [r["module"] for r in spec["reports"]]
    require(summary.get("status") == "PASS" and summary.get("platform") == "linux"
            and summary.get("modules") == selected, "assistant summary module inventory differs")
    records = summary.get("results")
    require(type(records) is list and [r.get("suite") for r in records] == selected,
            "assistant summary result inventory differs")
    stream_name = next(g["file"] for g in expected["groups"] if g["kind"] == "assistant")
    printed = [r for r in objects(payloads[stream_name]) if "suite" in r and "pytest_exit" in r]
    require(len(printed) == len(selected) and {r["suite"] for r in printed} == set(selected),
            "assistant printed result inventory differs")
    reader_raw = read(args.work / "private/control/res15_check_junit.py", MIB)
    require(identity(reader_raw) == cfg["junit_reader"], "retained JUnit reader changed")
    namespace = {"__name__": "_read_only_existing_junit_reader", "__file__": str(args.junit_reader)}
    exec(compile(reader_raw, str(args.junit_reader), "exec"), namespace)
    results = []
    for row, record in zip(spec["reports"], records):
        module = row["module"]
        count = modules[module][1]
        selection = decoded(payloads[row["json"]])
        check_selection(selection, row, count, spec["policy_sha256"])
        require(record.get("status") == "PASS" and record.get("pytest_exit") == 0
                and record.get("passed") == count and record.get("failed") == record.get("skipped") == 0
                and record.get("selection") == selection
                and next(r for r in printed if r["suite"] == module) == record,
                "assistant successful receipt differs")
        xml_raw = payloads[row["xml"]]
        xml_path = args.work / "private/verified-junit" / (sha(module.encode("utf-8"))[:16] + ".xml")
        write(xml_path, xml_raw)
        require(namespace["require_pass"](xml_path) == count, "existing strict JUnit reader refused parent count")
        cases = list(ET.fromstring(xml_raw).iter("testcase"))
        require(all(case.get("classname") == row["classname"] for case in cases), "JUnit module classname differs")
        nodes = [module + "::" + case.get("name", "") for case in cases]
        require(node_digest(nodes, expected["nodeid_digest"]) == modules[module][2],
                "original JUnit case identity differs from held terminal log")
        results.append({"module": module, "passed": count, "xml": identity(xml_raw),
                        "selection": identity(payloads[row["json"]]), "existing_require_pass": "PASS"})
    return results

def check_native(expected, payloads):
    result = []
    for row in expected["probes"]:
        reports = [obj for obj in objects(payloads[row["txt"]]) if "status" in obj]
        require(len(reports) == 1, "native status object inventory differs")
        obj = reports[0]
        for key, value in row["equals"].items():
            require(key in obj and type(obj[key]) is type(value) and obj[key] == value, "native original field differs")
        for key, size in row["lengths"].items():
            require(key in obj and type(obj[key]) in (list, dict) and len(obj[key]) == size, "native original count differs")
        counterpart = None
        if row.get("json") is not None:
            counterpart = decoded(payloads[row["json"]])
            require(counterpart == obj, "native JSON/TXT report objects differ")
        result.append({"txt": row["txt"], "json": row.get("json"), "observed": obj,
                       "existing_fields_match": True, "separate_json_matches": counterpart is not None})
    return result

def admit(args, cfg):
    private = args.work / "private"
    expected, containers, payloads = {}, {}, {}
    for key in COMPONENTS:
        expected[key] = expectation(args, cfg, key)
        meta = decoded(read(private / "api" / (key + ".json"), 2 * MIB))
        check_metadata(meta, cfg, key)
        incoming = private / "incoming" / key
        entries = list(incoming.iterdir())
        require(len(entries) == 1, "one original archive per component required")
        pin = cfg["artifacts"][key]
        manifest, data = admit_zip(entries[0], pin["bytes"], pin["sha256"], LIMITS, needed_members(expected[key]))
        containers[key] = manifest
        payloads[key] = data
        save(private / "archive-manifests" / (key + ".json"), manifest)
    save(private / "archive-admission.json", {"status": "BOTH_ORIGINAL_ZIP_BYTES_AND_CRC_ADMITTED",
         "product_outcome": "NOT_INFERRED", "archives": {k: containers[k]["archive"] for k in COMPONENTS}})
    results = {}
    for key in COMPONENTS:
        spec, data = expected[key], payloads[key]
        require(needed_members(spec) <= data.keys(), "required original report member is absent")
        require(text(data[spec["tested_commit_file"]]) in (SOURCE, SOURCE + "\n", SOURCE + "\r\n"),
                "original tested source differs")
        groups, all_nodes, subtests = [], [], []
        for group in spec["groups"]:
            start, end = group["module_range"]
            report, nodes = read_outcomes(data[group["file"]], spec["modules"][start:end],
                                          group["kind"], spec["nodeid_digest"])
            groups.append({"file": group["file"], **report})
            all_nodes.extend(nodes)
            subtests.extend(report["subtest_summaries"])
        require(len(all_nodes) == len(set(all_nodes)) == spec["overall"]["cases"]
                and sum(len(g["modules"]) for g in groups) == spec["overall"]["modules"],
                "complete original parent population differs")
        require(sorted(subtests) == sorted(spec["typed_subtest_summaries"]), "passed-subtest summary observations differ")
        result = {"status": "EXISTING_ORIGINAL_OUTCOMES_MATCH", "groups": groups,
                  "original_job_id": ORIGINAL_COMPONENT_JOBS[key], "original_run_attempt": 1,
                  "parent_cases": len(all_nodes), "modules": spec["overall"]["modules"],
                  "typed_subtest_summaries": subtests,
                  "typed_subtest_summary_total": sum(r[2] for r in subtests),
                  "individual_subreport_ledger_admission": "NOT_CLAIMED",
                  "observed_log_nodeids_sha256": node_digest(all_nodes, spec["nodeid_digest"]),
                  "held_full_job_log_order_digest_matches":
                    node_digest(all_nodes, spec["nodeid_digest"]) == spec["overall"]["observed_log_nodeids_sha256"]}
        if key == "native":
            result["native_probes"] = check_native(spec, data)
        else:
            result["retained_xml"] = check_assistant(args, cfg, spec, data)
        results[key] = result
    save(private / "admission.json", {"schema": "carr.same-original-admission/1",
         "status": "SAME_TWO_ORIGINAL_ARCHIVES_AND_SUPPORTED_OUTCOMES_ADMITTED",
         "source": SOURCE, "original_run_id": RUN_ID, "original_run_attempt": 1,
         "components": results, "whole_carr_run_outcome": "NOT_INFERRED",
         "acquisition": {"same_immutable_selected_artifacts": True,
                        "additional_transport_action_invocations": {"native": 1, "linux": 1},
                        "low_level_http_transfer_count": "NOT_CLAIMED_ACTION_INTERNAL_RETRIES_POSSIBLE"},
         "product_executions": 0, "new_tests": 0, "models": 0, "freezer_or_collection": 0,
         "source_or_owner_activation": "NOT_RUN",
         "normalization": "UTF8 leading BOM only; split LF and remove terminal CR; strip ANSI CSI for parsing only; preserve internal spaces, escapes and original ZIP bytes"})

def seal(args, cfg):
    private = args.work / "private"
    require(private.is_dir(), "no receiving state to retain")
    members, total = {}, 0
    for path in sorted(private.rglob("*")):
        require(not path.is_symlink(), "retention symlink refused")
        if path.is_dir():
            continue
        name = safe_name(path.relative_to(private).as_posix())
        require(name != "retention-manifest.json", "retention was already sealed")
        row = file_identity(path, 64 * MIB)
        members[name] = row
        total += row["bytes"]
        require(len(members) <= 1024 and total <= 256 * MIB, "retention bounds exceeded")
    save(private / "retention-manifest.json", {"schema": "carr.same-original-retention/1",
         "source": SOURCE, "original_run_id": RUN_ID, "members": members, "total_bytes": total,
         "product_outcome": "See actual admission or failure record; retention is not product acceptance",
         "product_executions": 0, "source_or_owner_activation": "NOT_RUN"})

def emit(args, cfg):
    private = args.work / "private"
    artifact_id = os.environ.get("RETAINED_ARTIFACT_ID", "")
    digest = os.environ.get("RETAINED_ARTIFACT_DIGEST", "")
    require(re.fullmatch(r"[1-9][0-9]*", artifact_id or "")
            and re.fullmatch(r"(sha256:)?[0-9a-f]{64}", digest or ""), "successful original retention required")
    retained = decoded(read(private / "retention-manifest.json", 8 * MIB))
    for name, row in retained["members"].items():
        require(file_identity(private / safe_name(name), 64 * MIB) == row, "retained original changed")
    raw = read(private / "admission.json", 16 * MIB)
    admission = decoded(raw)
    require(admission.get("status") == "SAME_TWO_ORIGINAL_ARCHIVES_AND_SUPPORTED_OUTCOMES_ADMITTED",
            "outcome admission must succeed before public emission")
    summary = {"event": "CARR_SAME_ORIGINAL_ADMISSION_V1", "source": SOURCE, "original_run_id": RUN_ID,
               "original_run_attempt": 1, "retained_artifact_id": int(artifact_id),
               "retained_artifact_digest": digest, "admission_report": identity(raw),
               "retention_manifest": file_identity(private / "retention-manifest.json", 8 * MIB),
               "components": {}, "whole_carr_run_outcome": "NOT_INFERRED",
               "product_executions": 0, "new_tests": 0,
               "source_or_owner_activation": "NOT_RUN"}
    for key in COMPONENTS:
        result = admission["components"][key]
        manifest = decoded(read(private / "archive-manifests" / (key + ".json"), 8 * MIB))
        incoming = list((private / "incoming" / key).iterdir())
        require(len(incoming) == 1, "retained original archive selection changed")
        pin = cfg["artifacts"][key]
        current = file_identity(incoming[0], pin["bytes"])
        require(current == manifest["archive"] and current["bytes"] == pin["bytes"]
                and current["sha256"] == pin["sha256"]
                and retained["members"].get(incoming[0].relative_to(private).as_posix()) == current,
                "retained original ZIP no longer matches admitted immutable bytes")
        summary["components"][key] = {"archive": manifest["archive"], "member_count": manifest["member_count"],
             "original_job_id": ORIGINAL_COMPONENT_JOBS[key], "original_run_attempt": 1,
             "file_count": manifest["file_count"], "total_uncompressed_bytes": manifest["total_uncompressed_bytes"],
             "modules": result["modules"], "parent_cases": result["parent_cases"],
             "typed_subtest_summary_total": result["typed_subtest_summary_total"],
             "native_status_objects": len(result.get("native_probes", [])),
             "retained_junit_modules": len(result.get("retained_xml", [])),
             "observed_log_nodeids_sha256": result["observed_log_nodeids_sha256"],
             "held_full_job_log_order_digest_matches": result["held_full_job_log_order_digest_matches"]}
    print(json.dumps(summary, sort_keys=True, ensure_ascii=True), flush=True)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "api", "admit", "seal", "emit"))
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--bindings", required=True, type=Path)
    parser.add_argument("--bindings-sha256", required=True)
    parser.add_argument("--program-sha256", required=True)
    parser.add_argument("--expectations-dir", required=True, type=Path)
    parser.add_argument("--junit-reader", required=True, type=Path)
    args = parser.parse_args()
    try:
        os.umask(0o077)
        require(sys.version_info[:3] == (3, 11, 18) and sys.flags.isolated
                and sys.flags.dont_write_bytecode and not sys.flags.optimize, "exact isolated no-bytecode Python required")
        require(sha(read(Path(__file__), MIB)) == args.program_sha256, "program identity differs")
        raw = read(args.bindings, MIB)
        require(sha(raw) == args.bindings_sha256, "binding identity differs")
        cfg = decoded(raw)
        require(cfg.get("schema") == "carr.same-original-zip-admission/1"
                and cfg.get("repository") == REPOSITORY and cfg.get("repository_id") == REPOSITORY_ID
                and cfg.get("source_commit") == SOURCE and cfg.get("source_tree") == SOURCE_TREE
                and cfg.get("product_tree") == PRODUCT_TREE and cfg.get("original_run_id") == RUN_ID
                and cfg.get("original_run_attempt") == 1
                and set(cfg["artifacts"]) == set(COMPONENTS)
                and set(cfg["expectations"]) == set(COMPONENTS), "fixed original binding differs")
        require(os.environ.get("GITHUB_REPOSITORY") == REPOSITORY
                and os.environ.get("GITHUB_EVENT_NAME") == "push"
                and os.environ.get("GITHUB_REF") == "refs/heads/" + cfg["transport_branch"]
                and os.environ.get("GITHUB_RUN_ATTEMPT") == "1", "one exact receiving route/attempt required")
        args.work = args.work.resolve()
        args.bindings = args.bindings.resolve(strict=True)
        args.expectations_dir = args.expectations_dir.resolve(strict=True)
        args.junit_reader = args.junit_reader.resolve(strict=True)
        {"prepare": prepare, "api": api, "admit": admit, "seal": seal, "emit": emit}[args.phase](args, cfg)
        if args.phase != "emit":
            print(json.dumps({"event": "CARR_ORIGINAL_RECEIVING_STAGE_V1", "phase": args.phase, "status": "PASS"}), flush=True)
        return 0
    except Exception as exc:
        private = args.work / "private"
        if private.is_dir():
            target = private / ("failure-" + args.phase + ".json")
            if not target.exists():
                try:
                    save(target, {"phase": args.phase, "error_type": type(exc).__name__,
                         "error": str(exc), "traceback": traceback.format_exc(),
                         "product_executions": 0, "source_or_owner_activation": "NOT_RUN"})
                except Exception:
                    pass
        print(json.dumps({"event": "CARR_ORIGINAL_RECEIVING_STAGE_V1", "phase": args.phase,
                         "status": "REFUSED", "error_type": type(exc).__name__}), flush=True)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
