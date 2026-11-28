from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import zipfile

import pytest

from carr_library.application import LibraryApp
from carr_library.library_backup import restore_backup
from carr_library.speech.reading import ReadingDocument
from carr_library.speech.session import ReaderDraftStore, ReaderResume
from carr_library.speech.source import read_source_range
from carr_library.reader.reading_desk import ReadingDesk
from carr_library.reader.reading_state import ReadingState
from carr_library.security._files import TrustError
from carr_library.security.anchors import Anchor
from carr_library.security.installation import UpdateTransaction, unpack
from carr_library.security.updates import LocalRepositoryClient, Release, VerifiedPackage
from .conftest import MemoryAnchor, SyntheticBundleAdapter, bundle, idle


@pytest.fixture
def setup_update(tmp_path, repository, clock):
    app = LibraryApp(tmp_path / 'research')
    workspace = app.create_workspace('Populated library')
    book = app.add_text(workspace, 'Exact source', 'Original quotation. Незмінний текст.\fSecond page.')
    topic = app.create_topic(workspace, 'Notes')
    hit, = app.search(workspace, 'Original')
    evidence = app.save_hit(workspace, topic, hit.ref, hit.revision, 'Retain this separate note.')
    page = ReadingDesk(app, workspace, book['edition']).page(1)
    state = ReadingState(app.root)
    state.remember(page.location)
    bookmark = state.add_bookmark(page.location, 'Return to this exact source')
    reading = read_source_range(ReadingDesk(app, workspace, book['edition']), 1, 1).reading_document()
    ReaderDraftStore(app.root, slot='update-saved-copy').save(ReaderResume(reading))
    draft = ReadingDocument.from_dict(reading.to_dict())
    draft.replace(0, len(draft.text), 'Explicit spoken derivative.')
    ReaderDraftStore(app.root, slot='update-editable-draft').save(ReaderResume(draft, cursor=3))
    # Pending work and private voice configuration are not moved or retargeted
    # during an application-only update.
    retained = {}
    for name, data in (
        ('pending/synthetic-import.json', b'{"resume":"same-input-and-output-paths"}'),
        ('models/synthetic-voice/config.json', b'{"voice":"existing-local-voice"}'),
        ('audio-projects-retained/output.wav', b'existing-output-not-an-audio-fixture'),
    ):
        path = app.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        retained[path] = data
    # EntitlementStore has an explicitly configured owner root; it is not an
    # application LibraryApp sidecar. Keep this opaque preservation sentinel
    # outside the typed user-data backup, without treating it as a signed grant.
    protected = tmp_path / 'client-state' / 'entitlement.json'
    protected.parent.mkdir()
    protected.write_bytes(b'synthetic-owner-state-not-a-grant')
    retained[protected] = protected.read_bytes()
    policy = repository.policy()
    raw_a = bundle('A')
    # Initial A is a locally created, trusted test installation, not an update.
    installed = tmp_path / 'program'
    with zipfile.ZipFile(io.BytesIO(raw_a)) as fixture:
        fixture.extractall(installed)
    repository.publish(bundle('B'))
    client = LocalRepositoryClient(tmp_path / 'cache', policy)
    review = client.check(repository.root, repository.target_path)
    package = client.download(repository.root, repository.target_path, reviewed_sha256=review.sha256)
    anchor = MemoryAnchor(Anchor(1, sha256(raw_a).hexdigest(), clock.now))
    adapter = SyntheticBundleAdapter()
    work = tmp_path / 'updates'
    transaction = UpdateTransaction(app, installed, work, policy, anchor, adapter, idle_lease=idle, clock=clock)
    return app, workspace, topic, bookmark, reading, retained, package, transaction, anchor, adapter


def assert_preserved(data):
    app, workspace, topic, bookmark, reading, retained, *_ = data
    assert app.evidence(workspace, topic)[0].note == 'Retain this separate note.'
    assert app.search(workspace, 'Original')[0].quote == 'Original'
    assert ReadingDesk(app, workspace, bookmark.location.edition).page(1).raw_text == reading.source_text
    assert ReadingState(app.root).bookmarks(workspace, bookmark.location.edition) == (bookmark,)
    saved = ReaderDraftStore(app.root, slot='update-saved-copy').load().document
    resume = ReaderDraftStore(app.root, slot='update-editable-draft').load()
    draft = resume.document
    assert saved.source_text == reading.source_text
    assert draft.source_text == reading.source_text
    assert saved.source_anchor == draft.source_anchor == reading.source_anchor
    assert saved.source_anchor['quotation_authority'] is False
    assert draft.text == 'Explicit spoken derivative.' and resume.cursor == 3
    assert draft.undo() and draft.text == reading.source_text
    for path, raw in retained.items():
        assert path.read_bytes() == raw


def test_signed_a_to_b_real_stage_backup_activation_and_checked_restore_preserve_library(setup_update, tmp_path):
    app, workspace, topic, bookmark, reading, retained, package, transaction, anchor, adapter = setup_update
    result = transaction.apply(package)
    assert result['status'] == 'complete'
    assert anchor.load().sequence == 2
    assert (transaction.installed / 'version.txt').read_text() == 'B'
    assert (Path(result['previous']) / 'version.txt').read_text() == 'A'
    assert adapter.prepared == adapter.checked == 1
    assert adapter.activated_path == transaction.installed
    assert_preserved(setup_update)
    restored = LibraryApp(restore_backup(Path(result['backup']), tmp_path / 'restored', result['backup_sha256']))
    assert restored.evidence(workspace, topic)[0].note == 'Retain this separate note.'
    assert ReadingState(restored.root).bookmarks(workspace, bookmark.location.edition) == (bookmark,)
    restored_draft = ReaderDraftStore(restored.root, slot='update-editable-draft').load()
    assert restored_draft.document.text == 'Explicit spoken derivative.'
    assert restored_draft.document.source_text == reading.source_text
    assert restored_draft.document.source_anchor == reading.source_anchor
    assert restored_draft.cursor == 3
    assert not (restored.root / 'state' / 'trusted-client').exists()
    assert (tmp_path / 'client-state' / 'entitlement.json').read_bytes() == b'synthetic-owner-state-not-a-grant'
    assert anchor.load().sequence == 2
    with pytest.raises(TrustError, match='rollback or replay'):
        transaction.apply(package)


def test_failed_health_restores_a_and_keeps_checked_backup(setup_update):
    *_, package, transaction, anchor, adapter = setup_update
    adapter.fail = True
    with pytest.raises(TrustError, match='health'):
        transaction.apply(package)
    assert (transaction.installed / 'version.txt').read_text() == 'A'
    assert anchor.load().sequence == 1
    record = json.loads(transaction.journal.read_bytes())
    assert record['phase'] == 'rolled-back'
    assert (transaction.work / record['failed'] / 'version.txt').read_text() == 'B'
    assert (transaction.work / record['backup'] / 'manifest.json').exists()
    assert_preserved(setup_update)


@pytest.mark.parametrize('after', ['old-moved', 'new-active'])
def test_process_death_between_renames_recovers_a_without_touching_data(setup_update, monkeypatch, after):
    from carr_library.security import installation
    *_, package, transaction, anchor, adapter = setup_update
    original = installation.os.rename
    class PowerLoss(BaseException):
        pass
    def interrupted(source, destination):
        original(source, destination)
        if (after == 'old-moved' and Path(source) == transaction.installed) or (
                after == 'new-active' and Path(destination) == transaction.installed):
            raise PowerLoss()
    monkeypatch.setattr(installation.os, 'rename', interrupted)
    with pytest.raises(PowerLoss):
        transaction.apply(package)
    monkeypatch.undo()
    restarted = UpdateTransaction(transaction.app, transaction.installed, transaction.work,
        transaction.policy, anchor, adapter, idle_lease=idle, clock=transaction.clock)
    assert restarted.recover() == 'rolled-back'
    assert (transaction.installed / 'version.txt').read_text() == 'A'
    assert anchor.load().sequence == 1
    assert_preserved(setup_update)


def test_crash_after_protected_commit_finalizes_b_instead_of_rolling_back(setup_update, monkeypatch):
    *_, package, transaction, anchor, adapter = setup_update
    original = transaction._write
    def interrupted(record, phase):
        if phase == 'complete':
            raise OSError('synthetic final journal failure')
        return original(record, phase)
    monkeypatch.setattr(transaction, '_write', interrupted)
    with pytest.raises(OSError):
        transaction.apply(package)
    assert anchor.load().sequence == 2
    monkeypatch.undo()
    assert transaction.recover() == 'complete'
    assert (transaction.installed / 'version.txt').read_text() == 'B'
    assert_preserved(setup_update)


def test_protected_store_failure_rolls_back_without_losing_data(setup_update):
    *_, package, transaction, anchor, adapter = setup_update
    anchor.fail = True
    with pytest.raises(TrustError, match='protected-store'):
        transaction.apply(package)
    assert (transaction.installed / 'version.txt').read_text() == 'A'
    assert anchor.load().sequence == 1
    assert_preserved(setup_update)


def test_active_work_refuses_update_before_any_stage_or_backup(setup_update):
    *_, package, transaction, anchor, adapter = setup_update
    @contextmanager
    def busy():
        raise TrustError('An active render is running.')
        yield
    transaction.idle_lease = busy
    with pytest.raises(TrustError, match='active render'):
        transaction.apply(package)
    assert list(transaction.work.glob('stage-*')) == []
    assert adapter.prepared == adapter.checked == 0
    assert_preserved(setup_update)


def test_changed_package_and_redirected_recovery_paths_are_rejected(setup_update):
    *_, package, transaction, anchor, adapter = setup_update
    original = package.path.read_bytes()
    package.path.write_bytes(b'x' * len(original))
    with pytest.raises(TrustError, match='checksum'):
        transaction.apply(package)
    package.path.write_bytes(original)
    transaction.apply(package)
    record = json.loads(transaction.journal.read_bytes())
    record['backup'] = '../research'
    transaction.journal.write_text(json.dumps(record))
    with pytest.raises(TrustError, match='paths'):
        transaction.recover()
    assert_preserved(setup_update)


