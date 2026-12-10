"""Independent source spans survive every dossier route without invented IDs."""
import csv
from dataclasses import replace
from hashlib import sha256
from io import BytesIO, StringIO
import json
import re

import pytest

from carr_library.application import LibraryApp
from carr_library.citations.anchors import Identity, Locator, Metadata, make_anchor
from carr_library.library_backup import restore_backup
from carr_library.research import anchored_export
from carr_library.research.anchored_export import SavedEvidence, export_saved
from carr_library.research.evidence_export import Evidence, SourceReference, export_topic
from carr_library.research.outline_export import export_topic_outline
from carr_library.research.span_snapshot import EvidenceReference


FORMATS = ('text', 'markdown', 'csv', 'ris', 'bibtex', 'docx', 'html')


@pytest.fixture
def sources():
    pages, spans = {}, []
    for edition, first_page, texts in (
            ('first-edition', 7, ('Primary source\r\nexact first page.', 'Primary second page.')),
            ('other-edition', 3, ('Незалежний оригінал\r\n``` quote.', 'Друга сторінка джерела.'))):
        identity = Identity('library', edition, sha256(edition.encode()).hexdigest(), 'old-' + edition)
        metadata = Metadata('Saved author', 'Historical ' + edition, 'II', 'First')
        anchors = []
        for offset, raw in enumerate(texts):
            locator = Locator('physical_page', first_page + offset,
                              'iv' if offset == 0 else 'candidate', offset == 0)
            pages[identity, locator] = raw
            anchors.append(make_anchor(identity, locator, raw, 0, len(raw), metadata,
                                       text_verified=True))
        spans.append(tuple(anchors))
    references = (EvidenceReference('topic', 'original-primary', 'c' * 64, spans[0]),
                  EvidenceReference('topic', 'original-secondary', 'd' * 64, spans[1]))
    row = SavedEvidence('topic', 'comparison', spans[0][0], 'Only the selected research note.',
                        spans[0], references=references)
    calls = []

    def load(identity, locator):
        calls.append((identity, locator))
        return identity, locator, pages[identity, locator], True

    return row, load, pages, calls


def document_parts(result, format):
    if format == 'docx':
        from docx import Document
        document = Document(BytesIO(result))
        quotes = [json.loads(p.text) if p.style.name.endswith(' JSON') else p.text
                  for p in document.paragraphs if p.style.name.startswith('Dossier Quotation')]
        notes = [json.loads(p.text) if p.style.name.endswith(' JSON') else p.text
                 for p in document.paragraphs if p.style.name.startswith('Dossier Note')]
        return quotes, notes, '\n'.join(p.text for p in document.paragraphs)
    from lxml import html
    document = html.fromstring(result)
    quotes = [json.loads(e.text_content()) if e.get('data-encoding') == 'json-string'
              else e.text_content() for e in document.xpath('//blockquote')]
    notes = [json.loads(e.text_content()) if e.get('data-encoding') == 'json-string'
             else e.text_content() for e in document.xpath('//pre[@class="note" or @class="note_json"]')]
    assert not document.xpath('//script|//a[@href]|//img[@src]|//iframe')
    return quotes, notes, document.text_content()


@pytest.mark.parametrize('format', FORMATS)
def test_independent_spans_keep_real_note_and_original_record_identities(sources, format):
    row, load, pages, calls = sources
    result = export_saved('library', 'topic', (row,), load, format=format)
    expected = [anchor.quote for span in (row.anchors, row.references[1].anchors) for anchor in span]
    assert calls == list(pages)
    if format in ('docx', 'html'):
        quotes, notes, text = document_parts(result, format)
        assert quotes == expected and notes == [row.note]
        assert 'Evidence records: 1. Source slices: 4. Bibliography entries: 2.' in text
        assert 'Primary source 1 of 2' in text and 'Referenced source 2 of 2' in text
    elif format == 'csv':
        records = list(csv.DictReader(StringIO(result)))
        assert [json.loads(item['quotation_json']) for item in records] == expected
        assert [json.loads(item['evidence_id_json']) for item in records] == [row.evidence_id] * 4
        assert [item['source_group'] for item in records] == ['1', '1', '2', '2']
        assert [item['source_slice'] for item in records] == ['1', '2', '1', '2']
        assert [item['source_slices'] for item in records] == ['2'] * 4
        assert [json.loads(item['research_note_json']) for item in records] == [row.note, row.note, '', '']
        for item, origin in zip(records, (row.references[0],) * 2 + (row.references[1],) * 2):
            assert json.loads(item['source_records_json']) == [dict(
                topic_id=origin.topic, evidence_id=origin.evidence, checksum=origin.checksum)]
        text = result
    elif format in ('ris', 'bibtex'):
        assert row.note not in result and all(quote not in result for quote in expected)
        assert result.count('TY  - GEN' if format == 'ris' else '@misc{') == 2
        if format == 'ris':
            keys = [line for line in result.splitlines() if line.startswith('ID  - ')]
        else:
            keys = [line for line in result.splitlines() if line.startswith('@misc{')]
        assert len(keys) == len(set(keys)) == 2
        text = result
    else:
        text = result
        if format == 'text':
            quotes = [json.loads(line.split(': ', 1)[1]) for line in text.splitlines()
                      if line.startswith('Exact quotation: ')]
            assert quotes == expected
        else:
            for quote in expected:
                assert text.count(json.dumps(quote, ensure_ascii=False)) == 1
        assert 'Evidence 1, primary source 1 of 2' in text
        assert 'Evidence 1, referenced source 2 of 2' in text
    for origin in row.references:
        assert origin.evidence in text and origin.checksum in text
    for anchor in (row.anchors[0], row.references[1].anchors[0]):
        assert anchor.metadata.title in text and anchor.identity.revision in text
    assert 'printed page candidate' not in text
    assert all(left + right not in text for left, right in zip(expected, expected[1:]))


