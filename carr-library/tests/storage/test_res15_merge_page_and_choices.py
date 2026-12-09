"""Actual derived-index foreign keys and a solvable editable-name choice."""
from contextlib import closing
from pathlib import Path
import sqlite3
from types import SimpleNamespace

from carr_library.application import LibraryApp
from carr_library.library_backup import create_backup, restore_backup
from tests.storage.test_res15_merge_independent import (authored, inventory, close_app, preview,
                                         apply, assert_saved)


def test_rebackup_remerge_deduplicates_logical_pages_after_internal_ids_change(authored, tmp_path):
    first, second = authored('Left'), authored('Right')
    destination = tmp_path / 'first-merge'
    review = preview(first, second, destination)
    assert review['conflicts'] == review['blockers'] == []
    apply(first, second, destination, review)
    with closing(sqlite3.connect(destination / 'library.sqlite')) as db:
        pages = dict(db.execute('SELECT revision,id FROM page'))
        assert len(pages) == 2
        changed = [record for record in (first, second)
                   if pages[record.saved.anchor.identity.revision] != record.page_id]
        assert changed, 'The fixture must exercise a real internal-rowid change.'
        assert db.execute('SELECT count(*) FROM active_page p JOIN indexed i ON p.id=i.id AND p.raw=i.raw').fetchone() == (2,)
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
        for token in ('LeftOnlyAnchor', 'RightOnlyAnchor'):
            assert db.execute('SELECT count(*) FROM page_fts WHERE page_fts MATCH ?', (token,)).fetchone() == (1,)
    app = LibraryApp(destination)
    try:
        backup = tmp_path / 'merged-backup'
        checksum = create_backup(app, backup)
    finally:
        close_app(app)
    merged = SimpleNamespace(backup=backup, checksum=checksum)
    prior = inventory(backup)
    output = tmp_path / 'second-merge'
    review = preview(changed[0], merged, output)
    assert review['conflicts'] == review['blockers'] == []
    receipt = apply(changed[0], merged, output, review)
    assert receipt['verified'] and Path(receipt['root']) == output
    assert_saved(output, first)
    assert_saved(output, second)
    with closing(sqlite3.connect(output / 'library.sqlite')) as db:
        assert db.execute('SELECT count(*) FROM page').fetchone() == (2,)
        assert db.execute('SELECT count(*) FROM indexed').fetchone() == (2,)
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
    assert inventory(backup) == prior
    assert inventory(first.backup) == first.before and inventory(second.backup) == second.before


def test_editable_collection_rename_remains_a_solvable_choice(authored, tmp_path):
    base = authored('Rename')
    snapshots = []
    added = None
    for side in ('first', 'second'):
        root = restore_backup(base.backup, tmp_path / (side + '-fork'), base.checksum)
        app = LibraryApp(root)
        try:
            if side == 'first':
                added = app.create_collection(base.workspace, 'Shared name')
            else:
                app.rename_collection(base.workspace, base.collection, 'Shared name')
            backup = tmp_path / (side + '-backup')
            checksum = create_backup(app, backup)
        finally:
            close_app(app)
        snapshots.append(SimpleNamespace(backup=backup, checksum=checksum, before=inventory(backup)))
    first, second = snapshots
    destination = tmp_path / 'resolved-new-library'
    review = preview(first, second, destination)
    assert review['blockers'] == [], 'A fixed-name blocker must not discard a valid editable choice.'
    conflict, = review['conflicts']
    assert conflict['first_preview'] == {'name': 'Rename collection'}
    assert conflict['second_preview'] == {'name': 'Shared name'}
    receipt = apply(first, second, destination, review, {conflict['id']: 'first'})
    assert receipt['verified']
    assert_saved(destination, base)
    with closing(sqlite3.connect(destination / 'library.sqlite')) as db:
        assert set(db.execute('SELECT id,name FROM catalog_collection WHERE workspace=?',
                              (base.workspace,))) == {(base.collection, 'Rename collection'), (added, 'Shared name')}
    assert inventory(first.backup) == first.before and inventory(second.backup) == second.before
