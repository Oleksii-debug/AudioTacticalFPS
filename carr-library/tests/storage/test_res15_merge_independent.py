"""Independent actual-service merge checks; no native/model acceptance claim."""
from contextlib import closing
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library import backup_merge
from carr_library.library_backup import create_backup, restore_backup, verify_backup


def inventory(root):
    return {str(path.relative_to(root)): sha256(path.read_bytes()).hexdigest()
            for path in sorted(root.rglob('*')) if path.is_file()}


def close_app(app):
    close_search = getattr(app, 'close_search', None)
    if close_search is not None:
        assert close_search()


@pytest.fixture
def authored(tmp_path):
    owners = []

    def create(name):
        app = LibraryApp(tmp_path / (name + '-live'))
        owners.append(app)
        workspace = app.create_workspace(name + ' workspace')
        collection = app.create_collection(workspace, name + ' collection')
        topic = app.create_topic(workspace, name + ' topic')
        text = name + 'OnlyAnchor. Незмінний оригінал для незалежної перевірки.'
        result = app.add_text(workspace, name + ' original', text,
                              authors=(name + ' author',), collections=(collection,))
        assert result['state'] == 'complete'
        hit, = app.search(workspace, name + 'OnlyAnchor')
        evidence = app.save_hit(workspace, topic, hit.ref, hit.revision,
                                note=name + ' separately retained note')
        app.set_evidence_tags(workspace, topic, evidence, (name + ' tag',))
        query = app.save_query(workspace, topic, name + ' saved query', name + 'OnlyAnchor')
        saved, = app.evidence(workspace, topic)
        backup = tmp_path / (name + '-backup')
        checksum = create_backup(app, backup)
        verify_backup(backup, checksum)
        with closing(sqlite3.connect(app.database)) as db:
            page_id, = db.execute('SELECT id FROM page').fetchone()
            evidence_payload, evidence_checksum = db.execute(
                'SELECT payload,checksum FROM research_evidence WHERE workspace=? AND topic=? AND id=?',
                (workspace, topic, evidence)).fetchone()
        return SimpleNamespace(app=app, workspace=workspace, collection=collection, topic=topic, query=query,
            edition=result['edition'], evidence=evidence, saved=saved, page_id=page_id,
            backup=backup, checksum=checksum, before=inventory(backup), name=name,
            evidence_payload=evidence_payload, evidence_checksum=evidence_checksum)

    yield create
    for app in owners:
        close_app(app)


def preview(first, second, destination):
    return backup_merge.preview_merge(first.backup, first.checksum,
                                      second.backup, second.checksum, destination)


def apply(first, second, destination, review, decisions=None):
    return backup_merge.merge_backups(first.backup, first.checksum,
        second.backup, second.checksum, destination,
        review_sha256=review['review_sha256'], decisions={} if decisions is None else decisions)


def assert_saved(root, record, expected_note=None):
    app = LibraryApp(root)
    try:
        saved, = app.evidence(record.workspace, record.topic)
        assert asdict(saved.anchor) == asdict(record.saved.anchor)
        assert saved.note == (record.saved.note if expected_note is None else expected_note)
        hit, = app.search(record.workspace, record.name + 'OnlyAnchor')
        assert hit.edition_id == record.edition and hit.revision == record.saved.anchor.identity.revision
        assert app.copy(record.workspace, hit.ref, hit.revision, 'quote') == record.name + 'OnlyAnchor'
        assert len(app.run_query(record.workspace, record.topic, record.query)) == 1
        assert app.evidence_tags(record.workspace, record.topic, record.evidence) == (record.name + ' tag',)
        with app.read() as db:
            assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
            assert db.execute('PRAGMA foreign_key_check').fetchall() == []
            actual = db.execute(
                'SELECT payload,checksum FROM research_evidence WHERE workspace=? AND topic=? AND id=?',
                (record.workspace, record.topic, record.evidence)).fetchone()
            assert tuple(actual) == (record.evidence_payload, record.evidence_checksum)
    finally:
        close_app(app)


def test_independent_libraries_with_same_internal_page_rowid_merge_both_exact_sources(authored, tmp_path):
    first, second = authored('Left'), authored('Right')
    assert first.page_id == second.page_id == 1
    assert first.workspace != second.workspace
    assert first.saved.anchor.identity.revision != second.saved.anchor.identity.revision
    destination = tmp_path / 'combined-new-root'
    review = preview(first, second, destination)
    assert review['blockers'] == [], review['blockers']
    assert review['conflicts'] == []
    receipt = apply(first, second, destination, review)
    assert receipt['verified'] and Path(receipt['root']) == destination
    assert_saved(destination, first)
    assert_saved(destination, second)
    app = LibraryApp(destination)
    try:
        assert not app.search(first.workspace, 'RightOnlyAnchor')
        assert not app.search(second.workspace, 'LeftOnlyAnchor')
    finally:
        close_app(app)
    assert inventory(first.backup) == first.before
    assert inventory(second.backup) == second.before


