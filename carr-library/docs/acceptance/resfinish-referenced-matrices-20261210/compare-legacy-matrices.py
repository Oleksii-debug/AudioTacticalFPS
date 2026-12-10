"""Compare both matrix serializers on one unchanged, unreferenced SQLite library."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from carr_library.application import LibraryApp
from carr_library.citations.anchors import Locator, make_anchor
from carr_library.research import review_matrix, topic_literature_matrix


def baseline(name, scratch):
    module_name = 'carr_library.research._before_' + name
    path = scratch / (name + '.py')
    blob = 'carr-library/src/carr_library/research/' + path.name
    path.write_bytes(subprocess.check_output(['git', 'show', sys.argv[1] + ':' + blob]))
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


destination = Path(sys.argv[2]).resolve()
destination.mkdir(parents=True, exist_ok=True)
manifest = {}
with tempfile.TemporaryDirectory(prefix='matrix-export-control-') as stage:
    scratch = Path(stage)
    before_review = baseline('review_matrix', scratch)
    before_topic = baseline('topic_literature_matrix', scratch)
    app = LibraryApp(scratch / 'library')
    workspace = app.create_workspace('Independent legacy data')
    topic = app.create_topic(workspace, 'Джерела / Порівняння')
    collection = app.create_collection(workspace, 'Архів')
    for count, query in enumerate(('First', 'Друге'), 1):
        parts = (query + ' record, with quotation "marks" and | pipes.\r\n=SUM(1,2)', 'Друга частина.')
        parts = parts[:count]
        app.add_text(workspace, query + ' historical title', '\f'.join(parts),
                     authors=('Історик',), collections=(collection,))
        hit, = app.search(workspace, query)
        with app.read(workspace) as db:
            selected, _, _ = app._anchor(db, workspace, hit.ref, hit.revision)
        anchors = tuple(make_anchor(selected.identity, Locator('logical_segment', position),
            raw, 0, len(raw), selected.metadata, text_verified=True)
            for position, raw in enumerate(parts, 1))
        with app.evidence_transaction(workspace) as store:
            store.save(topic, 'example-' + str(count), anchors, '=SUM(2,3)\r\nОкрема нотатка')
        app.set_evidence_tags(workspace, topic, 'example-' + str(count), ('Both', query))
    for version, review, matrix in (('before', before_review, before_topic),
                                    ('after', review_matrix, topic_literature_matrix)):
        output = {}
        for label, selected in (('all', None), ('collection', collection)):
            with app.read(workspace) as db:
                load, metadata, _ = app._loaders(db, workspace)
                output['review-' + label + '.csv'] = review.export_review_matrix(
                    db, workspace, load, metadata, collection=selected)
        for label, tag in (('all', None), ('one', 'First'), ('empty', 'Absent')):
            for kind in ('csv', 'markdown'):
                output['topic-' + label + '.' + kind] = matrix.export_matrix(
                    app, workspace, topic, tag_filter=tag, format=kind)
        for name, text in output.items():
            data = text.encode('utf-8')
            (destination / (version + '-' + name)).write_bytes(data)
            if version == 'after':
                assert data == (destination / ('before-' + name)).read_bytes(), name
                manifest[name] = dict(bytes=len(data), sha256=sha256(data).hexdigest())
print(json.dumps(manifest, sort_keys=True, indent=2))
