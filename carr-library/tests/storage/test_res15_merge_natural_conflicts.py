"""Natural uniqueness conflicts authored through two valid product branches."""
from types import SimpleNamespace
import pytest
from carr_library.application import LibraryApp
from carr_library.library_backup import create_backup, restore_backup
from tests.storage.test_res15_merge_independent import authored, inventory, close_app, preview, apply


@pytest.mark.parametrize('kind', ['collection', 'tag'])
def test_divergent_named_logical_ids_are_visible_before_apply(authored, tmp_path, kind):
    base = authored('Fork')
    snapshots = []
    for side in ('first', 'second'):
        live = restore_backup(base.backup, tmp_path / (side + '-fork'), base.checksum)
        app = LibraryApp(live)
        try:
            if kind == 'collection':
                app.create_collection(base.workspace, 'Same independently authored name')
            else:
                app.set_evidence_tags(base.workspace, base.topic, base.evidence,
                                      ('Same independently authored name',))
            backup = tmp_path / (side + '-snapshot')
            checksum = create_backup(app, backup)
        finally:
            close_app(app)
        snapshots.append(SimpleNamespace(backup=backup, checksum=checksum, before=inventory(backup)))
    first, second = snapshots
    destination = tmp_path / 'new-merged-root'
    review = preview(first, second, destination)
    observed = None
    if not review['blockers'] and not review['conflicts']:
        try:
            apply(first, second, destination, review)
        except Exception as error:
            observed = type(error).__name__ + ': ' + str(error)
    assert inventory(first.backup) == first.before and inventory(second.backup) == second.before
    assert not destination.exists()
    assert review['blockers'] or review['conflicts'], {
        'unreported_conflict': kind, 'actual_apply_error': observed,
        'preview_conflicts': review['conflicts'], 'preview_blockers': review['blockers']}
    blocker, = review['blockers']
    assert review['conflicts'] == []
    assert blocker['first_preview']['id'] != blocker['second_preview']['id']
    assert blocker['first_preview']['name'] == blocker['second_preview']['name']
    assert preview(first, second, destination)['review_sha256'] == review['review_sha256']
    with pytest.raises(ValueError, match='Contradictory immutable identities'):
        apply(first, second, destination, review)
    assert not destination.exists()
    assert inventory(first.backup) == first.before and inventory(second.backup) == second.before
