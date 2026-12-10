"""Independent, zero-model audit of the retained first native Windows artifacts.

Run with Python 3.11+ from any directory. Requires the exact SOURCE and RECEIVER
Git objects in this repository; it never invokes product code or extracts ZIPs.
Git may lazily obtain absent blobs in a partial clone. Outputs are deterministic.
"""
from __future__ import annotations

import collections
import hashlib
import json
from pathlib import Path, PurePosixPath
import sqlite3
import subprocess
import zipfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
SOURCE = "22cc52c857de60a6ffe542d3eca80b6d3e693cf1"
RECEIVER = "59d92dd721e6c7c7152bad87e57087c3a350e45f"
RUN = 48494028950
MODEL = "qwen3-4b-instruct-2507-q8_0"
ENDPOINT = "http://127.0.0.1:18089/v1"
ARTIFACTS = {
    "ordinary": (16376640908, 63348, "29bb4f93aef008933422c10ac710374fdb6a8938482f0e175243835fca052638", 52),
    "prerequisites": (16376121636, 44705, "38c606e5a3429b2f5c7c54c1ea52b13bd2204c329d05b29cb335df75835cfa98", 20),
}
CHECKS: list[str] = []


def require(condition, label):
    if not condition:
        raise ValueError(label)
    CHECKS.append(label)


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key: " + key)
        result[key] = value
    return result


def decode(raw):
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8-sig")
    return json.loads(raw, object_pairs_hook=unique,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def identity(raw):
    return {"bytes": len(raw), "sha256": digest(raw)}


def write(name, value):
    (HERE / name).write_text(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                      indent=2, allow_nan=False) + "\n", encoding="utf-8")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=REPO, timeout=120)


def database(raw, name):
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.deserialize(raw)
    connection.execute("PRAGMA query_only=ON")
    require([tuple(row) for row in connection.execute("PRAGMA integrity_check")] == [("ok",)],
            name + " independent SQLite integrity")
    return connection


def native(report, label, checks):
    require(report["status"] == report["windows_native"] == "PASS", label + " native status")
    require(report["errors"] == [] and len(report["checks"]) == checks, label + " check count")
    require(len(report["keyboard_events"]) == 82, label + " 82 native keyboard events")
    require(len(report["button_key_activations"]) == 11
            and all(row["observed"] is True for row in report["button_key_activations"]),
            label + " 11 observed button activations")
    require(len(report["wx_menu_events"]) == 40 and len(report["native_menus"]) == 4,
            label + " four native menus and 40 wx events")
    for i, menu in enumerate(report["native_menus"]):
        require(menu["opened"] and menu["closed"] and menu["selected"] == menu["target"]
                and menu["highlights"] == menu["path"], f"{label} menu {i} complete traversal")
        observations = menu["native_observations"]
        require(any(row["in_menu"] and row["highlighted"] == [menu["native_target"]]
                    and row["foreground_hwnd"] == row["owner_hwnd"] for row in observations),
                f"{label} menu {i} exact native target and foreground")
    require(report["native_menu_cleanup"] == [], label + " no menu cleanup failures")
    require(len(report["native_providers"]) == 11, label + " 11 accessibility states")
    for state in report["native_providers"]:
        require(state["status"] == "PASS" and len(state["rows"]) == 1,
                label + " accessibility " + state["state"])
        for row in state["rows"]:
            uia, msaa = row["uia"], row["msaa"]
            require(uia["result"] == msaa["result"] == "OBSERVED"
                    and uia["name"] == msaa["name"] == row["expected_name"]
                    and uia["role"] == row["expected_uia_role"]
                    and msaa["role"] == row["expected_msaa_role"]
                    and uia["has_focus"] == row["expected_focus"]
                    and bool(msaa["state"] & 4) == row["expected_focus"]
                    and uia["enabled"] and uia["focusable"],
                    label + " provider names roles focus " + row["control"])
            if "expected_readonly" in row:
                require(bool(msaa["state"] & 64) == row["expected_readonly"],
                        label + " MSAA readonly " + row["control"])
            if "expected_value" in row:
                expected = row["expected_value"].replace("\r\n", "\n")
                for provider in (uia, msaa):
                    observed = provider["value_observation"]
                    require(observed["result"] == "OBSERVED" and observed["complete"]
                            and observed["value"].replace("\r\n", "\n") == expected,
                            label + " complete native value " + row["control"])
    require(report["physical_keyboard"] == report["nvda"] == "NOT_RUN",
            label + " preserves physical and human NVDA boundary")


