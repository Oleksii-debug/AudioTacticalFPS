"""Read eight already-created public CI archives through the unchanged common reader.

No product execution or new acceptance threshold. Each selected artifact gets
one additional raw transport. Original outcomes, including failure, remain data.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import sys
import traceback
import zipfile

SHARED_SHA = "cafab27cd1822879c74f0e528c97d3bbbd79d61f66c4b432b2d3763760fd899b"
XML_SHA = "58aebea9824039994d69a2892942e233976c28ada143a629faf9c295d4248e9b"
KEYS = ("managed", "piper", "midi", "carr_a1", "native256", "hymt", "studio", "carr_a2")
IDS = (15980771214, 15980949228, 15980814464, 15982268144, 15983468262, 15984982736, 15985084245, 15986692775)
MIB = 1024 * 1024
BASE = "docs/release/evidence/2026-12-06-owned-original-admission-638"
BRANCH = "ops/resonance-owned-original-admission-638-20261206"


def require(value, message):
    if not value:
        raise ValueError(message)


def load_readers(args):
    common = args.assets / "docs/release/evidence/2026-12-06-carr-original-admission-5df/admit_archives.py"
    xml = args.assets / "carr-library/scripts/res15_check_junit.py"
    require(common.stat().st_size == 35095 and hashlib.sha256(common.read_bytes()).hexdigest() == SHARED_SHA,
            "unchanged shared archive reader differs")
    require(xml.stat().st_size == 5394 and hashlib.sha256(xml.read_bytes()).hexdigest() == XML_SHA,
            "unchanged C12 XML reader differs")
    # Both existing main entry points stay uncalled, including all pytest paths.
    return (runpy.run_path(str(common), run_name="archive_reader"),
            runpy.run_path(str(xml), run_name="existing_xml_reader"))


def prepare(args, cfg, common):
    require(cfg.get("activation_authorized") is True, "root HOLD: reconcile the existing common-reader failure before any owned transport")
    require(cfg.get("schema") == "resonance.eight-owned-original-bindings/1"
            and set(cfg["components"]) == set(KEYS)
            and tuple(cfg["components"][key]["artifact"]["id"] for key in KEYS) == IDS,
            "exact eight owned originals required")
    require(os.environ.get("GITHUB_REPOSITORY") == "Oleksii-debug/AudioTacticalFPS"
            and os.environ.get("GITHUB_REF") == "refs/heads/" + BRANCH
            and os.environ.get("GITHUB_RUN_ATTEMPT") == "1", "one exact owned receiving route required")
    require(not args.work.exists(), "fresh owned archive receiving directory required")
    (args.work / "private").mkdir(mode=0o700, parents=True)
    for key in KEYS:
        row = cfg["components"][key]
        artifact = row["artifact"]
        require(type(row["run_id"]) is int and row["run_id"] > 0 and row["run_attempt"] == (2 if key == "carr_a2" else 1)
                and re.fullmatch("[0-9a-f]{40}", row["head_sha"])
                and type(artifact["bytes"]) is int and 0 < artifact["bytes"] <= 64 * MIB
                and re.fullmatch("[0-9a-f]{64}", artifact["sha256"])
                and set(row["limits"]) == {"members", "member_bytes", "total_bytes"},
                "original metadata binding or finite limits invalid")
        common["safe_name"](artifact["name"])
    common["write"](args.work / "private/control/bindings.json", args.bindings.read_bytes())
    common["write"](args.work / "private/control/read_owned_originals.py", Path(__file__).read_bytes())
    common["save"](args.work / "private/prepared.json", {
        "status": "SAME_EIGHT_ORIGINAL_TRANSPORTS_PREPARED",
        "existing_common_reader_sha256": SHARED_SHA, "existing_XML_reader_sha256": XML_SHA,
        "product_tests": 0, "provider_joblog_requests": 0,
        "additional_raw_transport_per_original": 1,
        "other_5df_native_Linux_originals_in_this_route": False})


def scalar_observations(value):
    """Copy only literal receipt result fields; do not infer a result from sizes."""
    wanted = {"status", "scope", "outcome", "returncode", "return_code", "exit_code",
              "elapsed_seconds", "seconds", "process_cleanup", "cleanup", "native_exit_code",
              "nativeExitCode", "bridgeShutdown", "application_POST_count", "native_request_count",
              "actualApplicationPOSTCount", "actualNativeRequestCount", "observation_errors",
              "failed", "failures", "errors", "skipped", "passed", "collected", "selected",
              "checks", "checks_passed", "calls", "synthesis_calls", "source_commit", "source_sha",
              "tested_commit", "phase", "mode", "implementation", "utf8_mode", "isolated",
              "ignore_environment", "encoding", "preferred_encoding", "PYTHONUTF8"}
    pending, found, visited = [("$", value)], [], 0
    while pending:
        path, item = pending.pop()
        visited += 1
        if visited > 100000 or len(found) >= 4096:
            return {"fields": found, "bounded_traversal_truncated": True}
        if type(item) is dict:
            for key, child in item.items():
                next_path = path + "." + key
                if key in wanted:
                    if child is None or type(child) in (bool, int, float):
                        found.append({"path": next_path, "original_value": child})
                    elif type(child) is str and len(child) <= 2048:
                        found.append({"path": next_path, "original_value": child})
                    elif type(child) in (list, dict):
                        found.append({"path": next_path, "original_container_type": type(child).__name__,
                                      "original_container_length": len(child),
                                      "length_is_not_a_test_or_subreport_count": True})
                if type(child) in (dict, list):
                    pending.append((next_path, child))
        elif type(item) is list:
            pending.extend((path + "[" + str(i) + "]", child) for i, child in enumerate(item)
                           if type(child) in (dict, list))
    return {"fields": found, "bounded_traversal_truncated": False}


def xml_observation(path, raw, reader):
    """Observe original XML; the unchanged strict reader's refusal is descriptive."""
    result = {"original_byte_count": len(raw), "acceptance_threshold_added": False}
    try:
        result["unchanged_require_pass"] = {"accepted": True, "observed_cases": reader["require_pass"](path)}
    except Exception as exc:
        result["unchanged_require_pass"] = {"accepted": False, "exception_type": type(exc).__name__, "message": str(exc)}
    try:
        root = reader["ET"].parse(path).getroot()
        result["root_tag"] = root.tag
        result["original_suite_headers"] = [dict(node.attrib) for node in root.iter("testsuite")]
        rows = []
        for case in root.iter("testcase"):
            rows.append({"classname": case.get("classname", ""), "name": case.get("name"),
                         "outcome_elements": [node.tag for node in case if node.tag in ("failure", "error", "skipped")],
                         "original_attributes": dict(case.attrib)})
        result["case_rows"] = rows
        result["observed_testcase_elements"] = len(rows)
        identities = [(r["classname"], r["name"]) for r in rows]
        result["unique_classname_name_pairs"] = len(set(identities))
        result["duplicate_classname_name_pairs"] = len(identities) - len(set(identities))
        result["adverse_element_counts"] = dict(Counter(tag for row in rows for tag in row["outcome_elements"]))
        result["header_vs_case_element_difference_is_not_typed_subreports"] = True
    except Exception as exc:
        result["XML_read_error"] = {"type": type(exc).__name__, "message": str(exc)}
    return result


