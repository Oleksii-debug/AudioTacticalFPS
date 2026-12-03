"""Bind genuine stateless Zotero API notes without inventing bibliography facts."""
from copy import deepcopy
import importlib.util
from pathlib import Path

import pytest


_PATH = Path(__file__).resolve().parents[1] / "scripts/zotero_interoperability_smoke.py"
_SPEC = importlib.util.spec_from_file_location("zotero_interoperability_probe", _PATH)
probe = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(probe)


def parents(source_format="csl-json"):
    item_type = "journalArticle" if source_format == "ris" else "document"
    return [{"itemType": item_type, "key": key, "title": "Одна назва", "language": "uk"}
            for key in ("FIRSTKEY", "SECONDKEY")]


def graph(source_format="bibtex"):
    result = []
    for parent, edition in zip(parents(source_format), ("First", "Second")):
        result.extend((parent, {"itemType": "note", "parentItem": parent["key"],
            "note": '<p>CARR-Metadata-v1: {&quot;edition&quot;:&quot;' + edition +
                    '&quot;,&quot;volume&quot;:&quot;II&quot;}</p>'}))
    return result


def test_bibtex_return_binds_only_actual_notes_and_preserves_every_note_byte():
    actual = graph()
    before = deepcopy(actual)
    result = probe.prepare_return_items(actual, "bibtex")
    assert actual == before
    assert [item["key"] for item in result] == ["FIRSTKEY", "SECONDKEY"]
    for item, original, note in zip(result, actual[::2], actual[1::2]):
        assert item == dict(original, notes=[note])
        assert item["notes"][0] is not note
        assert "edition" not in item and "volume" not in item


@pytest.mark.parametrize("source_format", ["csl-json", "ris"])
def test_formats_using_extra_do_not_add_notes(source_format):
    actual = parents(source_format)
    actual[0]["extra"] = 'CARR-Metadata-v1: {"edition":"First"}'
    original = deepcopy(actual)
    assert probe.prepare_return_items(actual, source_format) == original
    assert actual == original
    assert all("notes" not in item for item in actual)


@pytest.mark.parametrize("damage", [
    "orphan", "standalone", "duplicate-parent", "missing-note", "extra-note",
    "extra-document", "changed-type", "existing-notes", "nontext-note",
])
def test_bibtex_return_rejects_incomplete_or_ambiguous_actual_graph(damage):
    actual = graph()
    if damage == "orphan":
        actual[1]["parentItem"] = "UNRELATED"
    elif damage == "standalone":
        del actual[1]["parentItem"]
    elif damage == "duplicate-parent":
        actual[3]["parentItem"] = actual[1]["parentItem"]
    elif damage == "missing-note":
        actual.pop()
    elif damage == "extra-note":
        actual.append(deepcopy(actual[1]))
    elif damage == "extra-document":
        actual.append({"itemType": "document", "key": "THIRDKEY"})
    elif damage == "changed-type":
        actual[0]["itemType"] = "book"
    elif damage == "existing-notes":
        actual[0]["notes"] = [{"note": "Unrelated nested note"}]
    else:
        actual[1]["note"] = {"invented": "metadata"}
    with pytest.raises(AssertionError):
        probe.prepare_return_items(actual, "bibtex")


@pytest.mark.parametrize("source_format", ["csl-json", "ris"])
def test_non_bibtex_return_rejects_unexpected_note_objects(source_format):
    with pytest.raises(AssertionError, match="Unexpected child notes"):
        probe.prepare_return_items(graph(source_format), source_format)


@pytest.mark.parametrize(("source_format", "unexpected_type"), [
    ("csl-json", "journalArticle"),
    ("ris", "document"),
    ("ris", "book"),
    ("bibtex", "journalArticle"),
])
def test_each_format_rejects_types_outside_its_pinned_translator_mapping(
        source_format, unexpected_type):
    actual = graph() if source_format == "bibtex" else parents(source_format)
    actual[0]["itemType"] = unexpected_type
    before = deepcopy(actual)
    with pytest.raises(AssertionError, match="pinned " + source_format + " import type"):
        probe.prepare_return_items(actual, source_format)
    assert actual == before
