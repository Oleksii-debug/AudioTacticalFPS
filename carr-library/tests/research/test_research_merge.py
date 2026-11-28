"""Real current research graphs, explicit conflicts and fresh-root publication."""
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import threading
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp, _CatalogPublisher
from carr_library.catalog.registration import Registration
from carr_library.ingest.source_profiles import OriginalTextProfile
from carr_library.backup_capacity import LARGE_SOURCE_PROFILE, RESEARCH_LIBRARY_PROFILE
from carr_library.library_backup import create_backup, restore_backup, INCOMPLETE
from carr_library.operations.broker import ResourceBroker
from carr_library.research.academic_library import AcademicLibrary
from carr_library.storage.revisions import Storage, Page, CURRENT_SCHEMA_VERSION
from carr_library import research_merge as merging


def inventory(root):
    return {str(path.relative_to(root)): sha256(path.read_bytes()).hexdigest()
            for path in root.rglob('*') if path.is_file()}


def logical(app):
    # Independent complete canonical research snapshot. Only the internal page
    # rowid and the derived FTS/index tables are deliberately excluded.
    tables = ('workspace', 'workspace_meta', 'catalog_asset', 'catalog_work',
              'catalog_author', 'catalog_edition', 'catalog_collection', 'catalog_membership',
              'revision', 'page', 'sealed', 'active', 'source_metadata', 'source_page_review',
              'research_topic', 'research_evidence', 'research_saved_query', 'research_tag',
              'research_evidence_tag', 'academic_reference', 'import_publication')
    with app.read() as db:
        result = {}
        for table in tables:
            columns = ('revision,ordinal,physical,printed,verified,raw,digest'
                       if table == 'page' else '*')
            rows = [tuple(row) for row in db.execute('SELECT ' + columns + ' FROM ' + table)]
            result[table] = sorted(rows, key=repr)
        return result


@pytest.fixture
def factory(tmp_path):
    opened = []
    def create(label, *, history=True):
        app = LibraryApp(tmp_path / (label + '-library'))
        opened.append(app)
        workspace = app.create_workspace(label, 'Exact workspace description')
        collection = app.create_collection(workspace, 'Selected sources')
        parent = app.create_topic(workspace, 'Parent')
        child = app.create_topic(workspace, 'Child', parent=parent)
        text = 'Needle exact Україна e\u0301 — Žilina.\r\nSecond line.\fTail without inferred page labels.'
        result = app.add_text(workspace, 'Original title', text, authors=('Автор',),
                              work_id='same-scoped-work', edition_id='same-scoped-edition',
                              collections=(collection,))
        assert result['state'] == 'complete'
        hit, = app.search(workspace, 'Needle')
        evidence = app.save_hit(workspace, child, hit.ref, hit.revision, label + ' exact note')
        app.set_evidence_tags(workspace, child, evidence, ('tag one', 'tag two'))
        query = app.save_query(workspace, child, 'Saved literal', 'Needle')
        with app.write(workspace) as db:
            reference = AcademicLibrary(db, workspace).create(
                title='Exact linked reference', authors=('Jane Author',), notes=label,
                edition_id=hit.edition_id, year='2026', tags=('saved',))
        if history:
            app.update_metadata(workspace, hit.edition_id, title='Current title',
                                authors=('Current Author',), language='uk',
                                expected_metadata=app.edition_metadata(workspace, hit.edition_id))
        ResourceBroker.for_app(app.root)
        return SimpleNamespace(app=app, workspace=workspace, collection=collection,
            parent=parent, topic=child, evidence=evidence, query=query, reference=reference,
            original=text, snapshot=logical(app), saved=app.evidence(workspace, child))
    yield create
    for app in opened:
        assert app.close_search()


def backup(item, path):
    checksum = create_backup(item.app, path)
    return path, checksum


def merge_pair(tmp_path, left, right):
    a, ah = backup(left, tmp_path / 'left-backup')
    b, bh = backup(right, tmp_path / 'right-backup')
    action = merging.ResearchContentMerge(a, ah, b, bh, tmp_path / 'merged', app=left.app)
    return action, a, b


