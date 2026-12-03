from html import escape
import json

import pytest

from carr_library.catalog import bibliographic_metadata as m


def test_exact_unicode_and_literal_markup_roundtrip():
    edition = '  Друге "видання" {чернетка} & <i>  '
    volume = "II – том \\ фінал"
    note = m.encode_metadata(edition, volume)
    assert note.startswith(m.PREFIX)
    assert "\n" not in note and "<" not in note and "&" not in note
    expected = {"edition": edition, "volume": volume}
    assert m.decode_metadata(note) == expected
    assert m.decode_metadata("<p>" + escape(note) + "</p>", allow_html=True) == expected
    assert m.decode_metadata("<p>" + escape(note) + "</p>") == {}


def test_absent_and_empty_values_are_not_invented():
    assert m.encode_metadata() is None
    assert m.decode_metadata(m.encode_metadata(volume="II")) == {"volume": "II"}
    assert m.decode_metadata(m.encode_metadata(edition="")) == {"edition": ""}


@pytest.mark.parametrize("line_break", ["<br>", "<br/>", "<br />"])
def test_narrow_zotero_paragraph_with_json_whitespace(line_break):
    note = m.PREFIX + '{"edition":"Second",' + line_break + '"volume":"II"}'
    assert m.decode_metadata("<p>" + note + "</p>", allow_html=True) == {
        "edition": "Second", "volume": "II"}


@pytest.mark.parametrize("note", [
    "private research prose",
    'Edition: First; volume: II',
    'CARR-Metadata-v2: {"edition":"First"}',
    'Quoted CARR-Metadata-v1: {"edition":"First"}',
    '<a href="file:///private">CARR-Metadata-v1: {"edition":"First"}</a>',
    '<p class="metadata">CARR-Metadata-v1: {"edition":"First"}</p>',
    '<p>Ordinary notes with <b>markup</b>.</p>',
])
def test_other_notes_and_markup_are_not_interpreted(note):
    assert m.decode_metadata(note, allow_html=True) == {}


@pytest.mark.parametrize("body", [
    "{}", "[]", "null", "false", '"not an object"',
    '{"edition":"First","edition":"Second"}',
    '{"title":"Invented title"}',
    '{"edition":"First","source_id":"invented"}',
    '{"edition":1}', '{"volume":true}', '{"volume":null}',
    '{"edition":{"volume":"II"}}', '{"edition":["First"]}',
    '{"edition":NaN}', '{"volume":Infinity}',
    '{"edition":"First"} trailing prose',
    '{"edition":"First"',
    '{"edition":"bad\\u0000"}',
    '{"edition":"bad\\u001b[0m"}',
    '{"edition":"bad\\u0085"}',
    '{"edition":"bad\\u2028"}',
    '{"edition":"bad\\ud800"}',
])
def test_recognized_malformed_envelopes_fail_closed(body):
    with pytest.raises(ValueError):
        m.decode_metadata(m.PREFIX + body)


def test_nested_json_is_rejected_before_parser_allocation(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Nested envelope must be rejected before JSON parsing.")
    monkeypatch.setattr(m.json, "loads", forbidden)
    with pytest.raises(ValueError, match="nested"):
        m.decode_metadata(m.PREFIX + '{"edition":' + "{" * 1000)


def test_encoded_controls_never_become_ris_lines_and_are_not_previewed():
    note = m.encode_metadata("First\nTY  - BOOK", "II\tIII")
    assert "\n" not in note and "\t" not in note
    assert json.loads(note[len(m.PREFIX):]) == {
        "edition": "First\nTY  - BOOK", "volume": "II\tIII"}
    with pytest.raises(ValueError, match="controls"):
        m.decode_metadata(note)


def test_html_is_decoded_once_and_nested_markup_is_rejected():
    note = m.PREFIX + '{"edition":"A &amp; B"}'
    assert m.decode_metadata("<p>" + escape(note) + "</p>", allow_html=True) == {
        "edition": "A &amp; B"}
    with pytest.raises(ValueError, match="markup"):
        m.decode_metadata('<p>' + m.PREFIX + '{"edition":"<b>First</b>"}</p>',
                          allow_html=True)


def test_bounds_apply_before_parse_and_to_decoded_values(monkeypatch):
    with pytest.raises(ValueError):
        m.decode_metadata(m.PREFIX + json.dumps({"edition": "x" * 4001}))
    monkeypatch.setattr(m, "MAX_NOTE_CHARS", 20)
    with pytest.raises(ValueError):
        m.decode_metadata(m.PREFIX + '{"edition":"First"}')
    with pytest.raises(ValueError):
        m.encode_metadata("First", "II")


@pytest.mark.parametrize("value", [1, True, [], {}, "bad\x00", "bad\ud800", "x" * 4001])
def test_invalid_catalog_values_do_not_create_envelopes(value):
    with pytest.raises(ValueError):
        m.encode_metadata(value, None)


def test_bibtex_note_has_a_balanced_standard_json_carrier():
    assert m.encode_bibtex_metadata() is None
    assert m.encode_bibtex_metadata("First", "II") == (
        r'CARR-Metadata-v1: \{"edition":"First","volume":"II"\}')
    assert m.encode_bibtex_metadata(volume="II") == (
        r'CARR-Metadata-v1: \{"volume":"II"\}')


@pytest.mark.parametrize("value", [
    "First", "unmatched {", "unmatched }", r"C:\path\file",
    '"quoted"', "A  B", "x~y", "A $B$", "a^b_c", "#%",
    "Олена", "𝒳", r"\textbf{Fake}", r"\input{private}",
    '"},@misc{injected,title={secret}}', "A &amp; B",
])
def test_bibtex_note_cannot_create_fields_records_or_macros(value):
    import bibtexparser
    note = m.encode_bibtex_metadata(value, "II")
    document = "@misc{selected,\n  title = {Safe},\n  note = {" + note + "},\n}\n"
    library = bibtexparser.parse_string(document, parse_stack=[])
    assert not library.failed_blocks
    assert len(library.entries) == 1
    assert library.entries[0].key == "selected"
    assert {field.key for field in library.entries[0].fields} == {"title", "note"}
    assert not library.strings
    assert r"\input" not in note and r"\textbf" not in note


def test_bibtex_astral_format_character_uses_a_json_surrogate_pair():
    note = m.encode_bibtex_metadata("A\U000e0001B", None)
    assert r"\\udb40\\udc01" in note
    assert "\U000e0001" not in note


def test_bibtex_envelope_keeps_existing_size_and_unicode_rejection(monkeypatch):
    with pytest.raises(ValueError):
        m.encode_bibtex_metadata("bad\ud800")
    with pytest.raises(ValueError):
        m.encode_bibtex_metadata("x" * 4001)
    monkeypatch.setattr(m, "MAX_NOTE_CHARS", 20)
    with pytest.raises(ValueError):
        m.encode_bibtex_metadata("First")
