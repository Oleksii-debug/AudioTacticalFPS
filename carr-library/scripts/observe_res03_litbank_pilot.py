"""Frozen independent-annotation EN pilot; diagnostic only, never acceptance.
LitBank (Bamman et al.; Sims & Bamman 2020), CC BY 4.0 repository notice;
paper mentions ShareAlike. No corpus text or gold labels in output.
Two preselected public-domain works, no training or gold-assisted prediction.
"""
import bisect
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from carr_library.audio.dialogue_suggestions import suggest

PRODUCT = "fe8efddabbf03b5dbfbd08368ca2398f41c24c3c"
PARSER = "c2298008706ae11b410caed05f7f604790a95a97"
DATA = "3e50db0ffc033d7ccbb94f4d88f6b99210328ed8"
WORKS = (
    ("41_the_legend_of_sleepy_hollow", "6e540ccbf1f80f7d8d7b09359f1f01d3cfb966da",
     "94542d0b2a83aeaa7550276b81cb4d7891ce7bea", "a463381ada0fd2e3a1ccde56ac5a138d787d29ce"),
    ("969_the_tenant_of_wildfell_hall", "8c57368684282406f260f65c18b1fa8e7c2e2eb8",
     "7e9277f5bc2fc9b7a43a37de3d11e8a1958eb80c", "2576828b9b4915107e481dd9d4cda23d63064365"),
)
TRANSLATION = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'})


