"""A newly opened project must not silently erase a distinct pending draft."""
import json

import pytest

from carr_library.ui.audio_studio import StudioController


@pytest.fixture
def pending(tmp_path):
    root = tmp_path / 'private'
    studio = StudioController(private_root=root)
    studio.new('Авторський оригінал. Original.')
    path = tmp_path / 'episode.json'
    studio.save(path)
    studio.edit_script('Попередня чернетка. Pending draft.')
    sidecar = studio.save_recovery()
    return root, studio, path, sidecar


def reopen(root, path):
    return StudioController(private_root=root).open(path)


@pytest.mark.parametrize('operation', ['save_recovery', 'save'])
def test_fresh_session_preserves_distinct_pending_draft(pending, operation):
    root, _, path, sidecar = pending
    saved, draft = path.read_bytes(), sidecar.read_bytes()
    fresh = reopen(root, path)
    fresh.edit_script('Інша незалежна редакція.')
    with pytest.raises(ValueError, match='different recovery draft'):
        getattr(fresh, operation)()
    assert path.read_bytes() == saved and sidecar.read_bytes() == draft
    assert fresh.dirty and fresh.script == 'Інша незалежна редакція.'
    fresh.recover()
    assert fresh.script == 'Попередня чернетка. Pending draft.'
    assert fresh.draft.source_text == 'Авторський оригінал. Original.'


def test_reviewed_draft_can_be_updated_and_committed(pending):
    root, _, path, sidecar = pending
    fresh = reopen(root, path)
    fresh.recover()
    fresh.edit_script('Відновлено й доповнено.')
    assert fresh.save_recovery() == sidecar
    fresh.save()
    assert not fresh.dirty
    again = reopen(root, path)
    assert again.script == 'Відновлено й доповнено.'
    again.edit_script('Наступний розділ.')
    assert again.save_recovery() == sidecar
    latest = reopen(root, path)
    latest.recover()
    assert latest.script == 'Наступний розділ.'


def test_same_proposed_draft_can_be_committed_without_losing_copy(pending):
    root, _, path, sidecar = pending
    fresh = reopen(root, path)
    fresh.recover()
    # Simulate another session that holds the exact pending document but has not
    # acknowledged the recovery file itself.
    fresh._recovery_hash = None
    retained = sidecar.read_bytes()
    fresh.save()
    assert sidecar.read_bytes() == retained
    assert reopen(root, path).script == fresh.script


@pytest.mark.parametrize('operation', ['save_recovery', 'save'])
@pytest.mark.parametrize('change', ['version', 'inner_id', 'base'])
def test_forged_same_identity_sidecar_is_not_replaceable(pending, operation, change):
    root, _, path, sidecar = pending
    value = json.loads(sidecar.read_text(encoding='utf-8'))
    if change == 'version':
        value['version'] = True
    elif change == 'inner_id':
        value['project']['project_id'] = 'f' * 32
    else:
        value['base_sha256'] = 'not-a-digest'
    sidecar.write_text(json.dumps(value), encoding='utf-8')
    saved, draft = path.read_bytes(), sidecar.read_bytes()
    fresh = reopen(root, path)
    fresh.edit_script('Other draft.')
    with pytest.raises(ValueError, match='another document'):
        getattr(fresh, operation)()
    assert path.read_bytes() == saved and sidecar.read_bytes() == draft


def test_changed_saved_base_cannot_publish_new_recovery(pending):
    _, studio, path, sidecar = pending
    before = sidecar.read_bytes()
    path.write_bytes(path.read_bytes() + b'\n')
    studio.edit_script('Another edit.')
    with pytest.raises(ValueError, match='changed outside'):
        studio.save_recovery()
    assert sidecar.read_bytes() == before


def test_save_as_does_not_transfer_recovery_acknowledgement(pending, tmp_path):
    root, studio, path, sidecar = pending
    target = tmp_path / 'copy.json'
    # The same bytes in another sidecar are not consent for that path.
    target_sidecar = target.with_name(target.name + '.recovery.json')
    target_sidecar.write_bytes(sidecar.read_bytes())
    old = sidecar.read_bytes()
    studio.edit_script('Independent copy.')
    studio.save(target)
    studio.edit_script('New copy edit.')
    with pytest.raises(ValueError, match='different recovery draft'):
        studio.save_recovery()
    assert sidecar.read_bytes() == old and target_sidecar.read_bytes() == old
    assert reopen(root, path).script == 'Авторський оригінал. Original.'


def test_stop_before_recovery_admission_preserves_pending_copy(pending):
    _, studio, path, sidecar = pending
    before = path.read_bytes(), sidecar.read_bytes()
    studio.edit_script('Stopped draft.')
    with pytest.raises(TimeoutError):
        studio.save_recovery(cancelled=lambda: True)
    assert (path.read_bytes(), sidecar.read_bytes()) == before