def text_observation(raw, common):
    case_rows, receipts, subtests = [], [], []
    for line_number, line in enumerate(common["lines"](raw), 1):
        match = common["CASE"].fullmatch(line)
        if match:
            case_rows.append({"nodeid": match.group(1), "outcome": match.group(2), "line": line_number})
        match = common["RECEIPT"].fullmatch(line)
        if match:
            status, module, passed, failed, skipped, exit_code, elapsed = match.groups()
            receipts.append({"status": status, "module": module, "passed": int(passed),
                             "failed": int(failed), "skipped": int(skipped),
                             "pytest_exit": int(exit_code), "elapsed_seconds": elapsed,
                             "original_line": line})
        if "subtests passed" in line:
            match = common["SUBTEST"].match(line)
            subtests.append({"original_line": line, "line": line_number,
                             "existing_reader_parsed_parent_passed": int(match.group(1)) if match else None,
                             "existing_reader_parsed_subtests_passed": int(match.group(2)) if match else None,
                             "added_to_parent_population": False})
    nodes = [r["nodeid"] for r in case_rows]
    return {"case_rows": case_rows, "outcome_counts": dict(Counter(r["outcome"] for r in case_rows)),
            "observed_terminal_rows": len(nodes), "unique_nodeids": len(set(nodes)),
            "duplicate_terminal_nodeids": len(nodes) - len(set(nodes)),
            "ordered_nodeids_sha256": common["node_digest"](nodes, "json-compact-utf8"),
            "strict_receipt_rows": receipts, "explicit_subtest_summary_lines": subtests,
            "normalization_for_parsing_only": "Existing common lines/CASE/RECEIPT/SUBTEST; original bytes unchanged",
            "whole_product_outcome_inferred": False}


