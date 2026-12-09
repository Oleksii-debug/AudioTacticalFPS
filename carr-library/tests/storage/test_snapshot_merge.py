"""Two genuine complete snapshots, explicit choices and fresh-root admission."""
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import os
import subprocess
import sys

import pytest

from carr_library.application import LibraryApp
from carr_library import library_backup as backup
from carr_library.snapshot_merge import Snapshot, merge_snapshots, preview_merge


def snapshot(app, folder):
    return Snapshot(str(folder), backup.create_backup(app, folder))


def inventory(folder):
    return {path.relative_to(folder).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in folder.rglob('*') if path.is_file()}


def choose(plan, value='first'):
    return {row.identity: value for row in plan.conflicts if not row.immutable}


@pytest.fixture
def branches(tmp_path):
    original = LibraryApp(tmp_path / 'original')
    ws = original.create_workspace('Спільна бібліотека')
    topic = original.create_topic(ws, 'Незмінна цитата')
    source = original.add_text(ws, 'Оригінал', 'Залізниця — точний текст.\r\nНаступний рядок.')
    hit, = original.search(ws, 'Залізниця')
    evidence = original.save_hit(ws, topic, hit.ref, hit.revision, 'Початкова нотатка')
    seed = snapshot(original, tmp_path / 'seed')
    a = LibraryApp(backup.restore_backup(seed.folder, tmp_path / 'first', seed.manifest_sha256))
    b = LibraryApp(backup.restore_backup(seed.folder, tmp_path / 'second', seed.manifest_sha256))
    return a, b, ws, topic, evidence, source


def edit_note(app, ws, topic, evidence, value):
    with app.write(ws) as db:
        db.execute('UPDATE research_evidence SET note=? WHERE workspace=? AND topic=? AND id=?',
                   (value, ws, topic, evidence))


def test_additive_same_library_merge_preserves_quotes_identities_and_both_sources(branches, tmp_path):
    a, b, ws, topic, evidence, source = branches
    anchor = a.evidence(ws, topic)[0].anchor
    a.add_text(ws, 'Перше доповнення', 'First independent addition.')
    b.add_text(ws, 'Друге доповнення', 'Second independent addition.')
    edit_note(a, ws, topic, evidence, 'First reviewed note')
    edit_note(b, ws, topic, evidence, 'Second reviewed note')
    first, second = snapshot(a, tmp_path / 'snap-a'), snapshot(b, tmp_path / 'snap-b')
    before = inventory(Path(first.folder)), inventory(Path(second.folder))
    plan = preview_merge(first, second)
    assert not plan.blocked
    note = next(row for row in plan.conflicts if row.kind == 'research_evidence')
    assert {row.kind for row in plan.conflicts} == {'research_evidence', 'pending_imports'}
    assert 'First reviewed note' in note.first
    assert 'Second reviewed note' in note.second
    choices = choose(plan, 'second')
    receipt = merge_snapshots(plan, choices, tmp_path / 'merged', confirmed=True)
    assert receipt['restored'] and receipt['automatic_execution'] is False
    assert receipt['plan_sha256'] == plan.sha256 and receipt['choices'] == choices
    merged = LibraryApp(receipt['path'])
    actual = merged.evidence(ws, topic)[0]
    assert actual.evidence_id == evidence and actual.anchor == anchor and actual.note == 'Second reviewed note'
    assert merged.search(ws, 'First') and merged.search(ws, 'Second')
    with merged.read(ws) as db:
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 3
    assert (inventory(Path(first.folder)), inventory(Path(second.folder))) == before
    final = snapshot(merged, tmp_path / 'merged-backup')
    reopened = LibraryApp(backup.restore_backup(final.folder, tmp_path / 'reopened', final.manifest_sha256))
    assert reopened.evidence(ws, topic)[0] == actual
    assert reopened.search(ws, 'First') and reopened.search(ws, 'Second')


def test_unrelated_workspaces_and_database_local_page_ids_merge(tmp_path):
    a, b = LibraryApp(tmp_path / 'a'), LibraryApp(tmp_path / 'b')
    aw, bw = a.create_workspace('First library'), b.create_workspace('Second library')
    a.add_text(aw, 'A', 'Original A')
    b.add_text(bw, 'B', 'Original B')
    first, second = snapshot(a, tmp_path / 'a-snap'), snapshot(b, tmp_path / 'b-snap')
    plan = preview_merge(first, second)
    assert {row.kind for row in plan.conflicts} == {'pending_imports'}
    result = merge_snapshots(plan, choose(plan), tmp_path / 'joined', confirmed=True)
    merged = LibraryApp(result['path'])
    assert {row.id for row in merged.workspaces()} == {aw, bw}
    assert merged.search(aw, 'Original') and merged.search(bw, 'Original')