def test_identical_full_spans_keep_all_membership_receipts_without_duplicate_quotes(sources):
    row, load, _, _ = sources
    alias = EvidenceReference('topic', 'another-saved-primary', 'e' * 64, row.anchors)
    result = export_saved('library', 'topic', (replace(row, references=row.references + (alias,)),),
                          load, format='csv')
    records = list(csv.DictReader(StringIO(result)))
    assert len(records) == 4
    origins = json.loads(records[0]['source_records_json'])
    assert [origin['evidence_id'] for origin in origins] == ['original-primary', alias.evidence]
    assert [origin['checksum'] for origin in origins] == ['c' * 64, alias.checksum]


def test_ris_keys_cannot_collide_with_a_real_evidence_identifier(sources):
    row, load, _, _ = sources
    key = 'evidence_' + sha256(json.dumps(['library', 'topic', row.evidence_id, 2],
        ensure_ascii=True, separators=(',', ':')).encode('ascii')).hexdigest()
    other = replace(row, evidence_id=key, references=())
    result = export_saved('library', 'topic', (row, other), load, format='ris')
    keys = [line for line in result.splitlines() if line.startswith('ID  - ')]
    assert len(keys) == len(set(keys)) == 3
    assert 'Citing evidence ID: "' + key + '"' in result
    assert 'Citing evidence ID: "' + row.evidence_id + '"' in result


@pytest.mark.parametrize('format', ('ris', 'bibtex'))
def test_primary_bibliography_provenance_without_a_primary_membership(sources, format):
    row, load, _, _ = sources
    row = replace(row, references=row.references[1:])
    result = export_saved('library', 'topic', (row,), load, format=format)
    primary = result.split('TY  - GEN' if format == 'ris' else '@misc{')[1]
    assert 'Primary source 1 of 2' in primary
    assert 'Citing evidence ID: "' + row.evidence_id + '"' in primary
    assert 'Edition ID: "' + row.anchor.identity.edition_id + '"' in primary
    assert 'Revision ID: "' + row.anchor.identity.revision + '"' in primary
    assert row.anchor.identity.asset_sha256 in primary
    assert 'original-primary' not in result
    assert row.note not in result and row.anchor.quote not in result


def test_equal_quotations_from_different_editions_remain_separate(sources):
    row, load, pages, _ = sources
    identity = replace(row.anchor.identity, edition_id='different-edition', revision='different-revision')
    anchors = tuple(replace(anchor, identity=identity) for anchor in row.anchors)
    for anchor, original in zip(anchors, row.anchors):
        pages[anchor.identity, anchor.locator] = pages[original.identity, original.locator]
    origin = EvidenceReference('topic', 'different-original', 'e' * 64, anchors)
    row = replace(row, references=row.references + (origin,))
    records = list(csv.DictReader(StringIO(export_saved('library', 'topic', (row,), load, format='csv'))))
    assert len(records) == 6
    assert json.loads(records[0]['quotation_json']) == json.loads(records[4]['quotation_json'])
    assert json.loads(records[0]['edition_id_json']) != json.loads(records[4]['edition_id_json'])
    assert [record['source_group'] for record in records] == ['1', '1', '2', '2', '3', '3']


