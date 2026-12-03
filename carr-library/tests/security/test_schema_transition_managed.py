"""Real paired journals, V5 databases, native owners and managed wrapper files.

Publisher keys, setup/runtime files, registry and the B child are explicit
synthetic fixtures. The child executes only the fixed SQLite DDL here; B's
actual ordinary LibraryApp migration and installed-child admission have their
own V6-lineage suite. These tests build/install no application and claim no
native setup, installed B health or physical crash qualification.
"""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

import pytest

from carr_library.application import LibraryApp
from carr_library.ingest.writer_guard import WriterBusy, exclusive_writer
from carr_library.research.academic_library import AcademicLibrary
from carr_library.security._files import TrustError, json_bytes, read_bytes
from carr_library.security.managed_installation import setup_receipt
from carr_library.security.schema_transition import (
    DESTINATION_FINGERPRINT, LocalSchemaTransitionReviewer, MIGRATION,
    PLAN_KIND, REVIEW_PROTOCOL, SOURCE_FINGERPRINT)
from carr_library.security.schema_transition_data import _publish_record
from carr_library.security.schema_transition_managed import ManagedSchemaTransition
from carr_library.security.schema_transition_records import _inputs
from carr_library.security.schema_transition_snapshot import catalog_snapshot, file_snapshot, payload_snapshot
from carr_library.security.updates import UpdateCancelled
from .conftest import idle
from . import test_managed_installation as managed_source
from .test_managed_installation import managed, _assert_original
from .test_schema_transition_review import publish_plan, tree_bytes


def no_check():
    pass


def payload_bytes(root):
    return {name: raw for name, raw in tree_bytes(root).items()
            if name != 'library.sqlite'
            and not (name in ('.carr-ingest-writer.lock', 'keyboard-shortcuts.json.lock') and raw == b'')}


class SyntheticBChild:
    """Explicit owned-child boundary substitute, not installed-health admission."""
    def __init__(self, live):
        self.live = live
        self.mode = None
        self.cancelled = False
        self.calls = 0

    def run(self, adapter, program, pairing, pairing_sha256, owner, cancelled):
        self.calls += 1
        owner.check(program, True)
        # The real A owner is still retained while the separate staged root has
        # its own ordinary native lock.
        with pytest.raises(WriterBusy):
            LibraryApp(self.live)
        inputs = _inputs(program, pairing, pairing_sha256)
        staged = inputs['staged_root']
        profile = inputs['pairing']['binding']['capacity_profile']
        before = catalog_snapshot(staged, 5, no_check, capacity_profile=profile)
        with exclusive_writer(staged):
            with closing(sqlite3.connect(staged / 'library.sqlite')) as db, db:
                db.execute("ALTER TABLE academic_reference ADD COLUMN edition TEXT NOT NULL DEFAULT '' CHECK(length(edition)<=4000)")
                db.execute('PRAGMA user_version=6')
                if self.mode == 'changed-private-note':
                    db.execute("UPDATE academic_reference SET notes='Unexpected altered private note'")
            if self.mode == 'changed-source':
                source = next((staged / 'originals').iterdir())
                source.write_bytes(source.read_bytes() + b' altered')
        after = catalog_snapshot(staged, 6, no_check, capacity_profile=profile)
        if self.mode not in ('changed-private-note',):
            assert after['legacy_sha256'] == before['legacy_sha256']
        receipt = setup_receipt(inputs['stage'], __import__(
            'carr_library.security.schema_transition_managed', fromlist=['_release'])._release(inputs))
        marker = adapter.maintenance.marker(program)
        inventory = adapter.maintenance.inventory(program / 'app')
        target = inputs['pairing']['binding']['application']
        program_identity = dict(source_commit=target['source_commit'], version=target['version'],
            bundle_sha256=receipt['bundle_manifest_sha256'], setup_sha256=receipt['setup_sha256'],
            owner_sha256=marker['owner_sha256'], inventory_sha256=sha256(json_bytes(inventory)).hexdigest(),
            helper_sha256=file_snapshot(program / 'app/.venv/Lib/site-packages/carr_library/security/schema_transition_health.py',
                                        32 * 1024**2, no_check)['sha256'],
            interpreter_sha256=file_snapshot(program / 'app/.venv/Scripts/python.exe',
                                             1024**3, no_check)['sha256'])
        pair = inputs['pairing']
        value = dict(schema=1, kind='carr-staged-schema-transition-health',
            status='STAGED_V6_VALIDATED', transaction=pair['transaction'],
            program_root=str(program), staged_directory='staged-data', pairing_sha256=pairing_sha256,
            prepared_sha256=pair['prepared']['sha256'], intent_sha256=inputs['prepared']['intent_sha256'],
            program_proof_sha256=pair['program_proof']['sha256'],
            setup_receipt_sha256=pair['setup_receipt']['sha256'],
            backup_manifest_sha256=inputs['prepared']['backup']['manifest_sha256'],
            plan_sha256=pair['binding']['plan_sha256'],
            application_sha256=target['sha256'], program=program_identity, staged=after,
            preserved_payload=payload_snapshot(staged, no_check, capacity_profile=profile))
        if self.mode == 'receipt-token':
            value['transaction'] = '0' * 32
        elif self.mode == 'receipt-stage':
            value['staged'] = {**after, 'sha256': '0' * 64}
        elif self.mode == 'receipt-helper':
            value['program']['helper_sha256'] = '0' * 64
        elif self.mode == 'receipt-extra':
            value['pretend_complete'] = True
        _publish_record(inputs['work'], 'health-v6.json', value)
        if self.mode == 'cancel':
            self.cancelled = True


