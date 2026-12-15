import csv
import io
import json
import tempfile
from pathlib import Path
from carr_library.application import LibraryApp
from carr_library.research.span_snapshot import EvidenceReference
from carr_library.research.topic_literature_matrix import build_literature_matrix

with tempfile.TemporaryDirectory(prefix='research-matrix-probe-') as temporary:
    app = LibraryApp(Path(temporary) / 'library')
    workspace = app.create_workspace('Source matrix regression')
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
    matrix = build_literature_matrix(app, workspace, topic, tag_filter='Only this note')
    actual_sources = [row.edition_id for row in matrix.sources]
    expected_sources = [row.anchor.identity.edition_id for row in originals]
    review = list(csv.DictReader(io.StringIO(app.export_review_matrix(workspace))))
    actual_quotes = [json.loads(row['quotation_json']) for row in review
                     if json.loads(row['evidence_id_json']) == 'comparison-note']
    expected_quotes = [row.anchor.quote for row in originals]
    print(json.dumps(dict(expected_sources=expected_sources, actual_sources=actual_sources,
        expected_review_quotes=expected_quotes, actual_review_quotes=actual_quotes), ensure_ascii=False))
    assert actual_sources == expected_sources and actual_quotes == expected_quotes, 'Matrix dropped independently cited originals'
