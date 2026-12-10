"""Verify the frozen first P8 development originals offline; never load a model."""
import hashlib
import json
import math
from pathlib import Path
import re
import statistics
import struct
import sys
import zipfile

SOURCE = "f4e0052574ac093ae83183fc533265a815c8dcd2"
FIXTURE_SHA256 = "3c509f5fd0d5d877807eea942dbe8bc8527828d33e37e518f5bee6e5883cf683"
PINS = {
    "development": (16375309140, 218528, "00ceccdc0eca079043ea9b76669eba84dab5c888615a88187661fcff0123cdd0", 36),
    "ubuntu": (16375526873, 48193, "64680b7326bb154f43854fe1f970005af733b4528cd00b99165e6177814dec9f", 5),
    "windows": (16374239535, 47730, "d2e86eb731fb612e78389832c508ecea535e2734a12c83624ce0f55dc36d94e8", 5),
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_original(directory, role):
    artifact_id, size, expected, members = PINS[role]
    data = (directory / ("original-" + role + ".zip")).read_bytes()
    assert len(data) == size and digest(data) == expected
    with zipfile.ZipFile(directory / ("original-" + role + ".zip")) as archive:
        names = archive.namelist()
        assert len(names) == members == len(set(names))
        assert len({Path(name).name for name in names}) == members
        assert archive.testzip() is None
        return {Path(name).name: archive.read(name) for name in names}


def verify(directory):
    originals = {role: read_original(directory, role) for role in PINS}
    native = originals["development"]
    features = json.loads(native["features.json"])
    selection = json.loads(native["selection.json"])
    fixture_bytes = (directory / "original-development-fixture.json").read_bytes()
    assert digest(fixture_bytes) == FIXTURE_SHA256
    fixture = json.loads(fixture_bytes)
    assert len(fixture["documents"]) == 16 and len(fixture["queries"]) == 24
    assert features["source_commit"] == selection["source_commit"] == SOURCE
    assert features["status"] == "COMPLETE"
    assert features["source_sha256"] == features["source_after_sha256"]
    assert features["source_unchanged"] is True
    assert features["model_instances"] == features["model_initializations_attempted"] == 1
    assert features["scorer_calls_started"] == features["complete_prevalidated_pairs"] == 384
    assert features["runtime_released"] and features["model_after_verified"]
    assert not features["automatic_retry"] and not features["production_activation"]
    assert digest(native["features.json"]) == selection["features_sha256"]
    rows = features["scopes"]
    assert [row["ordinal"] for row in rows] == list(range(1, 385))
    scores, times = [], []
    for row in rows:
        assert row["status"] == "COMPLETE" and len(row["anchors"]) == 1
        query = fixture["queries"][row["query_ordinal"] - 1]
        document = fixture["documents"][row["document_ordinal"] - 1]
        assert row["positive"] is (document["id"] in query["relevant"])
        assert row["language"] == query["language"]
        assert row["document_id"] == document["id"]
        assert row["query_sha256"] == digest(query["text"].encode("utf-8"))
        assert row["source_sha256"] == digest(document["text"].encode("utf-8"))
        anchor = row["anchors"][0]
        assert anchor["query_sha256"] == row["query_sha256"]
        assert anchor["window_sha256"] == row["source_sha256"]
        assert anchor["start"] == 0 and anchor["end"] == len(document["text"])
        assert anchor["window_sha256"] == digest(document["text"][anchor["start"]:anchor["end"]].encode("utf-8"))
        assert anchor["whole_cosine"] == row["whole_cosine"]
        assert anchor["selected_eligible"] is (row["whole_cosine"] >= 0.25)
        assert row["eligible_max_score"] == (anchor["score"] if anchor["selected_eligible"] else None)
        assert anchor["pair_tokens"] == anchor["prefix_tokens"] + anchor["body_tokens"] + anchor["suffix_tokens"]
        assert 0 < anchor["pair_tokens"] <= 512
        for label in ("no", "yes"):
            value = struct.unpack("<f", bytes.fromhex(anchor[label + "_logit_f32_hex"]))[0]
            assert math.isfinite(value) and value == anchor[label + "_logit"]
        assert anchor["score"] == float(anchor["yes_logit"]) - float(anchor["no_logit"])
        assert math.isfinite(anchor["elapsed_milliseconds"]) and anchor["elapsed_milliseconds"] >= 0
        scores.append(anchor["score"])
        times.append(anchor["elapsed_milliseconds"])
    high = min(score for row, score in zip(rows, scores) if row["positive"])
    low = max(score for score in scores if score < high)
    midpoint = low / 2.0 + high / 2.0
    assert low < midpoint < high
    assert selection["cutoff"] == midpoint and selection["cutoff_hex"] == midpoint.hex()
    raw = [score >= high for score in scores]
    raw_midpoint = [score >= midpoint for score in scores]
    assert raw == raw_midpoint == selection["reference_raw_predictions"] == selection["midpoint_raw_predictions"]
    predictions = [bool(row["lexical"] or row["whole_cosine"] >= 0.25 and hit) for row, hit in zip(rows, raw)]
    assert predictions == selection["predictions"] == selection["midpoint_predictions"]
    counts = {}
    for language in ("overall", "uk", "en", "sk"):
        pairs = [(row, hit) for row, hit in zip(rows, predictions) if language == "overall" or row["language"] == language]
        counts[language] = {
            "positive": sum(row["positive"] for row, _ in pairs),
            "retained_positive": sum(row["positive"] and hit for row, hit in pairs),
            "negative": sum(not row["positive"] for row, _ in pairs),
            "admitted_negative": sum(not row["positive"] and hit for row, hit in pairs),
        }
    assert counts == selection["counts"]
    assert counts["overall"] == {"positive": 36, "retained_positive": 36, "negative": 348, "admitted_negative": 39}
    assert sum(predictions) == selection["admitted"] == 75
    assert 384 - sum(predictions) == selection["rejected"] == 309
    assert [row["ordinal"] for row, score in zip(rows, scores) if score == low] == selection["lower_witness_ordinals"]
    assert [row["ordinal"] for row, score in zip(rows, scores) if row["positive"] and score == high] == selection["cutoff_witness_ordinals"]
    for previous in range(3, 8):
        changed = [row["ordinal"] for row, hit in zip(rows, predictions) if row["p%d_admitted" % previous] != hit]
        assert changed == selection["p%d_difference_ordinals" % previous]
    assert selection["status"] == "CANDIDATE_REQUIRES_ACTUAL_REPLAY"
    assert selection["production_readiness"] == "NOT_READY_FOR_PRODUCTION"
    assert not selection["automatic_retry"] and not selection["production_activation"]
    for name in ("firewall-before.json", "firewall-after.json", "firewall-cleanup.json"):
        assert json.loads(native[name])["status"] == "PASS"
    assert json.loads(native["firewall-cleanup-liveness.json"])["status"] == "QUIESCENT"
    gates = {}
    for role in ("ubuntu", "windows"):
        source = originals[role]
        assert source["tested-commit.txt"].decode("utf-8-sig").strip() == SOURCE
        assert json.loads(source["p8-preflight.json"])["source_sha256"] == features["source_sha256"]
        log = source["strict-source.txt"].decode("utf-8-sig")
        results = re.findall(r"^PASS: ([^:]+): junit_passed=(\d+), failed=(\d+), skipped=(\d+), pytest_exit=(\d+)", log, flags=re.M)
        assert len(results) == len({row[0] for row in results}) == 20
        assert all(row[2:] == ("0", "0", "0") for row in results)
        assert "Required suites complete: 20; passed=20; failed=0" in log
        assert sum(int(row[1]) for row in results) == 809
        gates[role] = {"suites": 20, "passed": 809, "failed": 0, "skipped": 0,
            "artifact_id": PINS[role][0], "artifact_sha256": PINS[role][2],
            "tested_commit_exact": True, "source_inventory_exact": True}
    return {
        "schema": "res11-p8-independent-first-development-review/1",
        "status": "DONE_DEVELOPMENT_ARITHMETIC_ONLY",
        "source_commit": SOURCE, "run_id": 48492342637, "job_id": 148966946288,
        "original_artifacts": [{"role": role, "id": pin[0], "bytes": pin[1], "sha256": pin[2], "members": pin[3]} for role, pin in PINS.items()],
        "zip_crc": "PASS_ALL_46_MEMBERS",
        "features_sha256": digest(native["features.json"]),
        "selection_sha256": digest(native["selection.json"]),
        "fixture_sha256": FIXTURE_SHA256,
        "original_fixture_identities_and_labels_checked": 384,
        "raw_float32_logit_pairs_verified": 384, "exact_raw_and_product_mask_equality": True,
        "cutoff": midpoint, "cutoff_hex": midpoint.hex(),
        "interval": {"low": low, "high": high, "low_hex": low.hex(), "high_hex": high.hex()},
        "counts": counts, "admitted": sum(predictions), "rejected": 384 - sum(predictions),
        "source_before_after_exact": True, "source_files": len(features["source_sha256"]),
        "model_instances": 1, "original_model_calls": 384, "model_replays_by_reviewer": 0,
        "source_gates": gates, "feasible_under_unchanged_development_rule": True,
        "native_isolation_receipts": "BEFORE_AFTER_PASS_OWNED_CLEANUP_PASS_QUIESCENT",
        "attempted_network_activity": "NOT_MEASURED",
        "quality_acceptance": "NOT_ASSESSED", "production_activation": False,
        "next": ["Freeze the P8 ordinary runtime and perform its first exact384 parity replay plus all21 primary reports/15 quality scopes on all5 exposed groups.",
                 "After unchanged prerequisites pass, independently freeze fresh qualification.",
                 "Complete authenticated permanent resource distribution and accepted ordinary-product activation."],
        "limits": ["The 36 positive and 348 negative pairs are the original development set; no fresh quality claim.",
                   "All384 hashes, labels and Unicode source slices match the exact immutable original fixture. No tokenizer/model replay was performed.",
                   "No product latency acceptance is inferred from development elapsed times.",
                   "No runtime source, model weights, threshold, frozen labels or quality policy altered."],
        "timing_development_only": {"full_seconds": features["elapsed_seconds"], "load_seconds": features["load_seconds"],
            "min_pair_ms": min(times), "median_pair_ms": statistics.median(times),
            "p95_pair_ms_nearest_rank": sorted(times)[math.ceil(0.95 * len(times)) - 1], "max_pair_ms": max(times)}
    }


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent), ensure_ascii=False, indent=2))