@pytest.fixture
def paired(managed, repository, tmp_path, clock, monkeypatch):
    d = managed
    with d.app.write(d.workspace) as db:
        edition_id, = db.execute('SELECT id FROM catalog_edition').fetchone()
        d.reference = AcademicLibrary(db, d.workspace).create(
            title='Academic fixture before V6', notes='Keep this exact private note',
            edition_id=edition_id)
    # The existing real managed wrapper fixture remains exact A. B's explicitly
    # synthetic bootstrap declares this placeholder in its normal owned
    # inventory before its child receipt is independently checked.
    original = managed_source._bootstrap

    def bootstrap(program):
        original(program)
        helper = program / '.venv/Lib/site-packages/carr_library/security/schema_transition_health.py'
        helper.parent.mkdir(parents=True)
        helper.write_bytes(b'# Synthetic installed B helper; never executed by this source fixture\n')

    monkeypatch.setattr(managed_source, '_bootstrap', bootstrap)
    repository.advance()
    info = repository.publish(d.package.path.read_bytes(), build=2,
                              custom={'data_schema': 6, 'version': '3.2.0'})
    policy = repository.policy(current_build=1)
    plan = dict(schema=1, kind=PLAN_KIND, migration=MIGRATION,
        product=policy.product, channel=policy.channel,
        bridge=dict(review_protocol=REVIEW_PROTOCOL, build=1, source_commit='1' * 40),
        source=dict(schema=5, fingerprint=SOURCE_FINGERPRINT),
        destination=dict(schema=6, fingerprint=DESTINATION_FINGERPRINT),
        application=dict(target=repository.target_path, length=info.length,
                         sha256=info.hashes['sha256'], version='3.2.0', build=2,
                         source_commit='2' * 40), notes='Synthetic fixed bridge plan.')
    publish_plan(repository, plan)
    reviewer = LocalSchemaTransitionReviewer(tmp_path / 'transition-cache', policy,
                                             bridge_source_commit='1' * 40)
    child = SyntheticBChild(d.app.root)
    work = tmp_path / 'paired-work'

    def reopen():
        return ManagedSchemaTransition(d.app.root, d.root, work, reviewer, d.anchor, d.adapter,
                                        idle_lease=idle, health_runner=child, clock=clock)

    d.transition = reopen()
    d.reopen_transition, d.reviewer, d.child = reopen, reviewer, child
    d.review = reviewer.review(repository.root, 'transition.json', d.app.root)
    d.repository = repository
    d.old_database = d.app.database.read_bytes()
    d.old_payload = payload_bytes(d.app.root)
    return d


def assert_v5_restored(d):
    assert d.app.database.read_bytes() == d.old_database
    assert payload_bytes(d.app.root) == d.old_payload
    with d.app.read(d.workspace) as db:
        assert AcademicLibrary(db, d.workspace).get(d.reference.id) == d.reference
    _assert_original(d)


