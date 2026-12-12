"""Trusted-local DOCX body preview using python-docx; never a verified citation."""
from hashlib import sha256
from io import BytesIO
from importlib.metadata import version

from carr_library.catalog.office_archive import validate_office


def _require_visible_text_paths(root, qn):
    """Reject text-bearing body content omitted by ordered iterators."""
    bodies = root.iter(qn('w:body'))
    body = next(bodies, None)
    if body is None or body.getparent() is not root or next(bodies, None) is not None:
        raise ValueError('unsupported body structure requires review')
    run, paragraph, hyperlink = (qn(name) for name in ('w:r', 'w:p', 'w:hyperlink'))
    cell, row, table = (qn(name) for name in ('w:tc', 'w:tr', 'w:tbl'))
    # python-docx 1.2.0 CT_R.text also emits these structural characters.
    # A control-only run can otherwise disappear without any w:t to check.
    text_tags = {qn(name) for name in ('w:t', 'w:tab', 'w:ptab',
                                       'w:br', 'w:cr', 'w:noBreakHyphen')}
    unsupported = {qn(name) for name in ('w:instrText', 'w:delInstrText', 'w:delText')}
    for element in root.iter():
        if element.tag in unsupported:
            raise ValueError('unsupported body structure requires review')
        if element.tag not in text_tags:
            continue
        owner = element.getparent()
        # w:tab also names a paragraph tab-stop property, not run content.
        if (element.tag == qn('w:tab') and owner is not None
                and owner.tag == qn('w:tabs') and owner.getparent() is not None
                and owner.getparent().tag == qn('w:pPr')):
            continue
        if owner is None or owner.tag != run:
            raise ValueError('unsupported body text path requires review')
        owner = owner.getparent()
        if owner is not None and owner.tag == hyperlink:
            owner = owner.getparent()
        if owner is None or owner.tag != paragraph:
            raise ValueError('unsupported body text path requires review')
        owner = owner.getparent()
        if owner is body:
            continue
        for tag in (cell, row, table):
            if owner is None or owner.tag != tag:
                raise ValueError('unsupported body text path requires review')
            owner = owner.getparent()
        if owner is not body:
            raise ValueError('unsupported body text path requires review')


def _normalize_text_leaves(root, qn):
    """Preserve XML character data split by non-content markup in w:t."""
    from lxml import etree
    for element in root.iter(qn('w:t')):
        if not len(element):
            continue
        # XML comments and processing instructions do not contribute text,
        # but their tails are character data. python-docx reads only .text.
        if any(child.tag not in (etree.Comment, etree.ProcessingInstruction)
               for child in element):
            raise ValueError('unsupported body text content requires review')
        value = (element.text or '') + ''.join(child.tail or '' for child in element)
        for child in list(element):
            element.remove(child)
        element.text = value


def _require_element_only_character_data(root, qn):
    """Reject non-whitespace XML character data outside text-bearing leaves."""
    from lxml import etree
    containers = {qn(name) for name in (
        'w:document', 'w:body', 'w:p', 'w:r', 'w:hyperlink',
        'w:tbl', 'w:tr', 'w:tc',
    )}
    controls = {qn(name) for name in (
        'w:tab', 'w:ptab', 'w:br', 'w:cr', 'w:noBreakHyphen',
    )}
    # XML whitespace may be indentation; Unicode spaces are character data.
    for element in root.iter():
        if element.tag not in containers and element.tag not in controls:
            continue
        if ((etree._Element.text.__get__(element) or '').strip(' \t\r\n')
                or any((child.tail or '').strip(' \t\r\n') for child in element)
                or (element.tag in controls and any(
                    child.tag not in (etree.Comment, etree.ProcessingInstruction)
                    for child in element))):
            raise ValueError('unsupported body structural character data requires review')


def _normalize_explicit_breaks(root, qn):
    """Keep authored page/column boundaries in the logical text preview.

    python-docx emits no character for these w:br variants, joining the words
    on either side. Use its ordinary newline mapping on the parsed DOM only;
    original bytes and logical paragraph/cell locators stay authoritative.
    Automatic lastRenderedPageBreak markers are layout hints, not authored
    separators, and must not interrupt a continuous source word.
    """
    kind_name = qn('w:type')
    for element in root.iter(qn('w:br')):
        kind = element.get(kind_name, 'textWrapping')
        if kind not in ('textWrapping', 'page', 'column'):
            raise ValueError('unsupported body break type requires review')
        if kind in ('page', 'column'):
            element.set(kind_name, 'textWrapping')


