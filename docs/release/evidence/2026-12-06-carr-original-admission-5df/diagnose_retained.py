"""Diagnose only retained CARR admission packet; no product execution or provider download."""
from __future__ import annotations
import argparse
import ast
import hashlib
import io
import json
from pathlib import Path
import re
import runpy
import sys
import traceback
from types import SimpleNamespace
import xml.etree.ElementTree as ET
import zipfile

PROGRAM = {"bytes": 35095, "sha256": "cafab27cd1822879c74f0e528c97d3bbbd79d61f66c4b432b2d3763760fd899b",
           "git_blob": "e8a59726df54973ad6be292f0b03843b123a5285"}
RELAY = {"bytes": 330345, "sha256": "52cd419171f73fd84b6277fd487246e1d639ce586aa5893f62f2922b212f2ea0"}
EXPECTED = {
    "native": {"bytes": 6761, "sha256": "2828f1d9fad78afb52690361ec946821246e9380ec9667503c051513dd35824a",
               "git_blob": "8a83d9baf5cc30e2b613f949a9aab1e7652c58e7"},
    "linux": {"bytes": 39483, "sha256": "07f04f87261a60e0c1ad094a4bc5e8ce7fb0e0304064a61724c85a300a933c3e",
              "git_blob": "78de3bfa52238cefa2716362cd66066d07e4fab0"}}
RAW_PINS = {
    "native": {"bytes": 28260, "sha256": "188327c19f94d8c864766965b709bc96dab39025f4c49a8850bf53815dfbd81a"},
    "linux": {"bytes": 189809, "sha256": "acd272d931fc57fab79a22dbc4495b235adc1b35d060d539fb9fc4b9fb949f42"}}
JUNIT = {"bytes": 5394, "sha256": "58aebea9824039994d69a2892942e233976c28ada143a629faf9c295d4248e9b",
         "git_blob": "9149f1ea4542011f6c88b9afdc6773b20f81279b"}
BINDING_SHA = "a7a196369a1d02d2d111b5055a4d8a737c3ab7305d582157b516d39b152f9095"
MIB = 1024 * 1024
RECORDS = []
STATIC = set()
H = {}

def require(value, message):
    if not value:
        raise ValueError(message)

def identify(raw):
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
            "git_blob": hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()}

def static_messages(source):
    values = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            index = 1 if node.func.id == "require" else 0
            if node.func.id in ("require", "ValueError") and len(node.args) > index:
                arg = node.args[index]
                if isinstance(arg, ast.Constant) and type(arg.value) is str:
                    values.add(arg.value)
    return values

def error(kind, message):
    return {"error_type": kind if re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]{0,79}", kind) else "UNRECOGNIZED",
            "static_error": message if message in STATIC else "NOT_EMITTED_DYNAMIC_MESSAGE",
            "message_sha256": hashlib.sha256(message.encode("utf-8")).hexdigest()}

def attempt(call):
    try:
        call()
        return {"comparison": "MATCH"}
    except Exception as exc:
        return {"comparison": "MISMATCH", **error(type(exc).__name__, str(exc))}

def add(kind, **fields):
    row = {"event": "CARR_RETAINED_DIAGNOSTIC_V1", "kind": kind, **fields}
    raw = json.dumps(row, ensure_ascii=True, sort_keys=True, allow_nan=False)
    require(len(raw.encode("ascii")) < 32768, "diagnostic record exceeds bound")
    require(sum(len(json.dumps(r, ensure_ascii=True).encode("ascii")) for r in RECORDS)
            + len(raw.encode("ascii")) <= 512 * 1024, "diagnostic output exceeds bound")
    RECORDS.append(row)

def probe_fields(obj, equals, lengths):
    return {
        "equals": [{"field": k, "present": k in obj, "observed_type": type(obj.get(k)).__name__,
                    "type_matches": k in obj and type(obj[k]) is type(v),
                    "equal": k in obj and type(obj[k]) is type(v) and obj[k] == v}
                   for k, v in equals.items()],
        "lengths": [{"field": k, "present": k in obj, "observed_type": type(obj.get(k)).__name__,
                     "observed_length": len(obj[k]) if k in obj and type(obj[k]) in (list, dict) else None,
                     "expected_length": v}
                    for k, v in lengths.items()]}