def test_success_publishes_only_db_after_independent_health_and_commits_last(paired):
    d = paired
    root_identity = (d.app.root.stat().st_dev, d.app.root.stat().st_ino)
    result = d.transition.apply(d.repository.root, d.review)
    assert result['status'] == 'complete' and result['schema'] == 6
    assert result['data_directory_replaced'] is False
    assert d.child.calls == 1 and d.anchor.load().sequence == 2
    assert (d.app.root.stat().st_dev, d.app.root.stat().st_ino) == root_identity
    assert payload_bytes(d.app.root) == d.old_payload
    with closing(sqlite3.connect(d.app.database)) as db, db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == 6
        assert db.execute('SELECT notes, edition FROM academic_reference WHERE id=?',
                          (d.reference.id,)).fetchone() == ('Keep this exact private note', '')
    state = d.transition._load()
    assert state['phase'] == 'complete'
    work = state['inputs']['work']
    assert (work / 'original-v5.sqlite').read_bytes() == d.old_database
    assert state['inputs']['pairing']['transaction'] == result['transaction']
    assert d.adapter.maintenance.marker(d.root)['state'] == 'complete'


@pytest.mark.parametrize('failure', ('bootstrap', 'health', 'wrapper', 'missing-wrapper', 'anchor'))
def test_program_or_anchor_failure_restores_genuine_v5_before_complete_a(paired, failure):
    d = paired
    if failure == 'anchor':
        d.anchor.fail = True
    else:
        d.adapter.failure = failure
    with pytest.raises((TrustError, RuntimeError)):
        d.transition.apply(d.repository.root, d.review)
    assert_v5_restored(d)
    assert d.transition._load()['phase'] == 'rolled-back'


@pytest.mark.parametrize('mode', ('changed-private-note', 'changed-source', 'receipt-token',
                                  'receipt-stage', 'receipt-helper', 'receipt-extra'))
def test_child_changes_or_unbound_receipts_never_publish_live_data(paired, mode):
    d = paired
    d.child.mode = mode
    with pytest.raises(TrustError):
        d.transition.apply(d.repository.root, d.review)
    assert_v5_restored(d)
    assert d.transition._load()['phase'] == 'rolled-back'


def test_cancellation_after_child_health_restores_a_and_preserves_live_bytes(paired):
    d = paired
    d.child.mode = 'cancel'
    with pytest.raises(UpdateCancelled):
        d.transition.apply(d.repository.root, d.review, cancelled=lambda: d.child.cancelled)
    assert_v5_restored(d)


@pytest.mark.parametrize('moment', ('before-replace', 'after-replace', 'directory-sync'))
def test_atomic_publication_failure_restores_exact_v5_and_retains_failed_v6(paired, monkeypatch, moment):
    import carr_library.security.schema_transition_managed as module
    d = paired
    original_replace, original_sync = module.os.replace, module._sync
    fired = []

    def replacement(source, destination):
        if Path(source).name == 'publish-v6.sqlite' and not fired:
            fired.append(moment)
            if moment == 'before-replace':
                raise OSError('Injected before database replacement')
            result = original_replace(source, destination)
            if moment == 'after-replace':
                raise OSError('Injected after database replacement')
            return result
        return original_replace(source, destination)

    def syncing(*paths):
        if moment == 'directory-sync' and fired == [moment]:
            fired.append('sync')
            raise OSError('Injected directory durability failure')
        return original_sync(*paths)

    monkeypatch.setattr(module.os, 'replace', replacement)
    monkeypatch.setattr(module, '_sync', syncing)
    with pytest.raises(OSError, match='Injected'):
        d.transition.apply(d.repository.root, d.review)
    assert fired
    assert_v5_restored(d)
    state = d.transition._load()
    assert state['phase'] == 'rolled-back'
    if moment != 'before-replace':
        retained = state['inputs']['work'] / 'failed-v6.sqlite'
        with closing(sqlite3.connect(retained)) as db, db:
            assert db.execute('PRAGMA user_version').fetchone()[0] == 6


def test_fresh_recovery_reads_pending_v6_without_constructing_old_library_app(paired, monkeypatch):
    d = paired
    d.anchor.fail = True

    def lost(*args):
        raise RuntimeError('Explicit interruption before automatic rollback')

    monkeypatch.setattr(d.transition, '_rollback', lost)
    with pytest.raises(TrustError):
        d.transition.apply(d.repository.root, d.review)
    with closing(sqlite3.connect(d.app.database)) as db, db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == 6
    assert d.adapter.maintenance.marker(d.root)['state'] == 'updating'
    d.anchor.fail = False
    recovered = d.reopen_transition()

    def forbidden(*args, **kwargs):
        raise AssertionError('Recovery must not construct schema5 LibraryApp on V6 data')

    with monkeypatch.context() as scope:
        scope.setattr(LibraryApp, '__init__', forbidden)
        assert recovered.recover()['status'] == 'rolled-back'
    assert_v5_restored(d)