def main():
    run = decode((HERE / "run.json").read_bytes())
    jobs = decode((HERE / "jobs.json").read_bytes())["jobs"]
    artifacts = decode((HERE / "artifacts.json").read_bytes())["artifacts"]
    require(run["id"] == RUN and run["run_attempt"] == 1 and run["head_sha"] == SOURCE
            and run["status"] == "completed" and run["conclusion"] == "success"
            and run["event"] == "push", "GitHub exact first source run success")
    require({row["id"] for row in jobs} == {148971722184, 148972586374}, "Both original job identities")
    require(all(row["conclusion"] == "success" and all(step["conclusion"] == "success"
                for step in row["steps"]) for row in jobs), "Every original job step succeeded")
    archives, inventory = {}, []
    for label, (artifact_id, byte_count, sha, count) in ARTIFACTS.items():
        raw = (HERE / (label + "-original.zip")).read_bytes()
        require(identity(raw) == {"bytes": byte_count, "sha256": sha}, label + " exact original ZIP")
        meta = next(row for row in artifacts if row["id"] == artifact_id)
        require(meta["size_in_bytes"] == byte_count and meta["digest"] == "sha256:" + sha
                and meta["workflow_run"]["id"] == RUN
                and meta["workflow_run"]["head_sha"] == SOURCE, label + " GitHub artifact binding")
        archive = zipfile.ZipFile(HERE / (label + "-original.zip"))
        names = archive.namelist()
        require(len(names) == count and len(set(names)) == count and archive.testzip() is None,
                label + " unique member names and original CRCs")
        for info in archive.infolist():
            require(not PurePosixPath(info.filename).is_absolute()
                    and ".." not in PurePosixPath(info.filename).parts, "safe retained name " + info.filename)
            body = archive.read(info.filename)
            inventory.append({"artifact_id": artifact_id, "archive": label + "-original.zip",
                              "original_name": info.filename, "crc32": f"{info.CRC:08x}", **identity(body)})
            if info.filename.endswith(".json"):
                decode(body)
        archives[label] = archive
    actual, pre = archives["ordinary"], archives["prerequisites"]
    get = lambda name: decode(actual.read("ordinary-route/" + name + ".json"))
    proof, acquisition = get("execution"), decode(actual.read("acquisition/execution.json"))
    preflight = decode(pre.read("preflight/preflight.json"))
    source = proof["source_before"]
    require(source["source_commit"] == SOURCE and source["application_installed"] is False
            and len(source["source_sha256"]) == 13, "13-path exact source identity")
    require(source == proof["source_after"] == acquisition["source_before"]
            == acquisition["source_after"] == preflight["source"], "Source before after acquire prove preflight identical")
    carry = []
    for path, sha in source["source_sha256"].items():
        path = "carr-library/" + path
        raw = git("show", SOURCE + ":" + path)
        require(digest(raw) == sha, "Git source bytes " + path)
        blob = git("rev-parse", SOURCE + ":" + path).decode().strip()
        target = git("ls-tree", RECEIVER, "--", path).decode().strip()
        row = {"path": path, "source_blob": blob, "source_sha256": sha, "receiver_status": "MISSING"}
        if target:
            target_raw = git("show", RECEIVER + ":" + path)
            row.update(receiver_blob=target.split()[2], receiver_sha256=digest(target_raw),
                       receiver_status="IDENTICAL" if raw == target_raw else "CHANGED")
        carry.append(row)
    counts = dict(collections.Counter(row["receiver_status"] for row in carry))
    require(counts == {"MISSING": 7, "CHANGED": 3, "IDENTICAL": 3}, "Receiver carry remains materially blocked")
    require(identity(pre.read("preflight/preflight.json")) == proof["preflight"] == acquisition["preflight"],
            "Exact prereq artifact consumed by both ordinary workers")
    for label, archive in archives.items():
        require(archive.read("source-commit.txt").decode("utf-8-sig").strip() == SOURCE,
                label + " original source commit file")
        require(decode(archive.read("source-runtime.json"))["application_installed"] is False,
                label + " uninstalled source mode")
    require(decode(actual.read("dependencies.json")) == decode(pre.read("dependencies.json"))
            and len(decode(actual.read("dependencies.json"))) == 27, "Both jobs used identical 27 dependency records")
    for name, count in [("observer-controls.txt", 70), ("dynamic-menu-controls.txt", 228)]:
        text = pre.read(name).decode("utf-8-sig")
        require(f"junit_passed={count}, failed=0, skipped=0, pytest_exit=0" in text,
                "Original source controls " + name)
    for language in ["en", "uk"]:
        raw = pre.read("native-" + language + ".json")
        report = decode(raw)
        require(identity(raw) == preflight["native_prerequisites"][language], language + " native preflight digest")
        native(report, language + " synthetic prereq", 113)
        require(report["language"] == language and report["model_transport"] == "SYNTHETIC_NO_NETWORK"
                and report["actual_model"] == "NOT_RUN_BY_THIS_PROBE", language + " prerequisite is not actual model evidence")
    report = get("native-route")
    native(report, "uk actual", 116)
    require(digest(actual.read("ordinary-route/native-route.json")) == proof["native_report_sha256"],
            "Actual native report original digest")
    require(report["language"] == "uk" and report["model_transport"] == "ORDINARY_DIRECTTRANSPORT_LOOPBACK"
            and report["model_post_count"] == proof["model_posts"] == proof["model_posts_sent"] == 2
            and report["maximum_model_posts"] == 2 and report["observer_violations"] == []
            and proof["observer_violations"] == [], "Exactly two actual ordinary loopback posts")
    profile, calls, approvals, ledgers = get("explicit-fixture-profile"), [], [], []
    require(profile["id"] == "local-research-qwen3" and profile["model"] == MODEL
            and profile["endpoint"] == ENDPOINT and profile["credential_ref"] is None
            and profile["local"] is True, "Fixed credential-free local profile")
    for ordinal in [1, 2]:
        call, sent, approval, ledger = [get(f"{name}-{ordinal}") for name in ["call", "sent", "approval", "ledger"]]
        require(call["ordinal"] == ordinal and call["profile"] == sent["profile"] == profile
                and call["peer"] == sent["peer"] == ["127.0.0.1", 18089]
                and call["route"] == "/chat/completions" and call["sent"] is True
                and call["started"] <= call["sent_at"] <= call["finished"], f"Original call {ordinal} route and chronology")
        request = actual.read(f"ordinary-route/request-{ordinal}.json")
        require(identity(request) == {key: call["request"][key] for key in ["bytes", "sha256"]}
                and sent["request"] == call["request"], f"Original call {ordinal} wire request identity")
        request_object = decode(request)
        require(request_object["model"] == MODEL and request_object["stream"] is False,
                f"Original call {ordinal} actual model selection")
        permit = approval["approval"]
        require(permit["mode"] == "LOCAL_ONLY" and permit["allow_loopback"] is True
                and permit["max_calls"] == 1 and permit["budget_micros"] == 0
                and permit["profile_fingerprint"] == approval["profile_fingerprint"]
                and permit["request_hashes"] == [approval["request_fingerprint"]], f"Original call {ordinal} bounded approval")
        require(len(ledger) == 1 and ledger[0]["id"] == approval["operation_id"]
                and ledger[0]["job"] == permit["job_id"]
                and ledger[0]["request_hash"] == approval["request_fingerprint"]
                and ledger[0]["estimate_micros"] == 0, f"Original call {ordinal} persistent ledger binding")
        calls.append(call); approvals.append(approval); ledgers.extend(ledger)
    require(approvals[0]["operation_id"] != approvals[1]["operation_id"]
            and approvals[0]["approval"]["job_id"] != approvals[1]["approval"]["job_id"], "Two separately approved operations")
    require(proof["original_calls"] == calls and proof["original_approvals"] == approvals
            and get("original-call-summary") == {"calls": calls, "approvals": approvals, "violations": []},
            "First original observations agree across independent receipts")
    response = actual.read("ordinary-route/response-1.json")
    require(identity(response) == {key: calls[0]["response"][key] for key in ["bytes", "sha256"]}
            and calls[0]["original_response_retained"] is True
            and decode(response)["choices"][0]["finish_reason"] == "stop"
            and ledgers[0]["state"] == "complete" and ledgers[0]["output_sha256"] == digest(response),
            "First exact returned response completed and recorded")
    require(calls[1]["status"] == "ERROR" and calls[1]["cancelled_observed"] is True
            and calls[1]["error_type"] == "ProviderError"
            and calls[1]["response"] == "NOT_RETURNED_BY_ORDINARY_TRANSPORT"
            and ledgers[1]["state"] == "uncertain" and ledgers[1]["output_sha256"] is None
            and "ordinary-route/response-2.json" not in actual.namelist(), "Stop preserves first cancellation and uncertain ledger")
    stop = get("first-stop-outcome")
    require(stop["call"] == calls[1] and stop["retry"] is False and stop["saved_note_count"] == 2
            and calls[1]["sent_at"] <= stop["stop_click_started"] <= calls[1]["finished"] <= stop["settled_at"]
            and 0 <= stop["settled_at"] - stop["stop_click_started"] <= 30, "Native Stop first outcome settles within 30 seconds")
    prefix = "ordinary-route/synthetic-library-parent/library/"
    db = database(actual.read(prefix + "api-operations.sqlite"), "operation ledger")
    require(sorted([dict(row) for row in db.execute("SELECT * FROM operation")], key=lambda row: row["id"])
            == sorted(ledgers, key=lambda row: row["id"]), "Original SQLite operations equal both independently bound receipts")
    db.close()
    db = database(actual.read(prefix + "library.sqlite"), "library")
    rows = [dict(row) for row in db.execute("SELECT * FROM research_evidence")]
    original, saved = get("original-evidence"), get("save-and-reopen")
    require(len(rows) == saved["saved_note_count"] == 2 and saved["reopened_rows_equal"] is True
            and saved["original_note_preserved"] is True
            and sorted(row["note"] for row in rows) == sorted(saved["notes"])
            and saved["model_posts_before_reopen"] == saved["model_posts_after_reopen"] == 1,
            "Two exact saved notes survive fresh LibraryApp reopen without another POST")
    old = next(row for row in rows if row["note"] == original["original_note"])
    new = next(row for row in rows if row["id"] != old["id"])
    require(new["note"] == actual.read("ordinary-route/first-rendered-review.txt").decode("utf-8"),
            "Displayed first draft equals original persisted note")
    for row in rows:
        require(digest(row["payload"].encode()) == row["checksum"] and row["workspace"] == original["workspace"]
                and row["topic"] == original["topic"], "Independent research payload checksum " + row["id"])
    old_payload, new_payload = decode(old["payload"]), decode(new["payload"])
    require(old_payload["version"] == 1 and new_payload["version"] == 2 and new_payload["primary"] == old_payload
            and new_payload["references"] == [{"checksum": old["checksum"], "evidence": old["id"],
                 "snapshot": old_payload, "topic": old["topic"]}], "Generated note retains exact independent source anchor snapshot")
    require(len(original["source_asset_sha256"]) == 1, "One original source asset retained")
    asset_name, asset_sha = next(iter(original["source_asset_sha256"].items()))
    source_asset = actual.read(prefix + "originals/" + asset_name)
    require(asset_name == asset_sha + ".txt" and digest(source_asset) == asset_sha
            and source_asset.decode() == original["source"],
            "Original source asset bytes unchanged")
    anchor = old_payload["anchors"][0]
    page = dict(db.execute("SELECT * FROM page").fetchone())
    require(len(old_payload["anchors"]) == 1 and anchor["quote"] == page["raw"] == source_asset.decode()
            and anchor["raw_sha256"] == page["digest"] == digest(source_asset)
            and anchor["start"] == 0 and anchor["end"] == anchor["raw_length"] == len(source_asset)
            and anchor["locator"] == {"index": 1, "kind": "logical_segment", "printed": None, "verified": False}
            and page["printed"] is None and page["physical"] is None and page["verified"] == 0,
            "Unpaginated original offsets and locator remain truthful")
    db.close()
    owned, ready, cleanup = get("owned-server-process"), get("ordinary-controller-readiness"), get("ordinary-controller-cleanup")
    require(owned["pid"] == ready["pid"] == cleanup["process_pid"] == 7508
            and ready["api_weight_attestation"] is False and ready["model_alias"] == MODEL
            and ready["source_lock_sha256"] == source["source_sha256"]["packaging/research-model-setup/source-lock.json"],
            "Ordinary owned controller identity; no HTTP weight attestation claim")
    require(cleanup["status"] == "PASS" and cleanup["controller_thread_stopped"] is True
            and cleanup["owned_family_quiescent"] is True and cleanup["controller_error_type"] is None
            and cleanup["controller_result"]["status"] == "STOPPED"
            and cleanup["controller_result"]["owned_family_stopped"] is True
            and cleanup["process_exit_code"] == 1, "Owned server intentionally stopped with original exit 1 and quiescent family")
    rule, before, after = get("firewall-owned"), get("firewall-before"), get("firewall-after")
    command = get("actual-server-argv")["command"]
    require(command[0] == rule["program"] and before == after and before["status"] == "PASS"
            and before["programs"] == [rule["program"]] and before["rules"] == [rule["name"]]
            and before["attempt_measurement"] == "NOT_MEASURED", "One exact authenticated owned firewall path before and after")
    lock = decode(git("show", SOURCE + ":carr-library/packaging/research-model-setup/source-lock.json"))
    require(rule["server_sha256"] == lock["runtime"]["files"]["llama-server.exe"]["sha256"]
            and rule["source_lock_sha256"] == ready["source_lock_sha256"]
            and command[2].endswith(next(iter(lock["model"]["files"])))
            and command[3:] == ["--alias", MODEL, "--host", "127.0.0.1", "--port", "18089", "--ctx-size", "4096",
                                 "--threads", "2", "--n-gpu-layers", "0", "--temp", "0", "--seed", "42", "--n-predict", "1536"],
            "Pinned native executable source lock and ordinary launch arguments")
    restored, live = get("firewall-cleanup-worker"), get("firewall-cleanup-liveness-worker")
    require(restored["status"] == "PASS" and restored["owned_program_quiescent"] is True
            and restored["program"] == rule["program"] and restored["name"] == rule["name"]
            and live == {"status": "QUIESCENT", "processes": [], "error": None}, "Owned firewall cleanup follows independent process quiescence")
    require({row["Name"]: row["Enabled"] for row in get("firewall-profiles-before")}
            == {"Domain": "True", "Private": "True", "Public": "True"}, "Original three firewall profile states retained")
    for stage in ["install", "after", "cleanup"]:
        helper = get("firewall-helper-" + stage + "-worker")
        require(helper["scope"] == "HELPER_CHILD_ONLY" and helper["parent_environment_modified"] is False,
                "Legacy firewall helper preserves parent environment " + stage)
    process = get("process")
    require(process["status"] == "PASS" and process["original_exit_code"] == 0
            and process["elapsed_seconds"] < process["hard_seconds"] == 1200
            and process["owned_family_cleanup"] == "CONFIRMED_BY_REQUIRED_PROCESS_OWNER"
            and process["native_firewall_cleanup"] == {"first_worker_cleanup": restored, "status": "ALREADY_RESTORED"},
            "Successful bounded proof worker retains first cleanup and supervisor restoration")
    scope = decode(actual.read("proof-scope.json"))
    for label, value in [("scope", scope), ("prove", proof), ("acquire", acquisition)]:
        require(value["automatic_retry"] is False and value["fresh_quality_credit"] is False
                and value["semantic_quality"] == "NOT_ASSESSED" and value["application_installed"] is False
                and value["installer"] == value["physical_keyboard"] == value["human_nvda"] == "NOT_RUN",
                label + " preserves original qualification boundaries")
    require(acquisition["model_calls"] == 0 and acquisition["preparation"]["registered"] is False,
            "Explicit resource acquisition does not register provider or infer")
    failure = (HERE / "first-checkout-failure.log").read_text(encoding="utf-8")
    require("Filename too long" in failure and "d382d7e61512edb65bcbf64f977b33111484691b27e3213384508ff0b74f45fe.txt" in failure,
            "Original 8315 checkout failure preserved separately")
    write("original-members.json", {"schema": "resfinish-original-artifact-members/1", "members": inventory})
    write("receiver-carry.json", {"schema": "resfinish-native-carry/1", "source": SOURCE, "receiver": RECEIVER,
          "status": "NOT_ESTABLISHED_PENDING_OWNER_INTEGRATION", "scope": "13 source-attested receipt dependencies; not a full transitive import closure",
          "counts": counts, "paths": carry,
          "decision": "Do not receive actively owned research implementation without its quality and integration review; this native proof cannot certify absent or changed receiver code."})
    retained = {name: identity((HERE / name).read_bytes()) for name in
                ["ordinary-original.zip", "prerequisites-original.zip", "run.json", "jobs.json", "artifacts.json",
                 "prerequisites-job.log", "ordinary-job.log", "first-checkout-failure.log"]}
    review = {"schema": "resfinish-native-independent-review/1", "status": "PASS_EXACT_SOURCE_SCOPED",
        "source": SOURCE, "receiver": RECEIVER, "run": RUN, "attempt": 1,
        "audit_method": "Independent offline inspection of original ZIP bytes, API metadata, decoded original job logs, SQLite and exact Git source; no product execution or model rerun",
        "checks": CHECKS, "check_count": len(CHECKS), "retained_files": retained,
        "native_scope": {"actual_language": "uk", "actual_checks": 116, "synthetic_prerequisite_languages": ["en", "uk"],
                         "synthetic_checks_each": 113, "observer_controls": 70, "dynamic_menu_controls": 228,
                         "original_model_posts": 2, "saved_notes": 2, "reopen_additional_posts": 0},
        "stop": {"transport_cancel_seconds": round(calls[1]["finished"] - stop["stop_click_started"], 3),
                 "settled_seconds": round(stop["settled_at"] - stop["stop_click_started"], 3), "retry": False,
                 "ledger_state": "uncertain", "owned_server_exit_code": 1},
        "source_review": {"ordinary_controller": "Pass-through ordinary controller; verified_runtime rehashes locked assets and retains readers during child lifetime",
                          "transport": "Observer delegates original gateway, DirectTransport and HTTPConnection; preserves original requests, response and cancellation",
                          "native_route": "Programmatic synthetic workspace selection followed by actual wx.UIActionSimulator menu, Tab and Space flow; native Win32 menu and UIA/MSAA observations",
                          "firewall": "One authenticated executable; quiescent cleanup removes only owned rule and restores all original profile states. Attempts NOT_MEASURED."},
        "carry_to_receiver": "NOT_ESTABLISHED_PENDING_OWNER_INTEGRATION", "carry_counts": counts,
        "not_claimed": ["semantic benchmark quality", "fresh quality credit", "installed application", "installer proof",
                        "physical keyboard", "human NVDA", "measured network attempt counts", "whole Plan6 or whole product DONE"],
        "prior_failure": {"run": 48492692065, "source": "8315b7cb207bbdf0d66c85565bfb9b844bc903d1",
                          "status": "FAIL_CHECKOUT_FILENAME_TOO_LONG", "owner_alias_fix": "40d8386ddd5bdcd6d7911ae1483de194bfd83483",
                          "decision": "Preserve first failure. Existing owner fix and first 22cc success need no duplicate patch or model rerun."}}
    write("independent-review.json", review)
    print(json.dumps({key: review[key] for key in ["status", "source", "run", "check_count", "carry_to_receiver", "carry_counts", "stop"]}, indent=2))


if __name__ == "__main__":
    main()