def assert_content(item, app):
    assert app.evidence(item.workspace, item.topic) == item.saved
    assert app.run_query(item.workspace, item.topic, item.query)
    assert app.evidence_tags(item.workspace, item.topic, item.evidence) == ('tag one', 'tag two')
    hit, = app.search(item.workspace, item.original.split('\f')[0], collection=item.collection)
    assert app.copy(item.workspace, hit.ref, hit.revision, 'quote') == hit.quote
    assert hit.quote == item.original.split('\f')[0]
    with app.read(item.workspace) as db:
        assert AcademicLibrary(db, item.workspace).get(item.reference.id) == item.reference
    return hit


def test_disjoint_full_graphs_keep_history_evidence_exact_ids_and_sources(factory, tmp_path):
    left, right = factory('Left'), factory('Right')
    action, a, b = merge_pair(tmp_path, left, right)
    before = inventory(a), inventory(b)
    preview = action.prepare()
    description = json.loads(preview.payload)
    assert description['profile'] == merging.PROFILE
    assert {row['state'] for row in description['workspaces']} == {'left_only', 'right_only'}
    assert not description['incompatible_stable_ids']
    assert all(description['omitted'][side] for side in ('left', 'right'))
    assert 'operational' in description['notice'] and 'audio' in description['notice']
    result = action.merge(preview, {left.workspace: 'left', right.workspace: 'right'},
                          acknowledged_omissions=True)
    restored = LibraryApp(result.path)
    try:
        expected = {table: sorted(set(left.snapshot[table] + right.snapshot[table]), key=repr)
                    for table in left.snapshot}
        assert logical(restored) == expected
        assert_content(left, restored)
        assert_content(right, restored)
        with restored.read() as db:
            assert db.execute('SELECT count(*) FROM sealed').fetchone()[0] == 4
            assert db.execute('SELECT count(*) FROM indexed').fetchone()[0] == 4
            assert db.execute("SELECT count(*) FROM page_fts WHERE page_fts MATCH 'Needle'").fetchone()[0] == 2
            ids = [row[0] for row in db.execute('SELECT id FROM page')]
            assert len(ids) == len(set(ids)) == 8
        assert len(tuple(restored.assets_dir.iterdir())) == 1
        assert next(restored.assets_dir.iterdir()).read_bytes() == left.original.encode('utf-8')
        assert not (result.path / 'state' / 'operations' / 'resources.json').exists()
        assert not (result.path / 'imports.sqlite').exists()
        assert not (result.path / INCOMPLETE).exists()
        followup = tmp_path / 'merged-full-backup'
        checksum = create_backup(restored, followup)
        final_root = restore_backup(followup, tmp_path / 'merged-roundtrip', checksum)
        final = LibraryApp(final_root)
        try:
            assert logical(final) == expected
            assert_content(left, final)
            assert_content(right, final)
        finally:
            assert final.close_search()
    finally:
        assert restored.close_search()
    assert (inventory(a), inventory(b)) == before
    assert not list(tmp_path.glob('.carr-research-merge-*'))


def test_identical_workspace_needs_one_whole_side_and_deduplicates(factory, tmp_path):
    left = factory('One')
    a, ah = backup(left, tmp_path / 'left-backup')
    b, bh = backup(left, tmp_path / 'right-backup')
    action = merging.ResearchContentMerge(a, ah, b, bh, tmp_path / 'merged', app=left.app)
    preview = action.prepare()
    row, = json.loads(preview.payload)['workspaces']
    assert row['state'] == 'identical'
    result = action.merge(preview, {left.workspace: 'right'}, acknowledged_omissions=True)
    app = LibraryApp(result.path)
    try:
        assert logical(app) == left.snapshot
        assert_content(left, app)
    finally:
        assert app.close_search()


