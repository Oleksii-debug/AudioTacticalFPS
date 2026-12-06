"""Transport existing original admission and rendering; never run a proof or freeze.

NEW container/transport adapter, not the historical local verifier. All original
2031/518/c91/443 program bytes remain pinned and unchanged. Raw originals stay in
the bounded retained artifact. Only two intended public controls enter stdout.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import tarfile
import time
import traceback
import urllib.request
import zipfile

MIB = 1024 * 1024
OUTER_NAMES = {
    "recovery-summary.json": MIB,
    "retained-originals-manifest.json": 8 * MIB,
    "sealed.json": MIB,
    "retained-originals.tar.gz": 128 * MIB,
}
PROOF_CASES = (
    ("positive-depth87", "PASS"), ("negative-fixture-byte", "REFUSE"),
    ("negative-workflow-budget", "REFUSE"), ("negative-runner-postimage", "REFUSE"),
    ("negative-real-depth2", "REFUSE"), ("restored-positive-depth87", "PASS"),
)
REFUSALS = {
    "wrong-source": "The explicit reviewed successor source differs.",
    "wrong-proof-hash": "The reviewed successor binding proof changed.",
    "wrong-producer": "The primary source-binding proof belongs to another O/S or outcome.",
    "wrong-source-pin": "The successful successor proof has stale source or allocation pins.",
    "wrong-ordinary-allocation": "The successful successor proof has stale source or allocation pins.",
    "wrong-finite-chain": "The successful proof does not retain its exact historical binding.",
}
API_NAMES = ("owner-producer-run.json", "owner-producer-attempt-jobs.json",
             "owner-producer-artifacts.json")

def require(value, label):
    if not value:
        raise ValueError(label)

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def ident(raw):
    return {"bytes": len(raw), "sha256": sha(raw),
            "git_blob": hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()}

def id2(raw):
    return {"bytes": len(raw), "sha256": sha(raw)}

def dumps(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2,
                       allow_nan=False) + "\n").encode("ascii")

def decoded(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, "duplicate JSON key")
            result[key] = value
        return result
    def finite(_):
        raise ValueError("non-finite JSON")
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=finite)

def stamp(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)

def read(path, limit, empty=False):
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and (empty or before.st_size > 0) and before.st_size <= limit,
            "regular bounded original required")
    with path.open("rb", buffering=0) as stream:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "input changed before read")
        raw = stream.read(limit + 1)
        stream.seek(0)
        require(raw == stream.read(limit + 1) and len(raw) == before.st_size
                and stamp(os.fstat(stream.fileno())) == stamp(before)
                and stamp(path.lstat()) == stamp(before), "input changed during read")
    return raw

def write(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb", buffering=0) as stream:
        require(stream.write(raw) == len(raw), "incomplete write")
        stream.flush()
        os.fsync(stream.fileno())
    require(read(path, max(1, len(raw)), empty=True) == raw, "written bytes changed")

def save(path, value):
    write(path, dumps(value))

def file_identity(path, limit):
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and 0 <= before.st_size <= limit, "regular bounded retained file required")
    digest = hashlib.sha256()
    git_digest = hashlib.sha1(b"blob " + str(before.st_size).encode("ascii") + b"\0")
    count = 0
    with path.open("rb", buffering=0) as stream:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "file changed before hashing")
        while block := stream.read(MIB):
            count += len(block)
            require(count <= limit, "file exceeds bound")
            digest.update(block)
            git_digest.update(block)
        require(count == before.st_size and stamp(os.fstat(stream.fileno())) == stamp(before)
                and stamp(path.lstat()) == stamp(before), "file changed during hashing")
    return {"bytes": count, "sha256": digest.hexdigest(), "git_blob": git_digest.hexdigest()}

def safe_name(name):
    require(type(name) is str and 0 < len(name) <= 1024 and "\\" not in name
            and ":" not in name and not name.startswith("/")
            and PurePosixPath(name).as_posix() == name
            and all(part not in ("", ".", "..", ".git") for part in name.split("/"))
            and all(ord(c) >= 32 and not 127 <= ord(c) < 160 for c in name),
            "unsafe original name")
    return name

def json_file(path, limit=32 * MIB):
    return decoded(read(path, limit))

def moment(value):
    require(type(value) is str, "missing original timestamp")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(parsed.tzinfo is not None, "timestamp must include timezone")
    return parsed

def git(root, *args):
    return subprocess.check_output(
        ["git", "--no-replace-objects", "-C", str(root), *args],
        stderr=subprocess.PIPE, timeout=30, text=True).strip()

def asset_map(cfg):
    return {row["key"]: row for row in cfg["assets"]}

def template_files(work):
    return work / "private" / "templates"

def load_renderer(work, cfg):
    assets = asset_map(cfg)
    path = work / "private/tools/renderer.py"
    raw = read(path, 2 * MIB)
    require(sha(raw) == assets["renderer"]["sha256"], "renderer pin differs")
    namespace = {"__name__": "_existing_readonly_receipt_reader", "__file__": str(path)}
    exec(compile(raw, str(path), "exec"), namespace)
    originals, helper = namespace["templates"](template_files(work), assets["workflow"]["sha256"])
    return namespace, originals, helper

def prepare(args, cfg):
    require(sys.version_info[:3] == (3, 11, 18) and not sys.flags.optimize,
            "exact transport Python and active assertions required")
    require(not args.work.exists(), "fresh transport work area required")
    args.work.mkdir(mode=0o700, parents=True)
    private = args.work / "private"
    private.mkdir(mode=0o700)
    save(private / "profile.json", cfg["profile"])
    require(sha(read(private / "profile.json", MIB)) == cfg["profile_sha256"],
            "profile byte pin differs")
    write(private / "transport/bindings.json", args.bindings.read_bytes())
    write(private / "transport/receive_and_render.py", Path(__file__).read_bytes())
    owner = args.assets / "owner"
    require(git(owner, "rev-parse", "HEAD") == cfg["profile"]["source_commit"]
            and git(owner, "rev-parse", "HEAD^{tree}") == cfg["profile"]["source_tree"]
            and git(owner, "show", "-s", "--format=%P", "HEAD").split() == [cfg["source"]["commit"]]
            and git(owner, "rev-parse", cfg["source"]["commit"] + "^{tree}") == cfg["source"]["tree"]
            and git(owner, "rev-parse", "HEAD:carr-library") == cfg["source"]["product_tree"]
            and not git(owner, "status", "--porcelain", "--untracked-files=no"),
            "exact clean owner checkout required")
    rows = asset_map(cfg)
    for key, row in rows.items():
        checkout = args.assets / row["checkout"]
        require(git(checkout, "rev-parse", "HEAD") == row["ref"], "asset commit differs")
        raw = read(checkout / row["path"], 2 * MIB)
        require(ident(raw) == {k: row[k] for k in ("bytes", "sha256", "git_blob")},
                "immutable existing program differs")
        target = private / ("tools/" + key + ".py") if key in ("receiver", "renderer") else template_files(args.work) / row["path"]
        write(target, raw)
    fixed = Path(cfg["transport"]["fixed_template_root"]) / rows["helper"]["path"]
    require(fixed.parent.is_dir() and not fixed.exists(), "fresh literal 2031 helper location required")
    write(fixed, read(template_files(args.work) / rows["helper"]["path"], 2 * MIB))
    lock = read(owner / cfg["packaging"]["lock_path"], 2 * MIB)
    require(ident(lock)["git_blob"] == cfg["packaging"]["lock_blob"]
            and cfg["packaging"]["stanza"] in lock.decode("utf-8"),
            "existing packaging dependency lock differs")
    write(private / "packaging.lock", cfg["packaging"]["stanza"].encode("ascii"))
    save(private / "stage-prepare.json", {"status": "PINNED_EXISTING_PROGRAMS_STAGED", "profile_sha256": cfg["profile_sha256"]})

def fetch_api(args, cfg):
    private = args.work / "private"
    require(not (private / "api").exists(), "API originals already captured")
    api = private / "api"
    api.mkdir()
    token = os.environ.get("ACTIONS_READ_TOKEN", "")
    require(token and os.environ.get("GITHUB_REPOSITORY") == cfg["repository"],
            "repository-bound read-only token required")
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **kw):
            return None
    client = urllib.request.build_opener(NoRedirect())
    def get(relative, target):
        request = urllib.request.Request("https://api.github.com/repos/" + cfg["repository"] + relative,
            headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
                     "X-GitHub-Api-Version": "2022-11-28"})
        with client.open(request, timeout=30) as response:
            require(response.status == 200, "metadata response is not success")
            raw = response.read(2 * MIB + 1)
        require(len(raw) <= 2 * MIB, "metadata exceeds existing cap")
        write(api / target, raw)
        return decoded(raw)
    p = cfg["profile"]
    prefix = "/actions/runs/" + str(p["run_id"])
    run = get(prefix, API_NAMES[0])
    require(run.get("id") == p["run_id"] and run.get("run_attempt") == p["run_attempt"]
            and run.get("workflow_id") == p["workflow_id"] and run.get("head_sha") == p["source_commit"]
            and run.get("status") == "completed" and run.get("conclusion") == "success",
            "core is not the exact successful owner")
    jobs = get(prefix + "/attempts/" + str(p["run_attempt"]) + "/jobs?per_page=100", API_NAMES[1])
    require(jobs.get("total_count") == 1 and len(jobs.get("jobs", [])) == 1
            and jobs["jobs"][0].get("id") == p["job_id"]
            and jobs["jobs"][0].get("status") == "completed"
            and jobs["jobs"][0].get("conclusion") == "success", "exact successful job required")
    get(prefix + "/artifacts?per_page=100", API_NAMES[2])
    prep = cfg["preparation"]
    prun = get("/actions/runs/" + str(prep["run_id"]), "preparation-run.json")
    pjobs = get("/actions/runs/" + str(prep["run_id"]) + "/attempts/1/jobs?per_page=100", "preparation-attempt-jobs.json")
    require(pjobs.get("total_count") == 1 and len(pjobs.get("jobs", [])) == 1
            and pjobs["jobs"][0].get("id") == prep["job_id"]
            and pjobs["jobs"][0].get("runner_id") == prep["runner_id"]
            and pjobs["jobs"][0].get("run_id") == prep["run_id"]
            and pjobs["jobs"][0].get("head_sha") == prep["control"]
            and pjobs["jobs"][0].get("status") == "completed"
            and pjobs["jobs"][0].get("conclusion") == "success", "exact preparation job differs")
    require(prun.get("id") == prep["run_id"] and prun.get("run_attempt") == prep["run_attempt"]
            and prun.get("workflow_id") == prep["workflow_id"] and prun.get("head_sha") == prep["control"]
            and prun.get("status") == "completed" and prun.get("conclusion") == "success",
            "original preparation run differs")
    art = get("/actions/artifacts/" + str(prep["artifact_id"]), "preparation-artifact.json")
    require(art.get("id") == prep["artifact_id"] and art.get("name") == prep["artifact_name"]
            and art.get("size_in_bytes") == prep["bytes"] and art.get("digest") == "sha256:" + prep["sha256"]
            and art.get("expired") is False
            and art.get("workflow_run", {}).get("id") == prep["run_id"]
            and art["workflow_run"].get("head_sha") == prep["control"]
            and art["workflow_run"].get("repository_id") == prep["repository_id"]
            and art["workflow_run"].get("head_repository_id") == prep["repository_id"],
            "first-freeze original artifact identity differs")
    save(private / "stage-api.json", {"status": "ORIGINAL_API_BYTES_CAPTURED", "owner_api_files": list(API_NAMES),
         "owner_outcome": "SUCCESS_OBSERVED_PENDING_UNCHANGED_ADMISSION"})

class BoundedReader:
    def __init__(self, source, limit):
        self.source, self.limit, self.count = source, limit, 0
    def read(self, size=-1):
        require(size >= 0, "unbounded decompression request")
        raw = self.source.read(min(size, self.limit - self.count + 1))
        self.count += len(raw)
        require(self.count <= self.limit, "decompressed TAR exceeds bound")
        return raw

def unpack_preparation(args, cfg):
    prep = cfg["preparation"]
    private = args.work / "private"
    incoming = private / "preparation-download"
    entries = list(incoming.iterdir())
    require(len(entries) == 1, "one preparation ZIP required")
    original = entries[0]
    before = file_identity(original, 128 * MIB)
    require(before["bytes"] == prep["bytes"] and before["sha256"] == prep["sha256"],
            "preparation original ZIP bytes differ")
    outer = private / "preparation-outer"
    outer.mkdir()
    with original.open("rb") as stream:
        end = zipfile._EndRecData(stream)
        require(end is not None and end[zipfile._ECD_ENTRIES_TOTAL] == 4
                and end[zipfile._ECD_ENTRIES_THIS_DISK] == 4
                and end[zipfile._ECD_DISK_NUMBER] == end[zipfile._ECD_DISK_START] == 0
                and end[zipfile._ECD_SIZE] <= 8 * MIB
                and 0 <= end[zipfile._ECD_OFFSET] <= end[zipfile._ECD_OFFSET] + end[zipfile._ECD_SIZE] <= prep["bytes"],
                "preparation ZIP directory differs")
        stream.seek(0)
        with zipfile.ZipFile(stream) as archive:
            infos = archive.infolist()
            require(len(infos) == 4 and {x.filename for x in infos} == set(OUTER_NAMES),
                    "preparation ZIP exact outer set differs")
            for info in infos:
                require(info.orig_filename == info.filename and not info.is_dir()
                        and stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG)
                        and not info.external_attr & (stat.FILE_ATTRIBUTE_DIRECTORY | stat.FILE_ATTRIBUTE_REPARSE_POINT)
                        and not info.flag_bits & (1 | 0x40 | 0x2000)
                        and info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                        and 0 < info.file_size <= OUTER_NAMES[info.filename],
                        "invalid preparation ZIP member")
                with archive.open(info) as item:
                    raw = item.read(OUTER_NAMES[info.filename] + 1)
                    require(len(raw) == info.file_size and not item.read(1), "outer member size or CRC differs")
                write(outer / info.filename, raw)
    require(file_identity(original, 128 * MIB) == before, "original ZIP changed")
    manifest = json_file(outer / "retained-originals-manifest.json", 8 * MIB)
    summary = json_file(outer / "recovery-summary.json", MIB)
    sealed = json_file(outer / "sealed.json", MIB)
    require(manifest.get("schema") == "resonance.root-frozen-cloud-originals/1"
            and manifest.get("source") == cfg["source"]["commit"]
            and manifest.get("producer") == cfg["profile"]["source_commit"]
            and manifest.get("preparatory_run_id") == str(prep["run_id"])
            and manifest.get("archive") == "retained-originals.tar.gz"
            and manifest.get("source_or_git_checkouts_included") is False
            and manifest.get("tokens_or_ambient_environment_included") is False
            and manifest.get("owner_activation") == "NOT_PERFORMED", "original manifest binding differs")
    compressed = outer / manifest["archive"]
    pin = file_identity(compressed, 128 * MIB)
    require(pin == {"bytes": manifest["archive_bytes"], "sha256": manifest["archive_sha256"],
                    "git_blob": manifest["archive_git_blob"]}, "retained TAR digest differs")
    require(sealed.get("archive_sha256") == pin["sha256"] and sealed.get("source") == cfg["source"]["commit"]
            and sealed.get("phase") == "prove"
            and sealed.get("status") == "COLLECTION_CONTROLS_PROOF_AND_GENUINE_FREEZER_DONE_INACTIVE",
            "original seal differs")
    members = manifest.get("members")
    require(type(members) is dict and 0 < len(members) <= 2000, "bounded original inventory required")
    folded = set()
    total = 0
    for name, row in members.items():
        safe_name(name)
        require(name.casefold() not in folded and type(row) is dict
                and set(row) == {"bytes", "sha256", "git_blob"}
                and type(row["bytes"]) is int and 0 <= row["bytes"] <= 64 * MIB
                and re.fullmatch("[0-9a-f]{64}", row["sha256"])
                and re.fullmatch("[0-9a-f]{40}", row["git_blob"]), "invalid original member pin")
        folded.add(name.casefold())
        total += row["bytes"]
    require(total <= 512 * MIB, "original member total exceeds bound")
    evidence = private / "preparation-evidence"
    evidence.mkdir()
    observed = {}
    with compressed.open("rb") as raw_stream, gzip.GzipFile(fileobj=raw_stream) as gz:
        bounded = BoundedReader(gz, 528 * MIB)
        with tarfile.open(fileobj=bounded, mode="r|") as archive:
            for index, info in enumerate(archive, 1):
                name = safe_name(info.name)
                require(index <= 2500 and info.isfile() and not info.issparse()
                        and not info.mode & (stat.S_ISUID | stat.S_ISGID)
                        and name in members and name not in observed
                        and info.size == members[name]["bytes"], "invalid original TAR member")
                stream = archive.extractfile(info)
                require(stream is not None, "missing TAR payload")
                with stream:
                    raw = stream.read(64 * MIB + 1)
                    require(len(raw) == info.size and not stream.read(1), "TAR payload length differs")
                require(ident(raw) == members[name], "original member identity differs")
                write(evidence / name, raw)
                observed[name] = ident(raw)
        while bounded.read(MIB):
            pass
    require(observed == members, "not every exact original was read")
    require(file_identity(compressed, 128 * MIB) == pin
            and file_identity(original, 128 * MIB) == before, "container changed during original admission")
    require(read(evidence / "recovery-summary.json", MIB) == read(outer / "recovery-summary.json", MIB),
            "inner and outer summaries differ")
    return evidence, summary, members, before

def argument(command, name):
    require(type(command) is list and command.count(name) == 1, "original command argument differs")
    index = command.index(name)
    require(index + 1 < len(command), "original argument value missing")
    return command[index + 1]

def review_preparation(args, cfg, evidence, summary, members):
    prep, profile, source = cfg["preparation"], cfg["profile"], cfg["source"]
    assets = asset_map(cfg)
    require(summary.get("status") == "COLLECTION_CONTROLS_PROOF_AND_GENUINE_FREEZER_DONE_INACTIVE"
            and summary.get("source") == source["commit"] and summary.get("source_tree") == source["tree"]
            and summary.get("product_tree") == source["product_tree"]
            and summary.get("producer") == profile["source_commit"] and summary.get("producer_tree") == profile["source_tree"]
            and summary.get("preparatory_run_id") == str(prep["run_id"])
            and summary.get("preparatory_run_attempt") == 1
            and summary.get("root_pins_sha256") == prep["root_pins_sha256"]
            and summary.get("actual_control_proof") == "PASS"
            and summary.get("actual_freezer_qualification") == "GENUINE_FREEZE_AND_SIX_NEGATIVE_GUARDS_PASS"
            and summary.get("frozen_expectations_sha256") == prep["first_freeze_sha256"]
            and summary.get("restored_binding_sha256") == prep["source_bound_sha256"]
            and summary.get("owner_activation") == "NOT_PERFORMED"
            and summary.get("source_ref_mutation") == "NOT_PERFORMED"
            and summary.get("git_api_mutations") == 0
            and all(summary.get(k) is None for k in ("producer_run_id", "producer_run_attempt",
                    "producer_workflow_id", "producer_job_id")), "preparation summary differs")
    pins = {
        "programs/root-pins.json": prep["root_pins_sha256"],
        "producer-handoff.json": prep["handoff_sha256"],
        "programs/recover_owner_preparation.py": cfg["program_sha256"]["recovery"],
        "programs/prove_actual_owner_controls_original.py": cfg["program_sha256"]["proof"],
        "package-originals/tools/prepare_consumer_binding.py": assets["renderer"]["sha256"],
        "package-originals/tools/qualify_successor_freezer.py": cfg["program_sha256"]["qualifier"],
    }
    for name, expected in pins.items():
        require(members.get(name, {}).get("sha256") == expected, "retained reviewed input differs")
    original_proof = read(evidence / "programs/prove_actual_owner_controls_original.py", 2 * MIB).decode("utf-8")
    bound_proof = original_proof
    replacements = (
        ("8ad6aaa133e2c3659032ac4ddb28f17471a8119f", source["commit"], 1),
        ("f8693bcafe4a33a9ed66b7eb474cc316ff89b78e", profile["source_commit"], 1),
        ("16878b238288ae4d56814d6e2ececfc7b5388ed9", profile["source_tree"], 1),
        ("depth66", "depth87", 3), ("--depth=66", "--depth=87", 2),
        ('"real_depth": 66', '"real_depth": 87', 1),
        ('len(receipt["source_pins"]) == 2667', 'len(receipt["source_pins"]) == 2676', 1),
    )
    for before, after, count in replacements:
        require(bound_proof.count(before) == count, "proof binding preimage differs")
        bound_proof = bound_proof.replace(before, after)
    actual_bound = read(evidence / "programs/prove_actual_owner_controls_bound.py", 2 * MIB)
    require(actual_bound == bound_proof.encode("utf-8"), "retained proof has nonbinding changes")
    inverse = bound_proof
    for before, after, count in reversed(replacements):
        require(inverse.count(after) == count, "proof inverse is ambiguous")
        inverse = inverse.replace(after, before)
    require(inverse == original_proof, "proof byte inverse differs")
    derivation = json_file(evidence / "proof-derivation.json")
    require(derivation.get("before_sha256") == cfg["program_sha256"]["proof"]
            and derivation.get("after_sha256") == sha(actual_bound)
            and derivation.get("source") == source["commit"]
            and derivation.get("producer") == profile["source_commit"]
            and derivation.get("producer_tree") == profile["source_tree"]
            and derivation.get("real_depth") == 87 and derivation.get("source_pins") == 2676
            and derivation.get("full_byte_inverse") == "PASS"
            and derivation.get("other_checks_budgets_and_negatives") == "UNCHANGED",
            "original proof derivation differs")
    for path, pin in cfg["controls"].items():
        require(members.get("controls/" + path) == pin, "actual owner control original differs")
    root_pins = json_file(evidence / "programs/root-pins.json")
    require(root_pins["source"] == source and root_pins["dimensions"]["checkout_depth"] == 87
            and root_pins["dimensions"]["source_pins"] == 2676, "root-frozen source dimensions differ")
    proof = json_file(evidence / "proof-originals/proof-receipt.json")
    wanted_controls = {p: {"blob": v["git_blob"], "bytes": v["bytes"], "sha256": v["sha256"]}
                       for p, v in cfg["controls"].items()}
    require(proof.get("schema") == "resonance.actual-fixture-successor-control-proof/1"
            and proof.get("status") == "PASS" and proof.get("source") == source["commit"]
            and proof.get("producer") == profile["source_commit"] and proof.get("producer_tree") == profile["source_tree"]
            and proof.get("controls") == wanted_controls and proof.get("real_depth") == 87
            and proof.get("real_shallow") is True and proof.get("focused_runner_current_binding") == "PASS"
            and proof.get("parent_command_files") == "UNCHANGED" and proof.get("owned_worktrees") == "UNREGISTERED"
            and proof.get("historical_execution") == "NOT_TRANSFERRED"
            and proof.get("actual_windows_product_execution") == "NOT_RUN",
            "actual original proof receipt differs")
    require([(r.get("label"), r.get("expected")) for r in proof["results"]] == list(PROOF_CASES),
            "original proof cases differ")
    for row in proof["results"]:
        label = row["label"]
        require(row.get("log") == label + ".log"
                and type(row.get("exit_code")) is int
                and ((row["exit_code"] == 0) if row["expected"] == "PASS" else (row["exit_code"] != 0))
                and sha(read(evidence / "proof-originals" / row["log"], 64 * MIB, empty=True)) == row["log_sha256"],
                "proof case original outcome or log differs")
        receipt = evidence / "proof-originals" / (label + "-focused-source-binding.json")
        if row["expected"] == "PASS":
            positive_raw = read(receipt, 8 * MIB)
            positive_binding = decoded(positive_raw)
            require(sha(positive_raw) == row["receipt_sha256"]
                    and positive_binding.get("status") == "SOURCE_BOUND"
                    and positive_binding.get("producer_commit") == profile["source_commit"]
                    and positive_binding.get("composed_parent") == source["commit"]
                    and len(positive_binding["source_pins"]) == 2676
                    and len(positive_binding["production_files"]) == 566,
                    "positive proof original differs")
        else:
            require(not receipt.exists(), "refused case created a positive receipt")
    binding_path = evidence / "freezer-input/successor-binding-original.json"
    binding_raw = read(binding_path, 8 * MIB)
    require(sha(binding_raw) == prep["source_bound_sha256"]
            and binding_raw == read(evidence / "proof-originals/restored-positive-depth87-focused-source-binding.json", 8 * MIB),
            "genuine restored SOURCE_BOUND bytes differ")
    binding = decoded(binding_raw)
    require(binding.get("status") == "SOURCE_BOUND" and binding.get("producer_commit") == profile["source_commit"]
            and binding.get("composed_parent") == source["commit"] and len(binding["source_pins"]) == 2676
            and len(binding["production_files"]) == 566, "SOURCE_BOUND current identity differs")
    frozen_path = evidence / "freezer-originals/positive-source-expectations.json"
    frozen_raw = read(frozen_path, 8 * MIB)
    require(sha(frozen_raw) == prep["first_freeze_sha256"], "the original first freeze changed")
    frozen = decoded(frozen_raw)
    require(frozen.get("schema") == "resonance.source-owned-consumer-expectations/1"
            and frozen.get("status") == "SOURCE_EXPECTATIONS_FROZEN_PRODUCER_IDS_UNBOUND"
            and frozen.get("owner") == {"commit": profile["source_commit"], "tree": profile["source_tree"], "sole_parent": source["commit"]}
            and frozen.get("product") == {"commit": source["commit"], "tree": source["tree"], "parents": source["parents"]}
            and frozen.get("owner_control_blobs") == {p: v["git_blob"] for p, v in cfg["controls"].items()}
            and all(k in frozen and frozen[k] is None for k in ("run_id", "run_attempt", "workflow_id", "job_id"))
            and frozen.get("owner_success_receipts_used") is False
            and frozen.get("activation") == frozen.get("native_execution") == "NOT_RUN",
            "first frozen identity or unbound outcome differs")
    expected = frozen["expectations"]
    digest = sha(json.dumps(expected, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii"))
    require(frozen.get("expectations_sha256") == digest
            and expected.get("source_commit") == profile["source_commit"]
            and expected.get("source_tree") == profile["source_tree"]
            and expected.get("collected") == 3566 and len(expected["modules"]) == 69
            and frozen.get("collection_scope") == {"whole_modules": 375, "whole_nodes": 15137,
                    "focused_modules": 69, "focused_nodes": 3566}
            and frozen["predecessor_review"]["original_successor_binding"] == ident(binding_raw)
            and frozen["predecessor_review"]["original_successor_binding_file"] == "successor-binding-original.json",
            "original frozen digest or source scope differs")
    require(moment(frozen["frozen_at_utc"]) <= moment(prep["preactivation_summary_time"])
            < moment(prep["canonical_activation_time"]), "first freeze chronology differs")
    renderer, original_templates, helper = load_renderer(args.work, cfg)
    require(frozen["template_files"] == {p: ident(raw) for p, raw in original_templates.items()},
            "first-freeze original templates differ")
    source_entries = renderer["tree"](args.assets / "owner", source["commit"])
    product_raw, product, product_originals = renderer["collection"](
        helper, evidence / "product-collection/source-inventory.json",
        source["commit"], source["tree"], source_entries)
    external_raw, external, external_originals = renderer["collection"](
        helper, evidence / "external-collection/source-inventory.json",
        source["commit"], source["tree"], source_entries, external=True)
    require(len(product["requested_modules"]) == 375 and len(product["nodes"]) == 15137
            and len(external["nodes"]) == 33
            and frozen["source_collection_originals"] == product_originals
            and frozen["external_collection"]["originals"] == external_originals
            and frozen["external_collection"]["collection_sha256"] == sha(external_raw)
            and frozen["external_collection"]["collected"] == 33
            and expected["collection_sha256"] == sha(product_raw), "original collection identities differ")
    qualification = json_file(evidence / "freezer-originals/qualification.json")
    require(qualification.get("schema") == "resonance.current-dag-freezer-qualification/1"
            and qualification.get("status") == "GENUINE_FREEZE_AND_SIX_NEGATIVE_GUARDS_PASS"
            and qualification.get("owner") == profile["source_commit"] and qualification.get("source") == source["commit"]
            and qualification.get("freezer_sha256") == assets["renderer"]["sha256"]
            and qualification.get("original_binding_sha256") == sha(binding_raw)
            and qualification.get("original_source_inventory_sha256") == sha(product_raw)
            and qualification.get("original_external_inventory_sha256") == sha(external_raw)
            and qualification.get("positive_frozen_sha256") == sha(frozen_raw)
            and qualification.get("positive_expectations_sha256") == digest
            and qualification.get("negative_cases") == 6
            and qualification.get("original_inputs_unchanged") is True,
            "original first-freezer qualification differs")
    positive = qualification["positive"]
    negatives = qualification["negatives"]
    require(positive.get("name") == "positive" and [r.get("name") for r in negatives] == list(REFUSALS),
            "exact original freezer case order differs")
    for row in [positive] + negatives:
        name = row["name"]
        is_positive = name == "positive"
        require(row.get("accepted") is True and row.get("timeout") is False
                and type(row.get("returncode")) is int and row["returncode"] == (0 if is_positive else 1)
                and row.get("output_created") is is_positive
                and row.get("expected_rejection") == (None if is_positive else REFUSALS[name]),
                "original freezer case outcome differs")
        stdout = read(evidence / "freezer-originals" / (name + "-stdout.log"), 8 * MIB, empty=True)
        stderr = read(evidence / "freezer-originals" / (name + "-stderr.log"), 8 * MIB, empty=True)
        require(sha(stdout) == row["stdout_sha256"] and sha(stderr) == row["stderr_sha256"],
                "original freezer streams differ")
        if not is_positive:
            require(REFUSALS[name].encode("utf-8") in stderr
                    and not (evidence / "freezer-originals" / (name + "-source-expectations.json")).exists(),
                    "exact refusal guard or absent output differs")
        moment(row["started_at_utc"])
        moment(row["completed_at_utc"])
    wrappers = {}
    for label in ("actual-owner-proof", "actual-freezer-qualification"):
        receipt = json_file(evidence / "commands" / (label + ".json"))
        require(type(receipt.get("exit_code")) is int and receipt["exit_code"] == 0
                and receipt.get("timeout_seconds") == 1800 and receipt.get("ambient_github_removed") is True
                and isinstance(receipt.get("seconds"), (int, float)) and not isinstance(receipt["seconds"], bool)
                and math.isfinite(receipt["seconds"]) and receipt["seconds"] >= 0
                and sha(read(evidence / "commands" / (label + ".log"), 64 * MIB, empty=True)) == receipt["log_sha256"],
                "original wrapper result differs")
        require("-I" in receipt["command"] and "-B" in receipt["command"], "original isolated command differs")
        require(argument(receipt["command"], "--producer" if label == "actual-owner-proof" else "--owner")
                == profile["source_commit"], "original wrapper owner differs")
        if label == "actual-freezer-qualification":
            require(argument(receipt["command"], "--reviewed-source") == source["commit"]
                    and argument(receipt["command"], "--successor-binding-sha256") == sha(binding_raw)
                    and Path(argument(receipt["command"], "--successor-binding")).name == "successor-binding-original.json",
                    "original freezer wrapper binding differs")
        wrappers[label] = {"exit_code": 0, "seconds": receipt["seconds"],
                           "started_at_utc": receipt["started_at_utc"], "completed_at_utc": receipt["completed_at_utc"]}
    return {"schema": "resonance.original-preparation-transport-admission/1", "status": "ORIGINALS_ADMITTED_NO_REEXECUTION",
            "source": source["commit"], "owner": profile["source_commit"], "owner_tree": profile["source_tree"],
            "original_members": len(members), "original_member_bytes": sum(v["bytes"] for v in members.values()),
            "first_freeze": ident(frozen_raw), "frozen_at_utc": frozen["frozen_at_utc"],
            "expectations_sha256": digest, "source_bound": ident(binding_raw),
            "proof_cases": [x[0] for x in PROOF_CASES], "freezer_cases": ["positive"] + list(REFUSALS),
            "wrappers": wrappers, "new_proof": False, "new_freeze": False,
            "original_collection_execution": "COLLECT_ONLY", "windows_acceptance": "NOT_GRANTED_BY_THIS_READ"}

def invoke(args, cfg, label, command):
    private = args.work / "private"
    assets = asset_map(cfg)
    expected = assets["renderer" if label == "518-render" else "receiver"]["sha256"]
    require(sha(read(Path(command[3]), 2 * MIB)) == expected, "existing CLI source changed")
    fixed = Path(cfg["transport"]["fixed_template_root"]) / assets["helper"]["path"]
    require(sha(read(fixed, 2 * MIB)) == assets["helper"]["sha256"], "literal 2031 helper changed")
    logs = private / "commands"
    logs.mkdir(exist_ok=True)
    require(not (logs / (label + ".json")).exists(), "receiving stage already attempted")
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("GITHUB_", "ACTIONS_")) and k not in ("GH_TOKEN", "ACTIONS_READ_TOKEN")}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUTF8"] = "1"
    start, began = time.monotonic(), datetime.now(timezone.utc).isoformat()
    with (logs / (label + "-stdout.log")).open("xb") as out, (logs / (label + "-stderr.log")).open("xb") as err:
        result = subprocess.run([str(x) for x in command], cwd=private, env=env, stdout=out, stderr=err, check=False)
    record = {"command": [str(x) for x in command], "exit_code": result.returncode,
              "started_at_utc": began, "completed_at_utc": datetime.now(timezone.utc).isoformat(),
              "seconds": round(time.monotonic() - start, 3),
              "stdout": file_identity(logs / (label + "-stdout.log"), 64 * MIB),
              "stderr": file_identity(logs / (label + "-stderr.log"), 64 * MIB)}
    save(logs / (label + ".json"), record)
    require(result.returncode == 0, "unchanged receiving program refused")

def receiver_command(args, cfg, stage):
    private = args.work / "private"
    return [sys.executable, "-I", "-B", private / "tools/receiver.py", stage,
        "--area", private / "api", "--freeze", private / "preparation-evidence/freezer-originals/positive-source-expectations.json",
        "--freeze-sha256", cfg["preparation"]["first_freeze_sha256"],
        "--profile", private / "profile.json", "--profile-sha256", cfg["profile_sha256"],
        "--owner", cfg["profile"]["source_commit"]]

def admit_preparation_and_metadata(args, cfg):
    evidence, summary, members, zip_identity = unpack_preparation(args, cfg)
    review = review_preparation(args, cfg, evidence, summary, members)
    review["original_zip"] = zip_identity
    save(args.work / "private/preparation-admission.json", review)
    invoke(args, cfg, "2031-metadata", receiver_command(args, cfg, "metadata"))
    admission = json_file(args.work / "private/api/api-admission.json", 2 * MIB)
    require(admission["status"] == "EXACT_SUCCESSFUL_OWNER_PRODUCER"
            and admission["binding"] == cfg["profile"], "unchanged metadata admission differs")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write("owner_artifact_id=" + str(admission["artifact"]["id"]) + "\n")

def finish(args, cfg):
    private = args.work / "private"
    require(importlib.metadata.version("packaging") == cfg["packaging"]["version"], "pinned packaging runtime required")
    command = receiver_command(args, cfg, "inputs") + [
        "--project", args.assets / "owner/carr-library", "--download", private / "owner-download",
        "--inputs", private / "owner-inputs"]
    invoke(args, cfg, "2031-original11-wheel", command)
    admitted = json_file(private / "api/original-wheel-and-inputs-admission.json")
    require(admitted.get("status") == "EXACT_OWNER_TESTED_WHEEL_ADMITTED"
            and admitted.get("binding") == cfg["profile"]
            and len(admitted.get("retained_inputs", {})) == 11, "unchanged full original11 admission differs")
    assets = asset_map(cfg)
    command = [sys.executable, "-I", "-B", private / "tools/renderer.py", "render",
        "--template-root", template_files(args.work), "--workflow-sha256", assets["workflow"]["sha256"],
        "--frozen", private / "preparation-evidence/freezer-originals/positive-source-expectations.json",
        "--frozen-sha256", cfg["preparation"]["first_freeze_sha256"],
        "--admission", private / "api/api-admission.json", "--api-directory", private / "api",
        "--output", private / "rendered", "--report", private / "render-report.json"]
    invoke(args, cfg, "518-render", command)
    report = json_file(private / "render-report.json")
    require(report.get("status") == "ADMITTED_BINDING_DATA_RENDERED_NOT_ACTIVATED"
            and report.get("required_sole_parent") == cfg["profile"]["source_commit"]
            and report.get("all_helper_functions_unchanged") is True
            and report.get("profile") == cfg["profile"], "unchanged renderer receipt differs")
    paths = [assets["helper"]["path"], assets["workflow"]["path"]]
    files = {p.relative_to(private / "rendered").as_posix() for p in (private / "rendered").rglob("*") if p.is_file()}
    require(files == set(paths) and {row["path"] for row in report["files"]} == files,
            "renderer must produce only two public controls")
    controls = []
    for path in paths:
        raw = read(private / "rendered" / path, 2 * MIB)
        row = next(x for x in report["files"] if x["path"] == path)
        require(row["after"] == ident(raw) and row["exact_inverse"] is True, "rendered control identity differs")
        raw.decode("utf-8", errors="strict")
        controls.append({"path": path, **ident(raw)})
    for key in ("helper", "workflow"):
        require(sha(read(template_files(args.work) / assets[key]["path"], 2 * MIB)) == assets[key]["sha256"],
                "existing templates changed")
    require(sha(read(private / "preparation-evidence/freezer-originals/positive-source-expectations.json", 8 * MIB))
            == cfg["preparation"]["first_freeze_sha256"], "first freeze changed after admission")
    require(not git(args.assets / "owner", "status", "--porcelain", "--untracked-files=no"), "owner source changed")
    save(private / "control-handoff.json", {"schema": "resonance.public-consumer-control-handoff/1",
        "status": "ORIGINALS_ADMITTED_CONTROLS_RENDERED_NOT_ACTIVATED", "profile": cfg["profile"],
        "first_freeze_sha256": cfg["preparation"]["first_freeze_sha256"],
        "render_report": file_identity(private / "render-report.json", 8 * MIB),
        "owner_admission": file_identity(private / "api/original-wheel-and-inputs-admission.json", 32 * MIB),
        "controls": controls, "consumer_activation": "NOT_RUN"})

def seal(args, cfg):
    private = args.work / "private"
    require(private.is_dir(), "no receiving state to retain")
    rows, total = {}, 0
    for path in sorted(private.rglob("*")):
        require(not path.is_symlink(), "retention must not contain symlinks")
        if path.is_dir():
            continue
        relative = safe_name(path.relative_to(private).as_posix())
        require(relative != "retention-manifest.json", "retention manifest already exists")
        row = file_identity(path, 512 * MIB)
        rows[relative] = row
        total += row["bytes"]
        require(len(rows) <= 5000 and total <= 2 * 1024 * MIB, "bounded original retention exceeded")
    save(private / "retention-manifest.json", {
        "schema": "resonance.original-transport-retention/1", "source": cfg["source"]["commit"],
        "owner": cfg["profile"]["source_commit"], "run_id": os.environ.get("GITHUB_RUN_ID"),
        "attempt": os.environ.get("GITHUB_RUN_ATTEMPT"), "members": rows,
        "total_bytes": total, "private_originals_not_printed": True,
        "new_product_tests": False, "new_proof": False, "new_freeze": False,
        "consumer_activation": "NOT_RUN"})

def emit(args, cfg):
    private = args.work / "private"
    artifact_id = os.environ.get("RETAINED_ARTIFACT_ID", "")
    artifact_digest = os.environ.get("RETAINED_ARTIFACT_DIGEST", "")
    require(re.fullmatch("[1-9][0-9]*", artifact_id or "")
            and re.fullmatch("(sha256:)?[0-9a-f]{64}", artifact_digest or ""), "successful original retention is required")
    retention = json_file(private / "retention-manifest.json", 8 * MIB)
    for name, wanted in retention["members"].items():
        require(file_identity(private / safe_name(name), 512 * MIB) == wanted, "retained original changed before handoff")
    handoff = json_file(private / "control-handoff.json", 8 * MIB)
    require(handoff["status"] == "ORIGINALS_ADMITTED_CONTROLS_RENDERED_NOT_ACTIVATED"
            and handoff["profile"] == cfg["profile"], "full admission must precede public handoff")
    chunk_size = cfg["transport"]["emit_chunk_characters"]
    public = {"event": "RESONANCE_CONTROL_BEGIN_V1", "owner": cfg["profile"]["source_commit"],
              "owner_tree": cfg["profile"]["source_tree"], "first_freeze_sha256": cfg["preparation"]["first_freeze_sha256"],
              "retained_artifact_id": int(artifact_id), "retained_artifact_digest": artifact_digest,
              "retention_manifest": file_identity(private / "retention-manifest.json", 8 * MIB), "controls": []}
    content = {}
    for row in handoff["controls"]:
        raw = read(private / "rendered" / row["path"], 2 * MIB)
        require(ident(raw) == {k: row[k] for k in ("bytes", "sha256", "git_blob")}, "public control changed")
        text = raw.decode("utf-8", errors="strict")
        require(text.encode("utf-8") == raw, "control UTF-8 roundtrip differs")
        chunks = [text[i:i + chunk_size] for i in range(0, len(text), chunk_size)]
        content[row["path"]] = chunks
        public["controls"].append({**row, "chunks": len(chunks)})
    require({r["path"] for r in public["controls"]} ==
            {asset_map(cfg)["helper"]["path"], asset_map(cfg)["workflow"]["path"]},
            "only the intended two public controls may be printed")
    print(json.dumps(public, ensure_ascii=True, sort_keys=True), flush=True)
    for row in public["controls"]:
        for index, chunk in enumerate(content[row["path"]]):
            print(json.dumps({"event": "RESONANCE_CONTROL_CHUNK_V1", "path": row["path"],
                              "index": index, "text": chunk}, ensure_ascii=True, sort_keys=True), flush=True)
    print(json.dumps({"event": "RESONANCE_CONTROL_END_V1", "owner": cfg["profile"]["source_commit"],
                      "controls": public["controls"], "consumer_activation": "NOT_RUN"},
                     ensure_ascii=True, sort_keys=True), flush=True)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "api", "admit-preparation", "finish", "seal", "emit"))
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--assets", required=True, type=Path)
    parser.add_argument("--bindings", required=True, type=Path)
    parser.add_argument("--bindings-sha256", required=True)
    parser.add_argument("--adapter-sha256", required=True)
    args = parser.parse_args()
    try:
        os.umask(0o077)
        require(sys.flags.isolated and not sys.flags.optimize and sys.flags.dont_write_bytecode,
                "isolated no-bytecode invocation required")
        require(sha(Path(__file__).read_bytes()) == args.adapter_sha256, "adapter source identity differs")
        raw = read(args.bindings, MIB)
        require(sha(raw) == args.bindings_sha256, "transport binding identity differs")
        cfg = decoded(raw)
        require(cfg["schema"] == "resonance.original-transport-binding/1"
                and cfg["repository"] == "Oleksii-debug/AudioTacticalFPS"
                and os.environ.get("GITHUB_REPOSITORY") == cfg["repository"]
                and os.environ.get("GITHUB_EVENT_NAME") == "push"
                and os.environ.get("GITHUB_REF") == "refs/heads/" + cfg["transport"]["branch"]
                and os.environ.get("GITHUB_RUN_ATTEMPT") == "1", "one exact transport route/attempt required")
        args.work = args.work.resolve()
        args.assets = args.assets.resolve()
        require(not args.work.is_relative_to(args.assets) and not args.assets.is_relative_to(args.work),
                "transport originals must stay outside checked-out assets")
        if args.phase == "prepare":
            prepare(args, cfg)
        elif args.phase == "api":
            fetch_api(args, cfg)
        elif args.phase == "admit-preparation":
            admit_preparation_and_metadata(args, cfg)
        elif args.phase == "finish":
            finish(args, cfg)
        elif args.phase == "seal":
            seal(args, cfg)
        else:
            emit(args, cfg)
        if args.phase != "emit":
            print(json.dumps({"event": "RESONANCE_TRANSPORT_STAGE_V1", "phase": args.phase, "status": "PASS",
                              "owner": cfg["profile"]["source_commit"]}, sort_keys=True), flush=True)
        return 0
    except Exception as exc:
        private = args.work / "private"
        if private.is_dir():
            target = private / ("failure-" + args.phase + ".json")
            if not target.exists():
                try:
                    save(target, {"phase": args.phase, "error_type": type(exc).__name__,
                                  "error": str(exc), "traceback": traceback.format_exc(),
                                  "new_product_tests": False, "new_proof": False, "new_freeze": False})
                except Exception:
                    pass
        print(json.dumps({"event": "RESONANCE_TRANSPORT_STAGE_V1", "phase": args.phase,
                          "status": "REFUSED", "error_type": type(exc).__name__}), flush=True)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
