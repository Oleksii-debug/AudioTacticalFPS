"""Actual current atomic publication authority, without a substitute catalog.

Native-family/death and public batch acknowledgement cases live in the adjacent
atomic import suite. These cases exercise the same real publisher directly so
late callbacks and surviving journal records can be changed at exact boundaries.
"""
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
from types import SimpleNamespace
from uuid import uuid4

import pytest

from carr_library.application import LibraryApp
from carr_library.extract.page_ocr import config_from_dict
from carr_library.ingest.batches import ImportBatchStore
from carr_library.ingest.group_policy import AtomicImportGroup
from carr_library.ingest.group_publication import _AtomicCatalogGroup
from carr_library.ingest.historical_identity import request_origin
from carr_library.ingest.pipeline import canonical
from carr_library.ingest.publication_identity import PublicationAttempt, request_identity
from carr_library.ingest.source_profiles import OriginalTextProfile
from carr_library.ingest import worker


def freeze(case):
    entries = []
    for row in case.batch['rows']:
        record = worker.prepare_request(case.app.root, case.workspace, row['source'],
            ImportBatchStore._metadata(row, case.batch),
            config_from_dict(case.batch['config']), request_id=row['request_id'],
            expected_manifest=row['manifest'], source_profile=case.profile)
        record = dict(record, attempt=uuid4().hex, state='running', publication_candidate=None)
        worker._store(case.app.root, row['request_id'], record)
        entries.append((record, PublicationAttempt(record['attempt'], request_identity(record))))
    return tuple(entries)


@pytest.fixture
def case(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Atomic source authority')
    paths, originals = [], []
    for index in range(2):
        raw = ('\ufeffOriginal α ' + str(index) + '\r\nline\f\f'
               + 'Exact quote 😀 ' + str(index) + '\f').encode('utf-8')
        path = tmp_path / ('book-' + str(index) + '.txt')
        path.write_bytes(raw)
        paths.append(path)
        originals.append(raw)
    profile = OriginalTextProfile(256 * 1024, 128 * 1024, 4)
    batch = app.plan_import_batch_page(workspace, paths, source_profile=profile,
                                      file_budget=2, entry_budget=8, timeout=30)
    assert batch['version'] == 3 and batch['counts']['queued'] == 2
    value = SimpleNamespace(app=app, workspace=workspace, profile=profile, batch=batch,
                            paths=paths, originals=originals, policy=AtomicImportGroup())
    value.entries = freeze(value)
    try:
        yield value
    finally:
        assert app.close_search() is True


def journal_rows(case):
    path = case.app.root / 'imports.sqlite'
    if not path.exists():
        return ()
    with closing(sqlite3.connect(path)) as db:
        return tuple(db.execute('SELECT id,state FROM job ORDER BY id'))


def no_group_publication(case):
    with case.app.read(case.workspace) as db:
        for table in ('catalog_edition', 'revision', 'sealed', 'page', 'indexed',
                      'import_publication'):
            assert db.execute('SELECT count(*) FROM ' + table).fetchone()[0] == 0
    assert all(state not in ('complete', 'superseded') for _, state in journal_rows(case))
    assert all(path.read_bytes() == raw for path, raw in zip(case.paths, case.originals))


def staged_counter(monkeypatch):
    state = dict(count=0, group=None)
    actual = _AtomicCatalogGroup.defer

    def defer(group, ingest, row, plan):
        actual(group, ingest, row, plan)
        state['count'] += 1
        state['group'] = group

    monkeypatch.setattr(_AtomicCatalogGroup, 'defer', defer)
    return state


def change_retained(case):
    manifest = case.batch['rows'][0]['manifest']
    path = case.app.assets_dir / (manifest['sha256'] + '.txt')
    before = path.stat()
    raw = path.read_bytes()
    changed = raw.replace(b'Original', b'Changed!', 1)
    assert len(changed) == len(raw) and changed != raw
    path.write_bytes(changed)
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))


def committed_without_journal_settlement(case, monkeypatch):
    def interrupted(group, results):
        assert group.committed and not group.storage.db.in_transaction
        raise SystemExit(73)

    with monkeypatch.context() as patch:
        patch.setattr(_AtomicCatalogGroup, 'settle', interrupted)
        with pytest.raises(SystemExit) as failure:
            case.app._import_group(case.workspace, case.entries, atomic_group=case.policy)
        assert failure.value.code == 73
    with case.app.read(case.workspace) as db:
        assert db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 2
        receipts = tuple(tuple(row) for row in db.execute(
            'SELECT revision,request_id,attempt,sha256 FROM import_publication ORDER BY revision'))
    checked = LibraryApp(case.app.root)
    try:
        results = []
        for record, attempt in case.entries:
            current = worker.load_request(case.app.root, record['request_id'])
            value = worker._reconcile_publication_in_app(
                checked, current, record['request_id'], attempt.attempt_id)
            assert value is not None and value['state'] == 'complete'
            results.append(dict(value, request_id=record['request_id']))
    finally:
        assert checked.close_search() is True
    assert all(state == 'pending' for _, state in journal_rows(case))
    return tuple(results), receipts