def test_data_restore_precedes_any_program_or_wrapper_recovery(paired, monkeypatch):
    d = paired
    d.anchor.fail = True
    original = d.adapter.restore
    calls = []

    def restore(*args):
        assert d.app.database.read_bytes() == d.old_database
        calls.append('data already V5')
        if len(calls) == 1:
            raise RuntimeError('Explicit wrapper recovery interruption')
        return original(*args)

    monkeypatch.setattr(d.adapter, 'restore', restore)
    with pytest.raises(TrustError):
        d.transition.apply(d.repository.root, d.review)
    assert d.app.database.read_bytes() == d.old_database
    assert d.adapter.maintenance.marker(d.root)['state'] == 'updating'
    d.anchor.fail = False
    assert d.reopen_transition().recover()['status'] == 'rolled-back'
    assert calls == ['data already V5', 'data already V5']
    assert_v5_restored(d)


def test_committed_recovery_preserves_new_edition_and_private_note_edits(paired, monkeypatch):
    d = paired
    original = d.transition._event

    def interrupted(state, phase, **kwargs):
        if phase == 'complete':
            raise OSError('Explicit interruption after protected commit and complete marker')
        return original(state, phase, **kwargs)

    monkeypatch.setattr(d.transition, '_event', interrupted)
    with pytest.raises(OSError, match='protected commit'):
        d.transition.apply(d.repository.root, d.review)
    assert d.anchor.load().sequence == 2
    assert d.adapter.maintenance.marker(d.root)['state'] == 'complete'
    with closing(sqlite3.connect(d.app.database)) as db, db:
        db.execute('UPDATE academic_reference SET edition=?, notes=? WHERE id=?',
                   ('2nd edition — new user value', 'A newer private V6 note', d.reference.id))
    edited = d.app.database.read_bytes()
    recovered = d.reopen_transition()

    def forbidden(*args, **kwargs):
        raise AssertionError('Committed recovery must not construct old LibraryApp')

    with monkeypatch.context() as scope:
        scope.setattr(LibraryApp, '__init__', forbidden)
        assert recovered.recover()['status'] == 'complete'
    assert d.app.database.read_bytes() == edited
    assert payload_bytes(d.app.root) == d.old_payload
    assert d.anchor.load().sequence == 2
    assert d.reopen_transition().recover()['status'] == 'complete'
    assert d.app.database.read_bytes() == edited


def test_unexpected_precommit_v6_edits_are_retained_for_review_not_overwritten(paired, monkeypatch):
    d = paired

    def changed(expected, replacement, *, guard):
        with closing(sqlite3.connect(d.app.database)) as db, db:
            db.execute("UPDATE academic_reference SET notes='Unexpected but retained V6 edit'")
        raise TrustError('Explicit protected commit refusal after an outside write')

    monkeypatch.setattr(d.anchor, 'compare_and_set', changed)
    with pytest.raises(TrustError) as failure:
        d.transition.apply(d.repository.root, d.review)
    assert any('Unexpected live database edits' in note for note in failure.value.__notes__)
    before = d.app.database.read_bytes()
    with pytest.raises(TrustError, match='Unexpected live database edits'):
        d.reopen_transition().recover()
    assert d.app.database.read_bytes() == before
    assert d.adapter.maintenance.marker(d.root)['state'] == 'updating'
    assert d.anchor.load().sequence == 1


def test_reviewed_plan_is_refreshed_under_owners_and_revocation_prevents_staging(paired):
    d = paired
    d.repository.advance()
    d.repository.md['targets'].signed.targets.pop('transition.json')
    d.repository.flush()
    with pytest.raises(TrustError, match='No trusted transition plan'):
        d.transition.apply(d.repository.root, d.review)
    assert d.adapter.started == 0 and d.child.calls == 0
    assert not d.transition.journal.exists()
    assert_v5_restored(d)


def test_mismatched_recovery_root_never_modifies_either_library(paired, tmp_path):
    d = paired
    d.transition.apply(d.repository.root, d.review)
    other = LibraryApp(tmp_path / 'unrelated-v5-library')
    before_original, before_other = d.app.database.read_bytes(), tree_bytes(other.root)
    wrong = ManagedSchemaTransition(other.root, d.root, d.transition.work, d.reviewer,
        d.anchor, d.adapter, idle_lease=idle, health_runner=d.child)
    with pytest.raises(TrustError, match='retargeted'):
        wrong.recover()
    assert d.app.database.read_bytes() == before_original
    assert tree_bytes(other.root) == before_other


