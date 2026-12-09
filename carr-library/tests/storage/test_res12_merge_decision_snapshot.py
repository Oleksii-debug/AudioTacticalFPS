"""Approved merge choices remain fixed across ordinary progress callbacks."""
import json

from carr_library import backup_merge as merge
from carr_library import backup_merge_history as history
from carr_library.application import LibraryApp
from tests.storage.test_backup_merge import forks, args, preview, tree_bytes


def test_approved_decisions_are_detached_before_callbacks(forks, monkeypatch):
    review = preview(forks)
    submitted = {row['id']: 'first' for row in review['conflicts']}
    approved = dict(submitted)
    before = [tree_bytes(path) for path in forks['folders']]
    ready = False
    observed = False
    original_review = merge._review

    def reviewed(*args, **kwargs):
        nonlocal ready
        result = original_review(*args, **kwargs)
        ready = True
        return result

    def observer():
        nonlocal observed
        if ready and not observed:
            observed = True
            submitted.update({identity: 'second' for identity in submitted})
        return False

    monkeypatch.setattr(merge, '_review', reviewed)
    receipt = merge.merge_backups(*args(forks), review_sha256=review['review_sha256'],
        decisions=submitted, cancelled=observer)
    assert observed and submitted != approved
    result = LibraryApp(forks['destination'])
    assert result.evidence(forks['workspace'], forks['topic'])[0].note == 'first note Ω'
    assert receipt['decisions'] == approved
    archive = result.root / history.DIRECTORY / receipt['history_sha256']
    assert json.loads((archive / 'manifest.json').read_bytes())['decisions'] == approved
    assert [tree_bytes(path) for path in forks['folders']] == before