def test_settings_conflict_and_complete_assistant_units_keep_inert_permissions(branches, tmp_path):
    from carr_library.assistant import AssistantService, Plan, Scope, Step
    from carr_library.reader.appearance import ReaderAppearancePreferences, save_appearance, load_appearance
    a, b, ws, *_ = branches
    output = tmp_path / 'old-output'
    output.mkdir()
    ids = []
    for app, zoom in ((a, 125), (b, 175)):
        save_appearance(app.root, ReaderAppearancePreferences(zoom_percent=zoom), expected_token=None)
        service = AssistantService(app)
        ident = service.submit(Plan(Scope(ws, output_root=output), (Step('library.search', {'query': 'Залізниця'}),)))
        assert service.run(ident).status == 'complete'
        service.store.control(ident, 'pause')
        ids.append(ident)
    first, second = snapshot(a, tmp_path / 'a-snap'), snapshot(b, tmp_path / 'b-snap')
    plan = preview_merge(first, second)
    assert {row.kind for row in plan.conflicts} == {'component', 'pending_imports'}
    result = merge_snapshots(plan, choose(plan), tmp_path / 'merged', confirmed=True)
    merged = LibraryApp(result['path'])
    assert load_appearance(merged.root).preferences.zoom_percent == 125
    service = AssistantService(merged)
    assert {row.id for row in service.jobs()} == set(ids)
    for ident in ids:
        with pytest.raises(PermissionError, match='review and submit'):
            service.resume(ident)
    for source in (first, second):
        for path in (Path(source.folder) / 'sidecars/state/assistant').glob('*.json'):
            assert (merged.root / 'state/assistant' / path.name).read_bytes() == path.read_bytes()


def test_conflicting_immutable_revision_is_visible_and_cannot_be_chosen(branches, tmp_path):
    from carr_library.storage.revisions import Page, Storage
    from contextlib import closing
    a, b, ws, _, _, source = branches
    for app, config in ((a, 'first extraction'), (b, 'second extraction')):
        with closing(Storage(app.database, schema_version=6)) as storage:
            storage.publish_revision(ws, source['edition'], 'f' * 32, source['asset'], config, [Page('Different retained extraction')])
    first, second = snapshot(a, tmp_path / 'a-snap'), snapshot(b, tmp_path / 'b-snap')
    plan = preview_merge(first, second)
    assert plan.blocked and any(row.kind == 'revision' and row.immutable for row in plan.conflicts)
    destination = tmp_path / 'refused'
    with pytest.raises(ValueError, match='immutable'):
        merge_snapshots(plan, {row.identity: 'first' for row in plan.conflicts}, destination, confirmed=True)
    assert not destination.exists()


@pytest.mark.parametrize(('second_request', 'second_attempt', 'blocked'), [
    ('c' * 32, 'd' * 32, True),
    ('e' * 32, 'd' * 32, False),
    ('c' * 32, 'e' * 32, False),
])
def test_import_publication_attempt_identity_is_reviewed_before_publication(
        branches, tmp_path, second_request, second_attempt, blocked):
    from contextlib import closing
    from carr_library.storage.revisions import Page, Storage
    a, b, ws, _, _, source = branches
    publications = [
        ('a' * 32, 'c' * 32, 'd' * 32, '1' * 64),
        ('b' * 32, second_request, second_attempt, '2' * 64),
    ]
    for app, row in zip((a, b), publications):
        with closing(Storage(app.database, schema_version=6)) as storage:
            storage.publish_revision(ws, source['edition'], row[0], source['asset'],
                'Synthetic retained extraction', [Page('Original retained text')])
        with app.write(ws) as db:
            db.execute('INSERT INTO import_publication VALUES(?,?,?,?)', row)
    first, second = snapshot(a, tmp_path / 'a-snap'), snapshot(b, tmp_path / 'b-snap')
    for item in (first, second):
        backup.verify_backup(item.folder, item.manifest_sha256)
    before = inventory(Path(first.folder)), inventory(Path(second.folder))
    plan = preview_merge(first, second)
    destination = tmp_path / 'merged'
    assert plan.blocked is blocked
    if blocked:
        collision, = (row for row in plan.conflicts if row.kind == 'import_publication' and row.immutable)
        assert collision.key == ('c' * 32, 'd' * 32)
        assert 'a' * 32 in collision.first and 'b' * 32 in collision.second
        assert '1' * 64 in collision.first and '2' * 64 in collision.second
        with pytest.raises(ValueError, match='immutable'):
            merge_snapshots(plan, {row.identity: 'first' for row in plan.conflicts},
                            destination, confirmed=True)
        assert not destination.exists()
    else:
        result = merge_snapshots(plan, choose(plan), destination, confirmed=True)
        merged = LibraryApp(result['path'])
        with merged.read(ws) as db:
            retained = {tuple(row) for row in db.execute(
                'SELECT revision,request_id,attempt,sha256 FROM import_publication')}
        assert all(row in retained for row in publications)
    assert (inventory(Path(first.folder)), inventory(Path(second.folder))) == before


