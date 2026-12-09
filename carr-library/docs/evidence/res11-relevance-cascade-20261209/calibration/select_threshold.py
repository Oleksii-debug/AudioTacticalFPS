"""Independent frozen selector for raw scores; no model, data, or label edits."""
import argparse
import hashlib
import json
import math
from pathlib import Path


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", type=Path, required=True)
    ap.add_argument("--scores", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    fixture = json.loads(args.fixture.read_text(encoding="utf-8"))
    receipt = json.loads(args.scores.read_text(encoding="utf-8"))
    pairs = fixture["pairs"]
    # The scorer receipt uses 'pairs'. A bare score list is also a complete input,
    # but no nested fallback or silent skipped rows are allowed.
    rows = receipt if isinstance(receipt, list) else receipt["pairs"]
    labels = json.loads(args.fixture.with_name("label_audit.json").read_text(encoding="utf-8"))["labels"]
    labels_by_id = {row["id"]: row for row in labels}
    assert fixture["schema"] == "carr-relevance-calibration/1"
    assert len(pairs) == len(rows) == 80
    by_id = {row["id"]: row for row in rows}
    assert len(by_id) == 80
    assert {pair["id"] for pair in pairs} == set(by_id)
    assert set(labels_by_id) == set(by_id)
    if isinstance(receipt, dict):
        assert receipt["fixture_sha256"] == sha256(args.fixture)
    joined = []
    for pair in pairs:
        row = by_id[pair["id"]]
        for field in ("query_language", "document_language", "relevant"):
            assert row[field] == pair[field], (pair["id"], field)
        score = row["logit"]
        assert isinstance(score, (int, float)) and not isinstance(score, bool) and math.isfinite(score)
        joined.append({**pair, "family": labels_by_id[pair["id"]]["family"], "logit": float(score)})
    for qlang in ("uk", "en"):
        for dlang in ("uk", "en"):
            for label in (True, False):
                assert sum(p["query_language"] == qlang and p["document_language"] == dlang and p["relevant"] is label for p in joined) == 10

    def metrics(subset, threshold):
        positive = [p for p in subset if p["relevant"]]
        negative = [p for p in subset if not p["relevant"]]
        tp = sum(p["logit"] >= threshold for p in positive)
        fp = sum(p["logit"] >= threshold for p in negative)
        return {"positives": len(positive), "negatives": len(negative), "true_positives": tp,
                "false_positives": fp, "recall": tp / len(positive), "false_positive_rate": fp / len(negative),
                "returned_precision": tp / (tp + fp) if tp + fp else None}

    candidates = []
    for threshold in sorted({p["logit"] for p in joined}):
        language = {lang: metrics([p for p in joined if p["query_language"] == lang], threshold) for lang in ("uk", "en")}
        overall = metrics(joined, threshold)
        # Integer arithmetic implements >= 95% without float-boundary ambiguity.
        feasible = all(m["true_positives"] * 100 >= 95 * m["positives"] for m in language.values())
        candidates.append({"threshold": threshold, "feasible": feasible, "overall": overall, "per_query_language": language})
    feasible = [row for row in candidates if row["feasible"]]
    assert feasible
    chosen = min(feasible, key=lambda row: (row["overall"]["false_positives"], -row["threshold"]))
    threshold = chosen["threshold"]
    directions = {f"{qlang}->{dlang}": metrics([p for p in joined if p["query_language"] == qlang and p["document_language"] == dlang], threshold) for qlang in ("uk", "en") for dlang in ("uk", "en")}
    errors = [{"id": p["id"], "family": p["family"], "query_language": p["query_language"],
               "document_language": p["document_language"], "relevant": p["relevant"], "logit": p["logit"],
               "admitted": p["logit"] >= threshold} for p in joined if (p["logit"] >= threshold) != p["relevant"]]
    output = {
        "schema": "carr-relevance-calibration-selection/1", "qualification": "DEVELOPMENT_CALIBRATION_ONLY",
        "fixture_sha256": sha256(args.fixture), "scores_sha256": sha256(args.scores),
        "protocol_sha256": sha256(Path(__file__).with_name("PROTOCOL.md")), "selector_sha256": sha256(Path(__file__)),
        "rule": "recall>=0.95 per query language; min FPR; tie highest observed threshold; logit>=threshold",
        "selected": chosen, "per_language_direction": directions, "errors": errors, "candidates": candidates,
        "acceptance": "NOT_EVALUATED; original regressions and unseen rubric remain required",
    }
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.output), "sha256": sha256(args.output), "selected": chosen, "per_language_direction": directions}))


if __name__ == "__main__":
    main()
