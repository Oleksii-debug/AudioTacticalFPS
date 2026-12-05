"""Opt-in source qualification: real process death around durable batch publication.

All inputs and both libraries are synthetic and isolated. The injected exit
occurs in the batch coordinator, never in the parser or database implementation.
Every import still runs the actual public worker path. Not a native UI test.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from docx import Document
import pytest
from reportlab.pdfgen.canvas import Canvas

from carr_library.application import LibraryApp
from carr_library.ingest.worker import load_request
from carr_library.storage.revisions import CURRENT_SCHEMA_VERSION
from tests.e2e.test_epub_import import write_epub
from tests.e2e.test_res10_archive_directory_import import corrupt_count

REPO = Path(__file__).resolve().parents[3]
FORMATS = ('txt', 'pdf', 'docx', 'epub')
CRASH_BEFORE = 78
CRASH_AFTER = 79


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def generate(root, per_format, *, extra_txt=0):
    valid = len(FORMATS) * per_format + extra_txt
    root.mkdir()
    authority = {}
    examples = {}
    for kind in FORMATS:
        directory = root / ('Джерела-' + kind + '-ľščť')
        directory.mkdir()
        for index in range(per_format):
            path = directory / f'{index:03d}-Ґанок-ž.{kind}'
            marker = f'rescrash{kind}{index:03d}'
            text = marker + ' Ґанок, їжак, knižnica ľščť.'
            if kind == 'txt':
                path.write_bytes((text + '\r\nSecond synthetic paragraph.').encode('utf-8'))
            elif kind == 'pdf':
                canvas = Canvas(str(path), invariant=1)
                canvas.drawString(72, 700, marker + ' exact source.')
                canvas.showPage()
                canvas.drawString(72, 700, 'Second synthetic physical page.')
                canvas.showPage()
                canvas.save()
            elif kind == 'docx':
                document = Document()
                document.add_paragraph(text)
                document.add_paragraph('Second synthetic paragraph.')
                document.save(path)
            else:
                write_epub(path, first_text=text)
            h = digest(path)
            assert h not in authority
            authority[h] = (kind, marker)
            examples.setdefault(kind, path)
    for index in range(extra_txt):
        path = root / f'extra-{index}-ї.txt'
        marker = f'rescrashextratxt{index}'
        path.write_text(marker + ' Ґанок, knižnica.', encoding='utf-8')
        h = digest(path)
        assert h not in authority
        authority[h] = ('txt', marker)
    duplicates = root / 'zz-дублікати'
    duplicates.mkdir()
    for kind, path in examples.items():
        shutil.copyfile(path, duplicates / ('copy.' + kind))
    damaged = root / 'zz-пошкоджені'
    damaged.mkdir()
    for kind in ('docx', 'epub'):
        corrupt_count(examples[kind], damaged / ('bad.' + kind))
    originals = {str(p.relative_to(root)): digest(p) for p in root.rglob('*') if p.is_file()}
    assert len(authority) == valid and len(originals) == valid + 6
    return authority, originals


def publication_ids(app, scope):
    with app.read(scope) as db:
        return {r[0] for r in db.execute(
            'SELECT r.id FROM import_publication p JOIN revision r '
            'ON r.id=p.revision WHERE r.workspace=?', (scope,))}


def child(root, scope, batch, phase):
    app = LibraryApp(root)
    if phase == 'before':
        def progress(record):
            if record['counts']['running'] == 1 and record['counts']['complete'] == 0:
                row, = [r for r in record['rows'] if r['state'] == 'running']
                request = load_request(app.root, row['request_id'])
                assert request.get('state') != 'complete'
                assert publication_ids(app, scope) == set()
                print('CRASH_BEFORE ' + row['request_id'], flush=True)
                os._exit(CRASH_BEFORE)
        app.run_import_batch(scope, batch, progress=progress)
    elif phase == 'after':
        resume = LibraryApp.resume_import

        def crash_after_resume(self, workspace, request_id, **kwargs):
            # Real worker execution, real request receipt, real SQLite commit.
            result = resume(self, workspace, request_id, **kwargs)
            assert result['state'] == 'complete', result
            request = load_request(self.root, request_id)
            assert request['state'] == 'complete'
            assert request['result']['id'] == result['id']
            assert publication_ids(self, workspace) == {result['id']}
            # The batch row is still running because the real call has not
            # returned to ImportBatchStore.run. Do not execute any cleanup.
            print('CRASH_AFTER ' + request_id + ' ' + result['id'], flush=True)
            os._exit(CRASH_AFTER)

        LibraryApp.resume_import = crash_after_resume
        app.run_import_batch(scope, batch)
    else:
        raise ValueError('unknown crash phase')
    raise AssertionError('the requested durable crash boundary was not reached')


def run_child(app, scope, batch, phase, expected):
    env = {**os.environ, 'PYTHONPATH': os.pathsep.join((str(REPO / 'src'), str(REPO),
                                                     os.environ.get('PYTHONPATH', ''))),
           'PYTHONUTF8': '1', 'PYTHONUNBUFFERED': '1', 'PYTHONDONTWRITEBYTECODE': '1'}
    started = time.monotonic()
    p = subprocess.run([sys.executable, '-B', str(Path(__file__).resolve()), '--child',
                        str(app.root), scope, batch, phase], env=env,
                       capture_output=True, encoding='utf-8', timeout=180)
    assert p.returncode == expected, (phase, p.returncode, p.stdout, p.stderr)
    prefix = 'CRASH_' + phase.upper() + ' '
    lines = [line for line in p.stdout.splitlines() if line.startswith(prefix)]
    assert len(lines) == 1, (p.stdout, p.stderr)
    return {'exit_code': p.returncode, 'boundary': lines[0],
            'seconds': round(time.monotonic()-started, 3)}


def verify_scope(app, scope, cols, final, authority, *, edition_scoped=False, checkpoint=None):
    valid = len(authority)
    rows = [r for r in final['rows'] if r['state'] == 'complete']
    assert len(rows) == valid
    expected_assets = set(authority)
    assert {r['manifest']['sha256'] for r in rows} == expected_assets
    expected_editions = {r['edition_id'] for r in rows}
    expected_revisions = {r['result']['id'] for r in rows}
    assert len(expected_editions) == len(expected_revisions) == valid
    assert publication_ids(app, scope) == expected_revisions
    for collection in cols:
        # Keep the actual public catalog bound, not a larger test-only limit.
        after = None
        books = []
        while True:
            page = app.browse(scope, collection=collection, limit=100, after=after)
            if not page:
                break
            ids = [b.edition_id for b in page]
            assert ids == sorted(set(ids))
            assert after is None or ids[0] > after
            books.extend(page)
            assert len(books) <= valid
            after = ids[-1]
        assert len(books) == valid
        assert {b.edition_id for b in books} == expected_editions
        assert {b.asset for b in books} == expected_assets
    with app.read(scope) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == CURRENT_SCHEMA_VERSION
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
        assert db.execute('SELECT count(*) FROM revision WHERE workspace=?', (scope,)).fetchone()[0] == valid
        assert db.execute('SELECT count(*) FROM active WHERE workspace=?', (scope,)).fetchone()[0] == valid
        assert db.execute('SELECT count(*) FROM catalog_membership WHERE workspace=?', (scope,)).fetchone()[0] == 2*valid
        by_edition = {r['id']: r['asset'] for r in db.execute(
            'SELECT id,asset FROM catalog_edition WHERE workspace=?', (scope,))}
        assert len(by_edition) == valid
        assert db.execute('SELECT count(*) FROM sealed s JOIN revision r ON s.revision=r.id '
                          'WHERE r.workspace=?', (scope,)).fetchone()[0] == valid
    unscoped_formats = set()
    for index, row in enumerate(rows, 1):
        h = row['manifest']['sha256']
        kind, marker = authority[h]
        assert by_edition[row['edition_id']] == h
        assert digest(app.assets.resolve(h)) == h
        metadata = app.edition_metadata(scope, row['edition_id'])
        assert metadata.title == row['title']
        # Large libraries intentionally require a bounded search scope. The
        # exact edition comes from the independently checked publication row.
        filters = {'edition_id': row['edition_id']} if edition_scoped else {}
        hit, = app.search(scope, marker, collection=cols[0], **filters)
        assert hit.edition_id == row['edition_id']
        assert hit.revision == row['result']['id']
        assert hit.quote == marker
        assert marker in app.preview(scope, hit.ref, hit.revision)
        assert bool(hit.verified) == (kind == 'txt')
        if edition_scoped and kind not in unscoped_formats:
            # Probe every format once at collection scope, independently
            # of the exhaustive exact-edition publication checks.
            if valid > 500:
                # The current product deliberately rejects more than 500
                # editions. Preserve this independent FAIL (issue #2374)
                # instead of aborting the remaining publication verification.
                with pytest.raises(ValueError, match=r'^Narrow the search to at most 500 editions using filters\.
            unscoped_formats.add(kind)
        if kind == 'txt':
            assert app.copy(scope, hit.ref, hit.revision, 'quote') == marker
        else:
            with pytest.raises(ValueError, match='unverified'):
                app.copy(scope, hit.ref, hit.revision, 'quote')
        with app.read(scope) as db:
            page = db.execute('SELECT raw,digest FROM page WHERE revision=? '
                              'AND instr(raw,?)>0', (hit.revision, marker)).fetchall()
            assert len(page) == 1
            assert sha256(page[0]['raw'].encode('utf-8')).hexdigest() == page[0]['digest']
        if checkpoint is not None and (index % 32 == 0 or index == valid):
            checkpoint('verified_sources', count=index)
    if edition_scoped:
        assert unscoped_formats == {kind for kind, _ in authority.values()}
    return expected_editions, expected_revisions


@pytest.mark.parametrize('per_format', (1248,) if os.environ.get('RES10_FULL_PUBLICATION') == '1'
                         else (12, 24, 48))
def test_process_death_mixed_corpus(tmp_path, per_format):
    extra_txt = 2 if per_format == 1248 else 0
    valid = len(FORMATS) * per_format + extra_txt
    started = time.monotonic()
    source = tmp_path / 'Матеріали-č'
    authority, originals = generate(source, per_format, extra_txt=extra_txt)
    assert len(authority) == valid and len(originals) == valid + 6
    formats = dict.fromkeys(FORMATS, per_format)
    formats['txt'] += extra_txt
    app = LibraryApp(tmp_path / 'Бібліотеки-ľ')
    scopes = [app.create_workspace('Перша незалежна бібліотека'),
              app.create_workspace('Druhá nezávislá knižnica')]
    collections = [tuple(app.create_collection(scope, name) for name in ('Тема', 'Knižnica'))
                   for scope in scopes]
    report = {'source': 'public batch/worker import; synthetic; no UI or app installation',
              'unique_documents': valid, 'original_files': len(originals),
              'workspaces': len(scopes), 'collections_per_workspace': 2,
              'formats': formats, 'scopes': []}
    identities = []
    output = os.environ.get('RES10_CRASH_REPORT')
    phase_path = None
    if output:
        phase_path = Path(output).with_stem(Path(output).stem + f'-{valid}-phases').with_suffix('.jsonl')
        phase_path.parent.mkdir(parents=True, exist_ok=True)
        # Never append a previous run's diagnostics to this run.
        with phase_path.open('x', encoding='utf-8'):
            pass
    for scope_index, (scope, cols) in enumerate(zip(scopes, collections), 1):
        t0 = time.monotonic()
        def checkpoint(phase, **detail):
            event = {'profile': valid, 'scope': scope_index, 'phase': phase,
                     'seconds': round(time.monotonic()-t0, 3), **detail}
            if phase_path is not None:
                with phase_path.open('a', encoding='utf-8') as stream:
                    stream.write(json.dumps(event, ensure_ascii=False) + '\n')
                    stream.flush()
                    os.fsync(stream.fileno())
        checkpoint('plan_start')
        plan = app.plan_import_batch(scope, [source], collections=cols)
        assert plan['counts']['queued'] == valid, plan['counts']
        assert plan['counts']['duplicate'] == 4 and plan['counts']['rejected'] == 2
        checkpoint('plan_complete')
        batch = plan['batch_id']
        other = next(s for s in scopes if s != scope)
        with pytest.raises(ValueError):
            app.import_batch(other, batch)
        first = run_child(app, scope, batch, 'before', CRASH_BEFORE)
        checkpoint('before_worker_exit', exit_code=first['exit_code'])
        app = LibraryApp(app.root)
        prior = app.import_batch(scope, batch)
        running, = [r for r in prior['rows'] if r['state'] == 'running']
        assert first['boundary'] == 'CRASH_BEFORE ' + running['request_id']
        assert prior['counts']['complete'] == 0 and not publication_ids(app, scope)
        assert app.browse(scope) == ()
        second = run_child(app, scope, batch, 'after', CRASH_AFTER)
        checkpoint('after_commit_exit', exit_code=second['exit_code'])
        app = LibraryApp(app.root)
        # The durable journal is still running, while the public read
        # reconciles a committed worker receipt without rewriting the journal.
        from carr_library.ingest.batches import ImportBatchStore
        store = ImportBatchStore(app)
        interrupted = store._load(batch)
        same, = [r for r in interrupted['rows'] if r['state'] == 'running']
        assert same['row_id'] == running['row_id'] and same['request_id'] == running['request_id']
        reconciled = app.import_batch(scope, batch)
        recovered, = [r for r in reconciled['rows'] if r['state'] == 'complete']
        assert recovered['row_id'] == same['row_id']
        assert recovered['request_id'] == same['request_id']
        assert store._load(batch) == interrupted
        receipt = load_request(app.root, same['request_id'])
        assert receipt['state'] == 'complete'
        revision = receipt['result']['id']
        assert second['boundary'] == 'CRASH_AFTER ' + same['request_id'] + ' ' + revision
        assert publication_ids(app, scope) == {revision}
        assert interrupted['counts']['complete'] == 0
        assert recovered['result']['id'] == revision
        stopped = False

        def progress(record):
            nonlocal stopped
            stopped = record['counts']['complete'] >= 8

        partial = app.run_import_batch(scope, batch, cancelled=lambda: stopped, progress=progress)
        assert partial['state'] == 'paused' and partial['counts']['complete'] == 8
        checkpoint('paused', count=8)
        app = LibraryApp(app.root)
        final = app.run_import_batch(scope, batch)
        assert final['counts']['complete'] == valid
        checkpoint('publication_complete', count=valid)
        assert final['counts']['duplicate'] == 4 and final['counts']['rejected'] == 2
        assert all(final['counts'][key] == 0 for key in ('queued', 'running', 'failed', 'quarantined'))
        assert app.run_import_batch(scope, batch)['rows'] == final['rows']
        done, = [r for r in final['rows'] if r['request_id'] == same['request_id']]
        assert done['result']['id'] == revision
        checkpoint('replay_complete')
        ids = verify_scope(app, scope, cols, final, authority,
                           edition_scoped=valid > 100, checkpoint=checkpoint)
        checkpoint('verification_complete')
        if not identities:
            assert app.browse(other) == ()
            assert app.search(other, next(iter(authority.values()))[1]) == ()
        identities.append(ids)
        report['scopes'].append({'before_worker_crash': first, 'after_commit_crash': second,
            'same_request_and_revision': True, 'cancelled_after': 8, 'counts': final['counts'],
            'verified_source_markers': valid, 'verified_txt_copies': formats['txt'],
            'search_scope': 'edition' if valid > 500 else
                ('edition + per-format collection' if valid > 100 else 'collection'),
            'whole_collection_search': 'FAIL' if valid > 500 else 'PASS',
            'whole_collection_search_reason': (
                '500-edition admission limit; issue #2374' if valid > 500 else None),
            'catalog_metadata': 'PASS',
            'integrity': 'PASS', 'foreign_keys': 'PASS', 'idempotent_replay': 'PASS',
            'seconds': round(time.monotonic()-t0, 3)})
    assert identities[0][0].isdisjoint(identities[1][0])
    assert identities[0][1].isdisjoint(identities[1][1])
    assert {str(p.relative_to(source)): digest(p) for p in source.rglob('*') if p.is_file()} == originals
    report.update(status='PASS', independent_editions=True, independent_revisions=True,
                  original_bytes_unchanged=True, elapsed_seconds=round(time.monotonic()-started, 3))
    if sys.platform.startswith('linux'):
        import resource
        report['parent_peak_rss_bytes'] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
        report['reaped_child_peak_rss_bytes'] = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss * 1024
        report['memory_scope'] = 'Linux process high-water marks; not concurrent process-tree total'
    output = os.environ.get('RES10_CRASH_REPORT')
    if output:
        path = Path(output).with_stem(Path(output).stem + f'-{valid}')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    if len(sys.argv) != 6 or sys.argv[1] != '--child':
        raise SystemExit('Invoke this module via pytest; --child is an internal crash fixture.')
    child(Path(sys.argv[2]), sys.argv[3], sys.argv[4], sys.argv[5])
):
                    app.search(scope, marker, collection=cols[0])
            else:
                unscoped, = app.search(scope, marker, collection=cols[0])
                assert (unscoped.edition_id, unscoped.revision, unscoped.quote) == (
                    hit.edition_id, hit.revision, hit.quote)
            unscoped_formats.add(kind)
        if kind == 'txt':
            assert app.copy(scope, hit.ref, hit.revision, 'quote') == marker
        else:
            with pytest.raises(ValueError, match='unverified'):
                app.copy(scope, hit.ref, hit.revision, 'quote')
        with app.read(scope) as db:
            page = db.execute('SELECT raw,digest FROM page WHERE revision=? '
                              'AND instr(raw,?)>0', (hit.revision, marker)).fetchall()
            assert len(page) == 1
            assert sha256(page[0]['raw'].encode('utf-8')).hexdigest() == page[0]['digest']
        if checkpoint is not None and (index % 32 == 0 or index == valid):
            checkpoint('verified_sources', count=index)
    if edition_scoped:
        assert unscoped_formats == {kind for kind, _ in authority.values()}
    return expected_editions, expected_revisions


@pytest.mark.parametrize('per_format', (1248,) if os.environ.get('RES10_FULL_PUBLICATION') == '1'
                         else (12, 24, 48))
def test_process_death_mixed_corpus(tmp_path, per_format):
    extra_txt = 2 if per_format == 1248 else 0
    valid = len(FORMATS) * per_format + extra_txt
    started = time.monotonic()
    source = tmp_path / 'Матеріали-č'
    authority, originals = generate(source, per_format, extra_txt=extra_txt)
    assert len(authority) == valid and len(originals) == valid + 6
    formats = dict.fromkeys(FORMATS, per_format)
    formats['txt'] += extra_txt
    app = LibraryApp(tmp_path / 'Бібліотеки-ľ')
    scopes = [app.create_workspace('Перша незалежна бібліотека'),
              app.create_workspace('Druhá nezávislá knižnica')]
    collections = [tuple(app.create_collection(scope, name) for name in ('Тема', 'Knižnica'))
                   for scope in scopes]
    report = {'source': 'public batch/worker import; synthetic; no UI or app installation',
              'unique_documents': valid, 'original_files': len(originals),
              'workspaces': len(scopes), 'collections_per_workspace': 2,
              'formats': formats, 'scopes': []}
    identities = []
    output = os.environ.get('RES10_CRASH_REPORT')
    phase_path = None
    if output:
        phase_path = Path(output).with_stem(Path(output).stem + f'-{valid}-phases').with_suffix('.jsonl')
        phase_path.parent.mkdir(parents=True, exist_ok=True)
        # Never append a previous run's diagnostics to this run.
        with phase_path.open('x', encoding='utf-8'):
            pass
    for scope_index, (scope, cols) in enumerate(zip(scopes, collections), 1):
        t0 = time.monotonic()
        def checkpoint(phase, **detail):
            event = {'profile': valid, 'scope': scope_index, 'phase': phase,
                     'seconds': round(time.monotonic()-t0, 3), **detail}
            if phase_path is not None:
                with phase_path.open('a', encoding='utf-8') as stream:
                    stream.write(json.dumps(event, ensure_ascii=False) + '\n')
                    stream.flush()
                    os.fsync(stream.fileno())
        checkpoint('plan_start')
        plan = app.plan_import_batch(scope, [source], collections=cols)
        assert plan['counts']['queued'] == valid, plan['counts']
        assert plan['counts']['duplicate'] == 4 and plan['counts']['rejected'] == 2
        checkpoint('plan_complete')
        batch = plan['batch_id']
        other = next(s for s in scopes if s != scope)
        with pytest.raises(ValueError):
            app.import_batch(other, batch)
        first = run_child(app, scope, batch, 'before', CRASH_BEFORE)
        checkpoint('before_worker_exit', exit_code=first['exit_code'])
        app = LibraryApp(app.root)
        prior = app.import_batch(scope, batch)
        running, = [r for r in prior['rows'] if r['state'] == 'running']
        assert first['boundary'] == 'CRASH_BEFORE ' + running['request_id']
        assert prior['counts']['complete'] == 0 and not publication_ids(app, scope)
        assert app.browse(scope) == ()
        second = run_child(app, scope, batch, 'after', CRASH_AFTER)
        checkpoint('after_commit_exit', exit_code=second['exit_code'])
        app = LibraryApp(app.root)
        # The durable journal is still running, while the public read
        # reconciles a committed worker receipt without rewriting the journal.
        from carr_library.ingest.batches import ImportBatchStore
        store = ImportBatchStore(app)
        interrupted = store._load(batch)
        same, = [r for r in interrupted['rows'] if r['state'] == 'running']
        assert same['row_id'] == running['row_id'] and same['request_id'] == running['request_id']
        reconciled = app.import_batch(scope, batch)
        recovered, = [r for r in reconciled['rows'] if r['state'] == 'complete']
        assert recovered['row_id'] == same['row_id']
        assert recovered['request_id'] == same['request_id']
        assert store._load(batch) == interrupted
        receipt = load_request(app.root, same['request_id'])
        assert receipt['state'] == 'complete'
        revision = receipt['result']['id']
        assert second['boundary'] == 'CRASH_AFTER ' + same['request_id'] + ' ' + revision
        assert publication_ids(app, scope) == {revision}
        assert interrupted['counts']['complete'] == 0
        assert recovered['result']['id'] == revision
        stopped = False

        def progress(record):
            nonlocal stopped
            stopped = record['counts']['complete'] >= 8

        partial = app.run_import_batch(scope, batch, cancelled=lambda: stopped, progress=progress)
        assert partial['state'] == 'paused' and partial['counts']['complete'] == 8
        checkpoint('paused', count=8)
        app = LibraryApp(app.root)
        final = app.run_import_batch(scope, batch)
        assert final['counts']['complete'] == valid
        checkpoint('publication_complete', count=valid)
        assert final['counts']['duplicate'] == 4 and final['counts']['rejected'] == 2
        assert all(final['counts'][key] == 0 for key in ('queued', 'running', 'failed', 'quarantined'))
        assert app.run_import_batch(scope, batch)['rows'] == final['rows']
        done, = [r for r in final['rows'] if r['request_id'] == same['request_id']]
        assert done['result']['id'] == revision
        checkpoint('replay_complete')
        ids = verify_scope(app, scope, cols, final, authority,
                           edition_scoped=valid > 100, checkpoint=checkpoint)
        checkpoint('verification_complete')
        if not identities:
            assert app.browse(other) == ()
            assert app.search(other, next(iter(authority.values()))[1]) == ()
        identities.append(ids)
        report['scopes'].append({'before_worker_crash': first, 'after_commit_crash': second,
            'same_request_and_revision': True, 'cancelled_after': 8, 'counts': final['counts'],
            'verified_source_markers': valid, 'verified_txt_copies': formats['txt'],
            'search_scope': 'edition + per-format collection' if valid > 100 else 'collection',
            'catalog_metadata': 'PASS',
            'integrity': 'PASS', 'foreign_keys': 'PASS', 'idempotent_replay': 'PASS',
            'seconds': round(time.monotonic()-t0, 3)})
    assert identities[0][0].isdisjoint(identities[1][0])
    assert identities[0][1].isdisjoint(identities[1][1])
    assert {str(p.relative_to(source)): digest(p) for p in source.rglob('*') if p.is_file()} == originals
    report.update(status='PASS', independent_editions=True, independent_revisions=True,
                  original_bytes_unchanged=True, elapsed_seconds=round(time.monotonic()-started, 3))
    if sys.platform.startswith('linux'):
        import resource
        report['parent_peak_rss_bytes'] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
        report['reaped_child_peak_rss_bytes'] = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss * 1024
        report['memory_scope'] = 'Linux process high-water marks; not concurrent process-tree total'
    output = os.environ.get('RES10_CRASH_REPORT')
    if output:
        path = Path(output).with_stem(Path(output).stem + f'-{valid}')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    if len(sys.argv) != 6 or sys.argv[1] != '--child':
        raise SystemExit('Invoke this module via pytest; --child is an internal crash fixture.')
    child(Path(sys.argv[2]), sys.argv[3], sys.argv[4], sys.argv[5])
