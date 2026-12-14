"""Frozen one-work independent diagnostic after #4064; not acceptance."""
import json
from pathlib import Path
import re
import sys
import observe_res03_litbank_after4058 as base
from observe_res03_normalized_offsets import NormalizedSource
from carr_library.audio.dialogue_suggestions import suggest

PRODUCT = "79e70963f1e12f287707791ee52891fddee29cf5"
PARSER = "658caa2ec8a598d10da3e579df0bd9b652ffbfe4"
STEM = "345_dracula"
RAW = "cce32135e8321ccd4912a7648019e8c306413414"
TOK = "f56913fcd37aaedba8b9f0486d2dac638bb81202"
ANN = "0481912bb298472cee0d5cc8c696fa25295eb9fa"


def normalized_predict(source):
    proposal = suggest(source)
    assert proposal == suggest(source) and proposal.source_sha256 == base.digest(source)
    index = NormalizedSource(source)
    out = []
    end = 0
    for turn in proposal.turns:
        assert end <= turn.start < turn.end <= len(source)
        end = turn.end
        out.append((index.spoken_span(turn.start, turn.end, turn.raw, turn.spoken),
                    turn.suggested_role))
    return out


def main():
    dataset, output = map(Path, sys.argv[1:3])
    raw = base.read_blob(dataset, "original/" + STEM + ".txt", RAW)
    tokens = base.read_blob(dataset, "quotations/tsv/" + STEM + "_brat.txt", TOK)
    sample = base.prepare(raw, tokens)
    reflow = "\n\n".join(" ".join(part.splitlines())
                            for part in re.split(r"\r?\n[ \t]*\r?\n", sample))
    assert base.norm(sample) == base.norm(reflow)
    pending = []
    for variant, source in (("raw_verbatim", sample), ("paragraph_reflow", reflow)):
        literal = base.predict(source)
        normalized = normalized_predict(source)
        assert len(literal) == len(normalized)
        assert [x[1] for x in literal] == [x[1] for x in normalized]
        for scorer, pred in (("literal_original", literal), ("normalized_unique", normalized)):
            pending.append((variant, scorer, base.digest(source),
                            base.digest(json.dumps(pred, ensure_ascii=False)), pred))
    print("Predictions frozen before annotation access:",
          [x[:4] for x in pending], flush=True)
    ann = base.read_blob(dataset, "quotations/tsv/" + STEM + "_brat.ann", ANN)
    gold = base.gold_spans(tokens, ann)
    results = [dict(variant=v, scorer=s, source_sha256=h, prediction_sha256=p,
                    **base.score(pred, gold)) for v, s, h, p, pred in pending]
    receipt = dict(product=PRODUCT, parser_blob=PARSER, dataset=base.DATA, work=STEM,
                   status="DIAGNOSTIC_ONLY_NO_THRESHOLD_NO_CEU",
                   citation="Sims and Bamman 2020 https://aclanthology.org/2020.emnlp-main.47/",
                   dataset_notice="LitBank CC BY4.0 repository; article mentions ShareAlike; aggregates only",
                   limits="One new EN work; blind history unproven; literal and normalized scores separate; no gold-assisted inference or named speaker acceptance; Ukrainian and physical/manual listening not run.",
                   results=results)
    output.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == "__main__":
    main()
