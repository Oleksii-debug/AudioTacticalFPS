"""Opt-in real 5,000-file publication test across two independent workspaces.

Reuse the accepted crash-corpus generator, real public batch/worker and exact
citation verification. Batches of 128 are intentional: this qualifies a
5,000-file library workload, not a single 5,000-row publication transaction.
"""
from collections import Counter
import json
import os
from pathlib import Path
import sys
import time

import pytest

from carr_library.application import LibraryApp
from scripts.qualification.res10.test_process_death_corpus import (
    CRASH_AFTER, CRASH_BEFORE, digest, generate, publication_ids, run_child,
    verify_scope,
)

BATCH_SIZE = 128
PER_FORMAT = int(os.environ.get('RES10_PUBLICATION_PER_FORMAT', '1248'))
if PER_FORMAT not in (12, 256, 1248):
    raise ValueError('Choose the 12-per-format smoke, 256-per-format boundary, or 1248-per-format qualification.')


def partition(root, originals):
    groups = [[], []]
    tail = []
    for relative in sorted(originals):
        path = root / relative
        if path.parent.name in ('zz-дублікати', 'zz-пошкоджені'):
            tail.append(path)
        else:
            index = int(path.name.split('-', 1)[0]) if path.parent != root else int(path.stem[-1])
            groups[index % 2].append(path)
    return groups, tail


def _receipt(report, name):
    output = os.environ.get('RES10_PUBLICATION_REPORT')
    if output:
        dest = Path(output)
        dest.mkdir(parents=True, exist_ok=True)
        path = dest / name
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        tmp.replace(path)