def outcome_context(key, group, modules, spec, raw):
    comparison = attempt(lambda: H["read_outcomes"](raw, modules, group["kind"], spec["nodeid_digest"]))
    expected = {r[0]: r for r in modules}
    nodes, receipts, outcomes = {m: [] for m in expected}, {m: [] for m in expected}, {m: {} for m in expected}
    unknown_cases = unknown_receipts = 0
    all_nodes = []
    observed_subtests = []
    current = None
    for line in H["lines"](raw):
        match = H["CASE"].fullmatch(line)
        if match:
            node, result = match.groups()
            module = node.split("::", 1)[0]
            current = module if module in expected else None
            if module not in expected:
                unknown_cases += 1
            else:
                nodes[module].append(node)
                outcomes[module][result] = outcomes[module].get(result, 0) + 1
                all_nodes.append(node)
        match = H["RECEIPT"].fullmatch(line)
        if match:
            status, module, passed, failed, skipped, exit_code, elapsed = match.groups()
            if module in expected:
                receipts[module].append({"status": status, "passed": int(passed), "failed": int(failed),
                                         "skipped": int(skipped), "pytest_exit": int(exit_code)})
            else:
                unknown_receipts += 1
        match = H["SUBTEST"].match(line)
        if match:
            observed_subtests.append([current, int(match.group(1)), int(match.group(2))])
    mismatches = []
    for module, count, digest in modules:
        actual = H["node_digest"](nodes[module], spec["nodeid_digest"])
        wanted_receipt = [{"status": "PASS", "passed": count, "failed": 0, "skipped": 0, "pytest_exit": 0}]
        receipt_matches = receipts[module] == (wanted_receipt if group["kind"] == "strict" else [])
        if len(nodes[module]) != count or actual != digest or not receipt_matches or outcomes[module] != {"PASSED": count}:
            mismatches.append(module)
            add("module_mismatch", component=key, report=group["file"], module=module,
                expected_count=count, observed_count=len(nodes[module]), unique_count=len(set(nodes[module])),
                expected_nodeids_sha256=digest, observed_nodeids_sha256=actual,
                outcomes=outcomes[module], strict_receipt_matches=receipt_matches, receipts=receipts[module])
    add("outcome_group", component=key, report=group["file"], modules=len(modules),
        observed_cases=len(all_nodes), duplicate_cases=len(all_nodes)-len(set(all_nodes)),
        unknown_case_count=unknown_cases, unknown_receipt_count=unknown_receipts,
        mismatched_modules=mismatches, typed_subtest_summaries=observed_subtests, **comparison)

def native_context(spec, payloads):
    for row in spec["probes"]:
        names = [row["txt"]] + ([row["json"]] if row.get("json") else [])
        if any(name not in payloads for name in names):
            add("native_probe", report=row["txt"], required_member_present=False)
            continue
        def inspect():
            objects = [v for v in H["objects"](payloads[row["txt"]]) if "status" in v]
            data = {"report": row["txt"], "status_object_count": len(objects),
                    "separate_json": row.get("json"), "required_member_present": True}
            if len(objects) == 1:
                data.update(probe_fields(objects[0], row["equals"], row["lengths"]))
                data["separate_json_semantically_equal"] = (H["decoded"](payloads[row["json"]]) == objects[0]) if row.get("json") else None
            data["reviewed_comparison"] = attempt(lambda: H["check_native"]({"probes": [row]}, payloads))
            add("native_probe", **data)
        result = attempt(inspect)
        if result["comparison"] != "MATCH":
            add("native_probe_parse", report=row["txt"], **result)

def assistant_context(args, cfg, spec, payloads):
    required = H["needed_members"](spec)
    if not required <= payloads.keys():
        add("assistant_comparison", comparison="NOT_REPLAYED_MISSING_MEMBERS")
        return
    original_args = SimpleNamespace(work=args.work, junit_reader=args.work / "private/control/res15_check_junit.py")
    add("assistant_comparison", **attempt(lambda: H["check_assistant"](original_args, cfg, spec, payloads)))
    assistant = spec["assistant"]
    modules = {r[0]: r for r in spec["modules"]}
    summary = H["decoded"](payloads[assistant["summary_file"]])
    selected = [r["module"] for r in assistant["reports"]]
    records = summary.get("results") if type(summary) is dict else None
    add("assistant_summary", is_object=type(summary) is dict,
        module_inventory_matches=type(summary) is dict and summary.get("modules") == selected,
        status_matches=type(summary) is dict and summary.get("status") == "PASS",
        platform_matches=type(summary) is dict and summary.get("platform") == "linux",
        result_count=len(records) if type(records) is list else None)
    for index, row in enumerate(assistant["reports"]):
        def inspect():
            module = row["module"]
            count, digest = modules[module][1:]
            selection = H["decoded"](payloads[row["json"]])
            equals = {"suite": module, "status": "PASS", "platform": "linux", "collected": count, "selected": count,
                      "deselected": [], "unexpected_skips": [], "policy_sha256": assistant["policy_sha256"],
                      "source_sha256": row["source_sha256"]}
            observed = {"module": module, "selection_object": type(selection) is dict,
                        "selection_comparison": attempt(lambda: H["check_selection"](selection, row, count, assistant["policy_sha256"]))}
            if type(selection) is dict:
                observed["selection_fields"] = probe_fields(selection, equals, {})
            record = records[index] if type(records) is list and len(records) > index else None
            if type(record) is dict:
                observed["receipt_fields"] = probe_fields(record, {"suite": module, "status": "PASS", "pytest_exit": 0,
                        "passed": count, "failed": 0, "skipped": 0, "selection": selection}, {})
            else:
                observed["receipt_object"] = False
            root = ET.fromstring(payloads[row["xml"]])
            cases = list(root.iter("testcase"))
            nodes = [module + "::" + case.get("name", "") for case in cases]
            observed["xml"] = {"bytes": len(payloads[row["xml"]]), "actual_parent_count": len(cases),
                "expected_parent_count": count, "classname_matches": all(case.get("classname") == row["classname"] for case in cases),
                "observed_nodeids_sha256": H["node_digest"](nodes, spec["nodeid_digest"]), "expected_nodeids_sha256": digest,
                "adverse_elements": {tag: len(list(root.iter(tag))) for tag in ("failure", "error", "skipped")}}
            add("assistant_module", **observed)
        result = attempt(inspect)
        if result["comparison"] != "MATCH":
            add("assistant_module_parse", module=row["module"], **result)