@pytest.mark.parametrize('name', ['../outside', '/absolute', 'C:/alternate', 'safe/../outside',
                                  'CON.txt', 'a//b', 'a/./b', 'trailing.'])
def test_even_signed_archive_cannot_escape_staging(repository, tmp_path, name):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w') as archive:
        archive.writestr(name, b'bad')
    raw = stream.getvalue()
    package = signed_package(repository, tmp_path / 'cache', raw)
    with pytest.raises(TrustError):
        unpack(package, tmp_path / 'stage', repository.policy())
    assert not (tmp_path / 'outside').exists()


def test_budget_and_link_members_rejected(repository, tmp_path):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w') as archive:
        info = zipfile.ZipInfo('link')
        info.create_system = 3
        info.external_attr = (0o120777 << 16)
        archive.writestr(info, b'../outside')
    raw = stream.getvalue()
    package = signed_package(repository, tmp_path / 'cache-link', raw)
    with pytest.raises(TrustError, match='linked'):
        unpack(package, tmp_path / 'stage', repository.policy())
    raw = bundle()
    package = signed_package(repository, tmp_path / 'cache-budget', raw)
    with pytest.raises(TrustError, match='entry budget'):
        unpack(package, tmp_path / 'stage', repository.policy(max_files=2))


def signed_package(repository, cache, raw):
    repository.publish(raw)
    client = LocalRepositoryClient(cache, repository.policy())
    review = client.check(repository.root, repository.target_path)
    return client.download(repository.root, repository.target_path, reviewed_sha256=review.sha256)


def test_plain_checksum_cannot_masquerade_as_a_tuf_verified_package(tmp_path):
    release = Release('carr-test', 'stable', '0.2', 2, 'a' * 40, 4, 'release.zip', 1, 'b' * 64, '')
    with pytest.raises(TrustError, match='TUF client'):
        VerifiedPackage(release, tmp_path / 'unverified.zip')


def test_forged_zip_directory_count_is_bounded_before_zipinfo_allocation(repository, tmp_path, monkeypatch):
    import struct
    from carr_library.security import installation
    raw = bytearray(bundle())
    end = raw.rfind(b'PK\x05\x06')
    struct.pack_into('<H', raw, end + 8, 10001)
    struct.pack_into('<H', raw, end + 10, 10001)
    package = signed_package(repository, tmp_path / 'cache', bytes(raw))
    def must_not_allocate(*args, **kwargs):
        raise AssertionError('ZipFile allocated entries before the budget check.')
    monkeypatch.setattr(installation.zipfile, 'ZipFile', must_not_allocate)
    with pytest.raises(TrustError, match='entry budget'):
        unpack(package, tmp_path / 'stage', repository.policy())


def test_aliased_parent_directories_are_refused_even_when_signed(repository, tmp_path):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w') as archive:
        archive.writestr('Folder/first.txt', b'first')
        archive.writestr('folder/second.txt', b'second')
    package = signed_package(repository, tmp_path / 'cache', stream.getvalue())
    with pytest.raises(TrustError, match='aliases'):
        unpack(package, tmp_path / 'stage', repository.policy())


def test_failed_preupdate_backup_never_activates_candidate(setup_update, monkeypatch):
    from carr_library import library_backup
    *_, package, transaction, anchor, adapter = setup_update
    def unavailable(*args, **kwargs):
        raise OSError('synthetic backup disk full')
    monkeypatch.setattr(library_backup, 'create_backup', unavailable)
    with pytest.raises(OSError, match='disk full'):
        transaction.apply(package)
    assert (transaction.installed / 'version.txt').read_text() == 'A'
    assert adapter.activated_path is None
    assert anchor.load().sequence == 1
    assert_preserved(setup_update)


# Managed setup admission is deliberately separate from activation. These small
# genuine TUF targets contain synthetic binaries that are never executed.
def _managed_members(build=2):
    from carr_library.security._files import json_bytes
    from carr_library.storage.revisions import SCHEMAS
    files = {
        'runtime/python.exe': b'synthetic pinned runtime; never executed',
        'ResearchLibrary.exe': b'synthetic native launcher; never executed',
        'install_windows.py': b'raise AssertionError("admission must not execute payload")\n',
        'install.lock': b'# synthetic offline lock\n',
        'README.txt': ('Synthetic managed build ' + str(build)).encode(),
    }
    bundle_manifest = json_bytes(dict(schema=1, bundled_python=True, bundled_launcher=True,
                                     source_commit=str(build) * 40,
                                     files={name: sha256(raw).hexdigest() for name, raw in files.items()}))
    helpers = {name: b'raise AssertionError("admission must not import captured helpers")\n'
               for name in ('maintenance.py', 'installation_lease.py', 'bundle_verifier.py', 'windows_process.py')}
    setup = b'MZ synthetic setup; signature qualification is not represented'
    manifest = dict(schema=1, kind='carr-managed-setup', product='carr-test', channel='stable',
                    version=f'0.{build}.0', build=build, source_commit=str(build) * 40,
                    data_schema=max(SCHEMAS), bundle_manifest_sha256=sha256(bundle_manifest).hexdigest(),
                    setup_sha256=sha256(setup).hexdigest(), setup_bytes=len(setup),
                    helpers={name: sha256(raw).hexdigest() for name, raw in helpers.items()})
    return {
        **{'bundle/' + name: raw for name, raw in files.items()},
        'bundle/bundle-manifest.json': bundle_manifest,
        **{'helpers/' + name: raw for name, raw in helpers.items()},
        'ResonanceSetup.exe': setup,
        'managed-setup.json': json_bytes(manifest),
    }


def _managed_zip(members):
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for name, raw in members.items():
            archive.writestr(name, raw)
    return output.getvalue()


def _managed_signed(repository, cache, members, *, build=2, custom=None):
    repository.publish(_managed_zip(members), build=build, custom=custom)
    client = LocalRepositoryClient(cache, repository.policy())
    release = client.check(repository.root, repository.target_path)
    return client.download(repository.root, repository.target_path, reviewed_sha256=release.sha256)


@pytest.fixture
def managed_admission_fixture(tmp_path, repository, clock):
    from carr_library.security.managed_setup import authenticate_installed_package, review_managed_package
    original = _managed_signed(repository, tmp_path / 'managed-a', _managed_members(2))
    anchors = MemoryAnchor(Anchor(original.release.build, original.release.sha256, clock.now))
    repository.advance()
    incoming = _managed_signed(repository, tmp_path / 'managed-b', _managed_members(3), build=3)
    policy = repository.policy(current_build=2)
    installed = authenticate_installed_package(original.path, policy, anchors)
    reviewed = review_managed_package(incoming, policy)
    return policy, anchors, installed, reviewed


def test_managed_admission_authenticates_independent_a_and_b_without_mutating_program_or_anchor(
        managed_admission_fixture, tmp_path):
    from carr_library.security.managed_setup import admit_managed_update, revalidate_managed_admission
    policy, anchors, installed, reviewed = managed_admission_fixture
    original_anchor = anchors.load()
    before = {path: path.read_bytes() for path in tmp_path.rglob('*') if path.is_file()}
    result = admit_managed_update(installed, reviewed, policy, anchors,
                                  reviewed_sha256=reviewed.package.release.sha256)
    assert result.installed.setup.build == 2 and result.incoming.setup.build == 3
    assert result.installed.setup.setup_sha256 == sha256(_managed_members(2)['ResonanceSetup.exe']).hexdigest()
    assert revalidate_managed_admission(result) == result
    assert anchors.load() == original_anchor
    assert {path: path.read_bytes() for path in tmp_path.rglob('*') if path.is_file()} == before
    assert not any(path.name in ('bootstrap-owner.json', 'managed-install.ini') for path in tmp_path.rglob('*'))


def test_managed_committed_b_recovery_needs_no_old_a_or_downgrade_permission(
        managed_admission_fixture, repository, tmp_path):
    from carr_library.security.managed_setup import authenticate_installed_package
    policy, anchors, installed, reviewed = managed_admission_fixture
    committed = Anchor(3, reviewed.package.release.sha256, anchors.load().max_utc)
    anchors.compare_and_set(anchors.load(), committed)
    installed.path.unlink()
    current_policy = replace(policy, current_build=3)
    recovered = authenticate_installed_package(reviewed.package.path, current_policy, anchors)
    assert recovered.setup.build == 3 and recovered.anchor == committed
    repository.advance()
    repository.publish(_managed_zip(_managed_members(2)), build=2)
    client = LocalRepositoryClient(tmp_path / 'no-downgrade', current_policy)
    with pytest.raises(TrustError, match='advance.*rollback'):
        client.check(repository.root, repository.target_path)
    assert anchors.load() == committed
    assert not installed.path.exists()


@pytest.mark.parametrize('anchor', [Anchor(), Anchor(2, '0' * 64), Anchor(3, '0' * 64)])
def test_managed_local_receipt_cannot_provision_or_replace_protected_authority(
        managed_admission_fixture, anchor):
    from carr_library.security.managed_setup import authenticate_installed_package
    policy, _, installed, _ = managed_admission_fixture
    anchors = MemoryAnchor(anchor)
    with pytest.raises(TrustError, match='anchor'):
        authenticate_installed_package(installed.path, policy, anchors)
    assert anchors.load() == anchor


def test_managed_matching_package_digest_still_requires_anchor_build_match(managed_admission_fixture):
    from carr_library.security.managed_setup import authenticate_installed_package
    policy, anchors, installed, _ = managed_admission_fixture
    anchors.value = Anchor(3, installed.anchor.digest, installed.anchor.max_utc)
    with pytest.raises(TrustError, match='build differs'):
        authenticate_installed_package(installed.path, policy, anchors)


