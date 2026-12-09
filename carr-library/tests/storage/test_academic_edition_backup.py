"""Full and incremental recovery preserve public edition metadata and sources."""
from carr_library.application import LibraryApp
from carr_library import incremental_backup
from carr_library.library_backup import restore_backup, verify_backup
from carr_library.research.academic_library import AcademicLibrary
from carr_library.storage.revisions import CURRENT_SCHEMA_VERSION
from carr_library.storage.schema_identity import expected_schema_fingerprint


def test_full_incremental_restore_and_rebackup_preserve_edition_snapshots(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Reference recovery')
    imported = app.add_text(workspace, 'Original source', 'Exact source wording survives recovery.',
                            authors=('Source Author',), edition='Original publication')
    hit, = app.search(workspace, 'wording')
    topic = app.create_topic(workspace, 'Evidence')
    app.save_hit(workspace, topic, hit.ref, hit.revision, 'Separate research note')
    evidence = app.evidence(workspace, topic)
    citation = app.copy(workspace, hit.ref, hit.revision)
    original = app.assets.resolve(imported['asset']).read_bytes()
    with app.write(workspace) as db:
        library = AcademicLibrary(db, workspace)
        reference = library.create(title='Independent bibliography metadata', edition='Second, revised',
            edition_id=imported['edition'], notes='Private research notes', tags=('Methods',))
        blank = library.create(title='Unknown edition')
        archived = library.create(title='Archived edition', edition='Перше')
        archived = library.archive(archived.id, expected=archived)

    full = tmp_path / 'full'
    digest = app.backup(full)
    manifest = verify_backup(full, digest)
    assert manifest['schema_version'] == CURRENT_SCHEMA_VERSION
    assert manifest['schema_fingerprint'] == expected_schema_fingerprint(CURRENT_SCHEMA_VERSION)
    restored = LibraryApp(restore_backup(full, tmp_path / 'from-full', digest))
    with restored.read(workspace) as db:
        library = AcademicLibrary(db, workspace)
        assert library.get(reference.id) == reference
        assert library.get(blank.id) == blank and blank.edition == ''
        assert library.get(archived.id) == archived

    repository = tmp_path / 'repository'
    incremental_backup.initialize_repository(repository)
    first = incremental_backup.create_snapshot(restored, repository)
    with restored.write(workspace) as db:
        updated = AcademicLibrary(db, workspace).update(reference.id, expected=reference,
                                                        edition='Third, annotated')
    second = incremental_backup.create_snapshot(restored, repository, parent=first['snapshot_sha256'])
    assert second['reused_bytes'] >= len(original)
    for snapshot, expected, name in ((first, reference, 'first'), (second, updated, 'second')):
        target = tmp_path / name
        receipt = incremental_backup.restore_snapshot(repository, snapshot['snapshot_sha256'], target)
        assert receipt['restored'] is True
        recovered = LibraryApp(target)
        with recovered.read(workspace) as db:
            library = AcademicLibrary(db, workspace)
            assert library.get(reference.id) == expected
            assert library.get(blank.id) == blank
            assert library.get(archived.id) == archived
        assert recovered.evidence(workspace, topic) == evidence
        selected, = recovered.search(workspace, 'wording')
        assert recovered.copy(workspace, selected.ref, selected.revision) == citation
        assert recovered.edition_metadata(workspace, imported['edition']).edition == 'Original publication'
        assert recovered.assets.resolve(imported['asset']).read_bytes() == original

    final_backup = tmp_path / 'rebackup'
    final_digest = recovered.backup(final_backup)
    verify_backup(final_backup, final_digest)
    final = LibraryApp(restore_backup(final_backup, tmp_path / 'final', final_digest))
    with final.read(workspace) as db:
        assert AcademicLibrary(db, workspace).get(reference.id) == updated
    assert final.evidence(workspace, topic) == evidence
    assert final.assets.resolve(imported['asset']).read_bytes() == original
