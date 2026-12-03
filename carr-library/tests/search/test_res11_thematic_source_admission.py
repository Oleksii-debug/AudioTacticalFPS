"""Synthetic SQLite FTS5 controls; no private data, model or external GUI."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import sqlite3

import pytest
from carr_library.citations.anchors import Locator, pdf_label_candidates
from carr_library.search import thematic as t


ASSET = 'a' * 64
RAW = 'railway archive'


def digest(raw):
    return sha256(raw.encode('utf-8')).hexdigest()


def row(*, page=1, revision='rev1', raw=RAW, printed=None, verified=0,
        physical=1, ordinal=1, edition='e1', workspace='w', asset=ASSET):
    return (page, workspace, edition, revision, asset, ordinal, physical,
            printed, verified, raw, digest(raw))


def database(*rows):
    db = sqlite3.connect(':memory:')
    db.execute('CREATE TABLE active_page(id,workspace,edition,revision,asset,'
               'ordinal,physical,printed,verified,raw,digest)')
    db.executemany('INSERT INTO active_page VALUES (?,?,?,?,?,?,?,?,?,?,?)', rows)
    return db


def run(db, query='railway'):
    return t.search_active(db, 'w', {'e1': 'work'}, query)


@pytest.mark.parametrize('label,verified', [
    ('17\n18', 1), ('17\t18', 1), ('17\u202e', 1), ('17\u2028', 1),
    ('17\x00', 1), ('17\x00', 0), (17, 0), (b'17', 0),
])
def test_active_labels_match_citation_boundary(label, verified):
    with database(row(printed=label, verified=verified)) as db:
        with pytest.raises(ValueError):
            run(db)


@pytest.mark.parametrize('revision', [None, '', '   ', 'rev\x00other', 7, b'rev'])
@pytest.mark.parametrize('raw', ['', RAW])
def test_invalid_revision_even_for_blank_pages(revision, raw):
    with database(row(revision=revision, raw=raw)) as db:
        with pytest.raises(ValueError):
            run(db)


@pytest.mark.parametrize('raw1,raw2', [('', ''), ('', RAW), (RAW, '')])
def test_duplicate_page_even_if_blank(raw1, raw2):
    with database(row(raw=raw1), row(raw=raw2, ordinal=2, physical=2)) as db:
        with pytest.raises(ValueError, match='duplicate active page'):
            run(db)


@pytest.mark.parametrize('field', ['work_id', 'edition_id', 'revision_id', 'passage_id'])
@pytest.mark.parametrize('bad', [1, ' ', 'id\x00other', '\ud800'])
def test_direct_passage_identifiers(field, bad):
    p = t.Passage('w', 'work', 'e1', 'rev1', 'p1', 1, 0, len(RAW), RAW, digest(RAW))
    with pytest.raises(ValueError):
        t.search('w', [replace(p, **{field: bad})], 'railway')


@pytest.mark.parametrize('scope', [{'e1': ' '}, {'e1': 'id\x00x'}, {'e1': '\ud800'},
                                  {'e\x00x': 'work'}, {' ': 'work'}])
def test_invalid_mapping_before_sql(scope):
    with database() as db:
        sql = []
        db.set_trace_callback(sql.append)
        with pytest.raises(ValueError):
            t.search_active(db, 'w', scope, 'railway')
        assert not sql


def test_sql_rejects_oversized_raw_before_python_transfer(monkeypatch):
    monkeypatch.setattr(t, '_MAX_SCOPE_CHARS', 8, raising=False)
    raw = 'railway ' + 'x' * 33
    with database(row(raw=raw)) as db:
        transferred = []
        def capture(cursor, values):
            if len(values) == 11:
                transferred.append(values[9])
            return values
        db.row_factory = capture
        with pytest.raises(ValueError):
            run(db)
        assert transferred == [None]


def test_direct_budget_before_hash(monkeypatch):
    monkeypatch.setattr(t, '_MAX_SCOPE_CHARS', 8, raising=False)
    p = t.Passage('w', 'work', 'e1', 'rev1', 'p1', 1, 0, len(RAW), RAW, digest(RAW))
    def forbidden_hash(*args):
        pytest.fail('oversized raw text was hashed before the budget check')
    monkeypatch.setattr(t, 'sha256', forbidden_hash)
    with pytest.raises(ValueError, match='budget'):
        t.search('w', [p], 'railway')


@pytest.mark.parametrize('label,verified,expected', [(None, 0, None), ('xvii', 0, None),
    ('17', 1, '17'), ('Розділ 17', 1, 'Розділ 17')])
def test_valid_physical_labels(label, verified, expected):
    with database(row(printed=label, verified=verified)) as db:
        hit, = run(db)
        assert hit['printed_label'] == expected
        assert hit['printed_label_verified'] is bool(verified)
        assert hit['raw_quote'] == RAW[hit['start']:hit['end']]


def test_valid_blank_and_logical_page():
    with database(row(raw=''), row(page=2, physical=None, ordinal=2)) as db:
        hit, = run(db)
        assert hit['locator_kind'] == 'logical_segment'
        assert hit['segment_index'] == 2
        assert hit['physical_index'] is None
        assert hit['printed_label'] is None


def test_unicode_budget_is_code_points_not_bytes(monkeypatch):
    monkeypatch.setattr(t, '_MAX_SCOPE_CHARS', 8, raising=False)
    raw = 'я😀я😀я😀я😀'
    with database(row(raw=raw)) as db:
        hit, = run(db, 'я')
        assert hit['raw_quote'] == raw
        assert hit['end'] == 8


def test_real_pdf_labels_and_exact_source_readback(tmp_path):
    from pypdf import PdfReader, PdfWriter
    from pypdf.constants import PageLabelStyle
    from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject

    writer = PdfWriter()
    for value in ('railway archive', 'bridge station'):
        page = writer.add_blank_page(width=612, height=792)
        font = DictionaryObject({NameObject('/Type'): NameObject('/Font'),
                                 NameObject('/Subtype'): NameObject('/Type1'),
                                 NameObject('/BaseFont'): NameObject('/Helvetica')})
        page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'):
            DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
        stream = DecodedStreamObject()
        stream.set_data(f'BT /F1 12 Tf 72 720 Td ({value}) Tj ET'.encode('ascii'))
        page[NameObject('/Contents')] = writer._add_object(stream)
    writer.set_page_label(0, 0, style=PageLabelStyle.LOWERCASE_ROMAN)
    writer.set_page_label(1, 1, style=PageLabelStyle.DECIMAL, start=17)
    data = BytesIO()
    writer.write(data)
    source = tmp_path / 'синтетичне джерело.pdf'
    source.write_bytes(data.getvalue())
    asset = sha256(source.read_bytes()).hexdigest()
    reader = PdfReader(source)
    labels = pdf_label_candidates(reader)
    assert tuple(l.printed for l in labels) == ('i', '17')
    assert all(not l.verified for l in labels)
    texts = tuple(page.extract_text() for page in reader.pages)
    assert texts == ('railway archive', 'bridge station')
    with database(*(row(page=i, ordinal=i, physical=i, printed=label.printed,
                        raw=raw, asset=asset) for i, (label, raw) in
                        enumerate(zip(labels, texts), 1))) as db:
        first, = run(db, '"railway archive"')
        second, = run(db, '"bridge station"')
        assert run(db, '"archive bridge"') == []
        assert [first['physical_index'], second['physical_index']] == [1, 2]
        for hit, raw in zip((first, second), texts):
            assert hit['raw_quote'] == raw[hit['start']:hit['end']]
            assert hit['asset_sha256'] == asset
            assert hit['raw_text_sha256'] == digest(raw)
            assert hit['printed_label'] is None and not hit['printed_label_verified']
            assert 'unverified' in Locator('physical_page', hit['physical_index']).display()
    assert sha256(source.read_bytes()).hexdigest() == asset
