#!/usr/bin/env python3
"""Independent two-source identity regression; no model, corpus, or writes.

Run with the project's dependency environment and a repository path.
Pass --baseline to execute the unmodified HEAD source in an isolated module.
Exit 1 identifies an accepted duplicated assessment; exit 0 means no mismatch.
"""
import copy
import hashlib
import itertools
import json
from pathlib import Path
import subprocess
import sys
import types

sys.dont_write_bytecode = True
repo = Path(sys.argv[1]).resolve()
product = repo / "carr-library"
sys.path[:0] = [str(product / "src"), str(product)]

from carr_library.citations.anchors import Anchor, Identity, Locator, Metadata
from carr_library.research import local_answers as module

relative = "carr-library/src/carr_library/research/local_answers.py"
source = (repo / relative).read_bytes()
if "--baseline" in sys.argv:
    source = subprocess.check_output(["git", "show", "HEAD:" + relative], cwd=repo)
    name = "carr_library.research._independent_wire4_baseline"
    module = types.ModuleType(name)
    module.__package__ = "carr_library.research"
    sys.modules[name] = module
    exec(compile(source, "<unmodified HEAD local_answers.py>", "exec"), module.__dict__)

sources = []
for number in (1, 2):
    raw = (f"Source {number} is an independently authored neutral parser fixture. " * 9)
    digest = hashlib.sha256(raw.encode()).hexdigest()
    anchor = Anchor(
        Identity("workspace", "edition-" + str(number), digest, "revision"),
        Locator("logical_segment", 1), digest, len(raw), 0, len(raw), raw,
        Metadata("Self-authored", "Parser evidence " + str(number)),
    )
    sources.append(module.ResearchSource("E" + str(number), "evidence-" + str(number), digest, anchor))
selected = module.ResearchInput(
    "workspace", "topic", "What is established?", "answer", "en", tuple(sources))
spans = module.research_spans(selected)
basis = {source.key: [span.key for span in spans if span.source_key == source.key]
         for source in sources}
assert all(len(value) == 2 for value in basis.values())
assert module.SCHEMA == "carr-research-draft/4"

first = dict(requirement="The one requested relation", sufficient=True,
    evidence=[dict(source_id=key, span_ids=list(reversed(basis[key])))
              for key in ("E2", "E1")])


def document(left, right, status):
    left, right = copy.deepcopy(left), copy.deepcopy(right)
    keys = [key for key in ("E2", "E1") if any(
        ref["source_id"] == key for part in (left, right) for ref in part["evidence"])]
    if status == "abstain":
        right["sufficient"] = False
    return dict(schema=module.SCHEMA, status=status,
        reason="" if status == "answer" else module._abstention("en"),
        assessment=dict(parts=[left, right] if status == "answer" else [left],
                        missing=None if status == "answer" else right),
        claims=[dict(text="Independent parser fixture.", evidence=keys, covers=[1, 2])]
               if status == "answer" else [])


def run_case(label, left, right, status, expect_duplicate):
    value = document(left, right, status)
    untouched = copy.deepcopy(value)
    try:
        parsed = module._parse(json.dumps(value), selected)
    except ValueError as error:
        duplicate = "may not be duplicated" in str(error)
        passed = expect_duplicate and duplicate
        outcome = "duplicate_rejected" if duplicate else "other_error: " + str(error)
    else:
        assert parsed[0] == status
        if status == "answer":
            assert parsed[1][0].evidence == tuple(value["claims"][0]["evidence"])
        else:
            assert parsed[1] == ()
        passed = not expect_duplicate
        outcome = "accepted"
    assert value == untouched
    return dict(case=label, status=status, passed=passed, outcome=outcome)


results = []
for reverse_outer, reverse_e2, reverse_e1 in itertools.product((False, True), repeat=3):
    second = copy.deepcopy(first)
    for ref, reverse in zip(second["evidence"], (reverse_e2, reverse_e1)):
        if reverse:
            ref["span_ids"].reverse()
    if reverse_outer:
        second["evidence"].reverse()
    for status in ("answer", "abstain"):
        label = f"same_sets_outer{int(reverse_outer)}_E2{int(reverse_e2)}_E1{int(reverse_e1)}"
        results.append(run_case(label, first, second, status, True))

for distinction in ("requirement", "span_membership", "source_identity", "source_membership"):
    left, right = copy.deepcopy(first), copy.deepcopy(first)
    right["evidence"].reverse()
    for ref in right["evidence"]:
        ref["span_ids"].reverse()
    if distinction == "requirement":
        right["requirement"] = "A different requested relation"
    elif distinction == "span_membership":
        right["evidence"][1]["span_ids"] = right["evidence"][1]["span_ids"][:1]
    elif distinction == "source_identity":
        left["evidence"] = left["evidence"][:1]
        right["evidence"] = right["evidence"][:1]
    else:
        left["evidence"] = left["evidence"][:1]
    for status in ("answer", "abstain"):
        results.append(run_case("distinct_" + distinction, left, right, status, False))

report = dict(schema="independent-wire4-identity-repro/1",
    baseline="--baseline" in sys.argv,
    source_sha256=hashlib.sha256(source).hexdigest(),
    synthetic_sources=2, spans_per_source=2, cases=len(results),
    passed=sum(row["passed"] for row in results),
    failed=sum(not row["passed"] for row in results), results=results)
print(json.dumps(report, ensure_ascii=False, indent=2))
raise SystemExit(bool(report["failed"]))