def test_managed_anchor_changed_during_real_package_read_refuses_authentication(managed_admission_fixture):
    from carr_library.security.managed_setup import authenticate_installed_package
    policy, anchors, installed, reviewed = managed_admission_fixture
    count = 0
    def changed():
        nonlocal count
        count += 1
        if count == 3:
            anchors.value = Anchor(3, reviewed.package.release.sha256, installed.anchor.max_utc)
        return False
    with pytest.raises(TrustError, match='identity changed during'):
        authenticate_installed_package(installed.path, policy, anchors, cancelled=changed)
    assert count >= 3 and anchors.load().sequence == 3


@pytest.mark.parametrize('change', ['incoming', 'installed', 'anchor', 'owner', 'review'])
def test_managed_admission_freshly_rechecks_bytes_anchor_owner_and_review(managed_admission_fixture, change):
    from carr_library.security.managed_setup import admit_managed_update
    policy, anchors, installed, reviewed = managed_admission_fixture
    checksum = reviewed.package.release.sha256
    if change == 'incoming':
        raw = reviewed.package.path.read_bytes()
        reviewed.package.path.write_bytes(b'x' + raw[1:])
    elif change == 'installed':
        raw = installed.path.read_bytes()
        installed.path.write_bytes(b'x' + raw[1:])
    elif change == 'anchor':
        anchors.value = Anchor(3, checksum, installed.anchor.max_utc)
    elif change == 'owner':
        anchors = MemoryAnchor(installed.anchor)
    else:
        checksum = '0' * 64
    before = anchors.load()
    with pytest.raises(TrustError):
        admit_managed_update(installed, reviewed, policy, anchors, reviewed_sha256=checksum)
    assert anchors.load() == before


def test_managed_capability_replacement_cannot_rebind_paths_or_signed_descriptions(
        managed_admission_fixture, tmp_path):
    from carr_library.security.managed_setup import ManagedAdmission, ReviewedManagedPackage
    policy, anchors, installed, reviewed = managed_admission_fixture
    with pytest.raises(TrustError, match='live protected'):
        replace(installed, path=tmp_path / 'different.zip')
    with pytest.raises(TrustError, match='live protected'):
        replace(installed, _store=MemoryAnchor(anchors.load()))
    with pytest.raises(TrustError, match='TUF capability'):
        replace(reviewed, setup=replace(reviewed.setup, build=50))
    with pytest.raises(TrustError, match='TUF capability'):
        ReviewedManagedPackage(reviewed.package, reviewed.setup, policy)
    with pytest.raises(TrustError, match='admission boundary'):
        ManagedAdmission(installed, reviewed)


def test_managed_installed_capability_cannot_be_used_as_incoming_tuf_authority(managed_admission_fixture):
    from carr_library.security.managed_setup import admit_managed_update, review_managed_package
    policy, anchors, installed, reviewed = managed_admission_fixture
    with pytest.raises(TrustError, match='TUF-verified'):
        review_managed_package(installed, policy)
    with pytest.raises(TrustError, match='capabilities'):
        admit_managed_update(installed, installed, policy, anchors,
                             reviewed_sha256=installed.anchor.digest)
    assert anchors.load() == installed.anchor


def test_managed_revalidation_refuses_commit_of_b_after_reviewed_a(managed_admission_fixture):
    from carr_library.security.managed_setup import admit_managed_update, revalidate_managed_admission
    policy, anchors, installed, reviewed = managed_admission_fixture
    admission = admit_managed_update(installed, reviewed, policy, anchors,
                                    reviewed_sha256=reviewed.package.release.sha256)
    anchors.compare_and_set(installed.anchor, Anchor(3, reviewed.package.release.sha256,
                                                   installed.anchor.max_utc))
    with pytest.raises(TrustError, match='identity changed'):
        revalidate_managed_admission(admission)
    assert anchors.load().sequence == 3


@pytest.mark.parametrize('field,value', [
    ('product', 'other-product'), ('channel', 'other-channel'), ('version', '0.9.0'),
    ('source_commit', '9' * 40), ('build', 3), ('data_schema', 999),
    ('setup_bytes', True), ('schema', True),
])
def test_managed_even_signed_package_requires_exact_context_and_typed_manifest(repository, tmp_path, field, value):
    from carr_library.security.managed_setup import review_managed_package
    from carr_library.security._files import json_bytes
    members = _managed_members()
    manifest = json.loads(members['managed-setup.json'])
    manifest[field] = value
    members['managed-setup.json'] = json_bytes(manifest)
    package = _managed_signed(repository, tmp_path / 'cache', members)
    with pytest.raises(TrustError):
        review_managed_package(package, repository.policy())


@pytest.mark.parametrize('member', ['ResonanceSetup.exe', 'helpers/maintenance.py', 'bundle/README.txt'])
def test_managed_even_signed_container_cannot_substitute_declared_setup_helper_or_payload(
        repository, tmp_path, member):
    from carr_library.security.managed_setup import review_managed_package
    members = _managed_members()
    members[member] = b'changed ' + members[member]
    package = _managed_signed(repository, tmp_path / 'cache', members)
    with pytest.raises(TrustError, match='length|checksum'):
        review_managed_package(package, repository.policy())


@pytest.mark.parametrize('name', [
    '../outside', 'helpers/extra.py', 'bundle/.venv/pyvenv.cfg', 'bundle/portable-update.ini',
    'bundle/managed-install.ini', 'bundle/owned-files.json', 'bundle/bootstrap-owner.json',
    'Bundle/README.txt', 'bundle/README.txt/child', 'bundle/runtime/python.exe:stream',
])
def test_managed_fixed_layout_refuses_traversal_state_aliases_and_extra_commands(repository, tmp_path, name):
    from carr_library.security.managed_setup import review_managed_package
    members = _managed_members()
    members[name] = b'untrusted'
    package = _managed_signed(repository, tmp_path / 'cache', members)
    with pytest.raises(TrustError):
        review_managed_package(package, repository.policy())
    assert not (tmp_path / 'outside').exists()


def test_managed_missing_declared_file_and_invalid_bundle_manifest_are_refused(repository, tmp_path):
    from carr_library.security.managed_setup import review_managed_package
    members = _managed_members()
    del members['bundle/README.txt']
    package = _managed_signed(repository, tmp_path / 'missing', members)
    with pytest.raises(TrustError, match='missing'):
        review_managed_package(package, repository.policy())
    repository.advance()
    members = _managed_members()
    members['bundle/bundle-manifest.json'] = b'{"schema":1}'
    package = _managed_signed(repository, tmp_path / 'manifest', members)
    with pytest.raises(TrustError, match='manifest checksum'):
        review_managed_package(package, repository.policy())


def test_managed_signed_link_and_duplicate_members_remain_refused(repository, tmp_path):
    from carr_library.security.managed_setup import review_managed_package
    for mode in ('link', 'duplicate'):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            for name, raw in _managed_members().items():
                archive.writestr(name, raw)
            info = zipfile.ZipInfo('linked-member' if mode == 'link' else 'managed-setup.json')
            if mode == 'link':
                info.create_system = 3
                info.external_attr = 0o120777 << 16
                archive.writestr(info, b'outside')
            else:
                with pytest.warns(UserWarning, match='Duplicate name'):
                    archive.writestr(info, b'{}')
        repository.advance()
        package = signed_package(repository, tmp_path / mode, stream.getvalue())
        with pytest.raises(TrustError, match='unlinked|Duplicate'):
            review_managed_package(package, repository.policy())


def test_managed_package_limits_apply_before_payload_processing(repository, tmp_path):
    from carr_library.security.managed_setup import review_managed_package
    package = _managed_signed(repository, tmp_path / 'cache', _managed_members())
    for policy in (repository.policy(max_package_bytes=package.release.length - 1),
                   repository.policy(max_files=2), repository.policy(max_unpacked_bytes=32)):
        with pytest.raises(TrustError, match='budget'):
            review_managed_package(package, policy)


def test_managed_requested_cancellation_never_advances_anchor_or_extracts_payload(
        managed_admission_fixture, tmp_path):
    from carr_library.security.managed_setup import admit_managed_update
    from carr_library.security.updates import UpdateCancelled
    policy, anchors, installed, reviewed = managed_admission_fixture
    before = {path: path.read_bytes() for path in tmp_path.rglob('*') if path.is_file()}
    with pytest.raises(UpdateCancelled):
        admit_managed_update(installed, reviewed, policy, anchors,
                             reviewed_sha256=reviewed.package.release.sha256, cancelled=lambda: True)
    assert anchors.load() == installed.anchor
    assert {path: path.read_bytes() for path in tmp_path.rglob('*') if path.is_file()} == before


def test_managed_retained_authentication_rejects_real_file_link(managed_admission_fixture, tmp_path):
    from carr_library.security.managed_setup import authenticate_installed_package
    policy, anchors, installed, _ = managed_admission_fixture
    alias = tmp_path / 'retained-hardlink.zip'
    os.link(installed.path, alias)
    with pytest.raises(TrustError, match='unlinked'):
        authenticate_installed_package(alias, policy, anchors)
    assert anchors.load() == installed.anchor


def test_managed_old_genuine_tuf_package_cannot_replay_the_protected_build(
        managed_admission_fixture, repository, tmp_path):
    from carr_library.security.managed_setup import admit_managed_update, review_managed_package
    policy, anchors, installed, _ = managed_admission_fixture
    repository.advance()
    package = _managed_signed(repository, tmp_path / 'historical-a', _managed_members(2))
    historical_review = review_managed_package(package, policy)
    with pytest.raises(TrustError, match='advance the protected'):
        admit_managed_update(installed, historical_review, policy, anchors,
                             reviewed_sha256=package.release.sha256)
    assert anchors.load() == installed.anchor


def test_managed_review_uses_private_verified_snapshot_and_admission_rechecks_live_bytes(
        managed_admission_fixture, monkeypatch):
    from carr_library.security import managed_setup
    policy, anchors, installed, reviewed = managed_admission_fixture
    original = managed_setup._inspect
    changed = []
    def replace_download_after_snapshot(snapshot, checked_policy, cancelled):
        assert checked_policy == policy
        raw = reviewed.package.path.read_bytes()
        reviewed.package.path.write_bytes(b'x' + raw[1:])
        changed.append(True)
        return original(snapshot, checked_policy, cancelled)
    monkeypatch.setattr(managed_setup, '_inspect', replace_download_after_snapshot)
    still_original = managed_setup.review_managed_package(reviewed.package, policy)
    assert changed == [True] and still_original == reviewed
    monkeypatch.setattr(managed_setup, '_inspect', original)
    with pytest.raises(TrustError, match='checksum'):
        managed_setup.admit_managed_update(installed, still_original, policy, anchors,
                                          reviewed_sha256=reviewed.package.release.sha256)
    assert anchors.load() == installed.anchor