def test_recovery_history_cannot_silently_skip_a_publication_phase(paired):
    d = paired
    d.transition.apply(d.repository.root, d.review)
    state = d.transition._load()
    path = state['inputs']['work'] / 'phase-0003.json'
    raw = path.read_bytes()
    value = json.loads(raw)
    value['previous_sha256'] = '0' * 64
    path.write_bytes(json_bytes(value))
    before = d.app.database.read_bytes()
    with pytest.raises(TrustError, match='history'):
        d.reopen_transition().recover()
    assert d.app.database.read_bytes() == before
    assert d.anchor.load().sequence == 2


def test_closed_wal_source_rolls_back_to_its_exact_genuine_v5_bytes(paired):
    d = paired
    with closing(sqlite3.connect(d.app.database)) as db, db:
        assert db.execute('PRAGMA journal_mode=WAL').fetchone()[0] == 'wal'
    assert d.app.database.read_bytes()[18:20] == b'\x02\x02'
    assert not any(Path(str(d.app.database) + suffix).exists()
                   for suffix in ('-wal', '-shm', '-journal'))
    d.old_database = d.app.database.read_bytes()
    d.review = d.reviewer.review(d.repository.root, 'transition.json', d.app.root)
    d.anchor.fail = True
    with pytest.raises(TrustError, match='protected-store failure'):
        d.transition.apply(d.repository.root, d.review)
    assert d.app.database.read_bytes() == d.old_database
    assert d.app.database.read_bytes()[18:20] == b'\x02\x02'
    assert d.reopen_transition().recover()['status'] == 'rolled-back'
    assert_v5_restored(d)


@pytest.mark.parametrize('suffix', ('-wal', '-shm', '-journal'))
@pytest.mark.parametrize('moment', ('before-publication', 'before-rollback'))
def test_unexpected_live_sidecars_are_never_overwritten_or_removed(paired, monkeypatch, suffix, moment):
    d = paired
    sidecar = Path(str(d.app.database) + suffix)
    contents = b'Explicit outside database work fixture: retain these bytes'
    if moment == 'before-publication':
        original = d.transition._event

        def event(state, phase, **kwargs):
            result = original(state, phase, **kwargs)
            if phase == 'publishing-data':
                sidecar.write_bytes(contents)
            return result

        monkeypatch.setattr(d.transition, '_event', event)
    else:
        def anchor_refusal(expected, replacement, *, guard):
            sidecar.write_bytes(contents)
            raise TrustError('Explicit precommit outside database activity')
        monkeypatch.setattr(d.anchor, 'compare_and_set', anchor_refusal)
    with pytest.raises(TrustError):
        d.transition.apply(d.repository.root, d.review)
    assert sidecar.read_bytes() == contents
    before = d.app.database.read_bytes()
    if moment == 'before-publication':
        assert before == d.old_database
    else:
        assert before != d.old_database
    assert d.adapter.maintenance.marker(d.root)['state'] == 'updating'
    with pytest.raises(TrustError, match='Close active database work'):
        d.reopen_transition().recover()
    assert sidecar.read_bytes() == contents and d.app.database.read_bytes() == before


@pytest.mark.parametrize('change', ('program', 'data-schema', 'wrapper', 'restore-marker'))
def test_rolled_back_terminal_status_rechecks_real_a_and_current_v5(paired, change):
    d = paired
    d.anchor.fail = True
    with pytest.raises(TrustError):
        d.transition.apply(d.repository.root, d.review)
    assert_v5_restored(d)
    if change == 'program':
        (d.root / 'app/version.txt').write_text('Changed program identity')
    elif change == 'data-schema':
        with closing(sqlite3.connect(d.app.database)) as db, db:
            db.execute('PRAGMA user_version=6')
    elif change == 'wrapper':
        (d.root / 'unins000.dat').write_bytes(b'Changed uninstaller identity')
    else:
        (d.app.root / '.restore-incomplete').write_bytes(b'New incomplete restore')
    before = tree_bytes(d.app.root)
    with pytest.raises((TrustError, ValueError)):
        d.reopen_transition().recover()
    assert tree_bytes(d.app.root) == before
    assert d.anchor.load().sequence == 1