def test_partially_overlapping_reference_keeps_its_complete_original_span(sources):
    row, load, _, _ = sources
    origin = EvidenceReference('topic', 'one-page-original', 'e' * 64, row.anchors[:1])
    row = replace(row, references=row.references + (origin,))
    records = list(csv.DictReader(StringIO(export_saved('library', 'topic', (row,), load, format='csv'))))
    assert [record['source_group'] for record in records] == ['1', '1', '2', '2', '3']
    assert [record['source_slices'] for record in records] == ['2', '2', '2', '2', '1']
    assert json.loads(records[-1]['quotation_json']) == origin.anchors[0].quote
    assert json.loads(records[-1]['source_records_json'])[0]['evidence_id'] == origin.evidence


@pytest.mark.parametrize('format', ('csv', 'markdown'))
def test_source_membership_text_roundtrips_without_becoming_a_formula_or_markup(sources, format):
    row, load, _, _ = sources
    identity = '=SUM(1,2)\r\n```text\n[reference](https://example.invalid)'
    reference = replace(row.references[1], evidence=identity)
    result = export_saved('library', 'topic', (replace(row, references=(reference,)),), load, format=format)
    if format == 'csv':
        records = list(csv.DictReader(StringIO(result)))
        encoded = records[-1]['source_records_json']
        assert encoded.startswith('[')
        assert json.loads(encoded)[0]['evidence_id'] == identity
    else:
        encoded = re.findall(r'(?m)^(`{3,})text\n([^\n]*)\n\1$', result)
        assert identity in [json.loads(value) for _, value in encoded]
        assert identity not in result


@pytest.mark.parametrize('damage', ('type', 'empty', 'foreign-topic', 'self', 'duplicate',
                                  'foreign-workspace', 'noncontiguous', 'digest', 'metadata'))
def test_late_malformed_reference_fails_before_any_historical_read(sources, damage):
    row, load, _, calls = sources
    reference = row.references[1]
    references = row.references
    if damage == 'type':
        references = (object(),)
    elif damage == 'empty':
        references = (replace(reference, anchors=()),)
    elif damage == 'foreign-topic':
        references = (replace(reference, topic='another-topic'),)
    elif damage == 'self':
        references = (replace(reference, evidence=row.evidence_id),)
    elif damage == 'duplicate':
        references += (reference,)
    else:
        first, last = reference.anchors
        changes = {
            'foreign-workspace': dict(identity=replace(last.identity, workspace='private-library')),
            'noncontiguous': dict(locator=replace(last.locator, index=20)),
            'digest': dict(raw_sha256='invalid'),
            'metadata': dict(metadata=replace(last.metadata, title=None)),
        }[damage]
        references = (replace(reference, anchors=(first, replace(last, **changes))),)
    valid = replace(row, evidence_id='earlier-valid', references=())
    with pytest.raises(ValueError):
        export_saved('library', 'topic', (valid, replace(row, references=references)), load)
    assert calls == []


@pytest.mark.parametrize('format', FORMATS)
def test_late_secondary_drift_never_reaches_any_renderer(sources, monkeypatch, format):
    row, load, pages, _ = sources
    changed = row.references[1].anchors[-1]
    pages[changed.identity, changed.locator] += ' changed retained source'
    monkeypatch.setattr(anchored_export, 'export_topic',
                        lambda *a, **k: pytest.fail('A renderer received unauthenticated secondary text'))
    with pytest.raises(ValueError, match='digest|quotation'):
        export_saved('library', 'topic', (row,), load, format=format)


@pytest.mark.parametrize('failure', (InterruptedError, TimeoutError, KeyboardInterrupt))
def test_secondary_read_control_signal_aborts_before_rendering(sources, monkeypatch, failure):
    row, load, _, _ = sources
    signal = failure('secondary source read stopped')

    def guarded_load(identity, locator):
        if identity == row.references[1].anchors[0].identity:
            raise signal
        return load(identity, locator)

    monkeypatch.setattr(anchored_export, 'export_topic',
                        lambda *a, **k: pytest.fail('A stopped export reached a renderer'))
    with pytest.raises(failure) as raised:
        export_saved('library', 'topic', (row,), guarded_load)
    assert raised.value is signal


def exported_row(**changes):
    raw = 'Exact original.'
    row = Evidence('library', 'topic', 'comparison', 'edition', 'old', 'a' * 64,
                   sha256(raw.encode()).hexdigest(), 'physical_page', 1, None,
                   None, False, raw, 0, len(raw), raw, 'Title', 'Author', 'First', True)
    return replace(row, **changes)


@pytest.mark.parametrize('damage', ('missing-primary', 'incomplete', 'count-drift', 'no-membership',
                                  'repeated-member', 'private-source-note', 'membership-drift'))
