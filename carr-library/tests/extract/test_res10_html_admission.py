"""Regression coverage for retained HTML preview admission, not browser rendering."""
from hashlib import sha256

import pytest

from carr_library.extract.document_formats_text import extract_text_document


@pytest.mark.parametrize("suffix", [".html", ".htm"])
@pytest.mark.parametrize("body", [
    "<p>before</p><div hidden/>not visible",
    "<p>before</p><script/>raw script text",
    "<p>before</p><style/>raw stylesheet",
    "<p>before</p><p aria-hidden='true'/>not visible",
])
def test_nonvoid_html_self_closing_is_rejected(suffix, body):
    with pytest.raises(ValueError, match="non-void self-closing"):
        extract_text_document(body.encode(), suffix)


def test_mail_html_has_same_admission():
    data = (b"MIME-Version: 1.0\r\nContent-Type: text/html; charset=utf-8\r\n"
            b"\r\n<p>before</p><div hidden/>not visible")
    with pytest.raises(ValueError, match="non-void self-closing"):
        extract_text_document(data, ".eml")


@pytest.mark.parametrize("suffix", [".html", ".htm", ".xhtml", ".eml"])
@pytest.mark.parametrize("reference", ["&#127;", "&#x7f;"])
def test_deleted_numeric_reference_is_rejected(suffix, reference):
    data = ("<p>before" + reference + "after</p>").encode()
    if suffix == ".eml":
        data = b"Content-Type: text/html; charset=utf-8\r\n\r\n" + data
    with pytest.raises(ValueError, match="character reference is invalid"):
        extract_text_document(data, suffix)


@pytest.mark.parametrize("suffix,markup,expected", [
    (".html", "<p>Ґанок<br/>žluťoučký</p>", "Ґанок\nžluťoučký"),
    (".html", "<p>Ґанок</p><div hidden>private</div>", "Ґанок"),
    (".xhtml", "<p>Ґанок<span/>žluťoučký</p>", "Ґанокžluťoučký"),
    (".html", "<p>Ґ&#1169; &#128;</p>", "Ґґ €"),
])
def test_preserved_html_text_and_source_identity(suffix, markup, expected):
    data = markup.encode("utf-8")
    result = extract_text_document(data, suffix)
    assert result["status"] == "review_required"
    assert result["provenance"]["asset_sha256"] == sha256(data).hexdigest()
    assert result["provenance"]["html_admission_revision"] == 1
    assert [r["raw_text"] for r in result["records"]] == [expected]
    assert result["records"][0]["text_sha256"] == sha256(expected.encode()).hexdigest()


def test_plain_markdown_is_not_subject_to_html_admission():
    source = b"<div hidden/>literal markup"
    result = extract_text_document(source, ".md")
    assert result["records"][0]["raw_text"] == source.decode()
    assert "html_admission_revision" not in result["provenance"]


@pytest.mark.parametrize("foreign", ["<svg/>", "<svg><path/></svg>", "<math><mspace/></math>"])
def test_foreign_content_remains_omitted(foreign):
    result = extract_text_document(("<p>before</p>" + foreign + "<p>after</p>").encode(), ".html")
    assert [r["raw_text"] for r in result["records"]] == ["before", "after"]
