"""Real application services: opposing source conclusions and immutable evidence.

The material is synthetic; an advanced hit is not a truth judgment.  DOCX
inspection here concerns a generated file, not live Microsoft Word or Zotero.
"""
import csv
from hashlib import sha256
import io
import json
from xml.etree import ElementTree
from zipfile import ZipFile

import pytest

from carr_library.application import LibraryApp
from carr_library.catalog.reference_exchange import preview_references


@pytest.mark.parametrize('language,first,second,subject,measure,negation', [
    pytest.param('uk', 'Експеримент підтвердив зростання. Оригінал.',
                 'Експеримент спростував зростання. Перевірка.',
                 'експеримент', 'зростання', 'спростував', id='uk'),
    pytest.param('en', 'The experiment confirmed growth. Original account.',
                 'The experiment refuted growth. Independent check.',
                 'experiment', 'growth', 'refuted', id='en'),
    pytest.param('sk', 'Experiment potvrdil rast. Pôvodný záznam.',
                 'Experiment vyvrátil rast. Nezávislá kontrola.',
                 'experiment', 'rast', 'vyvrátil', id='sk'),
])
@pytest.mark.parametrize('result_mode', ['short', 'thematic'])
def test_conflicting_editions_keep_separate_evidence_and_interchange(
        tmp_path, language, first, second, subject, measure, negation, result_mode):
    app = LibraryApp(tmp_path / 'library')
    w = app.create_workspace('Source comparison')
    other = app.create_workspace('Separate research')
    selected = app.create_collection(w, 'Selected editions')
    topic = app.create_topic(w, 'Opposing findings')
    title = 'Synthetic experiment'
    a = app.add_text(w, title, first, authors=('Synthetic Author',),
                     language=language, edition='Original', collections=(selected,))
    b = app.add_text(w, title, second, authors=('Synthetic Author',),
                     language=language, edition='Correction', collections=(selected,))
    app.add_text(w, 'Outside selection', second, language=language)
    app.add_text(other, 'Private unrelated library', first, language=language)
    assert a['edition'] != b['edition'] and a['asset'] != b['asset']
    common = dict(mode='advanced', collection=selected, language=language,
                  result_mode=result_mode)
    both = app.search(w, f'{subject} AND {measure}', **common)
    assert {h.edition for h in both} == {'Original', 'Correction'}
    old, = app.search(w, f'{subject} AND {measure} AND NOT {negation}', **common)
    opposing, = app.search(w, f'{subject} AND {measure} AND {negation}', **common)
    assert old.edition == 'Original' and opposing.edition == 'Correction'
    assert old.revision == a['id'] and opposing.revision == b['id']
    assert old.verified is True and opposing.verified is True
    assert old.quote in first and opposing.quote in second
    assert app.copy(w, old.ref, old.revision, 'quote') == old.quote
    assert app.copy(w, opposing.ref, opposing.revision, 'quote') == opposing.quote
    note = 'SYNTHETIC PRIVATE NOTE: conflicting evidence, not a source quotation.'
    old_id = app.save_hit(w, topic, old.ref, old.revision, note)
    opposing_id = app.save_hit(w, topic, opposing.ref, opposing.revision)
    before = {e.evidence_id: e for e in app.evidence(w, topic)}
    assert set(before) == {old_id, opposing_id}
    for evidence_id, raw, item in ((old_id, first, a), (opposing_id, second, b)):
        anchor = before[evidence_id].anchor
        assert anchor.identity.asset_sha256 == item['asset']
        assert anchor.locator.kind == 'logical_segment'
        assert anchor.locator.printed is None and anchor.locator.verified is False
        assert raw[anchor.start:anchor.end] == anchor.quote
        assert anchor.raw_sha256 == sha256(raw.encode('utf-8')).hexdigest()
    app.update_metadata(w, a['edition'], title=title, authors=('Synthetic Author',),
                        language=language, edition='Reissued')
    reopened = LibraryApp(app.root)
    now, = reopened.search(w, f'{subject} AND {measure} AND NOT {negation}', **common)
    assert now.edition == 'Reissued' and now.revision != old.revision
    assert now.quote == old.quote
    assert {e.evidence_id: e for e in reopened.evidence(w, topic)} == before
    for item, raw in ((a, first), (b, second)):
        assert reopened.assets.resolve(item['asset']).read_bytes() == raw.encode('utf-8')
    rows = list(csv.DictReader(io.StringIO(reopened.export_review_matrix(w, collection=selected))))
    assert len(rows) == 2
    by_id = {json.loads(row['evidence_id_json']): row for row in rows}
    assert set(by_id) == set(before)
    for evidence_id, evidence in before.items():
        row = by_id[evidence_id]
        assert json.loads(row['quotation_json']) == evidence.anchor.quote
        assert json.loads(row['revision_id_json']) == evidence.anchor.identity.revision
        assert json.loads(row['printed_page_json']) is None
        assert json.loads(row['edition_json']) == evidence.anchor.metadata.edition
    assert json.loads(by_id[old_id]['research_note_json']) == note
    # Metadata-only formats must not silently export private notes or source text.
    for fmt in ('ris', 'csl-json'):
        exported = reopened.export_bibliography(w, collection=selected, format=fmt)
        assert note not in exported and first not in exported and second not in exported
        hints = preview_references(exported.encode('utf-8'), format=fmt)
        assert len(hints) == 2
        assert {value for hint in hints for value in hint.editions} == {'Reissued', 'Correction'}
        assert all(not hint.metadata_verified for hint in hints)
    # Word-compatible file content, not a native Word automation test.
    data = reopened.export_topic(w, topic, format='docx')
    with ZipFile(io.BytesIO(data)) as doc:
        root = ElementTree.fromstring(doc.read('word/document.xml'))
        ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        paragraphs = [''.join(t.text or '' for t in p.findall('.//w:t', ns))
                      for p in root.findall('.//w:p', ns)]
        plain = '\n'.join(paragraphs)
        assert old.quote in plain and opposing.quote in plain and note in plain
        assert 'Original' in plain and 'Correction' in plain
        assert 'Private unrelated library' not in plain and 'Outside selection' not in plain
