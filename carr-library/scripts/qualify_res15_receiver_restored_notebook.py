"""Receiver source route: restore all 520 originals and the authenticated notebook.

Derived from accepted #2440 probe (blob b6f60cb010e9f13a8a06c7e4666339b57fb4b16a).
Retains its original assertions except the obsolete complete-literal 500-edition
guard, replaced by the current admitted literal route and unchanged ranked guard.
No production changes, monkeypatches, model/network calls or direct row injection.
"""
from collections import Counter
import csv
import io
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
from carr_library.research.export_file import capture_export_destination, write_export
from tests.e2e.test_epub_import import write_epub


QUERY = 'RestorationEvidence'
SOURCE_SHA = '688ebcd003cda00c590a26b47884735623ffdd33'
NOTE = 'Independent note: not part of the quoted original.'
TAG = 'Restored exact evidence'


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


def peak_self_rss_bytes():
    """Peak working set of this test process only; excludes child processes."""
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD)] + [
                (name, ctypes.c_size_t) for name in (
                    'PeakWorkingSetSize', 'WorkingSetSize', 'QuotaPeakPagedPoolUsage',
                    'QuotaPagedPoolUsage', 'QuotaPeakNonPagedPoolUsage',
                    'QuotaNonPagedPoolUsage', 'PagefileUsage', 'PeakPagefileUsage')]

        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        query = ctypes.WinDLL('psapi', use_last_error=True).GetProcessMemoryInfo
        query.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        query.restype = wintypes.BOOL
        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        if not query(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            raise ctypes.WinError(ctypes.get_last_error())
        return int(counters.PeakWorkingSetSize)
    import resource
    import sys
    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(value if sys.platform == 'darwin' else value * 1024)


def notebook_and_exports(app, workspace, foreign, topic, expected, directory):
    """Use ordinary application and export services, then independently read files."""
    rows = {row.evidence_id: row for row in app.evidence(workspace, topic)}
    assert rows == expected and len(rows) == 3
    result = app.search_notebook(workspace, 'Independent', field='note', tag=TAG)
    assert result.total_matches == result.evidence_scanned == 3 and not result.truncated
    assert {hit.evidence.evidence_id for hit in result.hits} == set(rows)
    assert app.search_notebook(workspace, 'Independent', field='quote').total_matches == 0
    assert app.search_notebook(foreign, 'Independent', field='note').total_matches == 0
    for hit in result.hits:
        item = rows[hit.evidence.evidence_id]
        reopened = app.get_notebook_hit(workspace, topic, item.evidence_id)
        assert hit.evidence == reopened.evidence == item
        assert item.note == NOTE and item.anchor.quote != NOTE
        assert hit.tags == reopened.tags == (TAG,)
        assert hit.topic_path == reopened.topic_path == ('Immutable evidence after restore',)
        assert hit.matched_fields == ('note',) and not hit.archived
    directory.mkdir()
    exported = {}
    for fmt in ('text', 'markdown', 'csv', 'ris', 'bibtex'):
        payload = app.export_topic(workspace, topic, format=fmt)
        target = directory / ('Докази-č.' + fmt)
        approval = capture_export_destination(target, private_root=app.root)
        receipt = write_export(target, payload, private_root=app.root, approval=approval)
        assert receipt.path == target.absolute()
        content = target.read_bytes()
        assert content == payload.encode('utf-8')
        text = content.decode('utf-8')
        if fmt == 'csv':
            decoded = list(csv.DictReader(io.StringIO(text)))
            assert len(decoded) == 3
            assert {json.loads(rec['evidence_id_json']) for rec in decoded} == set(rows)
            for rec in decoded:
                item = rows[json.loads(rec['evidence_id_json'])]
                anchor = item.anchor
                for field, value in (
                    ('workspace_id_json', workspace), ('topic_id_json', topic),
                    ('edition_id_json', anchor.identity.edition_id),
                    ('revision_id_json', anchor.identity.revision),
                    ('asset_sha256_json', anchor.identity.asset_sha256),
                    ('raw_text_sha256_json', anchor.raw_sha256),
                    ('quotation_json', anchor.quote), ('research_note_json', NOTE)):
                    assert json.loads(rec[field]) == value
                assert int(rec['start']) == anchor.start and int(rec['end']) == anchor.end
        elif fmt in ('ris', 'bibtex'):
            assert NOTE not in text
            if fmt == 'ris':
                assert {line[6:] for line in text.splitlines() if line.startswith('ID  - ')} == set(rows)
            else:
                assert text.count('@misc{') == 3
        else:
            assert text.count(json.dumps(NOTE, ensure_ascii=False)) == 3
            assert all(json.dumps(item.anchor.quote, ensure_ascii=False) in text for item in rows.values())
        exported[fmt] = sha256(content).hexdigest()
    return exported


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
        assert hit.verified and hit.quote == row['marker']
        evidence = app.save_hit(workspace, topic, hit.ref, hit.revision, note=NOTE)
        app.set_evidence_tags(workspace, topic, evidence, (TAG,))
        saved.append(evidence)
    evidence_before = tuple(asdict(item) for item in app.evidence(workspace, topic))
    assert len(evidence_before) == 3
    query = app.save_query(workspace, topic, 'Saved exact research query', 'Independent', field='note')
    query_before = tuple(asdict(item) for item in app.run_query(workspace, topic, query))
    assert len(query_before) == 3
    expected_notes = {item.evidence_id: item for item in app.evidence(workspace, topic)}
    assert set(expected_notes) == set(saved)
    exported_before = notebook_and_exports(app, workspace, foreign, topic,
                                         expected_notes, tmp_path / 'Exports-before')
    emit('notebook-before', status='PASS', notes=3, exact_exports=exported_before)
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
    # New complete literal path is required for >500, with the old ranked
    # guard retained. Do not select by edition ID: the full catalog is searched.
    for row in (rows[0], rows[248], rows[495]):
        for mode in ('phrase', 'word', 'terms', 'advanced'):
            query_text = row['marker']
            if mode == 'terms':
                query_text += ' ' + QUERY
            elif mode == 'advanced':
                query_text += ' AND ' + QUERY
            hit, = restored.search(workspace, query_text, collection=collection, mode=mode)
            assert hit.edition_id == row['edition'] and hit.revision == expected[row['edition']]['revision']
            assert hit.verified
            assert row['marker'] in restored.preview(workspace, hit.ref, hit.revision)
    for mode in ('thematic', 'semantic'):
        with pytest.raises(ValueError, match='at most 500 editions'):
            restored.search(workspace, QUERY, collection=collection, mode=mode)
    # Reopen through the actual library service, not an in-memory copy.
    reopened = LibraryApp(restored_root)
    assert tuple(asdict(item) for item in reopened.evidence(workspace, topic)) == evidence_before
    assert tuple(asdict(item) for item in reopened.run_query(workspace, topic, query)) == query_before
    exported_after = notebook_and_exports(reopened, workspace, foreign, topic,
                                        expected_notes, tmp_path / 'Exports-after')
    assert exported_after == exported_before
    assert inventory(backup) == backup_before
    emit('notebook-after', status='PASS', notes=3, exact_exports=exported_after,
         reopened=True, byte_identical=True)
    emit('complete', status='PASS', source_sha=SOURCE_SHA, exact_restored_results=520,
         separate_scope_results=4, saved_immutable_evidence=3,
         source_to_backup_to_restored_identity_equal=True,
         complete_literal_cases=12, ranked_scope_guard_preserved=True,
         notebook_reopened=True, exact_export_files=5, export_hashes=exported_after,
         peak_self_rss_bytes=peak_self_rss_bytes(),
         restored_library_bytes=sum(p.stat().st_size for p in restored_root.rglob('*') if p.is_file()),
         elapsed_seconds=monotonic()-started,
         limits=['Source services; not installed application or NVDA',
                 'Synthetic public fixtures; no real corpus or model quality claim',
                 'TXT quotations verified; nontext remain explicitly unverified',
                 'Memory covers test process only, not child or machine peak'])

