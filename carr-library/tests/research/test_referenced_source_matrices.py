"""Real saved-note projections retain every cited source and the citing identity."""
import csv
from io import StringIO
import json
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.citations.anchors import Locator, make_anchor
from carr_library.library_backup import restore_backup
from carr_library.research import review_matrix, topic_literature_matrix as matrix
from carr_library.research.span_snapshot import EvidenceReference
from carr_library.ui.literature_matrix import evidence_text, theme_summary, visible_sources


def rows(text):
    return list(csv.DictReader(StringIO(text)))


def value(row, field):
    return json.loads(row[field + '_json'])


@pytest.fixture
def research(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Source comparison')
    topic = app.create_topic(workspace, 'Selected research')
    collections = tuple(app.create_collection(workspace, name) for name in ('Primary collection', 'Secondary collection'))
    originals = []
    for number, (title, raw, query) in enumerate((
            ('Historical primary', 'Primary railway record.\r\nFirst segment.\fPrimary continuation.', 'Primary railway'),
            ('Історичний архів', 'Свідчення українського архіву.\r\nПерший сегмент.\fДруга частина джерела.', 'Свідчення'))):
        app.add_text(workspace, title, raw, authors=('Original author',),
                     edition_id=f'edition-{number}', collections=(collections[number],))
        hit, = app.search(workspace, query)
        with app.read(workspace) as db:
            selected, _, _ = app._anchor(db, workspace, hit.ref, hit.revision)
        anchors = tuple(make_anchor(selected.identity, Locator('logical_segment', position),
            text, 0, len(text), selected.metadata, text_verified=True)
            for position, text in enumerate(raw.split('\f'), 1))
        with app.evidence_transaction(workspace) as store:
            identity = ('01-primary', '02-secondary')[number]
            store.save(topic, identity, anchors, 'PRIVATE ORIGINAL NOTE ' + str(number))
            originals.append(store.get_saved(topic, identity))
        app.set_evidence_tags(workspace, topic, identity, ('PRIVATE SOURCE TAG',))
    references = tuple(EvidenceReference(topic, item.evidence_id, item.checksum, item.anchors)
                       for item in originals)
    citing = 'zz-comparison'
    note = 'Selected research interpretation.'
    with app.evidence_transaction(workspace) as store:
        store.save(topic, citing, originals[0].anchors, note, references=references)
        saved = store.get_saved(topic, citing)
    app.set_evidence_tags(workspace, topic, citing, ('Only comparison', 'Research'))
    foreign = app.create_workspace('Private separate library')
    foreign_topic = app.create_topic(foreign, 'Private research')
    app.add_text(foreign, 'PRIVATE FOREIGN TITLE', 'Primary railway foreign record.')
    hit, = app.search(foreign, 'Primary railway')
    app.save_hit(foreign, foreign_topic, hit.ref, hit.revision, 'PRIVATE FOREIGN NOTE')
    return SimpleNamespace(app=app, workspace=workspace, topic=topic, collections=collections,
        originals=tuple(originals), references=references, citing=citing, saved=saved, note=note)


def overview(research):
    return matrix.build_literature_matrix(research.app, research.workspace, research.topic,
                                          tag_filter='Only comparison')


def review_rows(research, collection=None):
    return [row for row in rows(research.app.export_review_matrix(research.workspace, collection=collection))
            if value(row, 'evidence_id') == research.citing]


def test_each_source_projection_keeps_primary_span_real_note_identity_and_its_own_quotations(research):
    result = overview(research)
    assert len(result.sources) == 2 and len(result.sections[0].evidence) == 1
    primary = result.sections[0].evidence[0]
    assert primary.anchors == research.saved.anchors and primary.references == research.references
    assert primary.source_spans == ()
    for source, original in zip(result.sources, research.originals):
        assert source.edition_id == original.anchor.identity.edition_id
        assert source.revision_id == original.anchor.identity.revision
        assert source.evidence_count == 1 and source.theme_counts == (('Only comparison', 1), ('Research', 1))
        item, = source.evidence
        assert (item.topic_id, item.evidence_id) == (research.topic, research.citing)
        assert item.anchors == research.saved.anchors
        assert item.references == research.references
        assert item.quotes == tuple(anchor.quote for anchor in original.anchors)
        assert item.note == research.note and item.tags == ('Only comparison', 'Research')
        shown = evidence_text(source, item)
        assert all(anchor.quote in shown for anchor in original.anchors)
        assert original.anchor.metadata.title in shown
        assert 'PRIVATE' not in shown


@pytest.mark.parametrize('format', ('csv', 'markdown'))
def test_filtered_source_exports_include_all_originals_without_their_private_notes(research, format):
    result = matrix.export_matrix(research.app, research.workspace, research.topic,
                                  tag_filter='Only comparison', format=format)
    assert 'PRIVATE' not in result
    if format == 'csv':
        exported = rows(result)
        assert len(exported) == 2
        for index, (row, original) in enumerate(zip(exported, research.originals), 1):
            assert value(row, 'evidence_ids') == [[research.topic, research.citing]]
            assert value(row, 'quotation_slices') == [[anchor.quote for anchor in original.anchors]]
            assert value(row, 'research_notes') == [research.note]
            groups, = value(row, 'source_groups')
            group, = groups
            assert (group['source_group'], group['source_groups']) == (index, 2)
            assert group['quotation_indices'] == [1, 2]
            assert group['source_records'] == [dict(topic_id=research.topic,
                evidence_id=original.evidence_id, checksum=original.checksum)]
    else:
        assert 'Primary source 1 of 2' in result and 'Referenced source 2 of 2' in result
        for original in research.originals:
            for anchor in original.anchors:
                assert result.count(json.dumps(anchor.quote, ensure_ascii=False)) == 1
            assert original.evidence_id in result and original.checksum in result
        assert result.count(research.note) == 2  # one citing note in each real source row


def test_review_csv_keeps_independent_span_positions_and_citing_note(research):
    result = review_rows(research)
    assert len(result) == 4
    assert [row['source_group'] for row in result] == ['1', '1', '2', '2']
    assert [row['source_slice'] for row in result] == ['1', '2', '1', '2']
    assert [row['source_slices'] for row in result] == ['2'] * 4
    assert [value(row, 'quotation') for row in result] == [
        anchor.quote for original in research.originals for anchor in original.anchors]
    for row in result:
        assert value(row, 'research_note') == research.note
        assert value(row, 'tags') == ['Only comparison', 'Research']
        assert 'PRIVATE' not in str(row)


@pytest.mark.parametrize('source_index', (0, 1))
def test_collection_filters_each_cited_source_after_full_authentication(research, source_index):
    original = research.originals[source_index]
    result = review_rows(research, research.collections[source_index])
    assert len(result) == 2
    assert all(value(row, 'edition_id') == original.anchor.identity.edition_id for row in result)
    assert all(row['source_group'] == str(source_index + 1) and row['source_groups'] == '2' for row in result)
    assert [value(row, 'quotation') for row in result] == [anchor.quote for anchor in original.anchors]
    with research.app.catalog_transaction(research.workspace) as catalog:
        catalog.remove(research.collections[source_index], original.anchor.identity.edition_id)
    assert review_rows(research, research.collections[source_index]) == []


def test_repeated_full_reference_retains_memberships_without_inflating_evidence_counts(research):
    new_identity = research.citing + '-with-alias'
    with research.app.evidence_transaction(research.workspace) as store:
        store.save(research.topic, 'primary-alias', research.originals[0].anchors, 'PRIVATE ALIAS NOTE')
        alias = store.get_saved(research.topic, 'primary-alias')
        refs = research.references + (EvidenceReference(research.topic, alias.evidence_id, alias.checksum, alias.anchors),)
        store.save(research.topic, new_identity, research.saved.anchors, research.note, references=refs)
    research.app.set_evidence_tags(research.workspace, research.topic, research.citing, ())
    research.app.set_evidence_tags(research.workspace, research.topic, new_identity, ('Only comparison', 'Research'))
    research.citing = new_identity
    result = overview(research)
    assert [source.evidence_count for source in result.sources] == [1, 1]
    primary, = result.sources[0].evidence
    assert len(primary.source_spans) == 1
    assert [ref.evidence_id for ref in primary.source_spans[0].references] == ['01-primary', 'primary-alias']
    assert primary.quotes == tuple(anchor.quote for anchor in research.saved.anchors)
    assert len(review_rows(research)) == 4


def test_equal_evidence_ids_under_distinct_topics_retain_separate_notes_tags_and_memberships(research):
    app, workspace = research.app, research.workspace
    child = app.create_topic(workspace, 'Related study', parent=research.topic)
    with app.evidence_transaction(workspace) as store:
        refs = []
        for original in research.originals:
            store.save(child, original.evidence_id, original.anchors, 'PRIVATE CHILD SOURCE')
            saved = store.get_saved(child, original.evidence_id)
            refs.append(EvidenceReference(child, saved.evidence_id, saved.checksum, saved.anchors))
        store.save(child, research.citing, research.saved.anchors, 'Child note', references=tuple(refs))
    app.set_evidence_tags(workspace, child, research.citing, ('Only comparison', 'Child tag'))
    result = matrix.build_literature_matrix(app, workspace, research.topic,
                                            include_descendants=True, tag_filter='Only comparison')
    assert len(result.sources) == 2
    for source in result.sources:
        assert [(item.topic_id, item.evidence_id, item.note) for item in source.evidence] == [
            (research.topic, research.citing, research.note), (child, research.citing, 'Child note')]
        assert all(ref.topic_id == item.topic_id for item in source.evidence
                   for span in item.source_spans for ref in span.references)
    assert 'Only comparison: 2 source versions; 2 evidence items.' in theme_summary(visible_sources(result))
    assert [[item.topic_id for item in items]
            for _, items in visible_sources(result, tag_filter='Child tag')] == [[child], [child]]
    assert [[item.topic_id for item in items]
            for _, items in visible_sources(result, include_descendants=False)] == [[research.topic], [research.topic]]
    exported = review_rows(research)
    assert len(exported) == 8
    for row in exported:
        scope = value(row, 'topic_id')
        assert value(row, 'research_note') == (research.note if scope == research.topic else 'Child note')
        assert {ref['topic_id'] for ref in value(row, 'source_records')} == {scope}
        assert 'PRIVATE' not in str(row)


def test_distinct_spans_in_one_source_keep_boundaries_and_count_the_citing_note_once(research):
    new_identity = research.citing + '-with-overlap'
    with research.app.evidence_transaction(research.workspace) as store:
        store.save(research.topic, 'one-page-original', research.originals[0].anchors[:1], 'PRIVATE SHORT NOTE')
        single = store.get_saved(research.topic, 'one-page-original')
        refs = research.references + (EvidenceReference(research.topic, single.evidence_id, single.checksum, single.anchors),)
        store.save(research.topic, new_identity, research.saved.anchors, research.note, references=refs)
    research.app.set_evidence_tags(research.workspace, research.topic, research.citing, ())
    research.app.set_evidence_tags(research.workspace, research.topic, new_identity, ('Only comparison', 'Research'))
    research.citing = new_identity
    result = overview(research)
    primary = next(source for source in result.sources if source.edition_id == research.saved.anchor.identity.edition_id)
    assert primary.evidence_count == 1
    item, = primary.evidence
    assert item.anchors == research.saved.anchors
    assert [span.index for span in item.source_spans] == [1, 3]
    assert [len(span.anchors) for span in item.source_spans] == [2, 1]
    assert item.quotes == tuple(anchor.quote for anchor in research.saved.anchors) + (single.anchor.quote,)
    exported = rows(matrix.export_matrix(research.app, research.workspace, research.topic,
                                         tag_filter='Only comparison', format='csv'))
    groups, = value(next(row for row in exported if value(row, 'edition_id') == primary.edition_id), 'source_groups')
    assert [group['quotation_indices'] for group in groups] == [[1, 2], [3]]
    assert len(review_rows(research)) == 5


@pytest.mark.parametrize('route', ('overview', 'topic-csv', 'review-csv'))
def test_changed_secondary_original_blocks_every_matrix_even_when_primary_matches(research, route):
    secondary = research.originals[1].anchor.identity
    research.app.assets.resolve(secondary.asset_sha256).write_bytes(b'changed retained original')
    with pytest.raises(ValueError):
        if route == 'overview':
            overview(research)
        elif route == 'topic-csv':
            matrix.export_matrix(research.app, research.workspace, research.topic,
                                  tag_filter='Only comparison', format='csv')
        else:
            research.app.export_review_matrix(research.workspace, collection=research.collections[0])


def test_secondary_projection_obeys_existing_source_limit(research, monkeypatch):
    monkeypatch.setattr(matrix, 'MAX_SOURCES', 1)
    with pytest.raises(ValueError, match='Too many source revisions'):
        overview(research)


def test_secondary_collection_obeys_existing_slice_limit(research, monkeypatch):
    monkeypatch.setattr(review_matrix, 'MAX_SOURCE_SLICES', 3)
    with pytest.raises(ValueError, match='Too many source slices'):
        review_rows(research, research.collections[1])


def test_late_references_charge_all_extended_csv_fields_to_the_exact_byte_limit(research, monkeypatch):
    result = research.app.export_review_matrix(research.workspace)
    size = len(result.encode('utf-8'))
    monkeypatch.setattr(review_matrix, 'MAX_BYTES', size)
    assert research.app.export_review_matrix(research.workspace) == result
    monkeypatch.setattr(review_matrix, 'MAX_BYTES', size - 1)
    with pytest.raises(ValueError, match='too large'):
        research.app.export_review_matrix(research.workspace)


def test_cancellation_during_final_csv_assembly_returns_no_partial_report(research, monkeypatch):
    cancelled = False
    write = review_matrix._BoundedOutput.write

    def stop_after_header(output, text):
        nonlocal cancelled
        result = write(output, text)
        cancelled = True
        return result

    monkeypatch.setattr(review_matrix._BoundedOutput, 'write', stop_after_header)
    with pytest.raises(TimeoutError, match='cancelled'):
        research.app.export_review_matrix(research.workspace, cancelled=lambda: cancelled)


def test_source_projections_history_and_exports_survive_reopen_and_backup(research, tmp_path):
    before = overview(research)
    review = research.app.export_review_matrix(research.workspace)
    topic = matrix.export_matrix(research.app, research.workspace, research.topic,
                                  tag_filter='Only comparison', format='csv')
    research.app.update_metadata(research.workspace, research.originals[1].anchor.identity.edition_id,
                                  title='Changed current title')
    research.app = LibraryApp(research.app.root)
    assert overview(research) == before
    assert research.app.export_review_matrix(research.workspace) == review
    backup = tmp_path / 'backup'
    checksum = research.app.backup(backup)
    research.app = LibraryApp(restore_backup(backup, tmp_path / 'restored', checksum))
    assert overview(research) == before
    assert research.app.export_review_matrix(research.workspace) == review
    assert matrix.export_matrix(research.app, research.workspace, research.topic,
                                tag_filter='Only comparison', format='csv') == topic