def test_managed_admission_cannot_rebind_an_equal_valued_capability_to_another_owner(
        managed_admission_fixture):
    from carr_library.security.managed_setup import (
        admit_managed_update, authenticate_installed_package, revalidate_managed_admission,
    )
    policy, anchors, installed, reviewed = managed_admission_fixture
    admission = admit_managed_update(installed, reviewed, policy, anchors,
                                    reviewed_sha256=reviewed.package.release.sha256)
    other_owner = MemoryAnchor(anchors.load())
    other_installed = authenticate_installed_package(installed.path, policy, other_owner)
    # Both are independently valid and semantically equal. They are different
    # owner capabilities, so the existing review must not migrate between them.
    assert other_installed == installed and other_installed is not installed
    assert other_installed._store is other_owner and admission.installed._store is anchors
    with pytest.raises(TrustError, match='admission boundary'):
        replace(admission, installed=other_installed)
    assert revalidate_managed_admission(admission).installed._store is anchors
    explicit_other_review = admit_managed_update(
        other_installed, reviewed, policy, other_owner,
        reviewed_sha256=reviewed.package.release.sha256)
    assert revalidate_managed_admission(explicit_other_review).installed._store is other_owner
    other_owner.value = Anchor(3, reviewed.package.release.sha256, other_owner.load().max_utc)
    with pytest.raises(TrustError, match='identity changed'):
        revalidate_managed_admission(explicit_other_review)
    assert revalidate_managed_admission(admission).installed._store is anchors
    assert anchors.load() == installed.anchor


def test_managed_admission_retains_exact_incoming_review_capability(managed_admission_fixture):
    from carr_library.security.managed_setup import admit_managed_update, review_managed_package
    policy, anchors, installed, reviewed = managed_admission_fixture
    admission = admit_managed_update(installed, reviewed, policy, anchors,
                                    reviewed_sha256=reviewed.package.release.sha256)
    separate_review = review_managed_package(reviewed.package, policy)
    assert separate_review == admission.incoming and separate_review is not admission.incoming
    with pytest.raises(TrustError, match='admission boundary'):
        replace(admission, incoming=separate_review)
    assert admission.incoming.package is reviewed.package


@pytest.fixture
def managed_context_owner(managed_admission_fixture, tmp_path):
    from carr_library.security.managed_context import ManagedContextStore
    from carr_library.security.managed_setup import admit_managed_update
    policy, active, installed, incoming = managed_admission_fixture
    root, work, data = (tmp_path / name for name in
                        ('managed installation Ω', 'managed protected work', 'managed user data'))
    for path in (root, work, data):
        path.mkdir()
    from carr_library.installation_lease import installation_lease
    with installation_lease(root, exclusive=True):
        pass
    sentinel = data / 'unchanged source Ω.txt'
    sentinel.write_bytes('Original source Ω. Незмінний текст.'.encode('utf-8'))
    (root / 'unmodified-installation-sentinel').write_bytes(b'no managed mutation in these context controls')
    pending = MemoryAnchor()
    # This group tests owner/retention boundaries before wrapper capture.
    # It does not present this inert owner token as a native wrapper adapter.
    wrappers = object()
    owner = ManagedContextStore(root, work, policy, active, pending, wrappers, data=data)
    admission = admit_managed_update(installed, incoming, policy, active,
                                    reviewed_sha256=incoming.package.release.sha256)
    return owner, admission, pending, sentinel


def test_managed_context_reservation_copies_exact_a_b_without_activating_or_advancing(
        managed_context_owner):
    owner, admission, pending, sentinel = managed_context_owner
    original = sentinel.read_bytes()
    root_before = {p.relative_to(owner.root): p.read_bytes()
                   for p in owner.root.rglob('*') if p.is_file()}
    active_before = owner.active.load()
    with owner.session() as session:
        reservation = session.reserve(admission)
        retained = session.reservation_root(reservation)
        assert (retained / 'before.zip').read_bytes() == admission.installed.path.read_bytes()
        assert (retained / 'after.zip').read_bytes() == admission.incoming.package.path.read_bytes()
        assert (retained / 'before.zip').stat().st_ino != admission.installed.path.stat().st_ino
        assert (retained / 'after.zip').stat().st_ino != admission.incoming.package.path.stat().st_ino
        assert session.current() is None
    assert owner.active.load() == active_before and pending.load() == Anchor()
    assert sentinel.read_bytes() == original
    assert {p.relative_to(owner.root): p.read_bytes()
            for p in owner.root.rglob('*') if p.is_file()} == root_before
    assert not (owner.root / 'bootstrap-owner.json').exists()


@pytest.mark.parametrize('field', ['session', 'admission', 'previous', 'raw'])
def test_managed_context_reservation_capability_cannot_be_rebound(managed_context_owner, field):
    owner, admission, _, _ = managed_context_owner
    with owner.session() as session:
        reservation = session.reserve(admission)
        replacement = {'session': object(), 'admission': admission,
                       'previous': Anchor(1, '0' * 64), 'raw': b'{}'}[field]
        if field == 'admission':
            from carr_library.security.managed_setup import revalidate_managed_admission
            replacement = revalidate_managed_admission(admission)
            assert replacement == reservation.admission and replacement is not reservation.admission
        with pytest.raises(TrustError, match='exact reviewed managed reservation'):
            replace(reservation, **{field: replacement})
    with pytest.raises(TrustError, match='session is no longer owned'):
        session.reservation_root(reservation)


def test_managed_context_refuses_a_second_actual_owner_lock(managed_context_owner):
    from carr_library.security._files import BusyError
    owner, _, _, _ = managed_context_owner
    with owner.session() as first:
        with pytest.raises(BusyError):
            with owner.session():
                pytest.fail('Two context owners must not overlap.')
        assert first.current() is None
    with owner.session() as after_release:
        assert after_release.current() is None


@pytest.mark.parametrize('which', ['root', 'work', 'data'])
def test_managed_context_rejects_real_root_replacement(managed_context_owner, which):
    owner, _, _, sentinel = managed_context_owner
    selected = getattr(owner, which)
    retained = selected.with_name(selected.name + '-retained')
    selected.rename(retained)
    selected.mkdir()
    with pytest.raises(TrustError, match='root identity changed'):
        with owner.session():
            pytest.fail('A replacement directory cannot inherit the configured owner.')
    assert retained.is_dir() and selected.is_dir()
    if which != 'data':
        assert sentinel.exists()
    else:
        assert (retained / sentinel.name).read_bytes().endswith('Незмінний текст.'.encode('utf-8'))


@pytest.mark.parametrize('which', ['active', 'pending', 'wrappers'])
def test_managed_context_rejects_live_owner_object_substitution(managed_context_owner, which):
    owner, _, _, _ = managed_context_owner
    old = getattr(owner, which)
    setattr(owner, which, object() if which == 'wrappers' else MemoryAnchor(old.load()))
    with pytest.raises(TrustError, match='owner, configuration'):
        with owner.session():
            pytest.fail('Equal-valued state cannot replace the configured owner object.')


def test_managed_context_requested_cancel_leaves_only_inert_private_retention(
        managed_context_owner):
    from carr_library.security.updates import UpdateCancelled
    owner, admission, pending, sentinel = managed_context_owner
    before = sentinel.read_bytes()
    def cancelled():
        return any(path.stat().st_size == admission.installed.path.stat().st_size
                   for path in owner.work.glob('managed-*/before.zip'))
    with owner.session(cancelled=cancelled) as session:
        with pytest.raises(UpdateCancelled):
            session.reserve(admission)
    copies = list(owner.work.glob('managed-*/before.zip'))
    assert len(copies) == 1
    assert copies[0].read_bytes() == admission.installed.path.read_bytes()
    assert not list(owner.work.glob('managed-*/after.zip'))
    assert not list(owner.work.glob('managed-context-*.json'))
    assert owner.active.load() == admission.installed.anchor and pending.load() == Anchor()
    assert sentinel.read_bytes() == before and not (owner.root / 'bootstrap-owner.json').exists()


def test_managed_context_rechecks_active_anchor_after_real_retention(managed_context_owner):
    owner, admission, pending, sentinel = managed_context_owner
    changed = []
    def observe():
        if not changed and any(owner.work.glob('managed-*/after.zip')):
            owner.active.value = Anchor(admission.incoming.setup.build,
                                        admission.incoming.package.release.sha256,
                                        owner.active.load().max_utc)
            changed.append(True)
        return False
    with owner.session(cancelled=observe) as session:
        with pytest.raises(TrustError, match='state changed while retaining'):
            session.reserve(admission)
    assert changed == [True] and pending.load() == Anchor()
    assert not list(owner.work.glob('managed-context-*.json'))
    assert sentinel.exists() and not (owner.root / 'bootstrap-owner.json').exists()


@pytest.mark.parametrize('mode', ['grow', 'truncate', 'replace', 'hardlink'])
def test_managed_context_retained_package_revalidation_uses_actual_bytes(
        managed_context_owner, mode):
    owner, admission, pending, _ = managed_context_owner
    with owner.session() as session:
        reservation = session.reserve(admission)
        root = session.reservation_root(reservation)
        path = root / 'before.zip'
        raw = path.read_bytes()
        if mode == 'grow':
            with path.open('ab') as stream:
                stream.write(b'foreign')
        elif mode == 'truncate':
            with path.open('r+b') as stream:
                stream.truncate(len(raw) - 1)
        elif mode == 'replace':
            path.write_bytes(b'x' + raw[1:])
        else:
            os.link(path, root / 'alias.zip')
        with pytest.raises(TrustError, match='length|protected anchor|unlinked'):
            session._authenticate_packages(json.loads(reservation.raw), 'A')
    assert pending.load() == Anchor() and owner.active.load() == admission.installed.anchor


