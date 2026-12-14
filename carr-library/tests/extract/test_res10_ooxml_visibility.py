"""OOXML visibility attributes must not silently expose hidden source text."""
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED

import pytest
from carr_library.extract.document_formats_xml import extract_xml_document

R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
REL = 'http://schemas.openxmlformats.org/package/2006/relationships'
CT = 'http://schemas.openxmlformats.org/package/2006/content-types'
X = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
A = 'http://schemas.openxmlformats.org/drawingml/2006/main'


def package(suffix, xml):
    if suffix == '.xlsx':
        root, part, kind = 'xl/workbook.xml', 'xl/worksheets/sheet1.xml', 'worksheet'
        order = f'<workbook xmlns="{X}" xmlns:r="{R}"><sheets><sheet sheetId="1" name="Дані" r:id="r1"/></sheets></workbook>'
    else:
        root, part, kind = 'ppt/presentation.xml', 'ppt/slides/slide1.xml', 'slide'
        order = f'<p:presentation xmlns:p="{P}" xmlns:r="{R}"><p:sldIdLst><p:sldId id="256" r:id="r1"/></p:sldIdLst></p:presentation>'
    folder, filename = root.split('/')
    target = BytesIO()
    with ZipFile(target, 'w', compression=ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', f'<Types xmlns="{CT}"><Default Extension="xml" ContentType="application/xml"/></Types>')
        z.writestr('_rels/.rels', f'<Relationships xmlns="{REL}"><Relationship Id="root" Type="{R}/officeDocument" Target="{root}"/></Relationships>')
        z.writestr(root, order)
        z.writestr(f'{folder}/_rels/{filename}.rels', f'<Relationships xmlns="{REL}"><Relationship Id="r1" Type="{R}/{kind}" Target="{part.split("/", 1)[1]}"/></Relationships>')
        z.writestr(part, xml)
    return target.getvalue()


def worksheet(place, flag):
    attr = f' hidden="{flag}"'
    row = f'<row r="2"{attr if place == "row" else ""}><c r="B2" t="inlineStr"><is><t>Приховане Ґ</t></is></c></row>'
    before = {'row': '', 'column': f'<cols><col min="2" max="2"{attr}/></cols>',
              'default': f'<sheetFormatPr zeroHeight="{flag}"/>'}[place]
    return f'<worksheet xmlns="{X}">{before}<sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>Видиме Ž</t></is></c></row>{row}</sheetData></worksheet>'


def presentation(place, flag):
    show = f' show="{flag}"' if place == 'slide' else ''
    hidden = f' hidden="{flag}"' if place == 'shape' else ''
    return f'<p:sld xmlns:p="{P}" xmlns:a="{A}"{show}><p:cSld><p:spTree><p:sp{hidden}><p:txBody><a:p><a:r><a:t>Приховане Ґ</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>'


@pytest.mark.parametrize('place', ['row', 'column'])
@pytest.mark.parametrize('flag', ['1', 'true', ' true ', '&#9;1&#10;'])
def test_hidden_xlsx_cells_never_become_visible(place, flag):
    result = extract_xml_document(package('.xlsx', worksheet(place, flag)), '.xlsx')
    assert [r['raw_text'] for r in result['records']] == ['Видиме Ž']
    assert f'hidden_{place}s_not_read' in result['warnings']


@pytest.mark.parametrize('place', ['row', 'column', 'default'])
@pytest.mark.parametrize('flag', ['FALSE', '2', ''])
def test_invalid_xlsx_visibility_requires_review(place, flag):
    with pytest.raises(ValueError, match='visibility'):
        extract_xml_document(package('.xlsx', worksheet(place, flag)), '.xlsx')


@pytest.mark.parametrize('flag', [' true ', '&#9;1&#10;'])
def test_default_hidden_xlsx_rows_require_review(flag):
    with pytest.raises(ValueError, match='Default hidden'):
        extract_xml_document(package('.xlsx', worksheet('default', flag)), '.xlsx')


@pytest.mark.parametrize('place', ['row', 'column', 'default'])
@pytest.mark.parametrize('flag', ['false', ' 0 '])
def test_visible_xlsx_text_preserved(place, flag):
    result = extract_xml_document(package('.xlsx', worksheet(place, flag)), '.xlsx')
    assert [r['raw_text'] for r in result['records']] == ['Видиме Ž', 'Приховане Ґ']


@pytest.mark.parametrize('place,flag,match', [
    ('slide', ' false ', 'no supported visible text'),
    ('slide', '&#9;0&#10;', 'no supported visible text'),
    ('shape', ' true ', 'Hidden presentation shapes'),
    ('shape', '&#9;1&#10;', 'Hidden presentation shapes'),
    ('slide', '2', 'visibility'), ('shape', '2', 'visibility'),
    ('slide', '', 'visibility'), ('shape', '', 'visibility'),
])
def test_hidden_or_invalid_pptx_is_not_imported(place, flag, match):
    with pytest.raises(ValueError, match=match):
        extract_xml_document(package('.pptx', presentation(place, flag)), '.pptx')


@pytest.mark.parametrize('place,flag', [('slide', ' true '), ('shape', ' false ')])
def test_visible_pptx_text_preserved(place, flag):
    result = extract_xml_document(package('.pptx', presentation(place, flag)), '.pptx')
    assert [r['raw_text'] for r in result['records']] == ['Приховане Ґ']