def test_five_thousand_publication(tmp_path):
    started = time.monotonic()
    root = tmp_path / 'Матеріали-č'
    authority, originals = generate(root, PER_FORMAT)
    for index in range(2):
        file = root / f'extra-{index}.txt'
        marker = f'resfulltextextra{index}'
        file.write_text(marker + ' Ґанок, knižnica.', encoding='utf-8')
        h = digest(file)
        assert h not in authority
        authority[h] = ('txt', marker)
        originals[str(file.relative_to(root))] = h
    assert len(originals) == 4*PER_FORMAT + 8 and len(authority) == 4*PER_FORMAT + 2
    groups, tail = partition(root, originals)
    assert [len(g) for g in groups] == [2*PER_FORMAT + 1]*2
    assert len(tail) == 6
    expected = [{digest(p): authority[digest(p)] for p in group} for group in groups]
    assert set(expected[0]).isdisjoint(expected[1])
    assert set(expected[0]) | set(expected[1]) == set(authority)

    app = LibraryApp(tmp_path / 'Бібліотеки-ľ')
    scopes = [app.create_workspace('Перша бібліотека'),
              app.create_workspace('Druhá knižnica')]
    cols = [tuple(app.create_collection(scope, name) for name in ('Тема', 'Knižnica'))
            for scope in scopes]
    report = {'phase': 'IN_PROGRESS', 'source_files': len(originals),
              'unique_documents': len(authority), 'batch_size': BATCH_SIZE,
              'workspaces': [], 'scope': 'partitioned real publications; no UI; synthetic'}
    _receipt(report, 'progress.json')
    identities = []
    all_counts = Counter()
    for i, (scope, collections, group) in enumerate(zip(scopes, cols, groups)):
        other = scopes[1-i]
        rows = []
        counts = Counter()
        receipts = []
        workspace = {'index': i, 'batches': receipts, 'phase': 'IN_PROGRESS'}
        report['workspaces'].append(workspace)
        groups_of_paths = [group[n:n+BATCH_SIZE] for n in range(0, len(group), BATCH_SIZE)]
        if i == 0:
            groups_of_paths.append(tail)
        for j, files in enumerate(groups_of_paths):
            t0 = time.monotonic()
            plan = app.plan_import_batch(scope, files, collections=collections)
            batch = plan['batch_id']
            assert plan['total'] == len(files)
            is_tail = i == 0 and j == len(groups_of_paths)-1
            if is_tail:
                assert plan['counts']['duplicate'] == 4 and plan['counts']['rejected'] == 2
                assert plan['counts']['queued'] == 0
            else:
                assert plan['counts']['queued'] == len(files)
            if j == 0:
                before = run_child(app, scope, batch, 'before', CRASH_BEFORE)
                app = LibraryApp(app.root)
                assert not publication_ids(app, scope)
                prior = app.import_batch(scope, batch)
                running, = [r for r in prior['rows'] if r['state'] == 'running']
                assert before['boundary'] == 'CRASH_BEFORE ' + running['request_id']
                after = run_child(app, scope, batch, 'after', CRASH_AFTER)
                app = LibraryApp(app.root)
                recovered = app.import_batch(scope, batch)
                same, = [r for r in recovered['rows'] if r['state'] == 'complete']
                assert same['request_id'] == running['request_id']
                assert same['edition_id'] == running['edition_id']
                assert after['boundary'] == 'CRASH_AFTER ' + same['request_id'] + ' ' + same['result']['id']
                assert publication_ids(app, scope) == {same['result']['id']}
                paused = False

                def progress(record):
                    nonlocal paused
                    paused = record['counts']['complete'] >= 8

                partial = app.run_import_batch(scope, batch, progress=progress, cancelled=lambda: paused)
                assert partial['state'] == 'paused' and partial['counts']['complete'] == 8
                app = LibraryApp(app.root)
                workspace.update(crash_before=before, crash_after=after, paused_after=8)
            final = app.run_import_batch(scope, batch)
            assert all(final['counts'][key] == 0 for key in ('queued', 'running', 'failed', 'quarantined'))
            assert final['counts']['complete'] == (0 if is_tail else len(files))
            assert app.run_import_batch(scope, batch)['rows'] == final['rows']
            rows.extend(final['rows'])
            counts.update(final['counts'])
            receipts.append({'batch': batch, 'counts': final['counts'],
                             'seconds': round(time.monotonic()-t0, 3)})
            workspace['counts'] = dict(counts)
            _receipt(report, 'progress.json')
            app = LibraryApp(app.root)
        assert counts['complete'] == len(expected[i])
        # Search beyond the old 500-edition cutoff (#2374, #2455).
        # The lexically last published edition cannot be in a truncated
        # first-500 selection. Compare to the independently bound row.
        target = max((row for row in rows if row['state'] == 'complete'),
                     key=lambda row: row['edition_id'])
        marker = expected[i][target['manifest']['sha256']][1]
        wanted = (target['edition_id'], target['result']['id'], marker)
        for collection in collections:
            hit, = app.search(scope, marker, collection=collection)
            assert (hit.edition_id, hit.revision, hit.quote) == wanted
        hit, = app.search(scope, marker)
        assert (hit.edition_id, hit.revision, hit.quote) == wanted
        assert app.search(other, marker) == ()
        workspace.update(whole_collection_search='PASS', whole_workspace_search='PASS',
                         foreign_workspace_search='PASS',
                         whole_collection_search_editions=len(expected[i]),
                         whole_collection_search_collections=len(collections))
        ids = verify_scope(app, scope, collections, {'rows': rows}, expected[i], edition_scoped=True)
        identities.append(ids)
        if i == 0:
            assert not app.browse(other) and not publication_ids(app, other)
        all_counts.update(counts)
        workspace.update(phase='PASS', verified_source_markers=len(expected[i]),
                         replay='PASS', sqlite_integrity='PASS', collections=2)
        _receipt(report, 'progress.json')
    assert all_counts['complete'] == len(authority)
    assert all_counts['duplicate'] == 4 and all_counts['rejected'] == 2
    assert identities[0][0].isdisjoint(identities[1][0])
    assert identities[0][1].isdisjoint(identities[1][1])
    assert {str(p.relative_to(root)): digest(p) for p in root.rglob('*') if p.is_file()} == originals
    report.update(phase='PASS', totals=dict(all_counts), originals_unchanged=True,
                  independent_editions=True, independent_revisions=True,
                  elapsed_seconds=round(time.monotonic()-started, 3))
    if sys.platform.startswith('linux'):
        import resource
        report.update(parent_peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024,
                      reaped_child_peak_rss_bytes=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss * 1024,
                      memory_scope='process high-water marks; not concurrent tree total')
    _receipt(report, 'final.json')
    print(json.dumps({k:v for k,v in report.items() if k != 'workspaces'}, ensure_ascii=False))