def test_managed_context_missing_protected_store_never_creates_a_local_fallback(
        managed_context_owner, monkeypatch):
    from carr_library.security.anchors import AnchorUnavailable
    owner, admission, pending, _ = managed_context_owner
    def unavailable():
        raise AnchorUnavailable('Explicit synthetic missing owner credential.')
    monkeypatch.setattr(pending, 'load', unavailable)
    with owner.session() as session:
        with pytest.raises(AnchorUnavailable, match='missing owner credential'):
            session.reserve(admission)
    assert not list(owner.work.glob('managed-*'))
    assert owner.active.load() == admission.installed.anchor


def test_managed_context_keeps_same_b_retries_separate_even_before_publication(
        managed_context_owner):
    owner, admission, pending, _ = managed_context_owner
    with owner.session() as session:
        first = session.reserve(admission)
        second = session.reserve(admission)
        one, two = json.loads(first.raw), json.loads(second.raw)
        assert one['transaction'] != two['transaction']
        assert session.reservation_root(first) != session.reservation_root(second)
        assert one['after'] == two['after']
        assert one['generation'] == two['generation'] == 1
    assert pending.load() == Anchor()


def test_managed_context_uses_distinct_vault_namespaces_and_binds_the_actual_backend(
        managed_context_owner):
    from carr_library.security.anchors import WindowsVaultAnchor
    from carr_library.security.managed_context import ManagedContextStore
    owner, _, _, _ = managed_context_owner
    class Vault:
        def __init__(self):
            self.values = {}
        def get(self, profile, reference):
            return self.values[(profile, reference)]
        def put(self, profile, value, *, reference):
            self.values[(profile, reference)] = value
    vault = Vault()
    profile = 'trust-test'
    reference = 'carr/provider/trust-test/' + '1' * 32
    active = WindowsVaultAnchor(reference, 'a' * 64, product='carr-test-active',
                                profile_id=profile, vault=vault)
    alias = WindowsVaultAnchor(reference, 'b' * 64, product='carr-test-pending',
                               profile_id=profile, vault=vault)
    with pytest.raises(TrustError, match='distinct owner namespaces'):
        ManagedContextStore(owner.root, owner.work, owner.policy, active, alias,
                            owner.wrappers, data=owner.data)
    pending = WindowsVaultAnchor('carr/provider/trust-test/' + '2' * 32, 'b' * 64,
                                 product='carr-test-pending', profile_id=profile, vault=vault)
    # Explicit fixture provisioning; the production store never provisions it.
    vault.put(profile, active.encode(owner.active.load()), reference=active.reference)
    vault.put(profile, pending.encode(Anchor()), reference=pending.reference)
    configured = ManagedContextStore(owner.root, owner.work, owner.policy, active, pending,
                                     owner.wrappers, data=owner.data)
    replacement = Vault()
    replacement.values.update(vault.values)
    pending.vault = replacement
    with pytest.raises(TrustError, match='owner, configuration'):
        with configured.session():
            pytest.fail('A different vault backend cannot inherit a live context owner.')
    assert not list(owner.work.glob('managed-context-*.json'))



@pytest.fixture
def managed_wrapper_module(monkeypatch):
    """Reuse the actual-file wrapper fixture; no independent synthetic serializer."""
    import importlib.util
    import sys
    import uuid
    path = Path(__file__).resolve().parents[1] / 'packaging/test_standard_installer.py'
    name = '_managed_installer_fixture_' + uuid.uuid4().hex
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def managed_wrapper_owner(tmp_path, repository, clock, managed_wrapper_module):
    from types import SimpleNamespace
    from carr_library.security.managed_context import ManagedContextStore
    from carr_library.security.managed_setup import (
        admit_managed_update, authenticate_installed_package, review_managed_package,
    )
    module = managed_wrapper_module
    a = module.create_managed_wrapper_fixture(tmp_path, build_number=2)
    b = module.create_managed_wrapper_fixture(tmp_path, build_number=3)
    original = _managed_signed(repository, tmp_path / 'managed-real-a', a.members,
                               custom={'version': '3.0.2', 'source_commit': 'a' * 40})
    active = MemoryAnchor(Anchor(2, original.release.sha256, clock.now))
    repository.advance()
    incoming = _managed_signed(repository, tmp_path / 'managed-real-b', b.members, build=3,
                               custom={'version': '3.0.3', 'source_commit': 'a' * 40})
    policy = repository.policy(current_build=2)
    installed = authenticate_installed_package(original.path, policy, active)
    reviewed = review_managed_package(incoming, policy)
    admission = admit_managed_update(installed, reviewed, policy, active,
                                    reviewed_sha256=incoming.release.sha256)
    app = LibraryApp(tmp_path / 'retained managed library')
    workspace = app.create_workspace('Managed upgrade preserves sources')
    book = app.add_text(workspace, 'Source Ω', 'Original quotation. Незмінний текст.\fSecond page.')
    topic = app.create_topic(workspace, 'Retained note')
    hit, = app.search(workspace, 'Original')
    app.save_hit(workspace, topic, hit.ref, hit.revision, 'Independent retained annotation.')
    page = ReadingDesk(app, workspace, book['edition']).page(1)
    bookmark = ReadingState(app.root).add_bookmark(page.location, 'Exact source bookmark')
    originals = {path: path.read_bytes() for path in (app.root / 'originals').rglob('*') if path.is_file()}
    pending = MemoryAnchor()
    work = tmp_path / 'managed transaction work'
    owner = ManagedContextStore(a.root, work, policy, active, pending, a.adapter, data=app.root)
    return SimpleNamespace(module=module, a=a, b=b, app=app, workspace=workspace,
        book=book, topic=topic, bookmark=bookmark, original_text=page.raw_text,
        originals=originals, active=active,
        pending=pending, policy=policy, admission=admission, owner=owner, work=work,
        repository=repository, clock=clock, tmp_path=tmp_path)


def _managed_preserved(case):
    assert {path: path.read_bytes() for path in case.originals} == case.originals
    assert case.app.evidence(case.workspace, case.topic)[0].note == 'Independent retained annotation.'
    assert case.app.search(case.workspace, 'Original')[0].quote == 'Original'
    assert ReadingState(case.app.root).bookmarks(case.workspace, case.book['edition']) == (case.bookmark,)
    assert ReadingDesk(case.app, case.workspace, case.book['edition']).page(1).raw_text == case.original_text


def _managed_prepared(case, session, *, veto=True):
    from carr_library.security._files import json_bytes
    reservation = session.reserve(case.admission)
    retained = session.reservation_root(reservation)
    before = case.a.adapter.capture_wrapper_snapshot(
        case.admission, case.a.root, retained / 'wrappers-a')
    checkpoint = session.begin(reservation, before)
    if veto:
        value, _ = session._validate(checkpoint)
        (case.a.root / 'bootstrap-owner.json').write_bytes(json_bytes(value['veto']))
    return checkpoint, before, retained


def _managed_backup(case, session, checkpoint):
    from dataclasses import asdict
    from carr_library.library_backup import create_backup
    from carr_library.security._files import json_value
    value, _ = session._validate(checkpoint)
    token = value['transaction']
    backup = 'backup-' + token
    record = dict(version=1, phase='prepared', program=str(case.a.root / 'app'),
        data=str(case.app.root), transaction=token, stage='stage-' + token,
        previous='.carr-previous-' + token, failed='failed-' + token,
        backup=backup, backup_sha256=create_backup(case.app, case.work / backup),
        before=json_value(case.active.load().encode()),
        release=asdict(case.admission.incoming.package.release))
    return session.publish_backup(checkpoint, record), record


def test_managed_context_protects_actual_wrapper_bytes_before_any_payload_mutation(managed_wrapper_owner):
    from carr_library.security._files import json_value
    from carr_library.security.managed_context import revalidate_wrapper_context
    from carr_library.security.managed_wrappers import require_wrapper_snapshot
    case = managed_wrapper_owner
    a_bytes = {p: p.read_bytes() for p in case.a.root.rglob('*') if p.is_file()}
    with case.owner.session() as session:
        checkpoint, before, retained = _managed_prepared(case, session, veto=False)
        raw = require_wrapper_snapshot(before)
        protected = case.work / ('managed-context-1-' + checkpoint.anchor.digest + '.json')
        assert protected.read_bytes() == checkpoint.raw
        assert sha256(protected.read_bytes()).hexdigest() == case.pending.load().digest
        assert json_value(checkpoint.raw)['preimage'] == json_value(raw)
        view = revalidate_wrapper_context(session.wrapper_context(checkpoint, 'verify'),
                                          sha256(raw).hexdigest())
        assert view.adapter is case.a.adapter
        assert view.work == retained and view.active_side == 'A' and view.phase == 'prepared'
    assert {p: p.read_bytes() for p in case.a.root.rglob('*') if p.is_file()} == a_bytes
    assert case.active.load() == case.admission.installed.anchor
    _managed_preserved(case)


@pytest.mark.parametrize('point', ['before-cas', 'after-cas'])
def test_managed_context_publication_survives_actual_cas_crash_boundaries(
        managed_wrapper_owner, monkeypatch, point):
    case = managed_wrapper_owner
    original = case.pending.compare_and_set
    class OwnerLost(BaseException):
        pass
    def interrupted(expected, replacement, *, guard=lambda: None):
        path = case.work / ('managed-context-' + str(replacement.sequence) + '-' + replacement.digest + '.json')
        assert path.is_file() and sha256(path.read_bytes()).hexdigest() == replacement.digest
        if point == 'before-cas':
            raise OwnerLost()
        original(expected, replacement, guard=guard)
        raise OwnerLost()
    monkeypatch.setattr(case.pending, 'compare_and_set', interrupted)
    with case.owner.session() as session:
        with pytest.raises(OwnerLost):
            _managed_prepared(case, session, veto=False)
    assert not (case.a.root / 'bootstrap-owner.json').exists()
    monkeypatch.setattr(case.pending, 'compare_and_set', original)
    with case.owner.session() as fresh:
        current = fresh.recover()
        if point == 'before-cas':
            assert current is None and case.pending.load() == Anchor()
        else:
            assert current is not None and fresh._validate(current)[0]['phase'] == 'prepared'
    assert case.active.load() == case.admission.installed.anchor
    _managed_preserved(case)