@pytest.mark.parametrize('side', ['left', 'right'])
def test_conflicting_workspace_chooses_complete_snapshot_without_retargeting(factory, tmp_path, side):
    left = factory('Conflict')
    a, ah = backup(left, tmp_path / 'left-backup')
    left.app.rename_workspace(left.workspace, 'Changed on right')
    with left.app.write(left.workspace) as db:
        db.execute('UPDATE research_evidence SET note=? WHERE workspace=? AND topic=? AND id=?',
                   ('Right note, same immutable anchor', left.workspace, left.topic, left.evidence))
    right_snapshot = logical(left.app)
    b, bh = backup(left, tmp_path / 'right-backup')
    action = merging.ResearchContentMerge(a, ah, b, bh, tmp_path / 'merged', app=left.app)
    preview = action.prepare()
    row, = json.loads(preview.payload)['workspaces']
    assert row['state'] == 'conflict' and row['left']['sha256'] != row['right']['sha256']
    result = action.merge(preview, {left.workspace: side}, acknowledged_omissions=True)
    app = LibraryApp(result.path)
    try:
        assert logical(app) == (left.snapshot if side == 'left' else right_snapshot)
        evidence, = app.evidence(left.workspace, left.topic)
        assert evidence.anchor == left.saved[0].anchor
        assert evidence.note == (left.saved[0].note if side == 'left' else 'Right note, same immutable anchor')
    finally:
        assert app.close_search()


def test_cross_workspace_global_revision_collision_is_previewed_and_refused(tmp_path):
    inputs, originals = [], []
    for label in ('left', 'right'):
        app = LibraryApp(tmp_path / (label + '-library'))
        workspace = app.create_workspace(label)
        raw = ('Needle ' + label).encode()
        digest = sha256(raw).hexdigest()
        app.assets.retain(raw, 'text/plain', digest)
        registration = Registration('work', 'edition',
            dict(sha256=digest, mime='text/plain', size=len(raw)), title=label)
        with closing(Storage(app.database, schema_version=CURRENT_SCHEMA_VERSION)) as storage:
            _CatalogPublisher(storage, registration).publish_revision(
                workspace, 'edition', 'fixed-shared-revision', digest, '{}', (Page(raw.decode()),))
        folder = tmp_path / (label + '-backup')
        checksum = create_backup(app, folder)
        inputs.append((folder, checksum, workspace))
        originals.append(inventory(folder))
        assert app.close_search()
    left, right = inputs
    action = merging.ResearchContentMerge(*left[:2], *right[:2], tmp_path / 'merged', app=app)
    preview = action.prepare()
    conflict, = json.loads(preview.payload)['incompatible_stable_ids']
    assert conflict == dict(kind='revision', identity='fixed-shared-revision',
                            left_workspaces=[left[2]], right_workspaces=[right[2]])
    with pytest.raises(ValueError, match='incompatible stable identities'):
        action.merge(preview, {left[2]: 'left', right[2]: 'right'}, acknowledged_omissions=True)
    assert not action.destination.exists()
    result = action.merge(preview, {left[2]: 'left', right[2]: 'omit'}, acknowledged_omissions=True)
    app = LibraryApp(result.path)
    try:
        assert [w.id for w in app.workspaces()] == [left[2]]
        assert app.search(left[2], 'Needle')
    finally:
        assert app.close_search()
    assert [inventory(row[0]) for row in inputs] == originals


@pytest.mark.parametrize('invalid', ['missing-choice', 'unavailable-side', 'all-omitted', 'no-ack', 'forged-preview'])
def test_explicit_exact_preview_and_choices_are_required(factory, tmp_path, invalid):
    left, right = factory('Left', history=False), factory('Right', history=False)
    action, a, b = merge_pair(tmp_path, left, right)
    preview = action.prepare()
    choices, ack = {left.workspace: 'left', right.workspace: 'right'}, True
    if invalid == 'missing-choice':
        choices.pop(right.workspace)
    elif invalid == 'unavailable-side':
        choices[left.workspace] = 'right'
    elif invalid == 'all-omitted':
        choices = dict.fromkeys(choices, 'omit')
    elif invalid == 'no-ack':
        ack = False
    else:
        preview = merging.MergePreview(preview.payload, action)
    before = inventory(a), inventory(b)
    with pytest.raises(ValueError):
        action.merge(preview, choices, acknowledged_omissions=ack)
    assert not action.destination.exists() and (inventory(a), inventory(b)) == before


@pytest.mark.parametrize('damage', ['original', 'database', 'manifest'])
def test_invalid_input_never_reaches_copy_or_destination(factory, tmp_path, monkeypatch, damage):
    left, right = factory('Left', history=False), factory('Right', history=False)
    action, a, b = merge_pair(tmp_path, left, right)
    if damage == 'original':
        next((a / 'originals').iterdir()).unlink()
    elif damage == 'database':
        with (a / 'library.sqlite').open('ab') as stream:
            stream.write(b'damaged')
    else:
        (a / 'manifest.json').write_text('{}')
    def forbidden(*args, **kwargs):
        raise AssertionError('No research copy before full input verification')
    monkeypatch.setattr(action, '_copy_workspace', forbidden)
    with pytest.raises(ValueError):
        action.prepare()
    assert not action.destination.exists()


