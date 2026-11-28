"""Actual standard and capacity-profile paths of the sole complete-backup owner."""
from copy import deepcopy
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import shutil
import socket
import subprocess

import pytest

from carr_library.application import LibraryApp
from carr_library.language_qualification.evidence import encode
from carr_library.language_qualification import build_capability_matrix
from carr_library.language_qualification import backup as module
from carr_library.language_qualification.evidence import EvidenceStore
from carr_library.library_backup import create_backup, restore_backup, verify_backup

_spec = importlib.util.spec_from_file_location('_qualification_fixture', Path(__file__).with_name('evidence_fixture.py'))
fixture = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fixture)
ROUTES = ('library', 'large-source')


def snapshot(app, path, route):
    assert route in ROUTES
    expected = create_backup(app, path, **(
        {'capacity_profile': 'large-source-v1'} if route == 'large-source' else {}))
    raw = (path / 'manifest.json').read_bytes()
    assert sha256(raw).hexdigest() == expected
    manifest = json.loads(raw)
    assert manifest['version'] in ((6,) if route == 'large-source' else (4, 5))
    return path, manifest, route


def entries(saved):
    return saved[1]['sidecars']


def filename(saved):
    return 'sidecars/' + module.FILENAME


def write_snapshot(saved, raw):
    path = saved[0] / filename(saved)
    path.write_bytes(raw)
    row = next(row for row in entries(saved) if row['path'] == module.FILENAME)
    row.update(size_bytes=len(raw), sha256=sha256(raw).hexdigest())


def restore(saved, target):
    path, manifest, route = saved
    raw = encode(manifest)
    (path / 'manifest.json').write_bytes(raw)
    return restore_backup(path, target, sha256(raw).hexdigest())