@pytest.mark.parametrize('change', ['json', 'wrapper', 'package', 'lease'])
def test_managed_recovery_refuses_real_context_or_retained_authority_substitution(
        managed_wrapper_owner, change):
    from carr_library.installation_lease import LEASE
    from carr_library.security._files import json_bytes
    case = managed_wrapper_owner
    with case.owner.session() as session:
        checkpoint, before, retained = _managed_prepared(case, session)
    old_pending, old_active = case.pending.load(), case.active.load()
    if change == 'json':
        path = case.work / ('managed-context-1-' + checkpoint.anchor.digest + '.json')
        raw = path.read_bytes()
        path.write_bytes(raw.replace(b'"prepared"', b'"aborted"', 1))
    elif change == 'wrapper':
        descriptor = json.loads(before._raw)
        row = next(row for row in descriptor['files'] if row['label'] == 'owner')
        (before.identity.retained_dir / row['retained']).write_bytes(b'{"foreign":"wrapper authority"}')
    elif change == 'package':
        (retained / 'before.zip').write_bytes(b'foreign retained archive')
    else:
        lease = case.a.root / LEASE
        lease.rename(case.a.root / 'retained-old-lease')
        lease.write_bytes(b'')
    with pytest.raises((TrustError, ValueError, OSError)):
        with case.owner.session() as fresh:
            current = fresh.recover()
            value, _ = fresh._validate(current)
            case.a.adapter.reopen_wrapper_snapshot(
                fresh.wrapper_context(current, 'verify'),
                json_bytes(value['preimage']),
                retained / 'wrappers-a')
    assert case.pending.load() == old_pending and case.active.load() == old_active
    assert (case.a.root / 'bootstrap-owner.json').exists()
    _managed_preserved(case)


def test_managed_new_session_cannot_reuse_old_checkpoint_or_equal_adapter_capability(
        managed_wrapper_owner):
    from carr_library.security.managed_context import ManagedContextStore
    from carr_library.security.managed_wrappers import WindowsManagedWrappers
    case = managed_wrapper_owner
    with case.owner.session() as first:
        checkpoint, before, retained = _managed_prepared(case, first)
        old_context = first.wrapper_context(checkpoint, 'verify')
    with case.owner.session() as second:
        with pytest.raises(TrustError, match='another session'):
            second.wrapper_context(checkpoint, 'verify')
        current = second.current()
        with pytest.raises(TrustError, match='Authenticate retained'):
            second.wrapper_context(current, 'verify')
        current = second.recover()
        adapter = WindowsManagedWrappers(case.a.adapter.maintenance, _native_io=case.a.native)
        with pytest.raises(TrustError, match='another wrapper adapter'):
            adapter.reopen_wrapper_snapshot(
                second.wrapper_context(current, 'verify'), before._raw, retained / 'wrappers-a')
        with pytest.raises(TrustError, match='session is no longer owned'):
            case.a.adapter.reopen_wrapper_snapshot(old_context, before._raw, retained / 'wrappers-a')
        assert second._validate(current)[0]['phase'] == 'prepared'
    # A new configured owner may reopen using its own capabilities, not rebind an old one.
    fresh_owner = ManagedContextStore(case.a.root, case.work, case.policy, case.active,
                                     case.pending, case.a.adapter, data=case.app.root)
    with fresh_owner.session() as fresh:
        assert fresh._validate(fresh.recover())[0]['phase'] == 'prepared'


def test_managed_context_records_real_backup_and_same_b_retry_uses_new_protected_epoch(
        managed_wrapper_owner):
    from carr_library.security._files import json_bytes
    from carr_library.security.managed_context import protected_activation_journal
    case = managed_wrapper_owner
    with case.owner.session() as session:
        prepared, before, _ = _managed_prepared(case, session)
        backed, record = _managed_backup(case, session, prepared)
        with pytest.raises(TrustError, match='changed or belongs'):
            session.wrapper_context(prepared, 'verify')
        value, _ = session._validate(backed)
        assert value['backup'] == {'name': record['backup'], 'sha256': record['backup_sha256']}
        terminal = session._advance(backed, 'aborted')
        terminal_value, _ = session._validate(terminal)
        (case.work / 'activation.json').write_bytes(
            json_bytes(protected_activation_journal(terminal_value, 'rolled-back')))
        # The actual handoff clears this only after wrapper/health/cleanup checks.
        (case.a.root / 'bootstrap-owner.json').unlink()
        second = session.reserve(case.admission)
        retained = session.reservation_root(second)
        second_before = case.a.adapter.capture_wrapper_snapshot(
            case.admission, case.a.root, retained / 'wrappers-a')
        next_checkpoint = session.begin(second, second_before)
        next_value, _ = session._validate(next_checkpoint)
        assert next_value['generation'] > terminal.anchor.sequence
        assert next_value['transaction'] != terminal_value['transaction']
        assert next_value['after'] == terminal_value['after']
        assert next_value['journal_before']['phase'] == 'rolled-back'
        assert next_value['journal_before']['transaction'] == terminal_value['transaction']
    _managed_preserved(case)


def test_managed_context_cannot_turn_unconfirmed_bootstrap_into_abort_or_finalization(
        managed_wrapper_owner):
    from carr_library.security._files import json_bytes
    case = managed_wrapper_owner
    with case.owner.session() as session:
        prepared, _, _ = _managed_prepared(case, session)
        backed, _ = _managed_backup(case, session, prepared)
        started = session._advance(backed, 'bootstrap-started')
        # Finalizer controls below reach that phase through the actual
        # preparation capability; no mutable journal can skip it here.
        with pytest.raises(TrustError, match='Invalid or repeated'):
            session._advance(started, 'finalization-started')
        assert session._validate(started)[0]['phase'] == 'bootstrap-started'
        with pytest.raises(TrustError, match='Invalid or repeated'):
            session._advance(started, 'aborted')
        with pytest.raises(TrustError, match='cannot authorize'):
            from carr_library.security.managed_context import revalidate_wrapper_context
            value, _ = session._validate(started)
            revalidate_wrapper_context(session.wrapper_context(started, 'restore'),
                sha256(json_bytes(value['preimage'])).hexdigest())
    assert (case.a.root / 'bootstrap-owner.json').exists()
    assert case.active.load() == case.admission.installed.anchor



@pytest.fixture
def managed_handoff_fixture(managed_wrapper_owner, monkeypatch):
    """Actual coordinator/files/TUF/backup; only native execution is explicit fixture I/O."""
    from types import SimpleNamespace
    import subprocess
    from carr_library.security import managed_handoff as handoff, managed_wrappers as wrappers
    case = managed_wrapper_owner
    state = SimpleNamespace(flows=[], bootstrap_calls=0, finalizer_calls=0,
                            health_calls=[], bootstrap_error=None, health_error=False,
                            after_finalization=None, before_health=None)
    original_flow_init = handoff._Flow.__init__
    def observe_flow(flow, *args, **kwargs):
        original_flow_init(flow, *args, **kwargs)
        state.flows.append(flow)
    monkeypatch.setattr(handoff._Flow, '__init__', observe_flow)
    original_lease = wrappers.installation_lease
    @contextmanager
    def delegated_lease(root, *, exclusive=False, owner=None):
        # Native Windows uses the real duplicated (PID, HANDLE) lease.
        # POSIX cannot duplicate that Windows owner; emulate only that nested
        # delegation while the real host flock stays held and is checked.
        held = next((flow for flow in reversed(state.flows)
                     if flow.lease.context is not None and Path(root) == flow.host.root), None)
        if os.name != 'nt' and held is not None:
            assert owner is None and exclusive
            held.lease.require()
            yield held.lease.handle
            held.lease.require()
        else:
            with original_lease(root, exclusive=exclusive, owner=owner) as handle:
                yield handle
    monkeypatch.setattr(wrappers, 'installation_lease', delegated_lease)
    def bootstrap(program):
        state.bootstrap_calls += 1
        assert (case.a.root / 'bootstrap-owner.json').is_file()
        if state.bootstrap_error is not None:
            raise state.bootstrap_error
        case.module.synthetic_bootstrap(program)
    monkeypatch.setattr(case.a.adapter.maintenance, '_bootstrap', bootstrap)
    def health(command, **options):
        state.health_calls.append((tuple(command), options))
        assert command[1:6] == ['-I', '-B', '-X', 'utf8', '-c']
        assert options['timeout'] <= 180
        if state.before_health is not None:
            state.before_health()
        return subprocess.CompletedProcess(command, 1 if state.health_error else 0)
    monkeypatch.setattr(handoff, '_run_owned', health)
    def finalizer(context, preparation, before, setup_path, *, cancelled=lambda: False):
        state.finalizer_calls += 1
        result = case.module.simulate_managed_wrapper_finalization(
            context, preparation, before, setup_path, cancelled=cancelled)
        if state.after_finalization is not None:
            state.after_finalization()
        return result
    monkeypatch.setattr(case.a.adapter, 'finalize_wrappers', finalizer)
    def new_host():
        return handoff.ManagedUpdateHandoff(case.app, case.a.root, case.work, case.policy,
            case.active, case.pending, case.a.adapter, clock=case.clock)
    case.host, case.new_host, case.native_boundary = new_host(), new_host, state
    return case