def main():
    global H, STATIC
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--relay-dir", required=True, type=Path)
    parser.add_argument("--program", required=True, type=Path)
    parser.add_argument("--work", required=True, type=Path)
    args = parser.parse_args()
    require(sys.version_info[:3] == (3, 11, 18) and sys.flags.isolated and sys.flags.dont_write_bytecode
            and not sys.flags.optimize, "exact isolated no-bytecode Python required")
    program_raw = args.program.read_bytes()
    require(identify(program_raw) == PROGRAM, "reviewed e8 program pin differs")
    H = runpy.run_path(str(args.program), run_name="_read_only_reviewed_e8")
    require(H["identity"](H["read"](args.program, MIB)) == PROGRAM, "reviewed e8 program changed during import")
    STATIC = static_messages(program_raw.decode("utf-8")) | static_messages(Path(__file__).read_text(encoding="utf-8"))
    args.work = args.work.resolve()
    relay_dir = args.relay_dir.resolve(strict=True)
    require(not args.work.exists() and not args.work.is_relative_to(relay_dir)
            and not relay_dir.is_relative_to(args.work)
            and not args.work.is_relative_to(H["checkout_root"](args.program.resolve())),
            "fresh disjoint diagnostic work required")
    args.work.mkdir(mode=0o700, parents=True)
    private = args.work / "private"
    private.mkdir(mode=0o700)
    try:
        entries = list(relay_dir.iterdir())
        require(len(entries) == 1, "exactly one retained relay required")
        raw = H["read"](entries[0], RELAY["bytes"])
        require(len(raw) == RELAY["bytes"] and H["sha"](raw) == RELAY["sha256"], "retained relay bytes differ")
        relay_copy = private / "incoming/relay.zip"
        H["write"](relay_copy, raw)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            names = [i.filename for i in z.infolist() if not i.is_dir()]
        outer, payloads = H["admit_zip"](relay_copy, RELAY["bytes"], RELAY["sha256"],
                                        {"members": 256, "member_bytes": 8*MIB, "total_bytes": 16*MIB}, names)
        H["save"](private / "outer-archive-manifest.json", outer)
        require("retention-manifest.json" in payloads and "failure-admit.json" in payloads,
                "retained manifest or original failure is absent")
        retained = H["decoded"](payloads["retention-manifest.json"])
        require(retained.get("schema") == "carr.same-original-retention/1"
                and retained.get("source") == H["SOURCE"] and retained.get("original_run_id") == H["RUN_ID"],
                "retained manifest source differs")
        members = retained.get("members")
        require(type(members) is dict and set(members) == set(payloads)-{"retention-manifest.json"},
                "retained manifest membership differs")
        require(all(members[name] == H["identity"](payloads[name]) for name in members)
                and retained.get("total_bytes") == sum(len(payloads[name]) for name in members),
                "retained manifest byte identity differs")
        H["write"](private / "failure-admit-original.json", payloads["failure-admit.json"])
        add("relay_container", artifact_id=15986615782, original_run_id=47646256447, original_attempt=1,
            archive=outer["archive"], member_count=outer["member_count"],
            retention_manifest=H["identity"](payloads["retention-manifest.json"]),
            member_inventory=[{"name": name, **H["identity"](payloads[name])} for name in sorted(payloads)],
            byte_crc_admission="VERIFIED", semantic_admission="NOT_INFERRED")
        failure = H["decoded"](payloads["failure-admit.json"])
        require(failure.get("phase") == "admit" and type(failure.get("traceback")) is str
                and type(failure.get("error")) is str and type(failure.get("error_type")) is str,
                "original failure structure differs")
        frames = []
        source_lines = program_raw.decode("utf-8").split("\n")
        for match in re.finditer(r'(?m)^  File "([^"\n]+)", line ([0-9]+), in ([A-Za-z_][A-Za-z_0-9]*)\r?$', failure["traceback"]):
            filename, number, function = match.groups()
            if filename.replace("\\", "/").rsplit("/", 1)[-1] == "admit_archives.py":
                number = int(number)
                frames.append({"file": "admit_archives.py", "line": number, "function": function,
                               "pinned_source_line": source_lines[number-1].strip() if 0 < number <= len(source_lines) else None})
        add("original_failure", phase="admit", **error(failure["error_type"], failure["error"]),
            traceback_sha256=H["sha"](failure["traceback"].encode("utf-8")), reviewed_program_frames=frames)
        for name in ("archive-admission.json", "archive-manifests/native.json", "archive-manifests/linux.json"):
            add("retained_container_record", name=name, present=name in payloads,
                identity=H["identity"](payloads[name]) if name in payloads else None)
        require(H["identity"](payloads["control/admit_archives.py"]) == PROGRAM
                and H["identity"](payloads["control/res15_check_junit.py"]) == JUNIT
                and H["sha"](payloads["control/bindings.json"]) == BINDING_SHA, "retained control pin differs")
        cfg = H["decoded"](payloads["control/bindings.json"])
        H["write"](private / "control/res15_check_junit.py", payloads["control/res15_check_junit.py"])
        for key in ("native", "linux"):
            spec_raw = payloads["control/" + key + "-expected.json"]
            require(H["identity"](spec_raw) == EXPECTED[key], "retained expectation pin differs")
            spec = H["decoded"](spec_raw)
            raw_names = [name for name in payloads if name.startswith("incoming/" + key + "/")]
            require(len(raw_names) == 1, "one retained original ZIP per component required")
            raw_zip = payloads[raw_names[0]]
            pin = RAW_PINS[key]
            require(len(raw_zip) == pin["bytes"] and H["sha"](raw_zip) == pin["sha256"], "nested original ZIP pin differs")
            nested_path = private / "nested" / (key + ".zip")
            H["write"](nested_path, raw_zip)
            needed = H["needed_members"](spec)
            container, reports = H["admit_zip"](nested_path, pin["bytes"], pin["sha256"], H["LIMITS"], needed)
            H["save"](private / ("nested-" + key + "-manifest.json"), container)
            old_name = "archive-manifests/" + key + ".json"
            old_equal = H["decoded"](payloads[old_name]) == container if old_name in payloads else None
            add("nested_container", component=key, archive=container["archive"],
                member_count=container["member_count"], recorded_manifest_present=old_name in payloads,
                recorded_manifest_matches=old_equal, expected_selected_members=sorted(needed),
                present_selected_members=sorted(reports), missing_selected_members=sorted(needed-reports.keys()),
                byte_crc_admission="VERIFIED", semantic_admission="NOT_INFERRED")
            tested = spec["tested_commit_file"]
            if tested in reports:
                add("tested_source", component=key,
                    matches=H["text"](reports[tested]) in (H["SOURCE"], H["SOURCE"]+"\n", H["SOURCE"]+"\r\n"))
            for group in spec["groups"]:
                if group["file"] not in reports:
                    continue
                start, end = group["module_range"]
                outcome_context(key, group, spec["modules"][start:end], spec, reports[group["file"]])
            if key == "native":
                native_context(spec, reports)
            else:
                assistant_context(args, cfg, spec, reports)
        add("scope", original_admission="FAILED_PRESERVED", diagnostic="ORIGINAL_DATA_ONLY",
            source_original_provider_downloads=0, product_executions=0, models=0,
            source_or_owner_activation="NOT_RUN", no_postimage_or_acceptance_change=True)
        H["save"](private / "diagnostic.json", {"records": RECORDS})
        for row in RECORDS:
            print(json.dumps(row, ensure_ascii=True, sort_keys=True, allow_nan=False), flush=True)
        return 0
    except Exception as exc:
        H["save"](private / "diagnostic-failure.json", {"error_type": type(exc).__name__, "error": str(exc),
                  "traceback": traceback.format_exc(), "records": RECORDS, "product_executions": 0})
        for row in RECORDS:
            print(json.dumps(row, ensure_ascii=True, sort_keys=True, allow_nan=False), flush=True)
        print(json.dumps({"event": "CARR_RETAINED_DIAGNOSTIC_V1", "kind": "diagnostic_refused",
                          **error(type(exc).__name__, str(exc)), "product_executions": 0}), flush=True)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