@pytest.mark.parametrize('bad', ['unconfirmed', 'missing', 'unknown', 'invalid', 'plan_changed'])
def test_no_default_choice_or_stale_review(branches, tmp_path, bad):
    a, b, ws, topic, evidence, *_ = branches
    edit_note(b, ws, topic, evidence, 'Changed note')
    plan = preview_merge(snapshot(a, tmp_path / 'a-snap'), snapshot(b, tmp_path / 'b-snap'))
    choices = choose(plan, 'second')
    if bad == 'missing':
        choices = {}
    if bad == 'unknown':
        choices['unreviewed'] = 'first'
    if bad == 'invalid':
        choices[plan.conflicts[0].identity] = 'newest'
    if bad == 'plan_changed':
        plan = replace(plan, sha256='0' * 64)
    with pytest.raises(ValueError):
        merge_snapshots(plan, choices, tmp_path / 'refused', confirmed=bad != 'unconfirmed')
    assert not (tmp_path / 'refused').exists()


def test_combined_topic_cycle_refuses_without_publishing(branches, tmp_path):
    a, b, ws, topic, *_ = branches
    second_topic = 'e' * 32
    for app in (a, b):
        with app.write(ws) as db:
            db.execute('INSERT INTO research_topic VALUES(?,?,?,?,?,?)', (ws, second_topic, None, 'Second topic', 0, 0))
    with a.write(ws) as db:
        db.execute('UPDATE research_topic SET parent=? WHERE workspace=? AND id=?', (second_topic, ws, topic))
    with b.write(ws) as db:
        db.execute('UPDATE research_topic SET parent=? WHERE workspace=? AND id=?', (topic, ws, second_topic))
    plan = preview_merge(snapshot(a, tmp_path / 'a-snap'), snapshot(b, tmp_path / 'b-snap'))
    choices = {row.identity: 'first' if row.kind == 'research_topic' and row.key[1] == topic else 'second'
               for row in plan.conflicts}
    with pytest.raises(ValueError, match='incompatible references'):
        merge_snapshots(plan, choices, tmp_path / 'refused', confirmed=True)
    assert not (tmp_path / 'refused').exists()


@pytest.mark.parametrize('mode', ['cancel', 'changed_source', 'existing', 'nested'])
def test_cancel_corruption_and_destination_guards(branches, tmp_path, mode):
    a, b, *_ = branches
    first, second = snapshot(a, tmp_path / 'a-snap'), snapshot(b, tmp_path / 'b-snap')
    plan = preview_merge(first, second)
    target = tmp_path / 'target'
    if mode == 'changed_source':
        original = next((Path(second.folder) / 'originals').iterdir())
        original.write_bytes(b'changed original')
    elif mode == 'existing':
        target.mkdir()
        (target / 'keep').write_bytes(b'do not replace')
    elif mode == 'nested':
        target = Path(first.folder) / 'nested'
    with pytest.raises((ValueError, FileExistsError, InterruptedError)):
        merge_snapshots(plan, choose(plan), target, confirmed=True, cancelled=lambda: mode == 'cancel')
    if mode == 'existing':
        assert (target / 'keep').read_bytes() == b'do not replace'
    else:
        assert not target.exists()


def test_real_process_death_cannot_publish_openable_partial_merge(branches, tmp_path):
    a, b, ws, *_ = branches
    b.add_text(ws, 'Second', 'Second independent retained input')
    first, second = snapshot(a, tmp_path / 'a-snap'), snapshot(b, tmp_path / 'b-snap')
    before = inventory(Path(first.folder)), inventory(Path(second.folder))
    target = tmp_path / 'crashed'
    code = '''
import os, sys
from pathlib import Path
from carr_library import library_backup as backup
from carr_library.snapshot_merge import Snapshot, preview_merge, merge_snapshots
a, ah, b, bh, out = sys.argv[1:]
target = Path(out)
original = backup._publish_verified_payload
def publish(source, destination, entry, cancelled):
    if Path(destination).parent == target / 'originals':
        os._exit(73)
    return original(source, destination, entry, cancelled)
backup._publish_verified_payload = publish
plan = preview_merge(Snapshot(a, ah), Snapshot(b, bh))
merge_snapshots(plan, {row.identity: 'first' for row in plan.conflicts}, target, confirmed=True)
'''
    environment = dict(os.environ)
    source_root = Path(__file__).resolve().parents[2]
    environment['PYTHONPATH'] = os.pathsep.join((str(source_root / 'src'), str(source_root),
                                               environment.get('PYTHONPATH', '')))
    result = subprocess.run([sys.executable, '-c', code, first.folder, first.manifest_sha256,
        second.folder, second.manifest_sha256, str(target)], capture_output=True, timeout=60,
        env=environment)
    assert result.returncode == 73, result.stderr.decode(errors='replace')
    assert (target / backup.INCOMPLETE).is_file()
    with pytest.raises(ValueError, match='incomplete'):
        LibraryApp(target)
    assert (inventory(Path(first.folder)), inventory(Path(second.folder))) == before
    plan = preview_merge(first, second)
    with pytest.raises(FileExistsError):
        merge_snapshots(plan, choose(plan), target, confirmed=True)
    result = merge_snapshots(plan, choose(plan), tmp_path / 'recovered', confirmed=True)
    assert LibraryApp(result['path']).search(ws, 'Second')