def public_selection(key, name, kind, observation, cfg):
    basename = Path(name).name
    policy = cfg["components"][key]["publish"]
    if basename in policy.get("basenames", []):
        return True
    if any(name == suffix or name.endswith("/" + suffix) for suffix in policy.get("suffixes", [])):
        return True
    if kind == "xml" and policy.get("all_xml"):
        return True
    if kind == "json" and policy.get("all_json"):
        return True
    if kind == "xml" and policy.get("adverse_xml") and observation.get("adverse_element_counts"):
        return True
    return False


def admit_one(args, cfg, key, common, xml_reader):
    row = cfg["components"][key]
    incoming = args.work / "private/incoming" / key
    files = list(incoming.iterdir())
    require(len(files) == 1, "one same raw original per component required")
    pin = row["artifact"]
    # The sole shared security implementation, unmodified and with one full CRC/member pass.
    manifest, _ = common["admit_zip"](files[0], pin["bytes"], pin["sha256"],
                                      row["limits"], wanted_members=())
    private = args.work / "private"
    common["save"](private / "inventories" / (key + ".json"), manifest)
    reports, originals, inspected_bytes = {}, [], 0
    with zipfile.ZipFile(files[0]) as archive:
        for name, member in manifest["members"].items():
            if member["kind"] != "file":
                continue
            extension = Path(name).suffix.casefold()
            if extension not in (".json", ".xml", ".txt", ".log"):
                continue
            if member["bytes"] > cfg["text_member_bytes"] or inspected_bytes + member["bytes"] > cfg["text_total_bytes_per_component"]:
                reports[name] = {"inspection": "BOUNDED_TEXT_OMITTED", "original_identity": member}
                continue
            # These are already-admitted members. Recheck their exact identities after
            # reading selected text; do not replace any common archive admission logic.
            raw = archive.read(name)
            require(common["identity"](raw) == {k: member[k] for k in ("bytes", "sha256", "git_blob")},
                    "selected text differs from admitted original")
            inspected_bytes += len(raw)
            path = private / "selected" / key / name
            common["write"](path, raw)
            kind = "xml" if extension == ".xml" else "json" if extension == ".json" else "text"
            try:
                if kind == "xml":
                    observation = xml_observation(path, raw, xml_reader)
                elif kind == "json":
                    value = common["decoded"](raw)
                    allowed = row.get("public_receipt_fields", {}).get(Path(name).name)
                    if key == "managed":
                        observation = {
                            "public_receipt_fields": {field: value[field] for field in (allowed or ()) if type(value) is dict and field in value},
                            "public_field_allowlist": allowed or [],
                            "other_raw_receipt_fields_retained_not_printed": True}
                    else:
                        observation = {"receipt_fields": scalar_observations(value)}
                else:
                    observation = text_observation(raw, common)
            except Exception as exc:
                observation = {"original_read_error": {"type": type(exc).__name__, "message": str(exc)},
                               "raw_original_preserved": True}
            common["save"](private / "member-outcomes" / key / (name + ".json"), observation)
            summary = {k: value for k, value in observation.items() if k != "case_rows"}
            summary["case_rows_retained_separately"] = "case_rows" in observation
            reports[name] = {"kind": kind, "original_identity": member, "observation": summary}
            if public_selection(key, name, kind, observation, cfg):
                try:
                    public_text = raw.decode("utf-8", errors="strict")
                    require(public_text.encode("utf-8") == raw, "public original UTF8 roundtrip differs")
                except UnicodeError:
                    reports[name]["public_text"] = "NOT_UTF8_ORIGINAL_RETAINED"
                else:
                    originals.append({"name": name, "path": path.relative_to(private).as_posix(),
                                      **common["identity"](raw)})
    require(common["file_identity"](files[0], pin["bytes"]) == manifest["archive"],
            "same raw ZIP changed during descriptive receipt reading")
    report = {"component": key, "scope": row["scope"], "original_execution": row["execution"],
              "integrity_status": manifest["status"], "original_archive": manifest["archive"],
              "input_head_sha": row["head_sha"], "product_source": row["product_source"],
              "artifact": row["artifact"], "workflow_id": row["workflow_id"],
              "job_id": row["job_id"], "runner_id": row["runner_id"],
              "original_run_id": row["run_id"], "original_run_attempt": row["run_attempt"],
              "members": reports, "selected_public_originals": originals,
              "prior_log_observations": row.get("prior_log_observations"),
              "prior_log_counts_are_not_current_archive_counts": True,
              "whole_product_outcome_inferred": False, "new_tests": 0,
              "additional_raw_transport_action_invocations": 1,
              "low_level_HTTP_request_count": "NOT_CLAIMED_ACTION_INTERNAL_REQUESTS_OR_RETRIES_POSSIBLE"}
    common["save"](private / "outcomes" / (key + ".json"), report)
    return {"integrity_status": manifest["status"], "scope": row["scope"],
            "original_execution": row["execution"], "archive": manifest["archive"],
            "inventory_path": "inventories/" + key + ".json", "outcomes_path": "outcomes/" + key + ".json"}