def test_real_group_keeps_every_exact_original_segment_and_distinct_receipt(case):
    results = case.app._import_group(case.workspace, case.entries, atomic_group=case.policy)
    assert tuple(result['request_id'] for result in results) == tuple(
        row['request_id'] for row in case.batch['rows'])
    assert all(result['state'] == 'complete' and result['verified'] is True
               and result['completed'] == result['total'] == 4 for result in results)
    with case.app.read(case.workspace) as db:
        for row, result, original in zip(case.batch['rows'], results, case.originals):
            saved = tuple(value[0] for value in db.execute(
                'SELECT raw FROM page WHERE revision=? ORDER BY ordinal', (result['id'],)))
            assert saved == tuple(original.decode('utf-8-sig').split('\f'))
            receipt = db.execute('SELECT request_id,attempt FROM import_publication '
                                 'WHERE revision=?', (result['id'],)).fetchone()
            record = worker.load_request(case.app.root, row['request_id'])
            assert tuple(receipt) == (row['request_id'], record['attempt'])
            assert (case.app.assets_dir / (row['manifest']['sha256'] + '.txt')).read_bytes() == original
    assert all(state == 'complete' for _, state in journal_rows(case))


@pytest.mark.parametrize('limit', ['requests', 'sources', 'fragments', 'checkpoints'])
def test_explicit_group_refuses_selected_limit_without_any_catalog_commit(case, limit):
    changes = {
        'requests': dict(maximum_requests=1),
        'sources': dict(maximum_source_bytes=sum(row['manifest']['size']
                                               for row in case.batch['rows']) - 1),
        'fragments': dict(maximum_fragments=7),
        'checkpoints': dict(maximum_checkpoint_bytes=1),
    }
    with pytest.raises(ValueError):
        case.app._import_group(case.workspace, case.entries,
                               atomic_group=replace(case.policy, **changes[limit]))
    no_group_publication(case)


def test_surviving_later_checkpoints_are_charged_before_earlier_new_writes(case, monkeypatch):
    actual = _AtomicCatalogGroup.defer

    def interrupt(group, ingest, row, plan):
        actual(group, ingest, row, plan)
        raise SystemExit(73)

    with monkeypatch.context() as patch:
        patch.setattr(_AtomicCatalogGroup, 'defer', interrupt)
        with pytest.raises(SystemExit):
            case.app._import_group(case.workspace, case.entries[1:], atomic_group=case.policy)
    no_group_publication(case)
    with closing(sqlite3.connect(case.app.root / 'imports.sqlite')) as db:
        before = tuple(db.execute('SELECT job,ordinal,payload,digest FROM checkpoint ORDER BY job,ordinal'))
        charged = sum(len(row[2].encode('utf-8')) for row in before)
    assert len(before) == 4 and charged > 0
    case.entries = freeze(case)
    with pytest.raises(ValueError):
        case.app._import_group(case.workspace, case.entries,
            atomic_group=replace(case.policy, maximum_checkpoint_bytes=charged))
    with closing(sqlite3.connect(case.app.root / 'imports.sqlite')) as db:
        after = tuple(db.execute('SELECT job,ordinal,payload,digest FROM checkpoint ORDER BY job,ordinal'))
    assert after == before
    no_group_publication(case)


@pytest.mark.parametrize('field', ['raw_text', 'provenance'])
def test_self_consistent_surviving_checkpoint_still_must_match_source(case, monkeypatch, field):
    with monkeypatch.context() as patch:
        staged = staged_counter(patch)
        with pytest.raises(InterruptedError):
            case.app._import_group(case.workspace, case.entries, atomic_group=case.policy,
                                   cancelled=lambda: staged['count'] == 2)
    no_group_publication(case)
    with closing(sqlite3.connect(case.app.root / 'imports.sqlite')) as db:
        row = db.execute('SELECT job,ordinal,payload FROM checkpoint WHERE ordinal=1 '
                         'ORDER BY job LIMIT 1').fetchone()
        value = json.loads(row[2])
        if field == 'raw_text':
            value[field] = value[field].replace('Original', 'Changed!', 1)
        else:
            value[field]['field'] += 1
        payload = canonical(value)
        db.execute('UPDATE checkpoint SET payload=?,digest=? WHERE job=? AND ordinal=?',
                   (payload, sha256(payload.encode('utf-8')).hexdigest(), row[0], row[1]))
        db.commit()
    case.entries = freeze(case)
    with pytest.raises(ValueError):
        case.app._import_group(case.workspace, case.entries, atomic_group=case.policy)
    no_group_publication(case)


