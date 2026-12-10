"""Relay one fixed original P8 preparation log; no graph, ZIP, model or evaluator access."""
from __future__ import annotations

import argparse
import base64
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
ORIGINAL_SOURCE = "40ad8e881a4f6c08f2d55b03ad317209daf18045"
ORIGINAL_TREE = "ef9c89eddb79ff5e7120505e619716c801b1828d"
ORIGINAL_RUN = 48481060941
ORIGINAL_ATTEMPT = 1
ORIGINAL_JOB = 148928493418
ORIGINAL_BRANCH = "res11/plan6-p8-qwen3-resource-preparation-20261209"
ORIGINAL_WORKFLOW = ".github/workflows/res11-p8-qwen3-resource-preparation.yml"
RELAY_BRANCH = "res11/plan6-p8-preparation-log-relay-20261209"
API = "https://api.github.com/repos/" + REPOSITORY
MAX_RECEIPT_BYTES = 16 * 1024 * 1024
MAX_LOG_BYTES = 4 * ((MAX_RECEIPT_BYTES + 2) // 3) + 2 * 1024 * 1024
MAX_API_BYTES = 128 * 1024
PART_BYTES = 320 * 1024
MAX_PARTS = (MAX_LOG_BYTES + PART_BYTES - 1) // PART_BYTES
CHUNK_CHARS = 16384
MAX_SUMMARY_BYTES = 96 * 1024
COOPERATIVE_SECONDS = 120
HARD_SECONDS = 150
KILL_GRACE_SECONDS = 10
PREFIX = "P8_QWEN3_PREPARATION_ONLY_"
PART_PREFIX = "P8_PREPARATION_ORIGINAL_LOG_PART_"


class CustodyError(Exception):
    pass


def require(condition, code):
    if not condition:
        raise CustodyError(code)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate_json_key")
        result[key] = value
    return result


def parse_json(raw):
    try:
        return json.loads(raw.decode("utf-8") if type(raw) is bytes else raw,
                          object_pairs_hook=unique,
                          parse_constant=lambda _: (_ for _ in ()).throw(CustodyError("nonfinite_json")))
    except (UnicodeError, json.JSONDecodeError):
        raise CustodyError("invalid_json_utf8") from None


def canonical(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode("utf-8")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def first_bytes(path, raw):
    require(type(raw) is bytes, "output_requires_bytes")
    with path.open("xb") as stream:
        stream.write(raw)


def first_json(path, value):
    first_bytes(path, canonical(value))


def fixed_error(exc):
    if isinstance(exc, CustodyError):
        return str(exc)
    if isinstance(exc, urllib.error.HTTPError):
        return "http_status_" + str(exc.code)
    return type(exc).__name__


def allowed_target(url, *, api_only=False):
    require(type(url) is str and len(url) <= 16384, 'redirect_length')
    try:
        parsed = urllib.parse.urlsplit(url)
        host = (parsed.hostname or '').lower()
        port = parsed.port
    except ValueError:
        raise CustodyError('redirect_parse') from None
    require(parsed.scheme == 'https' and not parsed.username and not parsed.password
            and port in (None, 443) and not parsed.fragment, 'redirect_not_https')
    if api_only:
        require(host == 'api.github.com' and parsed.path.startswith('/repos/' + REPOSITORY + '/'),
                'unexpected_api_target')
    else:
        allowed = (host == 'api.github.com'
                   or host.endswith('.blob.core.windows.net')
                   or host.endswith('.actions.githubusercontent.com')
                   or (host.endswith('.amazonaws.com') and '.s3' in host))
        require(allowed, 'unexpected_artifact_host')
    return parsed


def request_headers(url, token, *, authenticated):
    allowed_target(url, api_only=authenticated)
    headers = {'User-Agent': 'res11-p8-preparation-original-log-relay/1',
               'Accept': 'application/vnd.github+json',
               'X-GitHub-Api-Version': '2022-11-28'}
    if authenticated:
        require(type(token) is str and 20 <= len(token) <= 1024
                and '\r' not in token and '\n' not in token, 'missing_read_token')
        headers['Authorization'] = 'Bearer ' + token
    return headers


class NoAutomaticRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def remaining(deadline):
    value = deadline - time.monotonic()
    require(value > 0, 'cooperative_deadline')
    return value


def fetch(url, *, token, deadline, maximum, allow_redirects, partial=None):
    """Read once; at most three HTTPS redirects; authenticate only first API GET."""
    allowed_target(url, api_only=True)
    opener = urllib.request.build_opener(NoAutomaticRedirect)
    current = url
    for redirect in range(4):
        # A signed artifact redirect receives no Authorization header, even if
        # a later redirect returns to api.github.com.
        headers = request_headers(current, token, authenticated=redirect == 0)
        request = urllib.request.Request(current, headers=headers, method='GET')
        try:
            response = opener.open(request, timeout=min(40.0, remaining(deadline)))
        except urllib.error.HTTPError as exc:
            if exc.code in (301, 302, 303, 307, 308):
                location = exc.headers.get('Location')
                exc.close()
                require(allow_redirects and redirect < 3 and location,
                        'unexpected_or_excess_redirect')
                current = urllib.parse.urljoin(current, location)
                allowed_target(current)
                continue
            code = exc.code
            exc.close()
            raise CustodyError('http_status_' + str(code)) from None
        with response:
            require(response.status == 200, 'unexpected_http_status')
            declared = response.headers.get('Content-Length')
            if declared is not None:
                require(declared.isdecimal() and 0 < int(declared) <= maximum,
                        'http_content_length')
            chunks = []
            total = 0
            with (partial.open('xb') if partial is not None else contextlib.nullcontext()) as output:
                while True:
                    remaining(deadline)
                    block = response.read(min(65536, maximum + 1 - total))
                    if not block:
                        break
                    total += len(block)
                    require(total <= maximum, 'http_body_byte_bound')
                    chunks.append(block)
                    if output is not None:
                        output.write(block)
            require(total > 0 and (declared is None or total == int(declared)),
                    'incomplete_http_body')
            return b''.join(chunks)
    raise CustodyError('redirect_exhausted')



def plain_lines(raw):
    require(type(raw) is bytes and 0 < len(raw) <= MAX_LOG_BYTES, "original_log_size")
    try:
        text = raw.decode("utf-8")
    except UnicodeError:
        raise CustodyError("original_log_utf8") from None
    return [re.sub(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z ", "", line.lstrip("\ufeff"))
            for line in text.splitlines()]


def extract_receipt(raw):
    begin = None
    chunks = []
    ended = False
    for line in plain_lines(raw):
        if not line.startswith(PREFIX):
            continue
        require(not ended, "frame_after_end")
        if line.startswith(PREFIX + "BEGIN "):
            require(begin is None and not chunks, "duplicate_begin")
            begin = parse_json(line[len(PREFIX + "BEGIN "):])
            require(type(begin) is dict and set(begin) == {"bytes", "sha256", "chunks"},
                    "begin_fields")
            require(type(begin["bytes"]) is int and 0 < begin["bytes"] <= MAX_RECEIPT_BYTES
                    and type(begin["chunks"]) is int
                    and 0 < begin["chunks"] <= (4 * ((MAX_RECEIPT_BYTES + 2) // 3) + CHUNK_CHARS - 1) // CHUNK_CHARS
                    and type(begin["sha256"]) is str and re.fullmatch("[0-9a-f]{64}", begin["sha256"]),
                    "begin_bounds")
            expected_chars = 4 * ((begin["bytes"] + 2) // 3)
            require(begin["chunks"] == (expected_chars + CHUNK_CHARS - 1) // CHUNK_CHARS,
                    "begin_chunk_count")
        elif line.startswith(PREFIX + "CHUNK "):
            require(begin is not None, "chunk_before_begin")
            match = re.fullmatch(re.escape(PREFIX) + r"CHUNK ([1-9][0-9]*)/([1-9][0-9]*) ([A-Za-z0-9+/]+={0,2})", line)
            require(match is not None, "chunk_syntax")
            index, count, data = int(match[1]), int(match[2]), match[3]
            require(count == begin["chunks"] and index == len(chunks) + 1 and index <= count,
                    "chunk_order_or_count")
            expected_chars = 4 * ((begin["bytes"] + 2) // 3)
            require(len(data) == (CHUNK_CHARS if index < count else expected_chars - CHUNK_CHARS * (count - 1)),
                    "chunk_length")
            chunks.append(data)
        elif line.startswith(PREFIX + "END "):
            require(begin is not None and len(chunks) == begin["chunks"]
                    and line == PREFIX + "END " + begin["sha256"], "end_mismatch")
            ended = True
        else:
            raise CustodyError("unknown_frame_marker")
    require(begin is not None and ended, "incomplete_frame")
    encoded = "".join(chunks)
    try:
        receipt = base64.b64decode(encoded, validate=True)
    except ValueError:
        raise CustodyError("invalid_base64") from None
    require(base64.b64encode(receipt).decode("ascii") == encoded
            and len(receipt) == begin["bytes"] and digest(receipt) == begin["sha256"],
            "receipt_identity")
    report = parse_json(receipt)
    require(type(report) is dict, "receipt_object")
    return receipt, report


def validate_metadata(run, job):
    require(type(run) is dict and run.get("id") == ORIGINAL_RUN
            and run.get("run_attempt") == ORIGINAL_ATTEMPT
            and run.get("head_sha") == ORIGINAL_SOURCE
            and run.get("head_branch") == ORIGINAL_BRANCH
            and run.get("path") == ORIGINAL_WORKFLOW
            and run.get("event") == "push" and run.get("status") == "completed"
            and run.get("conclusion") == "success", "original_run_binding")
    require(type(job) is dict and job.get("id") == ORIGINAL_JOB
            and job.get("run_id") == ORIGINAL_RUN and job.get("run_attempt") == ORIGINAL_ATTEMPT
            and job.get("head_sha") == ORIGINAL_SOURCE
            and job.get("head_branch") == ORIGINAL_BRANCH
            and job.get("status") == "completed" and job.get("conclusion") == "success",
            "original_job_binding")
    steps = job.get("steps")
    require(type(steps) is list, "original_steps")
    expected = {
        5: "Require inert arithmetic, tail, quantizer, provenance and bound controls",
        6: "Acquire and transform the fixed graph once with a 900 second child deadline",
        7: "Record tracked source state after the first attempt",
        8: "Retain the first preparation, compact resource, complete provenance and any failure",
    }
    for number, name in expected.items():
        rows = [row for row in steps if row.get("number") == number]
        require(len(rows) == 1 and rows[0].get("name") == name
                and rows[0].get("status") == "completed" and rows[0].get("conclusion") == "success",
                "original_required_step")


def validate_original_report(report):
    require(report.get("schema") == "res11-p8-qwen3-scoring-head-preparation/1"
            and report.get("source_commit") == ORIGINAL_SOURCE
            and report.get("status") == "PREPARATION_ONLY"
            and report.get("execution_status") == "COMPLETE" and report.get("stage") == "complete"
            and report.get("first_error") is None and report.get("secondary_errors") == [],
            "original_preparation_identity")
    require(report.get("source_unchanged") is True and report.get("source_before") == report.get("source_after")
            and report.get("source_before", {}).get("commit") == ORIGINAL_SOURCE
            and report.get("source_before", {}).get("tree") == ORIGINAL_TREE
            and report.get("source_before", {}).get("tracked_diff_empty") is True,
            "original_source_state")
    require(all(type(report.get(key)) is int and report[key] == 0
                for key in ("model_calls", "native_model_operator_executions", "quality_evaluations"))
            and report.get("quality_acceptance") == "NOT_ASSESSED"
            and report.get("production_activation") is False and report.get("prior_results_replaced") is False,
            "original_zero_inference")
    return report


def original_summaries(raw, receipt):
    controls = []
    summaries = []
    for line in plain_lines(raw):
        if not line.startswith("{"):
            continue
        try:
            row = parse_json(line)
        except CustodyError:
            continue
        if type(row) is not dict:
            continue
        if row.get("status") == "PREPARATION_ONLY" and "controls" in row:
            controls.append(row)
        if row.get("status") == "PREPARATION_ONLY" and "receipt_sha256" in row and "process" in row:
            summaries.append(row)
    require(len(controls) == len(summaries) == 1, "original_summary_count")
    control, summary = controls[0], summaries[0]
    require(control.get("execution_status") == "PASS" and control.get("controls") == 37
            and all(type(control.get(k)) is int and control[k] == 0
                    for k in ("errors", "failures", "skipped", "publisher_requests", "model_calls", "quality_evaluations")),
            "original_controls")
    process = summary.get("process")
    require(summary.get("receipt_bytes") == len(receipt) and summary.get("receipt_sha256") == digest(receipt)
            and summary.get("execution_status") == "COMPLETE" and summary.get("source_unchanged") is True
            and type(process) is dict and process.get("child_attempts") == 1
            and type(process.get("exit_code")) is int and process["exit_code"] == 0
            and process.get("timed_out") is False and process.get("stop_confirmed") is True
            and process.get("automatic_retry") is False
            and process.get("source_after", {}).get("commit") == ORIGINAL_SOURCE,
            "original_supervisor")
    return control, summary


def graph_summary(graph):
    require(type(graph) is dict and type(graph.get("nodes")) is list
            and type(graph.get("initializers")) is list, "original_graph_inventory")
    fields = ("graph_name", "ir_version", "producer_name", "producer_version", "opsets",
              "inputs", "outputs", "node_op_counts", "external_tensor_files_read",
              "native_model_operator_executions")
    return {**{key: graph.get(key) for key in fields},
            "node_count": len(graph["nodes"]), "initializer_count": len(graph["initializers"])}


def compact_summary(report, raw, receipt, controls, supervisor):
    transformation = report.get("transformation", {})
    tail = transformation.get("tail", {})
    tail_fields = ("modified_original_node_indices", "unchanged_quantizer_original_index",
                   "quantizer_input_scope", "last_position_gather_scope", "removed_initializer_names",
                   "selected_token_ids_in_output_order", "original_head_weight",
                   "original_weight_scale", "original_weight_zero_point")
    result = {
        "schema": "res11-p8-original-preparation-log-relay/1", "status": "CUSTODY_ONLY",
        "original_source": ORIGINAL_SOURCE, "original_run": ORIGINAL_RUN,
        "original_attempt": ORIGINAL_ATTEMPT, "original_job": ORIGINAL_JOB,
        "original_log": {"bytes": len(raw), "sha256": digest(raw)},
        "original_receipt": {"bytes": len(receipt), "sha256": digest(receipt)},
        "original_controls": controls, "original_supervisor": supervisor,
        "original_preparation": {key: report.get(key) for key in (
            "execution_status", "first_error", "stage", "elapsed_seconds", "reader_versions",
            "bounds", "process_bounds", "scratch_bytes", "download_budget", "metadata_verification",
            "tokenizer_contract", "source_graph_before", "source_graph_after", "derived_graph",
            "tokenizer_after", "source_unchanged", "model_calls", "native_model_operator_executions",
            "quality_evaluations", "quality_acceptance", "production_activation", "prior_results_replaced")},
        "original_graph": graph_summary(report.get("original_graph")),
        "derived_graph": graph_summary(transformation.get("derived_graph")),
        "transformation": {"output_contract": transformation.get("output_contract"),
                           "tail": {key: tail.get(key) for key in tail_fields},
                           "equivalence": transformation.get("equivalence")},
        "relay_model_calls": 0, "relay_graph_or_zip_acquisitions": 0,
        "quality_acceptance": "NOT_ASSESSED",
    }
    require(len(canonical(result)) <= MAX_SUMMARY_BYTES, "compact_summary_bound")
    return result


def source_identity():
    expected = os.environ.get("GITHUB_SHA", "")
    require(re.fullmatch("[0-9a-f]{40}", expected) is not None, "relay_source")
    root = Path(__file__).resolve().parents[2]
    def git(*args):
        return subprocess.run(["git", "-C", str(root), *args], check=True,
                              capture_output=True, timeout=15).stdout.decode("utf-8").strip()
    require(git("rev-parse", "HEAD") == expected, "relay_checkout")
    git("diff", "--exit-code", "HEAD", "--")
    require(not git("status", "--porcelain", "--untracked-files=no"), "relay_source_dirty")
    return {"commit": expected, "tree": git("rev-parse", "HEAD^{tree}"), "tracked_diff_empty": True}


def execution_context():
    require(os.environ.get("GITHUB_REPOSITORY") == REPOSITORY
            and os.environ.get("GITHUB_RUN_ATTEMPT") == "1"
            and os.environ.get("GITHUB_EVENT_NAME") == "push"
            and os.environ.get("GITHUB_REF") == "refs/heads/" + RELAY_BRANCH
            and re.fullmatch("[1-9][0-9]*", os.environ.get("GITHUB_RUN_ID", "")) is not None,
            "relay_execution_context")


def partition_bytes(raw):
    require(type(raw) is bytes and 0 < len(raw) <= MAX_LOG_BYTES, "partition_total_bound")
    return [raw[start:start + PART_BYTES] for start in range(0, len(raw), PART_BYTES)]


def collect(directory):
    execution_context()
    began = time.monotonic()
    deadline = began + COOPERATIVE_SECONDS
    source = source_identity()
    token = os.environ.get("GH_TOKEN", "")
    run_raw = fetch(API + "/actions/runs/" + str(ORIGINAL_RUN) + "/attempts/1",
                    token=token, deadline=deadline, maximum=MAX_API_BYTES, allow_redirects=False)
    first_bytes(directory / "original-run-api.json", run_raw)
    job_raw = fetch(API + "/actions/jobs/" + str(ORIGINAL_JOB),
                    token=token, deadline=deadline, maximum=MAX_API_BYTES, allow_redirects=False)
    first_bytes(directory / "original-job-api.json", job_raw)
    validate_metadata(parse_json(run_raw), parse_json(job_raw))
    raw = fetch(API + "/actions/jobs/" + str(ORIGINAL_JOB) + "/logs",
                token=token, deadline=deadline, maximum=MAX_LOG_BYTES, allow_redirects=True,
                partial=directory / "original-job.log.partial")
    (directory / "original-job.log.partial").rename(directory / "original-job.log")
    receipt, report = extract_receipt(raw)
    first_bytes(directory / "preparation.json", receipt)
    validate_original_report(report)
    controls, supervisor = original_summaries(raw, receipt)
    summary = compact_summary(report, raw, receipt, controls, supervisor)
    first_json(directory / "compact-summary.json", summary)
    parts = partition_bytes(raw)
    rows = []
    for index, part in enumerate(parts):
        name = "part-%03d.bin" % (index + 1)
        first_bytes(directory / name, part)
        rows.append({"index": index + 1, "name": name, "bytes": len(part), "sha256": digest(part)})
    manifest = {
        "schema": "res11-p8-original-log-partitions/1", "status": "CUSTODY_ONLY",
        "original_source": ORIGINAL_SOURCE, "original_run": ORIGINAL_RUN,
        "original_attempt": ORIGINAL_ATTEMPT, "original_job": ORIGINAL_JOB,
        "relay_source": source["commit"], "relay_tree": source["tree"],
        "relay_run": os.environ["GITHUB_RUN_ID"], "relay_attempt": 1,
        "original_log": {"bytes": len(raw), "sha256": digest(raw)},
        "original_receipt": {"bytes": len(receipt), "sha256": digest(receipt)},
        "compact_summary": {"bytes": len(canonical(summary)), "sha256": digest(canonical(summary))},
        "part_bytes": PART_BYTES, "parts": rows,
        "original_log_acquisition_attempts": 1, "automatic_retry": False,
        "graph_acquisitions": 0, "zip_acquisitions": 0, "model_calls": 0, "quality_evaluations": 0,
    }
    first_json(directory / "partitions.json", manifest)
    require(source_identity() == source, "relay_source_after")
    remaining(deadline)
    first_json(directory / "collection.json", {
        "status": "CUSTODY_ONLY", "execution_status": "COMPLETE", "elapsed_seconds": time.monotonic() - began,
        "source_before": source, "source_after": source, "metadata_gets": 2,
        "original_log_acquisition_attempts": 1, "automatic_retry": False,
        "model_calls": 0, "graph_or_zip_acquisitions": 0, "quality_acceptance": "NOT_ASSESSED"})
    print("P8_PREPARATION_ORIGINAL_SUMMARY " + json.dumps(summary, ensure_ascii=False, sort_keys=True), flush=True)
    print("P8_PREPARATION_ORIGINAL_PARTITIONS " + json.dumps(manifest, ensure_ascii=False, sort_keys=True), flush=True)
    return 0


def validate_partition_manifest(value):
    require(type(value) is dict and value.get("schema") == "res11-p8-original-log-partitions/1"
            and value.get("original_source") == ORIGINAL_SOURCE
            and value.get("original_run") == ORIGINAL_RUN and value.get("original_attempt") == 1
            and value.get("original_job") == ORIGINAL_JOB
            and value.get("relay_source") == os.environ.get("GITHUB_SHA")
            and value.get("relay_run") == os.environ.get("GITHUB_RUN_ID")
            and value.get("relay_attempt") == 1, "partition_provenance")
    identity = value.get("original_log", {})
    rows = value.get("parts")
    require(type(identity.get("bytes")) is int and 0 < identity["bytes"] <= MAX_LOG_BYTES
            and re.fullmatch("[0-9a-f]{64}", identity.get("sha256", "")) is not None
            and value.get("part_bytes") == PART_BYTES
            and type(rows) is list and 1 <= len(rows) <= MAX_PARTS
            and len(rows) == (identity["bytes"] + PART_BYTES - 1) // PART_BYTES,
            "partition_inventory")
    for index, row in enumerate(rows, 1):
        require(type(row) is dict and set(row) == {"index", "name", "bytes", "sha256"}
                and row["index"] == index and row["name"] == "part-%03d.bin" % index
                and type(row["bytes"]) is int
                and row["bytes"] == (PART_BYTES if index < len(rows) else identity["bytes"] - PART_BYTES * (len(rows) - 1))
                and type(row["sha256"]) is str and re.fullmatch("[0-9a-f]{64}", row["sha256"]) is not None,
                "partition_row")
    return value


def emit_part(directory, index):
    execution_context()
    before = source_identity()
    manifest_path = directory / "partitions.json"
    require(manifest_path.is_file() and manifest_path.stat().st_size <= MAX_API_BYTES,
            "partition_manifest_file")
    manifest_raw = manifest_path.read_bytes()
    manifest = validate_partition_manifest(parse_json(manifest_raw))
    require(type(index) is int and 1 <= index <= len(manifest["parts"]), "partition_index")
    row = manifest["parts"][index - 1]
    path = directory / row["name"]
    require(path.is_file() and not path.is_symlink() and path.stat().st_size == row["bytes"], "partition_file")
    raw = path.read_bytes()
    require(digest(raw) == row["sha256"], "partition_hash")
    encoded = base64.b64encode(raw).decode("ascii")
    chunks = [encoded[start:start + CHUNK_CHARS] for start in range(0, len(encoded), CHUNK_CHARS)]
    header = {"original_source": ORIGINAL_SOURCE, "original_run": ORIGINAL_RUN,
              "original_attempt": 1, "original_job": ORIGINAL_JOB,
              "relay_source": before["commit"], "relay_run": os.environ["GITHUB_RUN_ID"],
              "index": index, "parts": len(manifest["parts"]), "bytes": len(raw),
              "sha256": digest(raw), "chunks": len(chunks), "original_log": manifest["original_log"],
              "manifest_sha256": digest(manifest_raw)}
    print(PART_PREFIX + "BEGIN " + json.dumps(header, sort_keys=True), flush=True)
    for number, chunk in enumerate(chunks, 1):
        print(PART_PREFIX + "CHUNK %d/%d %s" % (number, len(chunks), chunk), flush=True)
    print(PART_PREFIX + "END " + digest(raw), flush=True)
    require(source_identity() == before, "partition_source_after")
    return 0


def supervise(directory):
    execution_context()
    before = source_identity()
    directory.mkdir(parents=True, exist_ok=False)
    began = time.monotonic()
    child = subprocess.Popen([sys.executable, "-I", "-B", str(Path(__file__).resolve()),
                              "collect", "--output", str(directory.resolve())],
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             start_new_session=True)
    timed_out = False
    try:
        stdout, stderr = child.communicate(timeout=HARD_SECONDS)
    except subprocess.TimeoutExpired:
        timed_out = True
        os.killpg(child.pid, signal.SIGTERM)
        try:
            stdout, stderr = child.communicate(timeout=KILL_GRACE_SECONDS / 2)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, signal.SIGKILL)
            stdout, stderr = child.communicate(timeout=KILL_GRACE_SECONDS / 2)
    first_bytes(directory / "relay-stdout.log", stdout)
    first_bytes(directory / "relay-stderr.log", stderr)
    require(len(stdout) <= 2 * MAX_SUMMARY_BYTES and len(stderr) <= MAX_SUMMARY_BYTES, "relay_output_bound")
    after = source_identity()
    record = {"status": "CUSTODY_ONLY", "source_before": before, "source_after": after,
              "original_source": ORIGINAL_SOURCE, "original_run": ORIGINAL_RUN, "original_job": ORIGINAL_JOB,
              "relay_run": os.environ["GITHUB_RUN_ID"], "hard_seconds": HARD_SECONDS,
              "kill_grace_seconds": KILL_GRACE_SECONDS, "timed_out": timed_out,
              "termination_confirmed": child.poll() is not None, "returncode": child.returncode,
              "elapsed_seconds": time.monotonic() - began, "automatic_retry": False,
              "model_calls": 0, "graph_or_zip_acquisitions": 0, "quality_acceptance": "NOT_ASSESSED"}
    first_json(directory / "relay-process.json", record)
    sys.stdout.buffer.write(stdout)
    sys.stdout.buffer.flush()
    print("P8_PREPARATION_LOG_RELAY_PROCESS " + json.dumps(record, sort_keys=True), flush=True)
    require(not timed_out and child.returncode == 0 and child.poll() is not None and before == after,
            "relay_collection_incomplete")
    manifest = validate_partition_manifest(parse_json((directory / "partitions.json").read_bytes()))
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write("parts=" + json.dumps([row["index"] for row in manifest["parts"]], separators=(",", ":")) + "\n")
    return 0


def self_test():
    import unittest
    from unittest.mock import patch

    class Controls(unittest.TestCase):
        def frame(self, receipt):
            encoded = base64.b64encode(receipt).decode("ascii")
            chunks = [encoded[i:i + CHUNK_CHARS] for i in range(0, len(encoded), CHUNK_CHARS)]
            lines = [PREFIX + "BEGIN " + json.dumps({"bytes": len(receipt), "sha256": digest(receipt), "chunks": len(chunks)})]
            lines += [PREFIX + "CHUNK %d/%d %s" % (i + 1, len(chunks), value) for i, value in enumerate(chunks)]
            lines += [PREFIX + "END " + digest(receipt)]
            return ("\n".join("\ufeff2026-12-10T05:42:17.123Z " + line for line in lines) + "\n").encode("utf-8")

        def test_exact_unicode_and_multiple_chunks(self):
            raw = canonical({"text": "Українська — exact original. " * 2000})
            restored, value = extract_receipt(self.frame(raw))
            self.assertEqual(restored, raw)
            self.assertEqual(value, parse_json(raw))

        def test_duplicate_and_missing_markers_rejected(self):
            original = self.frame(canonical({"value": 1}))
            lines = original.splitlines(keepends=True)
            for value in (lines[0] + original, original + lines[-1], b"".join(lines[:-1])):
                with self.subTest(value=len(value)), self.assertRaises(CustodyError):
                    extract_receipt(value)

        def test_chunk_order_count_and_hash_rejected(self):
            original = self.frame(canonical({"text": "x" * 20000}))
            for value in (original.replace(b"CHUNK 1/2", b"CHUNK 2/2", 1),
                          original.replace(b"CHUNK 1/2", b"CHUNK 1/3", 1),
                          original[:-3] + b"0\n"):
                with self.subTest(value=len(value)), self.assertRaises(CustodyError):
                    extract_receipt(value)

        def test_invalid_utf8_json_and_base64_rejected(self):
            for raw in (b"\xff", b'{"x":1,"x":2}', b'{"x":NaN}'):
                with self.subTest(value=raw), self.assertRaises(CustodyError):
                    parse_json(raw)
            original = self.frame(canonical({"value": 1}))
            with self.assertRaises(CustodyError):
                extract_receipt(original.replace(b"CHUNK 1/1 ", b"CHUNK 1/1 !", 1))

        def test_original_metadata_binding(self):
            run = {"id": ORIGINAL_RUN, "run_attempt": 1, "head_sha": ORIGINAL_SOURCE,
                   "head_branch": ORIGINAL_BRANCH, "path": ORIGINAL_WORKFLOW, "event": "push",
                   "status": "completed", "conclusion": "success"}
            job = {"id": ORIGINAL_JOB, "run_id": ORIGINAL_RUN, "run_attempt": 1,
                   "head_sha": ORIGINAL_SOURCE, "head_branch": ORIGINAL_BRANCH,
                   "status": "completed", "conclusion": "success", "steps": [
                       {"number": 5, "name": "Require inert arithmetic, tail, quantizer, provenance and bound controls", "status": "completed", "conclusion": "success"},
                       {"number": 6, "name": "Acquire and transform the fixed graph once with a 900 second child deadline", "status": "completed", "conclusion": "success"},
                       {"number": 7, "name": "Record tracked source state after the first attempt", "status": "completed", "conclusion": "success"},
                       {"number": 8, "name": "Retain the first preparation, compact resource, complete provenance and any failure", "status": "completed", "conclusion": "success"}]}
            validate_metadata(run, job)
            for key, value in (("head_sha", "0" * 40), ("run_attempt", 2), ("conclusion", "failure")):
                with self.subTest(key=key), self.assertRaises(CustodyError):
                    validate_metadata({**run, key: value}, job)
            with self.assertRaises(CustodyError):
                validate_metadata(run, {**job, "id": ORIGINAL_JOB + 1})

        def test_receipt_source_and_zero_inference_binding(self):
            source = {"commit": ORIGINAL_SOURCE, "tree": ORIGINAL_TREE, "tracked_diff_empty": True}
            report = {"schema": "res11-p8-qwen3-scoring-head-preparation/1", "source_commit": ORIGINAL_SOURCE,
                      "status": "PREPARATION_ONLY", "execution_status": "COMPLETE", "stage": "complete",
                      "first_error": None, "secondary_errors": [], "source_unchanged": True,
                      "source_before": source, "source_after": source, "model_calls": 0,
                      "native_model_operator_executions": 0, "quality_evaluations": 0,
                      "quality_acceptance": "NOT_ASSESSED", "production_activation": False,
                      "prior_results_replaced": False}
            validate_original_report(report)
            for key, value in (("model_calls", 1), ("model_calls", False), ("source_unchanged", False),
                               ("execution_status", "ERROR"), ("source_commit", "0" * 40)):
                with self.subTest(key=key), self.assertRaises(CustodyError):
                    validate_original_report({**report, key: value})

        def test_partition_roundtrip_and_provenance(self):
            raw = bytes(range(256)) * (PART_BYTES // 256 + 3)
            parts = partition_bytes(raw)
            self.assertEqual(b"".join(parts), raw)
            self.assertEqual([len(x) for x in parts], [PART_BYTES, 768])
            manifest = {"schema": "res11-p8-original-log-partitions/1",
                        "original_source": ORIGINAL_SOURCE, "original_run": ORIGINAL_RUN,
                        "original_attempt": 1, "original_job": ORIGINAL_JOB, "relay_source": "a" * 40,
                        "relay_run": "123", "relay_attempt": 1, "original_log": {"bytes": len(raw), "sha256": digest(raw)},
                        "part_bytes": PART_BYTES, "parts": [{"index": i + 1, "name": "part-%03d.bin" % (i + 1),
                                                           "bytes": len(p), "sha256": digest(p)} for i, p in enumerate(parts)]}
            with patch.dict(os.environ, {"GITHUB_SHA": "a" * 40, "GITHUB_RUN_ID": "123"}):
                validate_partition_manifest(manifest)
                with self.assertRaises(CustodyError):
                    validate_partition_manifest({**manifest, "relay_run": "124"})

        def test_fixed_limits_and_transport_destinations(self):
            self.assertEqual((MAX_RECEIPT_BYTES, PART_BYTES, COOPERATIVE_SECONDS, HARD_SECONDS),
                             (16777216, 327680, 120, 150))
            self.assertEqual(MAX_LOG_BYTES, 4 * ((MAX_RECEIPT_BYTES + 2) // 3) + 2 * 1024 * 1024)
            for url in ("http://api.github.com/repos/" + REPOSITORY, "https://example.com/x",
                        "https://api.github.com@evil.example/x", "https://api.github.com/repos/elsewhere/x"):
                with self.subTest(url=url), self.assertRaises(CustodyError):
                    allowed_target(url, api_only=True)
            self.assertNotIn("Authorization", request_headers("https://logs.blob.core.windows.net/x", "x" * 30, authenticated=False))
            too_large = PREFIX + "BEGIN " + json.dumps({"bytes": MAX_RECEIPT_BYTES + 1, "sha256": "0" * 64, "chunks": 1})
            with self.assertRaises(CustodyError):
                extract_receipt(too_large.encode())

    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Controls))
    print(json.dumps({"status": "CUSTODY_ONLY", "controls": result.testsRun,
                      "errors": len(result.errors), "failures": len(result.failures),
                      "execution_status": "PASS" if result.wasSuccessful() else "FAIL",
                      "original_log_gets": 0, "model_calls": 0, "graph_or_zip_acquisitions": 0}, sort_keys=True))
    return 0 if result.wasSuccessful() and result.testsRun == 8 else 2


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("self-test", "supervise", "collect", "emit-part"))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--part", type=int)
    args = parser.parse_args()
    try:
        if args.command == "self-test":
            return self_test()
        require(args.output is not None, "output_required")
        if args.command == "collect":
            return collect(args.output)
        if args.command == "supervise":
            return supervise(args.output)
        require(args.part is not None, "part_required")
        return emit_part(args.output, args.part)
    except BaseException as exc:
        print(json.dumps({"status": "CUSTODY_ONLY", "execution_status": "ERROR",
                          "first_error": fixed_error(exc), "model_calls": 0,
                          "graph_or_zip_acquisitions": 0, "quality_acceptance": "NOT_ASSESSED"}, sort_keys=True), flush=True)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