@pytest.mark.parametrize('error_type', [RuntimeError, KeyboardInterrupt, SystemExit])
def test_fault_after_real_graph_copy_rolls_back_and_closes_private_databases(factory, tmp_path, monkeypatch, error_type):
    left, right = factory('Left'), factory('Right')
    action, a, b = merge_pair(tmp_path, left, right)
    preview, before = action.prepare(), (inventory(a), inventory(b))
    original = action._copy_workspace
    reached = []
    def fault(db, incoming, identity, check):
        original(db, incoming, identity, check)
        assert db.execute('SELECT count(*) FROM research_evidence').fetchone()[0] == 1
        assert db.execute('SELECT count(*) FROM page').fetchone()[0] == 4
        path = Path(db.execute('PRAGMA database_list').fetchone()[2])
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as reader:
            assert reader.execute('SELECT count(*) FROM workspace').fetchone()[0] == 0
        reached.append(path)
        raise error_type('Actual rows copied, before commit')
    monkeypatch.setattr(action, '_copy_workspace', fault)
    with pytest.raises(error_type, match='Actual rows'):
        action.merge(preview, {left.workspace: 'left', right.workspace: 'right'},
                     acknowledged_omissions=True)
    assert len(reached) == 1 and not reached[0].exists()
    assert not action.destination.exists()
    assert (inventory(a), inventory(b)) == before
    assert not list(tmp_path.glob('.carr-research-merge-*'))


def test_real_sqlite_validation_progress_remains_cancellable(factory, tmp_path, monkeypatch):
    left, right = factory('Left'), factory('Right')
    action, _, _ = merge_pair(tmp_path, left, right)
    preview = action.prepare()
    original, validating, observed = Storage.rebuild, threading.Event(), []
    def rebuild(storage):
        validating.set()
        try:
            return original(storage)
        finally:
            validating.clear()
    def cancelled():
        if validating.is_set():
            observed.append(True)
            return True
        return False
    monkeypatch.setattr(Storage, 'rebuild', rebuild)
    with pytest.raises(InterruptedError):
        action.merge(preview, {left.workspace: 'left', right.workspace: 'right'},
                     acknowledged_omissions=True, cancelled=cancelled)
    assert observed and not action.destination.exists()


def test_source_directory_replacement_after_preview_is_refused(factory, tmp_path):
    left, right = factory('Left', history=False), factory('Right', history=False)
    action, a, _ = merge_pair(tmp_path, left, right)
    preview = action.prepare()
    old = a.with_name('old-left')
    a.rename(old)
    a.mkdir()
    try:
        with pytest.raises(ValueError, match='changed'):
            action.merge(preview, {left.workspace: 'left', right.workspace: 'right'},
                         acknowledged_omissions=True)
        assert not action.destination.exists()
    finally:
        a.rmdir()
        old.rename(a)


def test_existing_output_and_undersized_staging_are_refused_before_restore(factory, tmp_path, monkeypatch):
    left, right = factory('Left', history=False), factory('Right', history=False)
    a, ah = backup(left, tmp_path / 'left-backup')
    b, bh = backup(right, tmp_path / 'right-backup')
    occupied = tmp_path / 'occupied'
    occupied.mkdir()
    (occupied / 'keep').write_bytes(b'unchanged')
    with pytest.raises(FileExistsError):
        merging.ResearchContentMerge(a, ah, b, bh, occupied, app=left.app)
    action = merging.ResearchContentMerge(a, ah, b, bh, tmp_path / 'merged', app=left.app,
                                          policy=replace(merging.MergePolicy(), staging_bytes=1))
    def forbidden(*args, **kwargs):
        raise AssertionError('No restore after failed measured staging admission')
    monkeypatch.setattr(merging.library_backup, 'restore_backup', forbidden)
    with pytest.raises(ValueError, match='staging-byte'):
        action.prepare()
    assert (occupied / 'keep').read_bytes() == b'unchanged' and not action.destination.exists()