def test_rolled_back_terminal_validation_keeps_later_valid_v5_user_edits(paired):
    d = paired
    d.anchor.fail = True
    with pytest.raises(TrustError):
        d.transition.apply(d.repository.root, d.review)
    with d.app.write(d.workspace) as db:
        changed = AcademicLibrary(db, d.workspace).update(
            d.reference.id, expected=d.reference, notes='Newer legitimate V5 private note')
    before = d.app.database.read_bytes()
    assert before != d.old_database
    assert d.reopen_transition().recover()['status'] == 'rolled-back'
    assert d.app.database.read_bytes() == before
    with d.app.read(d.workspace) as db:
        assert AcademicLibrary(db, d.workspace).get(d.reference.id) == changed


def test_explicit_large_profile_is_bound_through_package_backup_pairing_and_recovery(paired, clock):
    data = paired
    reviewer = LocalSchemaTransitionReviewer(data.reviewer.cache.parent / 'large-transition-cache',
        data.reviewer.policy, bridge_source_commit='1' * 40, capacity_profile='large-source-v1')
    reviewed = reviewer.review(data.repository.root, 'transition.json', data.app.root)
    transaction = ManagedSchemaTransition(data.app.root, data.root, data.transition.work,
        reviewer, data.anchor, data.adapter, idle_lease=idle, health_runner=data.child, clock=clock)
    result = transaction.apply(data.repository.root, reviewed)
    assert result['status'] == 'complete' and result['schema'] == 6
    state = transaction._load()
    assert state['inputs']['pairing']['binding']['capacity_profile'] == 'large-source-v1'
    manifest = json.loads((state['inputs']['backup_root'] / 'manifest.json').read_text('utf-8'))
    assert manifest['version'] == 6 and manifest['capacity_profile'] == 'large-source-v1'
    assert manifest['schema_version'] == 5
    current = data.app.database.read_bytes()
    # The original ordinary-profile coordinator cannot adopt the new profile
    # from a journal or backup. It must be selected explicitly on recovery too.
    with pytest.raises(TrustError, match='another bridge or library'):
        data.transition.recover()
    assert data.app.database.read_bytes() == current
    assert transaction.recover()['status'] == 'complete'


def test_committed_recovery_accepts_closed_wal_v6_and_retains_every_current_byte(paired, monkeypatch):
    from carr_library.security import schema_transition_managed as transaction

    data = paired
    assert data.transition.apply(data.repository.root, data.review)['status'] == 'complete'
    with closing(sqlite3.connect(data.app.database)) as db, db:
        assert db.execute('PRAGMA journal_mode=WAL').fetchone() == ('wal',)
        db.execute('UPDATE academic_reference SET edition=?, notes=? WHERE id=?',
                   ('Later exact edition', 'New private closed-WAL note', data.reference.id))
    current = data.app.database.read_bytes()
    assert current[18:20] == b'\x02\x02'
    assert all(not Path(str(data.app.database) + suffix).exists()
               for suffix in ('-wal', '-shm', '-journal'))

    def forbidden(*args, **kwargs):
        pytest.fail('Committed recovery must never construct V5 LibraryApp on current V6.')

    monkeypatch.setattr(transaction, 'LibraryApp', forbidden)
    assert data.reopen_transition().recover()['status'] == 'complete'
    assert data.app.database.read_bytes() == current
    assert all(not Path(str(data.app.database) + suffix).exists()
               for suffix in ('-wal', '-shm', '-journal'))
    assert not list(data.app.root.parent.glob('.committed-observation-*'))
    with closing(sqlite3.connect(data.app.database)) as db:
        assert db.execute('SELECT edition, notes FROM academic_reference WHERE id=?',
            (data.reference.id,)).fetchone() == ('Later exact edition', 'New private closed-WAL note')


def test_pairing_verifier_observes_precommit_cancellation_before_finishing_full_archive(
        paired, monkeypatch):
    from carr_library.security import schema_transition_pairing as pairing

    data = paired
    stopped, completed = [False], []
    original = pairing.verify_backup

    def cancel_before_verification(*args, **kwargs):
        stopped[0] = True
        result = original(*args, **kwargs)
        completed.append(result)
        return result

    monkeypatch.setattr(pairing, 'verify_backup', cancel_before_verification)
    with pytest.raises(InterruptedError):
        data.transition.apply(data.repository.root, data.review, cancelled=lambda: stopped[0])
    assert completed == []
    assert data.adapter.started == data.child.calls == 0
    assert not data.transition.journal.exists()
    assert data.app.database.read_bytes() == data.old_database
    assert data.adapter.maintenance.marker(data.root)['state'] == 'complete'
    assert not list(data.app.root.parent.glob('.resonance-schema-*/pairing.json'))