def extract_docx(data: bytes):
    """Return separate logical paragraphs, never invented page numbers.

    Body-only preview; unsupported structures fail closed. Use an isolated worker
    before processing untrusted documents. Publication requires separate review.
    """
    if type(data) is not bytes or not 0 < len(data) <= 64 * 1024 * 1024:
        raise ValueError('invalid source snapshot')
    validate_office(data, '.docx')
    from docx import Document
    from docx.oxml.ns import qn
    from docx.text.paragraph import Paragraph
    from docx.table import Table
    if version('python-docx') != '1.2.0':
        raise RuntimeError('unreviewed python-docx version')
    doc = Document(BytesIO(data))
    # The upstream paragraph/run iterators intentionally skip these constructs.
    # They must not turn a sentence containing an equation, symbol or wrapped
    # text into a shorter accepted preview. Match namespace URIs, since the
    # source document is free to choose its own XML prefixes.
    unsupported = {qn(name) for name in (
        'w:ins', 'w:del', 'w:sdt', 'w:moveFrom', 'w:moveTo', 'w:altChunk',
        # Table cell revisions are not w:ins/w:del wrappers. The row/cell
        # iterators do not choose an accepted or rejected revision view.
        'w:cellIns', 'w:cellDel', 'w:cellMerge',
        # Property revisions retain a prior view that the preview does not
        # resolve. In particular table/grid revisions affect logical locators.
        'w:pPrChange', 'w:rPrChange', 'w:tblPrChange', 'w:tblGridChange',
        'w:trPrChange', 'w:tcPrChange', 'w:tblPrExChange', 'w:sectPrChange',
        'w:drawing', 'w:pict', 'w:object', 'w:fldSimple', 'w:fldChar',
        'w:footnoteReference', 'w:endnoteReference', 'w:vanish',
        'w:webHidden', 'w:specVanish',
        'w:commentRangeStart', 'w:customXml', 'w:smartTag', 'w:ruby', 'w:sym',
        'w:softHyphen', 'w:dir', 'w:bdo',
        # Legacy dynamic page/date content and linked body content are not
        # represented by python-docx's paragraph/run text API.
        'w:pgNum', 'w:dayShort', 'w:dayLong', 'w:monthShort', 'w:monthLong',
        'w:yearShort', 'w:yearLong', 'w:contentPart', 'w:subDoc',
        'm:oMath', 'm:oMathPara',
    )}
    # python-docx does not select an mc:Choice or mc:Fallback for us.
    unsupported.add('{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent')
    if any(element.tag in unsupported for element in doc.element.iter()):
        raise ValueError('unsupported body structure requires review')
    # The text API does not resolve visibility inherited through styles.
    # Reject even unused or explicitly disabled hidden properties rather than
    # implement Word's style cascade or silently index possibly hidden text.
    hidden = {qn(name) for name in ('w:vanish', 'w:webHidden', 'w:specVanish')}
    if any(element.tag in hidden for element in doc.styles.element.iter()):
        raise ValueError('unsupported hidden text style requires review')
    # The optional Office 2007 effects-style part can carry alternate styles.
    # Use the same conservative visibility rule; never follow external targets.
    from docx.oxml import parse_xml
    for rel in doc.part.rels.values():
        if rel.reltype != 'http://schemas.microsoft.com/office/2007/relationships/stylesWithEffects':
            continue
        if rel.is_external:
            raise ValueError('external styles require review')
        if any(element.tag in hidden for element in parse_xml(rel.target_part.blob).iter()):
            raise ValueError('unsupported hidden text style requires review')
    # Normalize only the parsed in-memory DOM; original bytes remain authoritative.
    _require_element_only_character_data(doc.element, qn)
    _normalize_text_leaves(doc.element, qn)
    _require_visible_text_paths(doc.element, qn)
    _normalize_explicit_breaks(doc.element, qn)
    records = []
    total = 0

    def add(paragraph, locator):
        nonlocal total
        text = paragraph.text
        total += len(text)
        if len(records) >= 10000 or total > 10_000_000:
            raise ValueError('document text budget exceeded')
        records.append(dict(logical_locator=locator, raw_text=text,
                            text_sha256=sha256(text.encode('utf-8')).hexdigest(),
                            physical_index=None, printed_label=None,
                            printed_label_verified=False))

    for i, block in enumerate(doc.iter_inner_content(), 1):
        if isinstance(block, Paragraph):
            add(block, [i])
        elif isinstance(block, Table):
            if block._tbl.xpath('.//w:gridSpan | .//w:vMerge | .//w:hMerge | .//w:tbl'):
                raise ValueError('complex table requires review')
            # A row's cell iterator does not enforce the declared table grid.
            # Without this check a ragged row can acquire misleading locators.
            grids = block._tbl.xpath('./w:tblGrid')
            columns = len(block._tbl.xpath('./w:tblGrid/w:gridCol'))
            if len(grids) != 1 or not columns or not block._tbl.tr_lst:
                raise ValueError('nonrectangular table requires review')
            for j, row in enumerate(block.rows, 1):
                # python-docx reads the first matching row property. Reject
                # conflicting or repeated declarations before using its view.
                if (len(row._tr.xpath('./w:trPr')) > 1
                        or len(row._tr.xpath('./w:trPr/w:gridBefore')) > 1
                        or len(row._tr.xpath('./w:trPr/w:gridAfter')) > 1
                        or row.grid_cols_before or row.grid_cols_after
                        or len(row._tr.tc_lst) != columns):
                    raise ValueError('nonrectangular table requires review')
                for k, cell in enumerate(row.cells, 1):
                    paragraphs = cell.paragraphs
                    # A blank cell still contains a paragraph. A missing
                    # paragraph or repeated cell properties is malformed.
                    if not paragraphs or len(cell._tc.xpath('./w:tcPr')) > 1:
                        raise ValueError('nonrectangular table requires review')
                    for n, paragraph in enumerate(paragraphs, 1):
                        add(paragraph, [i, j, k, n])
        else:
            raise ValueError('unknown block type')
    if not any(r['raw_text'].strip() for r in records):
        raise ValueError('empty body preview')
    return dict(status='review_required', records=records,
                warnings=['body_only', 'logical_locator_not_page', 'layout_not_verified'],
                provenance=dict(asset_sha256=sha256(data).hexdigest(),
                                engine='python-docx', version='1.2.0'))