def _managed_next_admission(case, build):
    from carr_library.security.managed_setup import (
        admit_managed_update, authenticate_installed_package, review_managed_package,
    )
    current = case.active.load()
    retained = next(path for path in case.work.glob('managed-*/after.zip')
                    if sha256(path.read_bytes()).hexdigest() == current.digest)
    files = case.module.create_managed_wrapper_fixture(case.tmp_path, build_number=build)
    case.repository.advance()
    package = _managed_signed(case.repository, case.tmp_path / ('next-cache-' + str(build)),
        files.members, build=build,
        custom={'version': '3.0.' + str(build), 'source_commit': 'a' * 40})
    installed = authenticate_installed_package(retained, case.policy, case.active)
    reviewed = review_managed_package(package, case.policy)
    return admit_managed_update(installed, reviewed, case.policy, case.active,
                                reviewed_sha256=package.release.sha256)


def test_managed_handoff_real_transaction_preserves_sources_and_checked_backup(
        managed_handoff_fixture):
    from carr_library.library_backup import verify_backup
    case = managed_handoff_fixture
    old_active = case.active.load()
    old_uninstall = (case.a.root / 'unins000.dat').read_bytes()
    result = case.host.apply(case.admission)
    assert result['status'] == 'complete' and result['profile'] == 'managed-inno'
    assert result['restart'] == 'not-requested'
    assert case.active.load().sequence == 3 and case.active.load().digest == case.admission.incoming.package.release.sha256
    assert (Path(result['previous']) / 'README.txt').read_bytes() == case.a.members['bundle/README.txt']
    assert (case.a.root / 'app/README.txt').read_bytes() == case.b.members['bundle/README.txt']
    assert (case.a.root / 'unins000.dat').read_bytes() != old_uninstall
    assert not (case.a.root / 'bootstrap-owner.json').exists()
    assert json.loads((case.work / 'activation.json').read_bytes())['phase'] == 'complete'
    verify_backup(Path(result['backup']), result['backup_sha256'])
    restored = LibraryApp(restore_backup(Path(result['backup']),
        case.tmp_path / 'checked managed backup restore', result['backup_sha256']))
    assert restored.evidence(case.workspace, case.topic)[0].note == 'Independent retained annotation.'
    assert ReadingState(restored.root).bookmarks(case.workspace, case.book['edition']) == (case.bookmark,)
    assert case.native_boundary.bootstrap_calls == case.native_boundary.finalizer_calls == 1
    assert len(case.native_boundary.health_calls) >= 1
    assert old_active.sequence == 2 and case.pending.load().sequence > 1
    _managed_preserved(case)


@pytest.mark.parametrize('phase', ['old-moved', 'new-active'])
def test_managed_protected_recovery_reconciles_real_journal_and_allows_same_b_retry(
        managed_handoff_fixture, monkeypatch, phase):
    from carr_library.security import managed_handoff as handoff
    case = managed_handoff_fixture
    original = handoff._ManagedTransaction._write
    class OwnerLost(BaseException):
        pass
    def interrupted(transaction, record, current):
        original(transaction, record, current)
        if current == phase:
            raise OwnerLost()
    monkeypatch.setattr(handoff._ManagedTransaction, '_write', interrupted)
    with pytest.raises(OwnerLost):
        case.host.apply(case.admission)
    crashed = json.loads((case.work / 'activation.json').read_bytes())
    assert crashed['phase'] == phase
    assert (case.a.root / 'bootstrap-owner.json').exists()
    monkeypatch.setattr(handoff._ManagedTransaction, '_write', original)
    fresh = case.new_host()
    assert fresh.recover() == 'rolled-back'
    assert json.loads((case.work / 'activation.json').read_bytes())['phase'] == 'rolled-back'
    assert case.active.load() == case.admission.installed.anchor
    assert not (case.a.root / 'bootstrap-owner.json').exists()
    result = fresh.apply(case.admission)
    assert result['status'] == 'complete'
    next_record = json.loads((case.work / 'activation.json').read_bytes())
    assert next_record['transaction'] != crashed['transaction']
    assert case.active.load().sequence == 3
    _managed_preserved(case)


@pytest.mark.parametrize('point', ['active-cas', 'terminal-journal', 'veto-unlink'])
def test_managed_committed_b_recovers_without_a_and_allows_genuine_c(
        managed_handoff_fixture, monkeypatch, point):
    from carr_library.security import managed_handoff as handoff
    from carr_library.installation_lease import BOOTSTRAP_OWNER
    case = managed_handoff_fixture
    class OwnerLost(BaseException):
        pass
    with monkeypatch.context() as fault:
        if point == 'active-cas':
            original = case.active.compare_and_set
            def committed(expected, replacement, *, guard=lambda: None):
                original(expected, replacement, guard=guard)
                raise OwnerLost()
            fault.setattr(case.active, 'compare_and_set', committed)
        elif point == 'terminal-journal':
            original = handoff._ManagedTransaction._write
            def interrupted(transaction, record, phase):
                if phase == 'complete':
                    raise OwnerLost()
                return original(transaction, record, phase)
            fault.setattr(handoff._ManagedTransaction, '_write', interrupted)
        else:
            original = Path.unlink
            def interrupted(path, *args, **kwargs):
                if path == case.a.root / BOOTSTRAP_OWNER:
                    raise OwnerLost()
                return original(path, *args, **kwargs)
            fault.setattr(Path, 'unlink', interrupted)
        with pytest.raises(OwnerLost):
            case.host.apply(case.admission)
    assert case.active.load().sequence == 3
    # Historical A is deliberately unavailable; committed B is forward-only.
    case.admission.installed.path.unlink()
    for path in case.work.glob('managed-*/before.zip'):
        path.unlink()
    fresh = case.new_host()
    assert fresh.recover() == 'complete'
    assert not (case.a.root / BOOTSTRAP_OWNER).exists()
    assert json.loads((case.work / 'activation.json').read_bytes())['phase'] == 'complete'
    b_generation = case.pending.load().sequence
    admission_c = _managed_next_admission(case, 4)
    assert fresh.apply(admission_c)['status'] == 'complete'
    assert case.active.load().sequence == 4 and case.pending.load().sequence > b_generation
    _managed_preserved(case)


@pytest.mark.parametrize('boundary', ['bootstrap', 'finalizer'])
def test_managed_unknown_child_cleanup_keeps_veto_and_refuses_fresh_rollback(
        managed_handoff_fixture, monkeypatch, boundary):
    from carr_library.security import managed_handoff as handoff
    case = managed_handoff_fixture
    if boundary == 'bootstrap':
        case.native_boundary.bootstrap_error = case.a.adapter.maintenance.BootstrapCleanupError(
            'Explicit unconfirmed native child fixture.')
    else:
        def uncertain(*args, **kwargs):
            raise handoff.ActivationCleanupError('Explicit unconfirmed Inno Job fixture.')
        monkeypatch.setattr(case.a.adapter, 'finalize_wrappers', uncertain)
    with pytest.raises(handoff.ActivationCleanupError):
        case.host.apply(case.admission)
    before = {p: p.read_bytes() for p in case.a.root.rglob('*') if p.is_file()}
    active, pending = case.active.load(), case.pending.load()
    with pytest.raises(handoff.ManagedRecoveryRequired, match='cleanup has no protected completion'):
        case.new_host().recover()
    assert {p: p.read_bytes() for p in case.a.root.rglob('*') if p.is_file()} == before
    assert case.active.load() == active and case.pending.load() == pending
    assert (case.a.root / 'bootstrap-owner.json').exists()
    assert active == case.admission.installed.anchor
    _managed_preserved(case)


@pytest.mark.parametrize('failed', [False, True])
def test_managed_bootstrap_cleanup_result_must_be_protected_before_any_rollback(
        managed_handoff_fixture, monkeypatch, failed):
    from carr_library.security import managed_context as context, managed_handoff as handoff
    case = managed_handoff_fixture
    if failed:
        case.native_boundary.bootstrap_error = RuntimeError('Confirmed bootstrap failure fixture.')
    original = context._ManagedSession._advance
    def refuse_result(session, checkpoint, phase, **kwargs):
        if phase in ('bootstrap-stopped', 'payload-bootstrapped'):
            raise TrustError('Synthetic pending-store failure after confirmed cleanup.')
        return original(session, checkpoint, phase, **kwargs)
    monkeypatch.setattr(context._ManagedSession, '_advance', refuse_result)
    with pytest.raises(handoff.ManagedRecoveryRequired, match='protected.*successor'):
        case.host.apply(case.admission)
    assert (case.a.root / 'app/README.txt').read_bytes() == case.b.members['bundle/README.txt']
    assert len(list(case.a.root.glob('.carr-previous-*'))) == 1
    with pytest.raises(handoff.ManagedRecoveryRequired, match='cleanup has no protected completion'):
        case.new_host().recover()
    assert case.active.load() == case.admission.installed.anchor
    assert (case.a.root / 'bootstrap-owner.json').exists()


def test_managed_confirmed_bootstrap_failure_restores_a_and_preserves_backed_up_data(
        managed_handoff_fixture):
    case = managed_handoff_fixture
    case.native_boundary.bootstrap_error = RuntimeError('Confirmed bootstrap failure fixture.')
    with pytest.raises(RuntimeError, match='Confirmed bootstrap failure'):
        case.host.apply(case.admission)
    assert case.active.load() == case.admission.installed.anchor
    assert (case.a.root / 'app/README.txt').read_bytes() == case.a.members['bundle/README.txt']
    assert json.loads((case.work / 'activation.json').read_bytes())['phase'] == 'rolled-back'
    assert not (case.a.root / 'bootstrap-owner.json').exists()
    assert case.native_boundary.finalizer_calls == 0
    _managed_preserved(case)


def test_managed_failure_after_protected_postimage_restores_exact_a_wrappers(
        managed_handoff_fixture):
    case = managed_handoff_fixture
    original_registry = case.a.native.read_registry()
    original_wrappers = {path: path.read_bytes() for path in
                         list(case.a.programs.glob('*.lnk')) + list(case.a.root.glob('unins000.*'))}
    case.native_boundary.health_error = True
    # The first failed B health triggers rollback; A's fresh health then succeeds.
    def only_b_fails():
        case.native_boundary.health_error = (
            (case.a.root / 'app/README.txt').read_bytes() == case.b.members['bundle/README.txt'])
    case.native_boundary.before_health = only_b_fails
    with pytest.raises(TrustError, match='health check'):
        case.host.apply(case.admission)
    assert {path: path.read_bytes() for path in original_wrappers} == original_wrappers
    assert case.a.native.read_registry() == original_registry
    assert case.active.load() == case.admission.installed.anchor
    assert not (case.a.root / 'bootstrap-owner.json').exists()
    _managed_preserved(case)


