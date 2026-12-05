"""Independent source-route qualification of mixed corpus recovery above 500 editions.

No production changes, monkeypatches, network, synthetic catalog row injection or
relaxation of the legacy search ceiling. All files are newly authored fixtures.
"""
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
from statistics import median
from time import monotonic

from docx import Document
from reportlab.pdfgen.canvas import Canvas
import pytest

from carr_library.application import LibraryApp
from carr_library.library_backup import restore_backup, verify_backup
from tests.e2e.test_epub_import import write_epub


QUERY = 'RestorationEvidence'
SOURCE_SHA = '5e7d57179bb034206fc2fef14c4e3b676940ac79'


def emit(phase, **data):
    value = {'phase': phase, **data}
    print(json.dumps(value, ensure_ascii=False, sort_keys=True), flush=True)
    destination = os.environ.get('RES_SEARCH_BACKUP_REPORT')
    if destination:
        root = Path(destination)
        root.mkdir(parents=True, exist_ok=True)
        (root / f'{phase}.json').write_text(
            json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True), encoding='utf-8')


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def inventory(root):
    return {str(path.relative_to(root)): digest(path)
            for path in sorted(root.rglob('*')) if path.is_file()}


def author_corpus(folder):
    folder.mkdir()
    rows = []
    for kind, count in (('txt', 496), ('pdf', 8), ('docx', 8), ('epub', 8)):
        for number in range(count):
            marker = f'restoremarker{kind}{number:04d}'
            path = folder / f'{kind}-{number:04d}-Ґанок-ž.{kind}'
            text = f'{marker} {QUERY}. Synthetic independent original {number}.'
            if kind == 'txt':
                path.write_text(text + ' Незмінний оригінал.\n', encoding='utf-8')
            elif kind == 'docx':
                document = Document()
                document.add_paragraph(text + ' Незмінний оригінал.')
                document.save(path)
            elif kind == 'pdf':
                canvas = Canvas(str(path), invariant=1)
                canvas.drawString(40, 700, text)
                canvas.save()
            else:
                write_epub(path, first_text=text)
            rows.append({'path': path, 'kind': kind, 'marker': marker,
                         'asset': digest(path), 'edition': sha256(path.name.encode()).hexdigest()[:32]})
    assert len(rows) == len({row['asset'] for row in rows}) == 520
    return rows