def test_completed_real_publication_wins_over_late_cancellation(factory, tmp_path, monkeypatch):
    left, right = factory('Left', history=False), factory('Right', history=False)
    action, _, _ = merge_pair(tmp_path, left, right)
    preview, stopped = action.prepare(), threading.Event()
    original = merging.library_backup.restore_backup
    def restore(source, destination, checksum, **options):
        result = original(source, destination, checksum, **options)
        if Path(destination) == action.destination:
            assert not (result / INCOMPLETE).exists()
            stopped.set()
        return result
    monkeypatch.setattr(merging.library_backup, 'restore_backup', restore)
    result = action.merge(preview, {left.workspace: 'left', right.workspace: 'right'},
                          acknowledged_omissions=True, cancelled=stopped.is_set)
    assert stopped.is_set() and result.path == action.destination
    app = LibraryApp(result.path)
    try:
        assert len(app.workspaces()) == 2
        assert_content(left, app)
        assert_content(right, app)
    finally:
        assert app.close_search()


def test_actual_owned_import_receipt_is_preserved_without_request_replay(factory, tmp_path):
    left, right = factory('Left', history=False), factory('Right', history=False)
    sources = {}
    # Inline add_text has no supervising attempt receipt. Seed both sides
    # through the real owned importer before checking the nonempty union.
    for label, item in (('left', left), ('right', right)):
        previous = tmp_path / (label + '-owned-before.txt')
        raw = (label + ' prior owned receipt.').encode('utf-8')
        previous.write_bytes(raw)
        sources[previous] = raw
        result = item.app.import_file(item.workspace, previous, title=label + ' prior import',
            source_profile=OriginalTextProfile(len(raw), len(raw), 1))
        assert result['state'] == 'complete' and result['isolated'] and result['verified']
    source = tmp_path / 'owned-source.txt'
    raw = b'Genuine child receipt source.'
    source.write_bytes(raw)
    sources[source] = raw
    with left.app.read() as db:
        earlier_receipts = {tuple(row) for row in db.execute('SELECT * FROM import_publication')}
    imported = left.app.import_file(left.workspace, source, title='Owned import',
                                    source_profile=OriginalTextProfile(len(raw), len(raw), 1))
    assert imported['state'] == 'complete' and imported['isolated'] and imported['verified']
    with left.app.read() as db:
        left_receipts = {tuple(row) for row in db.execute('SELECT * FROM import_publication')}
    receipt, = left_receipts - earlier_receipts
    assert earlier_receipts and earlier_receipts < left_receipts
    with right.app.read() as db:
        right_receipts = {tuple(row) for row in db.execute('SELECT * FROM import_publication')}
    assert right_receipts and receipt not in right_receipts
    a, b = tmp_path / 'left-backup', tmp_path / 'right-backup'
    ah = create_backup(left.app, a, capacity_profile=LARGE_SOURCE_PROFILE)
    bh = create_backup(right.app, b, capacity_profile=LARGE_SOURCE_PROFILE)
    before = inventory(a), inventory(b)
    action = merging.ResearchContentMerge(a, ah, b, bh, tmp_path / 'merged',
                                         app=left.app, capacity_profile=LARGE_SOURCE_PROFILE)
    preview = action.prepare()
    assert any('import' in value for value in json.loads(preview.payload)['omitted']['left'])
    result = action.merge(preview, {left.workspace: 'left', right.workspace: 'right'},
                          acknowledged_omissions=True)
    app = LibraryApp(result.path)
    try:
        with app.read() as db:
            restored_receipts = {tuple(row) for row in db.execute('SELECT * FROM import_publication')}
            assert restored_receipts == left_receipts | right_receipts
            assert receipt in restored_receipts
        assert app.import_requests(left.workspace) == ()
        hit, = app.search(left.workspace, 'Genuine child receipt source.')
        assert app.copy(left.workspace, hit.ref, hit.revision, 'quote') == 'Genuine child receipt source.'
    finally:
        assert app.close_search()
    assert (inventory(a), inventory(b)) == before
    assert all(path.read_bytes() == value for path, value in sources.items())


