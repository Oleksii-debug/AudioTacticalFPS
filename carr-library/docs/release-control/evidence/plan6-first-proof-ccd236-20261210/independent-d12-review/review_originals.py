"""Independent read-only review packet for original ccd236 first90 receipts.

This never imports product code, executes a model, edits a fixture, replays a
saved library, or substitutes a model output. Semantic verdicts are separate.
"""
import concurrent.futures
import hashlib
import json
from pathlib import Path
import urllib.request
import zipfile

ROOT = Path(__file__).parent
SOURCE = "ccd236b46335faa05647689a0dedecb7b6124e36"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def get_json(z, name):
    return json.loads(z.read(name))


def main():
    artifacts = json.loads((ROOT / "verified_artifacts.json").read_text())
    counts = dict(zip_archives=0, crc_clean_members=0, fixture_bytes=0,
                  request_response_input_digests=0, authenticated_source_slices=0,
                  label_bindings=0, normal_stop_envelopes=0, raw_findings=0,
                  automatic_passes=0, first_calls=0, case_records=0,
                  discarded_abstention_findings=0,
                  reported_restores=0)
    for artifact in artifacts:
        path = ROOT / artifact["file_name"]
        assert sha(path.read_bytes()) == artifact["sha256_verified"]
        with zipfile.ZipFile(path) as z:
            assert z.testzip() is None
            assert len(z.namelist()) == len(set(z.namelist()))
            counts["crc_clean_members"] += len(z.namelist())
        counts["zip_archives"] += 1
    with zipfile.ZipFile(ROOT / "d12_proof_aggregate.zip") as z:
        aggregate = get_json(z, "result.json")
        aggregate_sha = sha(z.read("result.json"))
    assert aggregate["source_commit"] == SOURCE
    assert aggregate["status"] == "FAIL"
    assert aggregate["fresh_cases"] == 0
    assert aggregate["production_acceptance"] is False
    original_cohorts = {c["cohort_id"]: c for c in aggregate["cohorts"]}
    rows = []
    remote_files = {}
    campaign_bytes = None
    cohort_summaries = []
    for version in range(1, 10):
        cohort_id = f"regression-v{version}"
        with zipfile.ZipFile(ROOT / f"d12_proof_{cohort_id}.zip") as z:
            campaign_raw = z.read("campaign.json")
            if campaign_bytes is None:
                campaign_bytes = campaign_raw
            assert campaign_raw == campaign_bytes
            assert sha(campaign_raw) == aggregate["campaign_sha256"]
            campaign = json.loads(campaign_raw)
            corpus_raw = z.read("actual/frozen-corpus.json")
            policy_raw = z.read("actual/frozen-policy.json")
            corpus = json.loads(corpus_raw)
            cohort = next(c for c in campaign["cohorts"] if c["id"] == cohort_id)
            assert len(corpus["cases"]) == cohort["case_count"] == 10
            assert sha(corpus_raw) == cohort["sha256"]
            assert sha(policy_raw) == campaign["policy"]["sha256"]
            remote_files[cohort["path"]] = corpus_raw
            remote_files[campaign["policy"]["path"]] = policy_raw
            counts["fixture_bytes"] += len(corpus_raw)
            assert z.read("source-commit.txt").decode().strip() == SOURCE
            report = get_json(z, "cohort-report.json")
            assert report == original_cohorts[cohort_id]
            counts["reported_restores"] += report["backup_restore"] == "PASS_WITHOUT_MODEL_CALL"
            local_rows = []
            for number, case in enumerate(corpus["cases"], 1):
                prefix = f"actual/case-{number:02d}/"
                wire = next(w for w in report["wire_audit"] if w["case_number"] == number)
                for filename, digest_key in (("request.json", "request_artifact_sha256"),
                                             ("response.json", "response_artifact_sha256"),
                                             ("input.json", "selected_input_sha256")):
                    assert sha(z.read(prefix + filename)) == wire[digest_key]
                    counts["request_response_input_digests"] += 1
                inp = get_json(z, prefix + "input.json")
                request = get_json(z, prefix + "request.json")
                response = get_json(z, prefix + "response.json")
                result = get_json(z, prefix + "result.json")
                draft = get_json(z, prefix + "draft.json")
                binding = get_json(z, prefix + "source-metadata-binding.json")
                original_sources = {s["id"]: s for s in case["sources"]}
                bindings = {b["source_id"]: b for b in binding["bindings"]}
                user = json.loads(next(m["content"] for m in request["messages"] if m["role"] == "user"))
                assert user["question"] == inp["question"] == case["question"]
                assert user["language"] == inp["language"] == case["language"]
                assert user["mode"] == inp["mode"] == case["mode"]
                assert len(user["sources"]) == len(inp["sources"])
                selected = {}
                spans = {}
                for sent, src in zip(user["sources"], inp["sources"]):
                    anchor = src["anchor"]
                    identity = anchor["identity"]
                    original = original_sources[identity["edition_id"]]
                    mapping = bindings[identity["edition_id"]]
                    raw = z.read("actual/research-backup/originals/" + identity["asset_sha256"] + ".txt")
                    assert sha(raw) == identity["asset_sha256"] == mapping["source_sha256"]
                    assert raw == original["text"].encode("utf-8")
                    text = raw.decode("utf-8")
                    assert text[anchor["start"]:anchor["end"]] == anchor["quote"]
                    assert mapping["original_title"] == original.get("title")
                    assert mapping["original_edition"] == original.get("edition")
                    if mapping["mapping"] == "UNCHANGED":
                        assert mapping["catalog_title"] == original.get("title")
                        assert mapping["catalog_edition"] == original.get("edition")
                    else:
                        assert mapping["mapping"] == "EXPLICIT_SYNTHETIC_WORK_ALIAS_AND_REVERSIBLE_EDITION_LABEL"
                        assert mapping["declared_work_id"] == original["work"]
                        assert mapping["catalog_title"] == "Synthetic qualification work: " + original["work"]
                        assert json.loads(mapping["catalog_edition"]) == {"edition": original.get("edition"), "source_title": original.get("title")}
                    labels = {"title": mapping["catalog_title"], "edition": mapping["catalog_edition"]}
                    assert sent["labels"] == labels
                    assert all(anchor["metadata"][k] == v for k, v in labels.items())
                    assert sent["id"] == src["key"]
                    assert "".join(s["text"] for s in sent["spans"]) == anchor["quote"]
                    assert set(sent) == {"id", "labels", "spans"}
                    selected[src["key"]] = original["id"]
                    spans.update({s["id"]: {"source_id": original["id"], "text": s["text"]} for s in sent["spans"]})
                    counts["authenticated_source_slices"] += 1
                    counts["label_bindings"] += 1
                assert len(response["choices"]) == 1
                choice = response["choices"][0]
                assert choice["finish_reason"] == "stop"
                raw_answer = json.loads(choice["message"]["content"])
                assert raw_answer["schema"] == "carr-research-draft/7"
                assert draft["input"] == inp
                assert draft["status"] == raw_answer["audit"]["verdict"]
                assert len(draft["claims"]) == len(result["claims"])
                displayed_findings = raw_answer["findings"]
                if draft["status"] == "abstain":
                    # Preserve the product's actual rendered result. Hidden raw
                    # findings cannot supply missing displayed answer content.
                    assert not draft["claims"] and not result["claims"]
                    counts["discarded_abstention_findings"] += len(displayed_findings)
                    displayed_findings = []
                assert len(draft["claims"]) == len(displayed_findings)
                for finding, claim, retained in zip(displayed_findings, draft["claims"], result["claims"]):
                    assert finding["text"] == claim["text"] == retained["text"]
                    assert all(b in spans for b in finding["basis"])
                    assert set(claim["evidence"]) == set(b.split(".", 1)[0] for b in finding["basis"])
                    assert set(retained["source_ids"]) == {selected[k] for k in claim["evidence"]}
                assert result["id"] == case["id"] == wire["id"]
                assert result["expected_facts_for_independent_review"] == case["expected_facts"]
                assert result["model_calls"] == wire["model_calls"] == 1
                assert result["expected_status"] == case["expected_status"]
                counts["normal_stop_envelopes"] += 1
                counts["raw_findings"] += len(raw_answer["findings"])
                counts["automatic_passes"] += result["all_automatic_checks_pass"] is True
                counts["first_calls"] += 1
                counts["case_records"] += 1
                row = {"cohort": cohort_id, "case_number": number, "case": case,
                       "original_auto_pass": result["all_automatic_checks_pass"],
                       "original_checks": result["checks"], "draft_status": draft["status"],
                       "draft_reason": draft["reason"], "claims": result["claims"],
                       "raw_answer": raw_answer, "spans": spans,
                       "original_sha256": {name: sha(z.read(prefix + name)) for name in
                                           ("input.json", "request.json", "response.json", "draft.json", "draft.txt", "result.json")}}
                rows.append(row)
                local_rows.append(row)
            cohort_summaries.append({"cohort": cohort_id, "original_status": report["status"],
                                     "automatic_passes": report["automatic_passes"],
                                     "cases": len(local_rows), "fixture_sha256": sha(corpus_raw)})
    def check_remote(item):
        path, expected = item
        data = urllib.request.urlopen("https://raw.githubusercontent.com/Oleksii-debug/AudioTacticalFPS/" + SOURCE + "/carr-library/" + path, timeout=30).read()
        assert data == expected, path
        return {"path": path, "bytes": len(data), "sha256": sha(data), "exact_original_artifact_match": True}
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        remote_matches = list(pool.map(check_remote, remote_files.items()))
    report = {"schema": "independent-proof-first90-mechanical-intake/1", "source_commit": SOURCE,
              "run_id": 48492143013, "attempt": 1, "status": "PASS_ORIGINAL_IDENTITY_ONLY",
              "original_aggregate_status": aggregate["status"], "aggregate_sha256": aggregate_sha,
              "campaign_sha256": sha(campaign_bytes), "counts": counts, "cohorts": cohort_summaries,
              "remote_frozen_inputs": remote_matches, "semantic_review": "PENDING",
              "model_calls_by_reviewer": 0, "product_code_executed_by_reviewer": False,
              "backup_replayed_by_reviewer": False, "fresh_cases": 0,
              "production_acceptance": False}
    (ROOT / "review-packet.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
    (ROOT / "mechanical-intake.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"counts": counts, "remote_frozen_inputs_verified": len(remote_matches),
                      "original_aggregate_status": aggregate["status"]}, indent=2))


if __name__ == "__main__":
    main()
