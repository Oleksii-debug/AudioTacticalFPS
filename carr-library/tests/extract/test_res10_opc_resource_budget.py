from io import BytesIO
from zipfile import ZipFile
from xml.sax.saxutils import quoteattr

import pytest
from carr_library.extract import document_formats_xml as xml


@pytest.mark.parametrize('target', [
    ' slides/slide1.xml', 'slides//slide1.xml', 'slides/slide1.xml/.',
    'slides/slide1.xml/../..', 'slides/slide1.xml?', 'slides/slide1.xml#',
    'slides%2Fslide1.xml', '%2Fppt/slides/slide1.xml',
    'slides/slide%7F1.xml', '///ppt/slides/slide1.xml',
])
def test_ambiguous_relationship_targets_rejected(target):
    with pytest.raises(ValueError):
        xml._target('ppt/presentation.xml', target)


@pytest.mark.parametrize(('target', 'expected'), [
    ('slides/slide1.xml', 'ppt/slides/slide1.xml'),
    ('/ppt/slides/slide1.xml', 'ppt/slides/slide1.xml'),
    ('./slides/slide1.xml', 'ppt/slides/slide1.xml'),
    ('../shared/slide.xml', 'shared/slide.xml'),
    ('slides/Розділ%201.xml', 'ppt/slides/Розділ 1.xml'),
    ('slides/%D1%97.xml', 'ppt/slides/ї.xml'),
    ('slides/%23part.xml', 'ppt/slides/#part.xml'),
])
def test_valid_relationship_targets_preserved(target, expected):
    assert xml._target('ppt/presentation.xml', target) == expected


def archive_with(entries):
    raw = BytesIO()
    with ZipFile(raw, 'w') as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return ZipFile(BytesIO(raw.getvalue()))


@pytest.mark.parametrize('target', ['slides//slide1.xml', 'slides/slide1.xml?',
                                   'slides%2fslide1.xml', ' slides/slide1.xml'])
def test_real_zip_relationship_cannot_alias_existing_part(target):
    rel = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
           '<Relationship Id="r1" Type="slide" Target=' + quoteattr(target)
           + '/></Relationships>')
    with archive_with({'ppt/_rels/presentation.xml.rels': rel,
                       'ppt/slides/slide1.xml': '<slide/>'}) as archive:
        with pytest.raises(ValueError):
            xml._relationships(archive, 'ppt/presentation.xml', xml._Budget(1000))


@pytest.mark.parametrize('remaining', [0, 1, 3])
def test_total_xml_budget_rejected_before_decompression(monkeypatch, remaining):
    with archive_with({'one.xml': '<a/>'}) as archive:
        budget = xml._Budget(1000, xml_bytes=xml.MAX_XML_TOTAL - remaining)
        def forbidden(*args, **kwargs):
            pytest.fail('Archive member opened despite exhausted aggregate budget')
        monkeypatch.setattr(archive, 'open', forbidden)
        with pytest.raises(ValueError, match='XML size budget'):
            xml._member(archive, 'one.xml', budget)
        assert budget.xml_bytes == xml.MAX_XML_TOTAL - remaining


def test_exact_remaining_budget_and_valid_zip():
    with archive_with({'one.xml': '<a/>', 'two.xml': '<b/>'}) as archive:
        budget = xml._Budget(1000, xml_bytes=xml.MAX_XML_TOTAL - 4)
        assert xml._member(archive, 'one.xml', budget).tag == 'a'
        assert budget.xml_bytes == xml.MAX_XML_TOTAL
        with pytest.raises(ValueError, match='XML size budget'):
            xml._member(archive, 'two.xml', budget)
        assert budget.xml_bytes == xml.MAX_XML_TOTAL