@pytest.mark.parametrize('change', ['source', 'title', 'attempt', 'historical_origin', 'root'])
def test_last_real_cancel_callback_cannot_change_an_earlier_staged_authority(
        case, tmp_path, monkeypatch, change):
    original_root = case.app.root
    foreign = tmp_path / 'foreign'
    foreign.mkdir()
    with monkeypatch.context() as patch:
        staged = staged_counter(patch)
        changed = False

        def cancelled():
            nonlocal changed
            if staged['count'] != 2 or changed:
                return False
            changed = True
            if change == 'source':
                change_retained(case)
            elif change == 'root':
                patch.setattr(case.app, 'root', foreign)
            else:
                request_id = case.entries[0][0]['request_id']
                record = worker.load_request(original_root, request_id)
                if change == 'title':
                    record['metadata']['title'] = 'Late different title'
                elif change == 'attempt':
                    record['attempt'] = uuid4().hex
                else:
                    origin_id = uuid4().hex
                    record['historical_origin'] = request_origin(dict(
                        schema='carr-historical-import-origin/1',
                        archive_sha256='1' * 64, record_sha256='2' * 64,
                        request_id=origin_id, job=None, checkpoints=0,
                        source_sha256=record['expected_manifest']['sha256'],
                        review_sha256='3' * 64, record='import-requests/' + origin_id + '.json',
                        row_id=None), record['expected_manifest'], record['asset_sha256'])
                worker._store(original_root, request_id, record)
            return False

        with pytest.raises((ValueError, OSError, RuntimeError)):
            case.app._import_group(case.workspace, case.entries, atomic_group=case.policy,
                                   cancelled=cancelled)
        assert changed
    no_group_publication(case)


def test_final_complete_graph_check_rolls_back_every_group_member(case, monkeypatch):
    actual = _AtomicCatalogGroup.defer

    def corrupt_after_stage(group, ingest, row, plan):
        actual(group, ingest, row, plan)
        if len(group.staged) == 2:
            page = group.storage.db.execute('SELECT min(id) FROM indexed').fetchone()[0]
            assert page is not None
            group.storage.db.execute('DELETE FROM indexed WHERE id=?', (page,))

    monkeypatch.setattr(_AtomicCatalogGroup, 'defer', corrupt_after_stage)
    with pytest.raises(ValueError):
        case.app._import_group(case.workspace, case.entries, atomic_group=case.policy)
    no_group_publication(case)


def test_damaged_baseline_is_rejected_before_any_new_source_stage(case, monkeypatch):
    first = case.app._import_group(case.workspace, case.entries[:1], atomic_group=case.policy)[0]
    with closing(sqlite3.connect(case.app.database)) as db:
        page = db.execute('SELECT min(id) FROM indexed').fetchone()[0]
        db.execute('DELETE FROM indexed WHERE id=?', (page,))
        db.commit()
    attempted = []
    actual = case.app._import_file

    def observe(*args, **kwargs):
        attempted.append(True)
        return actual(*args, **kwargs)

    monkeypatch.setattr(case.app, '_import_file', observe)
    with pytest.raises(ValueError):
        case.app._import_group(case.workspace, case.entries[1:], atomic_group=case.policy)
    assert attempted == []
    with case.app.read(case.workspace) as db:
        assert tuple(row[0] for row in db.execute('SELECT id FROM revision')) == (first['id'],)
        assert db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 1
    second = case.batch['rows'][1]
    assert not (case.app.assets_dir / (second['manifest']['sha256'] + '.txt')).exists()


def test_postcommit_journals_recover_only_existing_receipts_without_republication(case, monkeypatch):
    results, receipts = committed_without_journal_settlement(case, monkeypatch)

    def no_publication(*args, **kwargs):
        raise AssertionError('Journal recovery must never run the import producer.')

    monkeypatch.setattr(case.app, '_import_file', no_publication)
    repaired = case.app._settle_import_group(case.entries, results, atomic_group=case.policy)
    assert all(result['state'] == 'complete' for result in repaired)
    assert all(state == 'complete' for _, state in journal_rows(case))
    with case.app.read(case.workspace) as db:
        assert tuple(tuple(row) for row in db.execute(
            'SELECT revision,request_id,attempt,sha256 FROM import_publication ORDER BY revision')) == receipts


@pytest.mark.parametrize('change', ['earlier_source', 'earlier_request'])
def test_recovery_rechecks_earlier_authorities_after_last_real_source_validation(
        case, monkeypatch, change):
    results, receipts = committed_without_journal_settlement(case, monkeypatch)
    actual = _AtomicCatalogGroup.validate
    seen = []

    def change_after_last(group, entry, job, **kwargs):
        value = actual(group, entry, job, **kwargs)
        seen.append(job)
        if len(seen) == 2:
            if change == 'earlier_source':
                change_retained(case)
            else:
                record = worker.load_request(case.app.root, case.entries[0][0]['request_id'])
                record['metadata']['title'] = 'Changed during recovery'
                worker._store(case.app.root, record['request_id'], record)
        return value

    monkeypatch.setattr(_AtomicCatalogGroup, 'validate', change_after_last)
    with pytest.raises((ValueError, RuntimeError)):
        case.app._settle_import_group(case.entries, results, atomic_group=case.policy)
    assert len(seen) == 2
    assert all(state == 'pending' for _, state in journal_rows(case))
    with case.app.read(case.workspace) as db:
        assert tuple(tuple(row) for row in db.execute(
            'SELECT revision,request_id,attempt,sha256 FROM import_publication ORDER BY revision')) == receipts
