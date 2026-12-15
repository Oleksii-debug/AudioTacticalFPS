"""Frozen two-work diagnostic after actual reception of #4118. Never acceptance.

No training, no label-assisted selection. All predictions for both works and
both source variants are frozen before opening the first annotation file.
Use the prior literal and unique normalized-offset scorers unchanged.
"""
import json
from pathlib import Path
import re
import subprocess
import sys

DATA = "3e50db0ffc033d7ccbb94f4d88f6b99210328ed8"
PARSER = "6068d655785d72d595d73af44634784e651a6f15"
REGRESSION = "5147d9d4dc3274c1476b967d002563eb436db6d8"
PARSER_PATH = "carr-library/src/carr_library/audio/dialogue_suggestions.py"
REGRESSION_PATH = "carr-library/tests/audio/test_res03_dialogue_narrative_context.py"
WORKS = (
    ("1342_pride_and_prejudice", "a6ca693fc98db370ef836c5b7a85eac512175765",
     "32af049471e8fc4ffc108acfa3dac7711083ad14", "deb96b22a38f4abed31459ae7738e3be3e2a3541"),
    ("730_oliver_twist", "3aee7b17a2fab3833bff643e6ac6fb5840ddcedd",
     "743a5748480c848d5bff26dc18b5cfd1a72b487b", "1bd002fca3684051246d35c23fdbc4f32686aa27"),
)


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


def require_blob(root, path, sha):
    assert git(root, "rev-parse", "HEAD:" + path) == sha
    assert git(root, "hash-object", path) == sha


def totals(rows):
    counts = {k: sum(row[k] for row in rows) for k in (
        "gold", "predictions", "tp", "fp", "fn",
        "matched_generic_speaker_abstentions",
        "matched_literal_name_agreement", "matched_explicit_label_unresolved",
        "false_narration_nonoverlap", "unresolved_prediction_offsets")}
    tp, p, g = (counts[k] for k in ("tp", "predictions", "gold"))
    assert counts["fp"] == p - tp and counts["fn"] == g - tp
    return dict(counts, precision=tp / p if p else None,
                recall=tp / g if g else None,
                f1=2 * tp / (p + g) if p or g else None)


def main():
    if len(sys.argv) != 5:
        raise SystemExit("usage: script CANDIDATE_CHECKOUT RECEIVED_SHA LITBANK_CHECKOUT OUTPUT_JSON")
    candidate, expected, dataset, output = sys.argv[1:]
    candidate, dataset, output = map(lambda x: Path(x).resolve(), (candidate, dataset, output))
    assert re.fullmatch(r"[0-9a-f]{40}", expected)
    assert git(candidate, "rev-parse", "HEAD") == expected
    assert git(dataset, "rev-parse", "HEAD") == DATA
    require_blob(candidate, PARSER_PATH, PARSER)
    require_blob(candidate, REGRESSION_PATH, REGRESSION)
    assert not git(candidate, "status", "--porcelain", "--", "carr-library/src", "carr-library/tests")
    sys.path.insert(0, str(candidate / "carr-library/src"))
    import observe_res03_litbank_after4058 as base
    from observe_res03_litbank_after4064 import normalized_predict
    from carr_library.audio import dialogue_suggestions
    assert Path(dialogue_suggestions.__file__).resolve() == (candidate / PARSER_PATH).resolve()
    assert base.DATA == DATA
    pending = []
    tokens_by_work = {}
    for stem, rawsha, toksha, annsha in WORKS:
        raw = base.read_blob(dataset, "original/" + stem + ".txt", rawsha)
        tok = base.read_blob(dataset, "quotations/tsv/" + stem + "_brat.txt", toksha)
        tokens_by_work[stem] = tok
        sample = base.prepare(raw, tok)
        reflow = "\n\n".join(" ".join(part.splitlines())
                            for part in re.split(r"\r?\n[ \t]*\r?\n", sample))
        assert base.norm(sample) == base.norm(reflow)
        for variant, source in (("raw_verbatim", sample), ("paragraph_reflow", reflow)):
            literal, normalized = base.predict(source), normalized_predict(source)
            assert [x[1] for x in literal] == [x[1] for x in normalized]
            for scorer, pred in (("literal_original", literal), ("normalized_unique", normalized)):
                pending.append((stem, variant, scorer, base.digest(source),
                                base.digest(json.dumps(pred, ensure_ascii=False)), pred))
    assert len(pending) == 8
    print("Predictions frozen before annotation access:", [x[:5] for x in pending], flush=True)
    gold_by_work = {}
    for stem, _, _, annsha in WORKS:
        ann = base.read_blob(dataset, "quotations/tsv/" + stem + "_brat.ann", annsha)
        gold_by_work[stem] = base.gold_spans(tokens_by_work[stem], ann)
    results = [dict(work=w, variant=v, scorer=s, source_sha256=h, prediction_sha256=p,
                    **base.score(pred, gold_by_work[w])) for w, v, s, h, p, pred in pending]
    micro = []
    for v in ("raw_verbatim", "paragraph_reflow"):
        for s in ("literal_original", "normalized_unique"):
            rows = [row for row in results if row["variant"] == v and row["scorer"] == s]
            assert len(rows) == len(WORKS)
            micro.append(dict(variant=v, scorer=s, **totals(rows)))
    require_blob(candidate, PARSER_PATH, PARSER)
    require_blob(candidate, REGRESSION_PATH, REGRESSION)
    assert not git(candidate, "status", "--porcelain", "--", "carr-library/src", "carr-library/tests")
    receipt = dict(product=expected, parser_blob=PARSER, regression_blob=REGRESSION, dataset=DATA,
                   status="DIAGNOSTIC_ONLY_NO_THRESHOLD_NO_CEU",
                   citation="Sims and Bamman 2020 https://aclanthology.org/2020.emnlp-main.47/",
                   dataset_notice="LitBank CC BY4.0 repository; article mentions ShareAlike; aggregates only",
                   limits="Two previously scored EN works; exposed paired regression diagnostic, not blind or independent holdout. No cross-variant pooling, named-speaker acceptance, Ukrainian or human listening proof.",
                   results=results, micro_by_variant_and_scorer=micro)
    output.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == "__main__":
    main()
