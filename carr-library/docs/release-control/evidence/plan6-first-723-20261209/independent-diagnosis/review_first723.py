"""Read immutable first723 artifacts and assemble a separate diagnostic report.

Only Python standard-library data processing is used. This program neither
imports product code nor executes a model, provider, parser, search or database.
Semantic notes are explicit reviewer-authored observations, not generated scores.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import zipfile

SOURCE = "7237059b645e2a57f83e4b4b672bdef45d78bc70"
ARCHIVE_COMMIT = "5af35ab59ca1e77a529c47edf2902777985282da"
ARCHIVE_PREFIX = "carr-library/docs/release-control/evidence/plan6-first-723-20261209/"
POLICY = "e610692c6a5bf65c2d2ddddfc654d88641fb12c09ca002b003a27e67c5ad89fc"
RUN = 48407839613


def digest(raw):
    return sha256(raw).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def inspect_artifacts(root):
    records = []
    for name in ("source", "native", "aggregate", *(f"regression-v{i}" for i in range(1, 8))):
        intake_path = root / (name + "-intake.json")
        intake = load(intake_path)
        archive = root / (name + ".zip")
        raw = archive.read_bytes()
        assert intake["run_id"] == RUN and intake["run_attempt"] == 1
        assert intake["source_commit"] == SOURCE
        assert len(raw) == intake["bytes"] and digest(raw) == intake["sha256"]
        declared = {entry["path"]: entry for entry in intake["members"]}
        assert len(declared) == len(intake["members"])
        with zipfile.ZipFile(archive) as stream:
            members = [item for item in stream.infolist() if not item.is_dir()]
            assert len(members) == len(declared)
            assert {item.filename for item in members} == set(declared)
            assert stream.testzip() is None
            for item in members:
                data = stream.read(item)
                entry = declared[item.filename]
                assert len(data) == entry["bytes"] and digest(data) == entry["sha256"]
                # Read-only equality check against the already-extracted originals.
                assert (root / name / item.filename).read_bytes() == data
        records.append({"name": name, "artifact_id": intake["artifact_id"],
                        "zip_bytes": len(raw), "zip_sha256": digest(raw),
                        "intake_sha256": digest(intake_path.read_bytes()),
                        "members": len(members), "zip_crc": "PASS",
                        "every_extracted_member_byte_exact": True})
    return records


def inspect_cases(root, notes):
    cases = []
    for version in range(1, 8):
        cohort = f"v{version}"
        base = root / ("regression-" + cohort) / "actual"
        assert digest((base / "frozen-policy.json").read_bytes()) == POLICY
        paths = sorted(base.glob("case-*"))
        assert len(paths) == len(notes[cohort]) == 10
        for index, (path, note) in enumerate(zip(paths, notes[cohort]), 1):
            assert path.name == f"case-{index:02}"
            inp, request, response, result = (load(path / (name + ".json"))
                                             for name in ("input", "request", "response", "result"))
            content = response["choices"][0]["message"]["content"]
            generated = json.loads(content)
            user = json.loads(request["messages"][1]["content"])
            assert user["question"] == inp["question"] and user["mode"] == inp["mode"]
            spans = {span["id"]: span["text"] for source in user["sources"] for span in source["spans"]}
            ids = [source["id"] for source in user["sources"]]
            groups = generated["evidence"]
            assert set(groups) == set(ids)
            assert all(span in spans and span.startswith(key + ".")
                       for key, group in groups.items() for span in group["basis"])
            requirements = generated["result"]["requirements"]
            joint = generated["result"]["joint"]
            used = {unit for part in requirements for unit in part["units"]}
            missing = [part["question"] for part in requirements if part["verdict"] == "missing"]
            relationships = []
            for part in requirements:
                for unit in part["units"]:
                    if unit != "J" and groups[unit]["role"] != "answer":
                        relationships.append("established-unit-is-not-answer:" + unit)
            # These totality checks are deliberately skipped by wire4 for missing
            # requirements. Record that actual distinction, rather than pretending
            # that withheld, nonempty findings make an abstention a parser failure.
            if not missing:
                relationships.extend("answer-not-directly-used:" + key
                                     for key, group in groups.items()
                                     if group["role"] == "answer" and key not in used)
                relationships.extend("premise-not-in-used-joint:" + key
                                     for key, group in groups.items()
                                     if group["role"] == "premise"
                                     and ("J" not in used or key not in joint["basis"]))
                if joint["text"] and "J" not in used:
                    relationships.append("nonempty-joint-not-used")
            draft_path = path / "draft.json"
            draft = load(draft_path) if draft_path.is_file() else None
            names = ["input.json", "request.json", "response.json", "result.json",
                     "source-metadata-binding.json"]
            if draft is not None:
                names.extend(["draft.json", "draft.txt"])
            hashes = {name: digest((path / name).read_bytes()) for name in names}
            record = {
                "cohort": cohort, "case_directory": path.name, "case_id": result["id"],
                "source_directory": path.relative_to(root).as_posix(),
                "original_result_status": result["status"], "original_error": result.get("error"),
                "original_result_reclassified": False,
                "original_model_calls": result["model_calls"],
                "mode": inp["mode"], "language": inp["language"], "question": inp["question"],
                "selected_source_count": len(ids), "selected_source_ids": ids,
                "raw_roles": {key: groups[key]["role"] for key in ids},
                "raw_group_span_ids": {key: groups[key]["basis"] for key in ids},
                "raw_joint_basis": joint["basis"], "raw_joint_nonempty": bool(joint["text"]),
                "raw_joint_used": "J" in used, "raw_requirement_count": len(requirements),
                "raw_missing_questions": missing,
                "observed_cross_field_inconsistencies": relationships,
                "saved_draft_exists": draft is not None,
                "visible_status": draft["status"] if draft is not None else "NO_DRAFT_PROTOCOL_REJECTION",
                "visible_claim_count": len(draft["claims"]) if draft is not None else 0,
                "raw_review_tags": note["tags"], "independent_review_note": note["note"],
                "finish_reason": response["choices"][0]["finish_reason"],
                "request_max_tokens": request["max_tokens"], "usage": response["usage"],
                "model_content_utf8_sha256": digest(content.encode("utf-8")),
                "original_file_sha256": hashes,
                "review_scope": "Raw generated content compared with original question and source spans; no rejected output is accepted or displayed."
            }
            cases.append(record)
    assert len(cases) == 70 and all(row["original_model_calls"] == 1 for row in cases)
    return cases


def summarize(cases):
    protocols = Counter(row["original_error"] for row in cases if row["original_error"])
    saved = [row for row in cases if row["saved_draft_exists"]]
    per = {}
    for version in range(1, 8):
        group = [row for row in cases if row["cohort"] == f"v{version}"]
        per[f"v{version}"] = {
            "first_calls": len(group),
            "automatic_pass": sum(row["original_result_status"] == "AUTOMATIC_CHECKS_PASS" for row in group),
            "protocol_rejections": sum(bool(row["original_error"]) for row in group),
            "saved_drafts": sum(row["saved_draft_exists"] for row in group),
            "saved_statuses": dict(Counter(row["visible_status"] for row in group if row["saved_draft_exists"]))}
    return {
        "original_calls": sum(row["original_model_calls"] for row in cases),
        "automatic_pass": sum(row["original_result_status"] == "AUTOMATIC_CHECKS_PASS" for row in cases),
        "protocol_rejections": sum(protocols.values()), "protocol_error_counts": dict(protocols),
        "saved_drafts": len(saved), "saved_statuses": dict(Counter(row["visible_status"] for row in saved)),
        "delivered_answer_or_summary_claims": sum(row["visible_claim_count"] for row in saved),
        "correct_visible_abstentions_by_independent_read": sum(row["visible_status"] == "abstain" and "FALSE_ABSTENTION" not in row["raw_review_tags"] for row in cases),
        "false_visible_abstentions_by_independent_read": sum("FALSE_ABSTENTION" in row["raw_review_tags"] for row in cases),
        "finish_reasons": dict(Counter(row["finish_reason"] for row in cases)),
        "completion_tokens_min": min(row["usage"]["completion_tokens"] for row in cases),
        "completion_tokens_max": max(row["usage"]["completion_tokens"] for row in cases),
        "prompt_tokens_min": min(row["usage"]["prompt_tokens"] for row in cases),
        "prompt_tokens_max": max(row["usage"]["prompt_tokens"] for row in cases),
        "total_tokens_max": max(row["usage"]["total_tokens"] for row in cases),
        "request_max_tokens_values": sorted({row["request_max_tokens"] for row in cases}),
        "selected_source_count_distribution": dict(Counter(row["selected_source_count"] for row in cases)),
        "cohorts": per,
        "raw_content_accepted_after_review": 0,
        "production_acceptance": "FAIL_RETAINED",
        "whole_plan_acceptance": "NOT_ESTABLISHED_BY_THIS_DIAGNOSIS"
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original-directory", type=Path, required=True)
    parser.add_argument("--output-directory", type=Path, required=True)
    args = parser.parse_args()
    original = args.original_directory.resolve(strict=True)
    output = args.output_directory.resolve()
    assert not output.is_relative_to(original), "Diagnosis must remain outside all original artifact folders."
    notes_path = Path(__file__).with_name("case-notes.json")
    artifacts = inspect_artifacts(original)
    cases = inspect_cases(original, load(notes_path))
    report = {
        "schema": "res11-first723-independent-wire4-diagnosis/1",
        "kind": "POST_FAILURE_READ_ONLY_DIAGNOSIS_NOT_A_NEW_ACCEPTANCE_RUN",
        "source_commit": SOURCE, "run_id": RUN, "run_attempt": 1,
        "original_archive_commit": ARCHIVE_COMMIT, "original_archive_prefix": ARCHIVE_PREFIX,
        "policy_sha256": POLICY,
        "review_method": "Independent full reading of all70 original questions, source texts and generated JSON, with per-case notes. Counts, raw-file hashes and extracted ZIP members rechecked by a separate standard-library reader. No product code execution, model call, retry, database replay or rewritten output.",
        "review_model_calls": 0, "source_or_original_edits": 0,
        "notes_sha256": digest(notes_path.read_bytes()),
        "reader_sha256": digest(Path(__file__).read_bytes()),
        "original_artifact_recheck": artifacts,
        "original_zip_bytes": sum(row["zip_bytes"] for row in artifacts),
        "original_zip_members": sum(row["members"] for row in artifacts),
        "summary": summarize(cases),
        "interpretation_limits": [
            "The first reported parser error is not necessarily the only inconsistency in a response.",
            "A raw-content observation does not turn a protocol-rejected response into a usable answer.",
            "A mechanical source/span/hash match is not semantic entailment or complete question coverage.",
            "Nonempty internal prose withheld by a correct abstention is distinguished from displayed false claims.",
            "No new benchmark score is assigned to the48 rejected outputs; all original statuses remain unchanged.",
            "The70 cases use one or two sources. They do not establish actual32-source context/output capacity or universal reasoning quality.",
            "The proposed successor remains an unqualified candidate until unchanged semantic gates, all known regressions and a separately frozen fresh cohort pass."
        ],
        "recommendation": {
            "candidate": "One-call question-part-local factual audit and answer, with no role/J/unit graph.",
            "part_order": ["ask", "audit", "basis", "finding", "verdict"],
            "established": "Nonempty authentic span basis and finding; supported affirmative and negative answers both count as established.",
            "missing": "Empty basis and finding; any missing original requested relation makes the host abstain after full structural validation.",
            "generation": "Keep one approved local Qwen call,1536 output tokens and4096 context; directly display the generated finding, without a second rewriting pass.",
            "audit": "Brief factual check of the exact requested predicate/type, observations, conditions and any missing link. It is neither semantic proof nor a substitute for the final answer.",
            "summary_scope": "Preserve all requested procedures, dependencies, methods, intervals and repeat/stop conditions. The existing UI permits a focused summary over a selected topic, so do not impose blanket citation coverage of unrelated selected excerpts.",
            "two_stage": "Not selected now. A fixed, explicitly authorized two-call design would need both first outputs retained, the verifier seeing original ask and original sources, unchanged truth gates and a new resource freeze. Same-model correlated errors and larger context remain risks.",
            "quality_policy_changed": False,
            "old_failures_reclassified": False
        },
        "cases": cases
    }
    output.mkdir(parents=True, exist_ok=True)
    path = output / "diagnosis.json"
    path.write_text(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    # A second read-only pass proves that producing the derivative did not change
    # the ZIPs or extracted originals. It is deliberately not a product rerun.
    assert inspect_artifacts(original) == artifacts
    assert inspect_cases(original, load(notes_path)) == cases
    print(json.dumps({"report": str(path), "sha256": digest(path.read_bytes()),
                      "artifact_count": len(artifacts), "member_count": report["original_zip_members"],
                      "summary": report["summary"]}, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