def test_identical_snapshots_deduplicate_without_changing_original_or_evidence(authored, tmp_path):
    first = authored('Exact')
    destination = tmp_path / 'deduplicated-new-root'
    review = preview(first, first, destination)
    assert not review['blockers'] and not review['conflicts']
    receipt = apply(first, first, destination, review)
    assert receipt['verified']
    assert_saved(destination, first)
    with closing(sqlite3.connect(destination / 'library.sqlite')) as db:
        assert db.execute('SELECT count(*) FROM workspace').fetchone() == (1,)
        assert db.execute('SELECT count(*) FROM page').fetchone() == (1,)
    assert inventory(first.backup) == first.before


@pytest.mark.parametrize('choice', ['first', 'second'])
def test_divergent_editable_note_requires_explicit_choice_and_retains_losing_bytes(authored, tmp_path, choice):
    first = authored('Evidence')
    root = restore_backup(first.backup, tmp_path / 'changed-live', first.checksum)
    changed = LibraryApp(root)
    try:
        with changed.evidence_transaction(first.workspace) as evidence:
            evidence.edit_note(first.topic, first.evidence, 'Explicitly edited second note')
        second_backup = tmp_path / 'changed-backup'
        second_hash = create_backup(changed, second_backup)
    finally:
        close_app(changed)
    second = SimpleNamespace(backup=second_backup, checksum=second_hash)
    before_second = inventory(second.backup)
    destination = tmp_path / 'chosen-new-root'
    review = preview(first, second, destination)
    assert not review['blockers']
    conflict, = review['conflicts']
    assert conflict['kind'] == 'catalog' and conflict['label'].startswith('research_evidence:')
    with pytest.raises(ValueError, match='Choose explicitly'):
        apply(first, second, destination, review)
    assert not destination.exists()
    receipt = apply(first, second, destination, review, {conflict['id']: choice})
    selected = first.saved.note if choice == 'first' else 'Explicitly edited second note'
    losing = 'Explicitly edited second note' if choice == 'first' else first.saved.note
    assert_saved(destination, first, selected)
    archive = destination / 'state' / 'merge-history' / receipt['history_sha256']
    manifest = json.loads((archive / 'manifest.json').read_bytes())
    saved_records = [row for row in manifest['entries'] if row['kind'] == 'catalog']
    assert len(saved_records) == 1
    payload = (archive / 'files' / saved_records[0]['sha256']).read_bytes()
    assert sha256(payload).hexdigest() == saved_records[0]['sha256']
    assert json.loads(payload)['record']['note'] == losing
    assert json.loads(payload)['record']['payload'] == first.evidence_payload
    assert json.loads(payload)['record']['checksum'] == first.evidence_checksum
    assert inventory(first.backup) == first.before and inventory(second.backup) == before_second


@pytest.mark.parametrize('target_kind', ['occupied', 'inside-first', 'inside-second'])
def test_destination_refusal_preserves_both_inputs_and_existing_sentinel(authored, tmp_path, target_kind):
    first, second = authored('TargetLeft'), authored('TargetRight')
    if target_kind == 'occupied':
        destination = tmp_path / 'occupied'
        destination.mkdir()
        (destination / 'sentinel').write_bytes(b'Keep this independently owned output')
    else:
        destination = (first if target_kind == 'inside-first' else second).backup / 'nested'
    with pytest.raises((FileExistsError, ValueError)):
        preview(first, second, destination)
    if target_kind == 'occupied':
        assert (destination / 'sentinel').read_bytes() == b'Keep this independently owned output'
    else:
        assert not destination.exists()
    assert inventory(first.backup) == first.before and inventory(second.backup) == second.before


def test_input_changed_after_review_is_refused_before_any_destination(authored, tmp_path):
    first = authored('Changed')
    destination = tmp_path / 'stale-review-output'
    review = preview(first, first, destination)
    manifest = first.backup / 'manifest.json'
    original = manifest.read_bytes()
    try:
        manifest.write_bytes(original + b'\n')
        with pytest.raises(ValueError):
            apply(first, first, destination, review)
        assert not destination.exists()
    finally:
        manifest.write_bytes(original)
    assert inventory(first.backup) == first.before
