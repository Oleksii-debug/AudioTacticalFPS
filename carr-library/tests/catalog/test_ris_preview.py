import hashlib
import pytest
from carr_library.catalog import ris_preview as m


def test_multilingual_batch_and_provenance():
    data = ('\ufeffTY  - BOOK\r\nTI  - Історія\r\nAU  - Автор А\r\nAU  - Автор Б\r\n'
            'LA  - uk\r\nVL  - II\r\nER  -\r\n\r\nTY  - JOUR\r\n'
            'TI  - Історія\r\nAU  - Other\r\nET  - 2\r\nDO  - 10.0/test\r\nER  -\r\n').encode()
    a,b = m.preview_ris(data)
    assert a.titles == b.titles == ('Історія',)
    assert a.authors == ('Автор А','Автор Б') and b.authors == ('Other',)
    assert a.languages == ('uk',) and a.volumes == ('II',)
    assert b.editions == ('2',) and b.identifiers == ('10.0/test',)
    assert a.record_number == 1 and b.record_number == 2
    assert a.batch_sha256 == b.batch_sha256 == hashlib.sha256(data).hexdigest()
    assert not a.metadata_verified and not b.metadata_verified


def test_conflicting_titles_are_not_silently_collapsed():
    a, = m.preview_ris(b'TY  - BOOK\nTI  - First\nTI  - Second\nT1  - Alternative\nER  -\n')
    assert a.titles == ('First','Second','Alternative')


def test_no_attachments_or_page_claims():
    a, = m.preview_ris(b'TY  - BOOK\nL1  - ../../secret.pdf\nUR  - https://invalid.example/\nSP  - 55\nEP  - 60\nN1  - private notes\nER  -\n')
    assert not a.titles and not a.authors
    assert not {'start_page','end_page','urls','notes','file_attachments1'} & a.__dict__.keys()
    assert 'secret' not in repr(a)
    assert not hasattr(a,'physical') and not hasattr(a,'printed')


@pytest.mark.parametrize('data', [b'', b'\xff', b'TY  - BOOK\n', b'ER  -\n',
    b'TY  - BOOK\nTY  - BOOK\nER  -\n', b'TY  - BOOK\nER  -\nTI  - stray\n',
    b'TY  - BOOK\nTI  - name\n continuation\nER  -\n',
    b'TY  - BOOK\nTI  - bad\x00\nER  -\n', b'TY  - BOOK\nER  - x\n',
    b'TY  - BOOK\nER  -\nTY  - JOUR\n'])
def test_invalid_batch(data):
    with pytest.raises(ValueError):
        m.preview_ris(data)


def test_bounds(monkeypatch):
    monkeypatch.setattr(m, 'MAX_RECORDS', 1)
    with pytest.raises(ValueError):
        m.preview_ris(b'TY  - BOOK\nER  -\n'*2)
    monkeypatch.setattr(m, 'MAX_BYTES', 8)
    with pytest.raises(ValueError):
        m.preview_ris(b'TY  - BOOK\nER  -\n')


def test_alias_order_and_repeated_authors():
    a, = m.preview_ris(b'TY  - BOOK\nA1  - First\nAU  - Second\nA1  - First\nT1  - Earlier\nTI  - Later\nER  -\n')
    assert a.authors == ('First', 'Second', 'First')
    assert a.titles == ('Earlier', 'Later')


def _metadata_ris(*lines):
    return ("TY  - GEN\nTI  - Дослідження залізниць\n"
            "AU  - Олена\nLA  - uk\n" + "\n".join(lines) + "\nER  -\n").encode()


def test_zotero_bibliographic_note_keeps_two_generic_editions_separate():
    from html import escape
    from carr_library.catalog.bibliographic_metadata import encode_metadata
    data = b"".join(_metadata_ris(
        "N1  - <p>" + escape(encode_metadata(edition, "II")) + "</p>")
        for edition in ("First", "Second"))
    first, second = m.preview_ris(data)
    assert first.reference_type == second.reference_type == "GEN"
    assert first.titles == second.titles == ("Дослідження залізниць",)
    assert first.authors == second.authors == ("Олена",)
    assert first.languages == second.languages == ("uk",)
    assert first.editions == ("First",) and second.editions == ("Second",)
    assert first.volumes == second.volumes == ("II",)
    assert first.metadata_from_note and second.metadata_from_note
    assert not first.metadata_verified and not second.metadata_verified
    assert first.record_number == 1 and second.record_number == 2
    assert first.batch_sha256 == second.batch_sha256 == hashlib.sha256(data).hexdigest()


def test_explicit_metadata_and_note_conflicts_remain_reviewable_alternatives():
    from carr_library.catalog.bibliographic_metadata import encode_metadata
    hint, = m.preview_ris(_metadata_ris(
        "ET  - Third", "VL  - III",
        "M2  - " + encode_metadata("First", "II"),
        "N1  - <p>" + encode_metadata("Second", "II") + "</p>",
        "N1  - <p>" + encode_metadata("First", "II") + "</p>"))
    assert hint.editions == ("Third", "First", "Second")
    assert hint.volumes == ("III", "II")
    assert hint.metadata_from_note and not hint.metadata_verified


def test_ordinary_notes_and_extra_are_not_returned():
    hint, = m.preview_ris(_metadata_ris(
        "M2  - private extra", "N1  - <p>private research note</p>",
        "N1  - Edition: Invented", "L1  - ../../private.pdf"))
    assert hint.editions == hint.volumes == ()
    assert not hint.metadata_from_note
    assert "private" not in repr(hint) and "Invented" not in repr(hint)
    assert not {"notes", "carr_metadata_notes", "carr_metadata_extra"} & vars(hint).keys()


def test_m2_does_not_interpret_html_wrappers():
    from carr_library.catalog.bibliographic_metadata import encode_metadata
    hint, = m.preview_ris(_metadata_ris("M2  - <p>" + encode_metadata("First") + "</p>"))
    assert not hint.editions and not hint.metadata_from_note


def test_malformed_envelope_rejects_complete_batch():
    from carr_library.catalog.bibliographic_metadata import encode_metadata
    valid = _metadata_ris("M2  - " + encode_metadata("First", "II"))
    invalid = _metadata_ris('N1  - CARR-Metadata-v1: {"edition":"Second","edition":"Third"}')
    with pytest.raises(ValueError):
        m.preview_ris(valid + invalid)


def test_note_candidate_limit_and_embedded_control_admission(monkeypatch):
    from carr_library.catalog.bibliographic_metadata import encode_metadata
    monkeypatch.setattr(m, "MAX_METADATA_CANDIDATES", 1)
    with pytest.raises(ValueError, match="too many"):
        m.preview_ris(_metadata_ris(
            "N1  - " + encode_metadata("First"),
            "N1  - " + encode_metadata("Second")))
    with pytest.raises(ValueError, match="controls"):
        m.preview_ris(_metadata_ris("N1  - " + encode_metadata("First\nSecond")))