def admit(args, cfg, common, xml_reader):
    results, failures = {}, []
    for key in KEYS:
        try:
            results[key] = admit_one(args, cfg, key, common, xml_reader)
        except Exception as exc:
            common["write"](args.work / "private/failures" / (key + ".txt"), traceback.format_exc().encode("utf-8"))
            results[key] = {"integrity_status": "NOT_ADMITTED", "reason_type": type(exc).__name__,
                            "original_execution": cfg["components"][key]["execution"],
                            "failure_detail_retained": True, "no_product_failure_inferred": True}
            failures.append(key)
    common["save"](args.work / "private/owned-original-admission.json", {
        "schema": "resonance.eight-owned-original-admission/1",
        "status": "ALL_EIGHT_ORIGINAL_ARCHIVES_READ" if not failures else "BOUNDED_READ_WITH_INTEGRITY_FAILURES",
        "components": results, "integrity_failure_components": failures,
        "existing_common_reader_sha256": SHARED_SHA,
        "scope": "Original data admission and descriptive results only; no new product acceptance threshold",
        "source_or_owner_changes": 0, "product_tests_or_reruns": 0, "model_execution": 0,
        "provider_joblog_recaptures": 0, "previous_local_materialization_claimed": False,
        "protected_other_lanes": ["5df native", "5df Linux"]})
    return 1 if failures else 0


def seal(args, cfg, common):
    private = args.work / "private"
    require(private.is_dir(), "receiving state required")
    members, total = {}, 0
    for path in sorted(private.rglob("*")):
        require(not path.is_symlink(), "retention symlink refused")
        if path.is_dir():
            continue
        name = common["safe_name"](path.relative_to(private).as_posix())
        require(name != "retention-manifest.json", "already sealed retention")
        identity = common["file_identity"](path, 64 * MIB)
        members[name] = identity
        total += identity["bytes"]
        require(len(members) <= 10000 and total <= 1024 * MIB, "owned original retention bound exceeded")
    common["save"](private / "retention-manifest.json", {
        "schema": "resonance.eight-owned-original-retention/1", "members": members, "total_bytes": total,
        "run_id": os.environ["GITHUB_RUN_ID"], "attempt": os.environ["GITHUB_RUN_ATTEMPT"],
        "new_product_execution": False, "whole_product_outcome": "NOT_INFERRED"})


def emit_record(kind, component, name, raw):
    text = raw.decode("utf-8", errors="strict")
    require(text.encode("utf-8") == raw, "public output must preserve exact UTF8 bytes")
    chunks = [text[i:i + 2048] for i in range(0, len(text), 2048)]
    identity = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    print(json.dumps({"event": "OWNED_ORIGINAL_BEGIN_V1", "kind": kind, "component": component,
                      "name": name, "identity": identity, "chunks": len(chunks)}, ensure_ascii=True), flush=True)
    for index, chunk in enumerate(chunks):
        print(json.dumps({"event": "OWNED_ORIGINAL_CHUNK_V1", "kind": kind, "component": component,
                          "name": name, "index": index, "text": chunk}, ensure_ascii=True), flush=True)
    print(json.dumps({"event": "OWNED_ORIGINAL_END_V1", "kind": kind, "component": component,
                      "name": name, "identity": identity}, ensure_ascii=True), flush=True)


