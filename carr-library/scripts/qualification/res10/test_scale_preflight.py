"""Actual 5,000-file mixed-format preflight, not 5,000 publications."""
from collections import Counter
import json
import os
from pathlib import Path
import sys
import time

import pytest

from carr_library.application import LibraryApp
from scripts.qualification.res10.test_process_death_corpus import digest, generate


def test_five_thousand_preflight(tmp_path):
    started = time.monotonic()
    root = tmp_path / 'Матеріали-č'
    authority, originals = generate(root, 1248)
    for index in range(2):
        file = root / f'extra-{index}-ї.txt'
        marker = f'preflight-extra-{index}'
        file.write_text(marker + ' Ґанок, knižnica.', encoding='utf-8')
        h = digest(file)
        assert h not in authority
        authority[h] = ('txt', marker)
        originals[str(file.relative_to(root))] = h
    assert len(originals) == 5000 and len(authority) == 4994

    app = LibraryApp(tmp_path / 'Бібліотеки-ľ')
    scopes = [app.create_workspace('Перша бібліотека'),
              app.create_workspace('Druhá knižnica')]
    cols = [tuple(app.create_collection(scope, name) for name in ('Тема', 'Knižnica'))
            for scope in scopes]
    # Abort a real bounded scan without publishing a partial plan.
    checks = 0

    def cancelled():
        nonlocal checks
        checks += 1
        return checks >= 512

    before = app.import_batches(scopes[0])
    with pytest.raises(InterruptedError):
        app.plan_import_batch(scopes[0], [root], collections=cols[0], cancelled=cancelled)
    assert app.import_batches(scopes[0]) == before
    assert not app.browse(scopes[0])

    receipts = []
    edition_sets = []
    for scope, collections in zip(scopes, cols):
        t0 = time.monotonic()
        planned = app.plan_import_batch(scope, [root], collections=collections)
        expected = {'queued': 4994, 'duplicate': 4, 'rejected': 2}
        assert planned['total'] == 5000
        assert {k: v for k, v in planned['counts'].items() if v} == expected
        rows = planned['rows']
        ready = [row for row in rows if row['state'] == 'queued']
        assert {row['manifest']['sha256'] for row in ready} == set(authority)
        assert Counter(authority[row['manifest']['sha256']][0] for row in ready) == {
            'txt': 1250, 'pdf': 1248, 'docx': 1248, 'epub': 1248}
        sources = {row['source']: row['manifest'] for row in ready}
        for row in rows:
            if row['state'] == 'duplicate':
                assert sources[row['duplicate_of']] == row['manifest']
        assert all(row['result'] is None for row in rows)
        edition_sets.append({row['edition_id'] for row in rows})
        assert len(edition_sets[-1]) == 5000
        app = LibraryApp(app.root)
        assert app.import_batch(scope, planned['batch_id']) == planned
        other = next(s for s in scopes if s != scope)
        with pytest.raises(ValueError):
            app.import_batch(other, planned['batch_id'])
        with app.read(scope) as db:
            assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
            assert db.execute('PRAGMA foreign_key_check').fetchall() == []
            assert db.execute('SELECT count(*) FROM revision WHERE workspace=?',
                              (scope,)).fetchone()[0] == 0
        assert app.browse(scope) == ()
        journal = app.root / 'import-batches' / (planned['batch_id'] + '.json')
        receipts.append({'counts': planned['counts'], 'journal_bytes': journal.stat().st_size,
                         'seconds': round(time.monotonic() - t0, 3)})
    assert edition_sets[0].isdisjoint(edition_sets[1])
    assert {str(p.relative_to(root)): digest(p) for p in root.rglob('*') if p.is_file()} == originals
    report = {'status': 'PASS', 'phase': 'preflight only; no document publications',
              'unique_documents': len(authority), 'source_files': len(originals),
              'workspaces': len(scopes), 'scopes': receipts,
              'cancelled_without_plan': True, 'original_bytes_unchanged': True,
              'elapsed_seconds': round(time.monotonic()-started, 3)}
    if sys.platform.startswith('linux'):
        import resource
        report['parent_peak_rss_bytes'] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
        report['memory_scope'] = 'Linux parent process high-water mark'
    output = os.environ.get('RES10_CRASH_REPORT')
    if output:
        path = Path(output).with_stem(Path(output).stem + '-preflight-5000')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))