def test_genuine_cancellation_callback_cannot_reenter_or_replace_active_preview(factory, tmp_path):
    left, right = factory('Left', history=False), factory('Right', history=False)
    action, _, _ = merge_pair(tmp_path, left, right)
    attempts = []
    def cancelled():
        if not attempts:
            attempts.append(True)
            with pytest.raises(ValueError, match='already active'):
                action.prepare()
        return False
    preview = action.prepare(cancelled=cancelled)
    assert attempts and action._preview is preview
    with pytest.raises(InterruptedError):
        action.merge(preview, {left.workspace: 'left', right.workspace: 'right'},
                     acknowledged_omissions=True, cancelled=lambda: True)
    # The same owner is released after cancellation and can be explicitly retried.
    current = action.prepare()
    assert current is not preview and not action.destination.exists()


@pytest.mark.parametrize('profile', [None, LARGE_SOURCE_PROFILE, RESEARCH_LIBRARY_PROFILE])
def test_current_backup_capacity_profiles_keep_exact_graph_and_output_envelope(factory, tmp_path, profile):
    left, right = factory('Left', history=False), factory('Right', history=False)
    a, b = tmp_path / 'left-backup', tmp_path / 'right-backup'
    ah = create_backup(left.app, a, capacity_profile=profile)
    bh = create_backup(right.app, b, capacity_profile=profile)
    before = inventory(a), inventory(b)
    action = merging.ResearchContentMerge(a, ah, b, bh, tmp_path / 'merged',
                                         app=left.app, capacity_profile=profile)
    preview = action.prepare()
    assert json.loads(preview.payload)['capacity_profile'] == profile
    result = action.merge(preview, {left.workspace: 'left', right.workspace: 'right'},
                          acknowledged_omissions=True)
    app = LibraryApp(result.path)
    try:
        expected = {table: sorted(set(left.snapshot[table] + right.snapshot[table]), key=repr)
                    for table in left.snapshot}
        assert logical(app) == expected
        assert_content(left, app)
        assert_content(right, app)
        followup = tmp_path / 'followup-backup'
        checksum = create_backup(app, followup, capacity_profile=profile)
        manifest = json.loads((followup / 'manifest.json').read_text(encoding='utf-8'))
        assert manifest.get('capacity_profile') == profile
        assert (manifest['version'] == 6) == (profile is not None)
        verified = merging.library_backup.verify_backup(followup, checksum)
        assert verified is not None
    finally:
        assert app.close_search()
    assert (inventory(a), inventory(b)) == before
    assert not result.cleanup_pending


def test_named_input_requires_explicit_covering_output_profile_before_restore(factory, tmp_path, monkeypatch):
    left, right = factory('Left', history=False), factory('Right', history=False)
    a, b = tmp_path / 'left-backup', tmp_path / 'right-backup'
    ah = create_backup(left.app, a, capacity_profile=RESEARCH_LIBRARY_PROFILE)
    bh = create_backup(right.app, b, capacity_profile=RESEARCH_LIBRARY_PROFILE)
    def forbidden(*args, **kwargs):
        raise AssertionError('No private input restoration before explicit capacity consent.')
    monkeypatch.setattr(merging.library_backup, 'restore_backup', forbidden)
    for profile in (None, LARGE_SOURCE_PROFILE):
        action = merging.ResearchContentMerge(a, ah, b, bh, tmp_path / 'merged',
                                             app=left.app, capacity_profile=profile)
        with pytest.raises(ValueError, match='covering both inputs'):
            action.prepare()
    assert not (tmp_path / 'merged').exists()


def test_actual_shared_reservation_uses_captured_app_and_full_peak_staging(factory, tmp_path, monkeypatch):
    left, right = factory('Left', history=False), factory('Right', history=False)
    action, a, b = merge_pair(tmp_path, left, right)
    broker = ResourceBroker.for_app(left.app.root)
    preview = action.prepare()
    assert not broker.snapshot()['leases']
    original, observed = action._copy_workspace, []
    def copy(db, incoming, identity, check):
        leases = broker.snapshot()['leases']
        assert len(leases) == 1
        lease, = leases
        request = lease['request']
        assert lease['operation_id'].startswith('backup:research-merge:')
        assert request['cpu_slots'] == 1
        assert request['memory_bytes'] == action.policy.memory_bytes
        assert request['disk_bytes'] == action._staging_required
        assert Path(request['disk_path']) == tmp_path
        assert request['disk_bytes'] >= 64 * 1024**2
        assert not (a / 'runtime').exists() and not (b / 'runtime').exists()
        observed.append(identity)
        return original(db, incoming, identity, check)
    monkeypatch.setattr(action, '_copy_workspace', copy)
    result = action.merge(preview, {left.workspace: 'left', right.workspace: 'right'},
                          acknowledged_omissions=True)
    assert set(observed) == {left.workspace, right.workspace}
    assert result.path.is_dir() and not broker.snapshot()['leases']