def digest(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def read_blob(root, path, sha):
    raw = (root / path).read_bytes()
    actual = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    assert actual == sha, (path, actual, sha)
    return raw.decode("utf-8")


def norm(s):
    return "".join(c for c in s.translate(TRANSLATION) if not c.isspace())


def mapping(s):
    return norm(s), [i for i, c in enumerate(s) if not c.isspace()]


def prepare(raw, tokens):
    key, positions = mapping(raw)
    target = norm(tokens)
    start = key.find(target)
    assert target and start >= 0 and key.find(target, start + 1) == -1, "unique raw alignment required"
    sample = raw[positions[start]:positions[start + len(target) - 1] + 1]
    assert norm(sample) == target
    return sample


def predict(source):
    proposal = suggest(source)
    assert proposal == suggest(source) and proposal.source_sha256 == digest(source)
    key, positions = mapping(source)
    out = []
    previous_end = 0
    for t in proposal.turns:
        assert previous_end <= t.start < t.end <= len(source)
        assert source[t.start:t.end] == t.raw
        previous_end = t.end
        at = t.raw.find(t.spoken)
        # Exact spoken substrings only; ambiguous or changed text never guessed.
        if not t.spoken or at < 0 or t.raw.find(t.spoken, at + 1) >= 0:
            span = None
        else:
            lo = bisect.bisect_left(positions, t.start + at)
            hi = bisect.bisect_left(positions, t.start + at + len(t.spoken))
            assert key[lo:hi] == norm(t.spoken)
            span = (lo, hi) if hi > lo else None
        out.append((span, t.suggested_role))
    return out


def gold_spans(tokens, ann):
    # LitBank coordinates are sentence and inclusive token indices.
    sentence = []
    key = ""
    for line in tokens.splitlines():
        row = []
        for tok in line.split():
            start = len(key)
            key += norm(tok)
            row.append((start, len(key)))
        sentence.append(row)
    assert key == norm(tokens)
    spans, attrs = {}, defaultdict(list)
    for line in ann.splitlines():
        if not line.strip():
            continue
        row = line.split("\t")
        if row[0] == "ATTRIB":
            assert len(row) == 3
            attrs[row[1]].append(row[2])
        elif row[0] == "QUOTE":
            assert len(row) == 7 and row[1] not in spans
            ss, st, es, et = map(int, row[2:6])
            assert min(ss, st, es, et) >= 0
            lo, hi = sentence[ss][st][0], sentence[es][et][1]
            assert lo < hi and key[lo:hi] == norm(row[6]), ("gold coordinate mismatch", row[1])
            # The product strips surrounding speech delimiters, not internal
            # punctuation. Remove exactly one matching outer pair or leading dash.
            if hi - lo >= 2 and ((key[lo] in "\"'" and key[hi - 1] == key[lo])
                                 or (key[lo] == "«" and key[hi - 1] == "»")):
                lo += 1
                hi -= 1
            elif key[lo] in "—–":
                lo += 1
            assert lo < hi
            spans[row[1]] = (lo, hi)
        else:
            raise ValueError("unexpected annotation row type")
    assert set(attrs) <= set(spans)
    return [(span, attrs[q]) for q, span in spans.items()]


def score(pred, gold):
    left = defaultdict(list)
    for span, role in pred:
        if span is not None:
            left[span].append(role)
    tp = generic = explicit_agreement = explicit_unresolved = 0
    for span, attrs in gold:
        if not left[span]:
            continue
        role = left[span].pop(0)
        tp += 1
        if role == "Dialogue":
            generic += 1
        else:
            # Literal agreement is not a coreference/speaker-identity proof.
            names = {re.sub(r"-\d+$", "", a).replace("_", " ").casefold() for a in attrs}
            if len(names) == 1 and role.casefold() in names:
                explicit_agreement += 1
            else:
                explicit_unresolved += 1
    fp, fn = len(pred) - tp, len(gold) - tp
    all_gold = [span for span, _ in gold]
    false_narration = sum(1 for span, _ in pred if span is not None
                          and not any(span[0] < g[1] and g[0] < span[1] for g in all_gold))
    unresolved = sum(1 for span, _ in pred if span is None)
    return dict(gold=len(gold), predictions=len(pred), tp=tp, fp=fp, fn=fn,
                precision=tp/len(pred) if pred else None,
                recall=tp/len(gold) if gold else None,
                f1=2*tp/(len(pred)+len(gold)) if pred or gold else None,
                matched_generic_speaker_abstentions=generic,
                matched_literal_name_agreement=explicit_agreement,
                matched_explicit_label_unresolved=explicit_unresolved,
                false_narration_nonoverlap=false_narration,
                unresolved_prediction_offsets=unresolved)


def main():
    dataset, output = map(Path, sys.argv[1:3])
    pending = []
    # All predictions (both works/variants) are fixed before opening any ann.
    for stem, rawsha, toksha, annsha in WORKS:
        raw = read_blob(dataset, "original/" + stem + ".txt", rawsha)
        tok = read_blob(dataset, "quotations/tsv/" + stem + "_brat.txt", toksha)
        sample = prepare(raw, tok)
        # Separate, explicitly non-verbatim diagnostic: unwrap intra-paragraph
        # line wraps, preserve paragraph boundaries, do not change characters.
        reflow = "\n\n".join(" ".join(part.splitlines())
                             for part in re.split(r"\r?\n[ \t]*\r?\n", sample))
        assert norm(reflow) == norm(sample)
        for variant, source in (("raw_verbatim", sample), ("paragraph_reflow", reflow)):
            pred = predict(source)
            pending.append((stem, annsha, tok, variant, digest(source),
                            digest(json.dumps(pred, ensure_ascii=False)), pred))
    print("Predictions frozen before annotation access:", [(x[0], x[3], x[4], x[5]) for x in pending])
    results = []
    for stem, annsha, tok, variant, sourcehash, predhash, pred in pending:
        ann = read_blob(dataset, "quotations/tsv/" + stem + "_brat.ann", annsha)
        result = score(pred, gold_spans(tok, ann))
        results.append(dict(work=stem, variant=variant, source_sha256=sourcehash,
                            prediction_sha256=predhash, **result))
    receipt = dict(product=PRODUCT, parser_blob=PARSER, dataset=DATA,
                   dataset_notice="LitBank CC BY 4.0 repository; article mentions ShareAlike; aggregates only",
                   citation="Sims and Bamman 2020 https://aclanthology.org/2020.emnlp-main.47/",
                   status="DIAGNOSTIC_ONLY_NO_THRESHOLD_NO_CEU",
                   limitations="Two selected EN samples only, not verified blind across all history; exact normalized span edges, no automatic named speaker acceptance; Ukrainian and physical/manual listening not run.",
                   results=results)
    output.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == "__main__":
    main()