def prepared(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Passive language evidence')
    app.add_text(workspace, 'Retained original', 'Незмінний збережений оригінал.', edition_id='original')
    store, first, before, token = fixture.saved(app.root)
    before, token = fixture.assess(store, first, token)
    revoked = fixture.observation('unicode_text')
    before, token = store.add(revoked, expected_token=token)
    before, token = fixture.assess(store, revoked, token, 'revoke')
    return app, store, first, revoked, before, token, workspace


@pytest.mark.parametrize('route', ROUTES)
def test_real_backups_preserve_history_but_restored_positive_reviews_are_dormant(tmp_path, monkeypatch, route):
    from carr_library.audio.engines import VoiceRegistry
    app, store, first, revoked, before, token, workspace = prepared(tmp_path)
    raw = store.path.read_bytes()
    forbidden = lambda *a, **k: pytest.fail('Passive evidence backup activated a runtime or external input.')
    monkeypatch.setattr(subprocess.Popen, '__init__', forbidden)
    monkeypatch.setattr(socket, 'create_connection', forbidden)
    monkeypatch.setattr(VoiceRegistry, 'voices', forbidden)
    saved = snapshot(app, tmp_path / 'backup', route)
    assert (saved[0] / filename(saved)).read_bytes() == raw
    assert all(not row['path'].endswith('.lock') for row in entries(saved))
    manifest_before = (saved[0] / 'manifest.json').read_bytes()
    verified = verify_backup(saved[0], sha256(manifest_before).hexdigest())
    assert verified == saved[1]
    assert (saved[0] / 'manifest.json').read_bytes() == manifest_before
    assert (saved[0] / filename(saved)).read_bytes() == raw
    assert store.load() == (before, token)
    shutil.rmtree(app.root)
    target = restore(saved, tmp_path / 'restored')
    current = EvidenceStore(target)
    result, new_token = current.load()
    assert result.observations == before.observations and result.reviews == before.reviews
    assert result.dormant_through == len(result.reviews) and result.revision == before.revision + 1
    matrix = build_capability_matrix(evidence=result, recorded_context=first.context.fingerprint)
    row = next(row for row in matrix.entries if row.language.id == first.language_id)
    assert row.capability('tts').status == 'candidate'
    assert row.capability('unicode_text').status == 'revoked'
    assert matrix.summary()['qualified_entries'] == 0
    assert (saved[0] / filename(saved)).read_bytes() == raw
    assert LibraryApp(target).edition_metadata(workspace, 'original').title == 'Retained original'
    reviewed, new_token = fixture.assess(current, first, new_token)
    matrix = build_capability_matrix(evidence=reviewed, recorded_context=first.context.fingerprint)
    row = next(row for row in matrix.entries if row.language.id == first.language_id)
    assert row.capability('tts').status == 'verified'
    assert row.capability('unicode_text').status == 'revoked'
    assert reviewed.reviews[:len(before.reviews)] == before.reviews
    assert not list(target.rglob('*.wav'))


@pytest.mark.parametrize('route', ROUTES)
@pytest.mark.parametrize('damage', [
    'unknown', 'review-target', 'self-review', 'context', 'catalog', 'dormant',
    'revision', 'approval-field',
])
def test_resigned_invalid_typed_evidence_cannot_be_restored(tmp_path, route, damage):
    app, store, first, revoked, before, token, workspace = prepared(tmp_path)
    saved = snapshot(app, tmp_path / 'backup', route)
    value = before.to_dict()
    if damage == 'unknown':
        value['execute'] = 'never'
    elif damage == 'review-target':
        value['reviews'][0]['observation_sha256'] = 'f' * 64
    elif damage == 'self-review':
        value['reviews'][0]['reviewer']['identity'] = first.test.executor.identity
    elif damage == 'context':
        value['observations'][0]['context']['environment_sha256'] = 'not-a-digest'
    elif damage == 'catalog':
        value['observations'][0]['catalog_sha256'] = 'f' * 64
    elif damage == 'dormant':
        value['dormant_through'] = len(value['reviews']) + 1
    elif damage == 'revision':
        value['revision'] = True
    elif damage == 'approval-field':
        value['observations'][0]['status'] = 'verified'
    raw = encode(value)
    write_snapshot(saved, raw)
    target = tmp_path / 'refused'
    with pytest.raises((ValueError, TypeError)):
        restore(saved, target)
    assert not target.exists()
    assert (saved[0] / filename(saved)).read_bytes() == raw
    assert store.load() == (before, token)


@pytest.mark.parametrize('route', ROUTES)
@pytest.mark.parametrize('unexpected', ['file', 'directory'])
def test_unknown_reserved_namespace_cannot_be_omitted_or_copied_opaquely(tmp_path, route, unexpected):
    app, store, *_ = prepared(tmp_path)
    if unexpected == 'file':
        extra = store.path.parent / 'undeclared.json'
        extra.write_bytes(b'{}')
    else:
        extra = store.path.parent / 'nested'
        extra.mkdir()
    with pytest.raises((ValueError, TypeError)):
        snapshot(app, tmp_path / 'must-refuse', route)
    assert extra.exists()


@pytest.mark.parametrize('route', ROUTES)
def test_portable_case_alias_is_rejected_before_looking_for_copied_state(tmp_path, route):
    app, store, *_ = prepared(tmp_path)
    saved = snapshot(app, tmp_path / 'backup', route)
    row = next(row for row in entries(saved) if row['path'] == module.FILENAME)
    row['path'] = row['path'].replace('language-qualification', 'Language-Qualification')
    with pytest.raises(ValueError, match='sidecar|unsupported|reserved'):
        restore(saved, tmp_path / 'refused')
    assert not (tmp_path / 'refused').exists()


def test_cancelled_dormancy_preparation_preserves_exact_copied_bytes_and_exception(tmp_path):
    app, store, *_ = prepared(tmp_path)
    raw = store.path.read_bytes()
    stop = InterruptedError('Original restore cancellation')

    def cancelled():
        raise stop

    with pytest.raises(InterruptedError) as caught:
        module.prepare_restored_state(app.root / 'state', cancelled=cancelled)
    assert caught.value is stop and store.path.read_bytes() == raw
    assert not list(store.path.parent.glob('.pending-*'))


@pytest.mark.parametrize('route', ROUTES)
def test_only_exact_writer_temporaries_are_excluded_from_passive_backup(tmp_path, route):
    app, store, *_ = prepared(tmp_path)
    (store.path.parent / '.pending-interrupted').write_bytes(b'Not committed JSON')
    saved = snapshot(app, tmp_path / 'backup', route)
    names = [row['path'] for row in entries(saved)]
    assert module.FILENAME in names
    assert not any('.pending-' in name or name.endswith('.lock') for name in names)
    target = restore(saved, tmp_path / 'restored')
    assert not list((target / 'state' / 'language-qualification').glob('.pending-*'))


@pytest.mark.parametrize('field', ['size_bytes', 'sha256'])
def test_current_manifest_binding_refuses_resigned_size_or_digest_changes(tmp_path, field):
    app, store, first, revoked, before, token, workspace = prepared(tmp_path)
    saved = snapshot(app, tmp_path / 'backup', 'library')
    original = (saved[0] / filename(saved)).read_bytes()
    row = next(row for row in entries(saved) if row['path'] == module.FILENAME)
    row[field] = row[field] + 1 if field == 'size_bytes' else 'f' * 64
    target = tmp_path / 'refused'
    with pytest.raises(ValueError, match='sidecar|digest|size'):
        restore(saved, target)
    assert not target.exists()
    assert (saved[0] / filename(saved)).read_bytes() == original
    assert store.load() == (before, token)


def test_current_backup_refuses_a_live_case_alias_instead_of_omitting_evidence(tmp_path):
    app, store, first, revoked, before, token, workspace = prepared(tmp_path)
    raw = store.path.read_bytes()
    alias = store.path.parent.with_name('Language-Qualification')
    held = tmp_path / 'held-evidence-namespace'
    store.path.parent.rename(held)
    held.rename(alias)
    with pytest.raises(ValueError, match='exact reserved'):
        snapshot(app, tmp_path / 'refused', 'library')
    assert not (tmp_path / 'refused').exists()
    assert (alias / 'evidence.json').read_bytes() == raw
    assert json.loads(raw)['revision'] == before.revision


def test_absent_namespace_first_save_cannot_cross_the_current_backup_writer(tmp_path, monkeypatch):
    from contextlib import contextmanager
    from carr_library import library_backup
    from carr_library.ingest.writer_guard import WriterBusy
    from carr_library.language_qualification.evidence import EvidenceSnapshot
    app = LibraryApp(tmp_path / 'library')
    store = EvidenceStore(app.root)
    value = fixture.observation()
    assert not (app.root / 'state').exists()
    actual = library_backup._language_evidence_guard
    attempted = []

    @contextmanager
    def observed_guard(root, *, cancelled=lambda: False):
        assert root == app.root and not store.path.exists()
        with actual(root, cancelled=cancelled):
            # The real backup already owns the library writer even when there
            # was no evidence directory for its component guard to lock.
            with pytest.raises(WriterBusy):
                store.add(value, expected_token=None)
            attempted.append(store.load())
            assert attempted[-1] == (EvidenceSnapshot(), None)
            assert not store.path.exists()
            yield

    monkeypatch.setattr(library_backup, '_language_evidence_guard', observed_guard)
    backup = tmp_path / 'backup'
    digest = create_backup(app, backup)
    assert attempted == [(EvidenceSnapshot(), None)]
    manifest = verify_backup(backup, digest)
    assert all(row['path'] != module.FILENAME for row in manifest.get('sidecars', ()))
    # The exact failed first write can proceed after the real backup releases
    # its writer. It cannot retroactively appear in the completed snapshot.
    snapshot, token = store.add(value, expected_token=None)
    assert snapshot.observations == (value,) and snapshot.reviews == ()
    assert store.load() == (snapshot, token)
    restored = restore_backup(backup, tmp_path / 'restored', digest)
    assert EvidenceStore(restored).load() == (EvidenceSnapshot(), None)
    assert store.load() == (snapshot, token)
    assert not list(store.path.parent.glob('.pending-*'))