def test_direct_renderer_cannot_accept_malformed_independent_source_groups(damage):
    primary = exported_row(source_count=2, source_references=(SourceReference('topic', 'first', 'b' * 64),))
    secondary = exported_row(source_index=2, source_count=2,
                             source_references=(SourceReference('topic', 'second', 'c' * 64),))
    rows = (primary, secondary)
    if damage == 'missing-primary':
        rows = (secondary,)
    elif damage == 'incomplete':
        rows = (primary,)
    elif damage == 'count-drift':
        rows = (primary, replace(secondary, source_count=3))
    elif damage == 'no-membership':
        rows = (primary, replace(secondary, source_references=()))
    elif damage == 'repeated-member':
        rows = (primary, replace(secondary, source_references=primary.source_references))
    elif damage == 'private-source-note':
        rows = (primary, replace(secondary, note='Private original note'))
    else:
        rows = (replace(primary, span_count=2), replace(primary, physical_index=2,
                span_index=2, span_count=2, source_references=secondary.source_references), secondary)
    with pytest.raises(ValueError):
        export_topic('library', 'topic', rows, format='html')


@pytest.fixture
def saved_library(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Source export regression')
    topic = app.create_topic(workspace, 'Saved comparison')
    ids = []
    for title, text, query in (
            ('First historical record', 'Primary railway record.', 'Primary railway'),
            ('Другий оригінал', 'Додаткове історичне свідчення.', 'Додаткове історичне')):
        app.add_text(workspace, title, text, authors=('Original author',))
        hit, = app.search(workspace, query)
        ids.append(app.save_hit(workspace, topic, hit.ref, hit.revision, 'Private original note'))
    with app.evidence_transaction(workspace) as store:
        originals = tuple(store.get_saved(topic, identity) for identity in ids)
        references = tuple(EvidenceReference(topic, row.evidence_id, row.checksum, row.anchors)
                           for row in originals)
        store.save(topic, 'comparison-note', originals[0].anchors,
                   'The selected research commentary.', references=references)
    app.set_evidence_tags(workspace, topic, 'comparison-note', ('Only this note',))
    return app, workspace, topic, originals


@pytest.mark.parametrize('format', FORMATS)
def test_real_saved_references_survive_topic_export_reopen_and_backup(saved_library, tmp_path, format):
    app, workspace, topic, originals = saved_library
    app.update_metadata(workspace, originals[1].anchor.identity.edition_id, title='Changed current title')
    before = app.export_topic(workspace, topic, format=format)
    if format == 'csv':
        rows = [row for row in csv.DictReader(StringIO(before))
                if json.loads(row['evidence_id_json']) == 'comparison-note']
        assert [json.loads(row['quotation_json']) for row in rows] == [row.anchor.quote for row in originals]
        assert [json.loads(row['source_records_json'])[0]['evidence_id'] for row in rows] == [
            row.evidence_id for row in originals]
    elif format in ('docx', 'html'):
        quotes, notes, text = document_parts(before, format)
        assert quotes.count(originals[1].anchor.quote) == 2
        assert notes.count('The selected research commentary.') == 1
        assert 'Changed current title' not in text
    elif format not in ('ris', 'bibtex'):
        assert before.count(json.dumps(originals[1].anchor.quote, ensure_ascii=False)) == 2
    else:
        assert before.count('TY  - GEN' if format == 'ris' else '@misc{') == 4
    reopened = LibraryApp(app.root)
    assert reopened.export_topic(workspace, topic, format=format) == before
    backup = tmp_path / 'backup'
    checksum = reopened.backup(backup)
    restored = LibraryApp(restore_backup(backup, tmp_path / 'restored', checksum))
    assert restored.export_topic(workspace, topic, format=format) == before


@pytest.mark.parametrize('format', ('text', 'markdown'))
def test_filtered_outline_retains_secondary_original_without_exporting_its_private_note(saved_library, format):
    app, workspace, topic, originals = saved_library
    result = export_topic_outline(app, workspace, topic, format=format, tag_filter='Only this note')
    for original in originals:
        assert result.count(json.dumps(original.anchor.quote, ensure_ascii=False)) == 1
        assert original.evidence_id in result and original.checksum in result
    assert 'Private original note' not in result
    assert result.count('The selected research commentary.') == 1
    assert 'Referenced source 2 of 2' in result


def test_application_hierarchical_outline_uses_the_same_independent_source_export(saved_library):
    app, workspace, topic, originals = saved_library
    result = app.export_outline(workspace, topic)
    assert result.count(json.dumps(originals[1].anchor.quote, ensure_ascii=False)) == 2
    assert ', referenced source 2 of 2**' in result