def collect(app, workspace, expected, *, collection=None):
    token, previous_tokens, observed, timings = None, set(), {}, []
    while True:
        started = monotonic()
        page = app.search_page(workspace, QUERY, collection=collection, cursor=token,
                               limit=29, page_budget=43)
        timings.append(monotonic() - started)
        assert page.scope_editions == len(expected)
        assert page.scanned_segments <= 43 and len(page.results) <= 29
        for hit in page.results:
            assert hit.edition_id not in observed
            row = expected[hit.edition_id]
            assert hit.workspace == workspace and hit.revision == row['revision']
            assert hit.quote == QUERY and hit.verified is (row['kind'] == 'txt')
            assert row['marker'] in app.preview(workspace, hit.ref, hit.revision)
            assert digest(app.assets.resolve(row['asset'])) == row['asset']
            if row['kind'] == 'txt':
                assert app.copy(workspace, hit.ref, hit.revision, 'quote') == QUERY
            else:
                with pytest.raises(ValueError, match='unverified'):
                    app.copy(workspace, hit.ref, hit.revision, 'quote')
            observed[hit.edition_id] = (hit.revision, hit.page, hit.quote, hit.verified)
        if page.complete:
            assert page.next_cursor is None
            break
        assert page.next_cursor not in previous_tokens
        previous_tokens.add(page.next_cursor)
        assert len(previous_tokens) < 100
        token = page.next_cursor
    assert set(observed) == set(expected)
    ordered = sorted(timings)
    return observed, {'pages': len(timings), 'results': len(observed),
                      'page_seconds': timings, 'p50_seconds': median(ordered),
                      'p95_seconds': ordered[(95 * len(ordered) + 99) // 100 - 1]}


def test_full_mixed_backup_restores_every_source_and_saved_exact_evidence(tmp_path):
    started = monotonic()
    materials = tmp_path / 'Матеріали-č'
    rows = author_corpus(materials)
    inputs_before = inventory(materials)
    app = LibraryApp(tmp_path / 'Бібліотека-ľ')
    workspace = app.create_workspace('Основна бібліотека')
    foreign = app.create_workspace('Other authority')
    collection = app.create_collection(workspace, 'Mixed complete collection')
    foreign_collection = app.create_collection(foreign, 'Independent mixed collection')
    topic = app.create_topic(workspace, 'Immutable evidence after restore')
    expected, foreign_expected = {}, {}

    def publish(scope, selected, target_collection, destination):
        for number, row in enumerate(selected, 1):
            result = app.import_file(scope, row['path'], title=row['marker'],
                authors=('Synthetic independent author',), language='uk',
                collections=(target_collection,), edition_id=row['edition'])
            assert result['state'] == 'complete', result
            assert result['verified'] is (row['kind'] == 'txt')
            if row['kind'] != 'txt':
                assert result['isolated'] is True
            destination[row['edition']] = {**row, 'revision': result['id']}
            if number % 100 == 0:
                print(f'IMPORTED {number}/{len(selected)}', flush=True)

    publish(workspace, rows, collection, expected)
    publish(foreign, [next(row for row in rows if row['kind'] == kind)
                     for kind in ('txt', 'pdf', 'docx', 'epub')], foreign_collection, foreign_expected)
    assert len(expected) == 520 and len(foreign_expected) == 4
    assert {row['revision'] for row in expected.values()}.isdisjoint(
        row['revision'] for row in foreign_expected.values())
    emit('import', status='PASS', source_sha=SOURCE_SHA, editions=524, unique_assets=520,
         formats=dict(Counter(row['kind'] for row in rows)),
         actual_isolated_document_imports=27, actual_inline_txt_imports=497,
         elapsed_seconds=monotonic()-started)

    original_hits, original_metrics = collect(app, workspace, expected, collection=collection)
    emit('source-search', status='PASS', **original_metrics)
    saved = []
    for row in (rows[0], rows[248], rows[495]):
        hit, = app.search(workspace, row['marker'], edition_id=row['edition'])
        evidence = app.save_hit(workspace, topic, hit.ref, hit.revision,
                                note='Independent note: not part of the quoted original.')
        saved.append(evidence)
    evidence_before = tuple(asdict(item) for item in app.evidence(workspace, topic))
    assert len(evidence_before) == 3
    query = app.save_query(workspace, topic, 'Saved exact research query', 'Independent', field='note')
    query_before = tuple(asdict(item) for item in app.run_query(workspace, topic, query))
    assert len(query_before) == 3
    assert inventory(materials) == inputs_before

    backup = tmp_path / 'Checked-backup-ž'
    backup_started = monotonic()
    manifest_digest = app.backup(backup)
    manifest = verify_backup(backup, manifest_digest)
    assert len(manifest['assets']) == 520
    backup_before = inventory(backup)
    emit('backup', status='PASS', manifest_sha256=manifest_digest, assets=520,
         bytes=sum(p.stat().st_size for p in backup.rglob('*') if p.is_file()),
         elapsed_seconds=monotonic()-backup_started)

    # Physically remove only this test's newly authored roots. Restored reading
    # must work using the backup and retained bytes without the original roots.
    shutil.rmtree(app.root)
    shutil.rmtree(materials)
    assert not app.root.exists() and not materials.exists()
    target = tmp_path / 'Відновлено-č'
    restore_started = monotonic()
    restored_root = restore_backup(backup, target, manifest_digest)
    restored = LibraryApp(restored_root)
    assert inventory(backup) == backup_before
    assert tuple(asdict(item) for item in restored.evidence(workspace, topic)) == evidence_before
    assert tuple(asdict(item) for item in restored.run_query(workspace, topic, query)) == query_before
    with restored.read(workspace) as db:
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
        assert db.execute('SELECT count(*) FROM catalog_edition').fetchone()[0] == 524
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 524
    emit('restore', status='PASS', original_library_removed=True, original_inputs_removed=True,
         backup_unchanged=True, saved_evidence=3, saved_query_results=3,
         elapsed_seconds=monotonic()-restore_started)

    restored_hits, restored_metrics = collect(restored, workspace, expected, collection=collection)
    assert restored_hits == original_hits
    emit('restored-collection-search', status='PASS', **restored_metrics)
    all_hits, all_metrics = collect(restored, workspace, expected)
    assert all_hits == original_hits
    emit('restored-library-search', status='PASS', **all_metrics)
    foreign_hits, foreign_metrics = collect(restored, foreign, foreign_expected,
                                            collection=foreign_collection)
    assert len(foreign_hits) == 4
    with pytest.raises(ValueError, match='at most 500 editions'):
        restored.search(workspace, QUERY, collection=collection)
    emit('complete', status='PASS', source_sha=SOURCE_SHA, exact_restored_results=520,
         separate_scope_results=4, saved_immutable_evidence=3,
         source_to_backup_to_restored_identity_equal=True,
         legacy_scope_guard_preserved=True, elapsed_seconds=monotonic()-started,
         limits=['Source services; not installed application or NVDA',
                 'Synthetic public fixtures; no real corpus or model quality claim',
                 'TXT quotations verified; nontext remain explicitly unverified'])