def emit(args, cfg, common):
    private = args.work / "private"
    artifact_id, artifact_digest = os.environ.get("RETAINED_ARTIFACT_ID", ""), os.environ.get("RETAINED_ARTIFACT_DIGEST", "")
    require(re.fullmatch("[1-9][0-9]*", artifact_id or "")
            and re.fullmatch("(sha256:)?[0-9a-f]{64}", artifact_digest or ""), "successful retention required")
    retention = common["decoded"](common["read"](private / "retention-manifest.json", 16 * MIB))
    for name, expected in retention["members"].items():
        require(common["file_identity"](private / common["safe_name"](name), 64 * MIB) == expected,
                "retained original changed before public output")
    raw = common["read"](private / "owned-original-admission.json", 16 * MIB)
    report = common["decoded"](raw)
    print(json.dumps({"event": "EIGHT_OWNED_ORIGINALS_V1", "retained_artifact_id": int(artifact_id),
                      "retained_artifact_digest": artifact_digest, "report_identity": common["identity"](raw),
                      "retention_manifest": common["file_identity"](private / "retention-manifest.json", 16 * MIB),
                      "status": report["status"], "whole_product_outcome": "NOT_INFERRED",
                      "additional_raw_transport_action_invocations": {key: 1 for key in KEYS},
                      "prior_local_materialization_claimed": False}, ensure_ascii=True), flush=True)
    emit_record("complete_receiving_report", "all", "owned-original-admission.json", raw)
    text_bytes, omitted = 0, []
    for key in KEYS:
        component = report["components"][key]
        if component["integrity_status"] != "ORIGINAL_ZIP_BYTES_AND_CRC_ADMITTED":
            continue
        for kind, field in (("complete_inventory", "inventory_path"), ("actual_outcome_summary", "outcomes_path")):
            path = component[field]
            data = common["read"](private / path, 32 * MIB)
            emit_record(kind, key, path, data)
        outcomes = common["decoded"](common["read"](private / component["outcomes_path"], 32 * MIB))
        per_component = 0
        for entry in outcomes["selected_public_originals"]:
            size = entry["bytes"]
            if size > cfg["public_text_member_bytes"] or per_component + size > cfg["components"][key]["publish"]["max_bytes"] or text_bytes + size > cfg["public_text_total_bytes"]:
                omitted.append({"component": key, "name": entry["name"], "bytes": size,
                                "sha256": entry["sha256"], "reason": "PUBLIC_TEXT_BUDGET_ORIGINAL_RETAINED"})
                continue
            data = common["read"](private / entry["path"], cfg["text_member_bytes"], empty=True)
            require(common["identity"](data) == {k: entry[k] for k in ("bytes", "sha256", "git_blob")},
                    "selected public original changed")
            emit_record("selected_original_receipt_text", key, entry["name"], data)
            per_component += size
            text_bytes += size
    print(json.dumps({"event": "EIGHT_OWNED_ORIGINALS_END_V1", "status": report["status"],
                      "selected_public_text_bytes": text_bytes, "retained_text_not_printed": omitted,
                      "product_outcome": "Only the original per-component outcomes reported above",
                      "no_new_tests_or_acceptance_threshold": True}, ensure_ascii=True), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("prepare", "admit", "seal", "emit"))
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--bindings", type=Path, required=True)
    parser.add_argument("--bindings-sha256", required=True)
    parser.add_argument("--wrapper-sha256", required=True)
    args = parser.parse_args()
    require(all(p.is_absolute() for p in (args.work, args.assets, args.bindings)), "absolute owned paths required")
    require(hashlib.sha256(args.bindings.read_bytes()).hexdigest() == args.bindings_sha256
            and hashlib.sha256(Path(__file__).read_bytes()).hexdigest() == args.wrapper_sha256,
            "reviewed inert controls changed")
    common, xml_reader = load_readers(args)
    cfg = common["decoded"](common["read"](args.bindings, 8 * MIB))
    try:
        if args.stage == "admit":
            return admit(args, cfg, common, xml_reader)
        {"prepare": prepare, "seal": seal, "emit": emit}[args.stage](args, cfg, common)
    except Exception:
        if (args.work / "private").is_dir():
            common["write"](args.work / "private/failures" / (args.stage + ".txt"), traceback.format_exc().encode("utf-8"))
        print("OWNED_ORIGINAL_RECEIVING_FAILED: " + args.stage + "; detail retained", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