@pytest.mark.parametrize('target', ['link', 'registry', 'veto', 'journal'])
def test_managed_recovery_never_overwrites_foreign_state(managed_handoff_fixture, monkeypatch, target):
    from carr_library.security import managed_handoff as handoff
    case = managed_handoff_fixture
    original = handoff._ManagedTransaction._write
    class OwnerLost(BaseException):
        pass
    def interrupted(transaction, record, phase):
        original(transaction, record, phase)
        if phase == 'health-checked':
            raise OwnerLost()
    monkeypatch.setattr(handoff._ManagedTransaction, '_write', interrupted)
    with pytest.raises(OwnerLost):
        case.host.apply(case.admission)
    monkeypatch.setattr(handoff._ManagedTransaction, '_write', original)
    if target == 'link':
        path = case.a.programs / 'Resonance.lnk'
        path.write_bytes(b'foreign bytes must survive refusal')
    elif target == 'registry':
        case.a.native.registry['keys'][0]['values'].append(case.a.native.string('Foreign', 'retain'))
        case.a.native.registry['keys'][0]['values'].sort(key=lambda row: row['name'])
    elif target == 'veto':
        path = case.a.root / 'bootstrap-owner.json'
        path.write_bytes(b'{"foreign":"owner"}')
    else:
        path = case.work / 'activation.json'
        record = json.loads(path.read_bytes())
        record['previous'] = '.carr-previous-' + '0' * 32
        path.write_text(json.dumps(record), encoding='utf-8')
    observed = case.a.native.read_registry() if target == 'registry' else path.read_bytes()
    with pytest.raises((TrustError, handoff.ManagedRecoveryRequired, ValueError)):
        case.new_host().recover()
    assert (case.a.native.read_registry() if target == 'registry' else path.read_bytes()) == observed
    assert (case.a.root / 'bootstrap-owner.json').exists()
    assert case.active.load() == case.admission.installed.anchor
    _managed_preserved(case)


@pytest.mark.parametrize('field', ['active', 'pending', 'policy', 'wrappers', 'maintenance', 'app', 'contexts'])
def test_managed_handoff_rejects_rebound_live_configuration_before_mutation(
        managed_handoff_fixture, field):
    case = managed_handoff_fixture
    setattr(case.host, field, object())
    with pytest.raises(TrustError, match='owner or trusted configuration'):
        case.host.apply(case.admission)
    assert case.pending.load() == Anchor()
    assert not list(case.work.glob('managed-*'))
    assert not (case.a.root / 'bootstrap-owner.json').exists()
    _managed_preserved(case)


def test_managed_handoff_anchor_accessors_validate_current_owner(managed_handoff_fixture):
    case = managed_handoff_fixture
    assert case.host.active_anchor is case.active and case.host.pending_anchor is case.pending
    case.host.active = MemoryAnchor(case.active.load())
    with pytest.raises(TrustError, match='owner or trusted configuration'):
        _ = case.host.active_anchor
    with pytest.raises(TrustError, match='owner or trusted configuration'):
        _ = case.host.pending_anchor



def test_managed_cancel_during_finalizer_is_honored_only_after_protected_cleanup_result(
        managed_handoff_fixture):
    from carr_library.security.updates import UpdateCancelled
    case = managed_handoff_fixture
    requested = []
    def cancelled_after_child():
        requested.append(True)
        assert case.active.load() == case.admission.installed.anchor
        assert (case.a.root / 'bootstrap-owner.json').is_file()
    case.native_boundary.after_finalization = cancelled_after_child
    with pytest.raises(UpdateCancelled):
        case.host.apply(case.admission, cancelled=lambda: bool(requested))
    assert requested == [True]
    with case.host.contexts.session() as session:
        value, side = session._validate(session.recover())
        assert value['phase'] == 'aborted' and side == 'A' and value['postimage'] is not None
    assert case.active.load() == case.admission.installed.anchor
    assert not (case.a.root / 'bootstrap-owner.json').exists()
    assert json.loads((case.work / 'activation.json').read_bytes())['phase'] == 'rolled-back'
    _managed_preserved(case)


def test_managed_cancel_after_active_cas_never_reports_an_a_rollback(
        managed_handoff_fixture, monkeypatch):
    case = managed_handoff_fixture
    requested = []
    original = case.active.compare_and_set
    def committed(expected, replacement, *, guard=lambda: None):
        original(expected, replacement, guard=guard)
        requested.append(True)
    monkeypatch.setattr(case.active, 'compare_and_set', committed)
    result = case.host.apply(case.admission, cancelled=lambda: bool(requested))
    assert requested == [True] and result['status'] == 'complete'
    assert case.active.load().sequence == 3
    assert not (case.a.root / 'bootstrap-owner.json').exists()
    _managed_preserved(case)


def test_managed_active_store_refusal_restores_all_owned_a_state(managed_handoff_fixture):
    case = managed_handoff_fixture
    registry = case.a.native.read_registry()
    before = {p: p.read_bytes() for p in case.a.programs.glob('*.lnk')}
    case.active.fail = True
    with pytest.raises(TrustError, match='protected-store failure'):
        case.host.apply(case.admission)
    assert case.active.load() == case.admission.installed.anchor
    assert case.a.native.read_registry() == registry
    assert {p: p.read_bytes() for p in before} == before
    assert not (case.a.root / 'bootstrap-owner.json').exists()
    assert json.loads((case.work / 'activation.json').read_bytes())['phase'] == 'rolled-back'
    _managed_preserved(case)


def test_managed_b_commit_survives_pending_terminal_cas_refusal(
        managed_handoff_fixture, monkeypatch):
    case = managed_handoff_fixture
    original = case.pending.compare_and_set
    def refuse_terminal(expected, replacement, *, guard=lambda: None):
        path = case.work / ('managed-context-' + str(replacement.sequence) + '-' + replacement.digest + '.json')
        if json.loads(path.read_bytes())['phase'] == 'committed':
            raise TrustError('Synthetic terminal-context publication refusal.')
        return original(expected, replacement, guard=guard)
    monkeypatch.setattr(case.pending, 'compare_and_set', refuse_terminal)
    with pytest.raises(TrustError, match='terminal-context publication'):
        case.host.apply(case.admission)
    assert case.active.load().sequence == 3
    assert (case.a.root / 'bootstrap-owner.json').exists()
    assert (case.a.root / 'app/README.txt').read_bytes() == case.b.members['bundle/README.txt']
    monkeypatch.setattr(case.pending, 'compare_and_set', original)
    assert case.new_host().recover() == 'complete'
    assert case.active.load().sequence == 3
    assert not (case.a.root / 'bootstrap-owner.json').exists()
    _managed_preserved(case)


def test_managed_boolean_health_cannot_mint_the_protected_commit(
        managed_handoff_fixture, monkeypatch):
    from carr_library.security import managed_handoff as handoff
    case = managed_handoff_fixture
    monkeypatch.setattr(handoff._ManagedPayload, 'health', lambda *args: True)
    with pytest.raises(TrustError, match='owned wrapper and health completion'):
        case.host.apply(case.admission)
    assert case.active.load() == case.admission.installed.anchor
    assert (case.a.root / 'app/README.txt').read_bytes() == case.a.members['bundle/README.txt']
    assert not (case.a.root / 'bootstrap-owner.json').exists()
    _managed_preserved(case)


@pytest.mark.parametrize('point', ['before-journal', 'after-context-before-veto'])
def test_managed_backup_or_prepared_context_without_journal_recovers_and_retries(
        managed_handoff_fixture, monkeypatch, point):
    from carr_library.security import managed_handoff as handoff
    from carr_library.security import installation
    case = managed_handoff_fixture
    class OwnerLost(BaseException):
        pass
    with monkeypatch.context() as fault:
        if point == 'before-journal':
            original = installation.UpdateTransaction._write
            def crash(transaction, record, phase):
                if phase == 'prepared':
                    raise OwnerLost()
                return original(transaction, record, phase)
            fault.setattr(installation.UpdateTransaction, '_write', crash)
        else:
            fault.setattr(handoff._Flow, '_record_veto',
                          lambda flow: (_ for _ in ()).throw(OwnerLost()))
        with pytest.raises(OwnerLost):
            case.host.apply(case.admission)
    assert not (case.work / 'activation.json').exists()
    assert (case.a.root / 'app/README.txt').read_bytes() == case.a.members['bundle/README.txt']
    assert case.new_host().recover() == 'rolled-back'
    assert not (case.a.root / 'bootstrap-owner.json').exists()
    assert case.new_host().apply(case.admission)['status'] == 'complete'
    _managed_preserved(case)


def test_managed_prior_terminal_journal_survives_new_prepared_crash(
        managed_handoff_fixture, monkeypatch):
    from carr_library.security import managed_handoff as handoff
    case = managed_handoff_fixture
    assert case.host.apply(case.admission)['status'] == 'complete'
    previous = (case.work / 'activation.json').read_bytes()
    next_admission = _managed_next_admission(case, 4)
    class OwnerLost(BaseException):
        pass
    with monkeypatch.context() as fault:
        fault.setattr(handoff._Flow, '_record_veto',
                      lambda flow: (_ for _ in ()).throw(OwnerLost()))
        with pytest.raises(OwnerLost):
            case.host.apply(next_admission)
    assert (case.work / 'activation.json').read_bytes() == previous
    assert case.new_host().recover() == 'rolled-back'
    assert case.active.load().sequence == 3
    assert (case.work / 'activation.json').read_bytes() == previous
    assert case.new_host().apply(next_admission)['status'] == 'complete'
    assert case.active.load().sequence == 4
    _managed_preserved(case)