def test_changed_captured_app_root_refuses_before_any_restore(factory, tmp_path, monkeypatch):
    left, right = factory('Left', history=False), factory('Right', history=False)
    action, _, _ = merge_pair(tmp_path, left, right)
    def forbidden(*args, **kwargs):
        raise AssertionError('Changed owner must never start backup restoration.')
    monkeypatch.setattr(merging.library_backup, 'restore_backup', forbidden)
    original = left.app.root
    try:
        left.app.root = right.app.root
        with pytest.raises(ValueError, match='captured application root changed'):
            action.prepare()
    finally:
        left.app.root = original
    assert not action.destination.exists()


def test_committed_result_survives_private_search_cleanup_attention(factory, tmp_path, monkeypatch):
    left, right = factory('Left', history=False), factory('Right', history=False)
    action, a, b = merge_pair(tmp_path, left, right)
    preview, before = action.prepare(), (inventory(a), inventory(b))
    original = LibraryApp.close_search
    observed = []
    def close(app, *args, **kwargs):
        result = original(app, *args, **kwargs)
        if app.root.name == 'merged' and app.root != action.destination:
            assert action.destination.is_dir()
            assert not (action.destination / INCOMPLETE).exists()
            observed.append(app.root)
            return False
        return result
    monkeypatch.setattr(LibraryApp, 'close_search', close)
    result = action.merge(preview, {left.workspace: 'left', right.workspace: 'right'},
                          acknowledged_omissions=True)
    assert observed and result.path == action.destination
    assert len(result.cleanup_pending) == 1 and str(result.path) in result.cleanup_pending[0]
    assert not ResourceBroker.for_app(left.app.root).snapshot()['leases']
    app = LibraryApp(result.path)
    try:
        assert_content(left, app)
        assert_content(right, app)
    finally:
        assert app.close_search()
    assert (inventory(a), inventory(b)) == before


def test_selected_vault_snapshot_exports_merge_through_same_full_backup_authority(factory, tmp_path):
    from carr_library import incremental_backup
    left, right = factory('Left'), factory('Right')
    inputs, repositories = [], []
    for name, item in (('left', left), ('right', right)):
        repository = tmp_path / (name + '-repository')
        incremental_backup.initialize_repository(repository)
        saved = incremental_backup.create_snapshot(item.app, repository,
                                                   capacity_profile=RESEARCH_LIBRARY_PROFILE)
        exported = incremental_backup.materialize_snapshot(repository, saved['snapshot_sha256'],
            tmp_path / (name + '-full'), capacity_profile=RESEARCH_LIBRARY_PROFILE)
        assert exported['backup_manifest_sha256'] == saved['backup_manifest_sha256']
        inputs.append((Path(exported['path']), exported['backup_manifest_sha256']))
        repositories.append(repository)
    action = merging.ResearchContentMerge(*inputs[0], *inputs[1], tmp_path / 'merged',
        app=left.app, capacity_profile=RESEARCH_LIBRARY_PROFILE)
    before = tuple(inventory(path) for path in (*repositories, *(pair[0] for pair in inputs)))
    preview = action.prepare()
    assert json.loads(preview.payload)['input_sha256'] == [pair[1] for pair in inputs]
    result = action.merge(preview, {left.workspace: 'left', right.workspace: 'right'},
                          acknowledged_omissions=True)
    output = LibraryApp(result.path)
    try:
        expected = {table: sorted(set(left.snapshot[table] + right.snapshot[table]), key=repr)
                    for table in left.snapshot}
        assert logical(output) == expected
        assert_content(left, output)
        assert_content(right, output)
        assert output.import_requests(left.workspace) == ()
        assert output.import_requests(right.workspace) == ()
    finally:
        assert output.close_search()
    assert tuple(inventory(path) for path in (*repositories, *(pair[0] for pair in inputs))) == before
