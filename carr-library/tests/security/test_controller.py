from hashlib import sha256
import json
import threading
import time

import pytest

from carr_library.security._files import TrustError
from carr_library.security.controller import TrustController
from carr_library.security.entitlements import EntitlementStore
from carr_library.security.refresh import RefreshWorker
from carr_library.security.__main__ import main
from carr_library.security.updates import LocalRepositoryClient
from .conftest import MemoryAnchor, REFERENCE, RenewalProvider, accept, envelope, grant, bundle


def test_private_status_has_no_import_or_update_configuration(capsys):
    controller = TrustController()
    assert controller.entitlement is controller.updates is controller.refresh is None
    assert 'Private perpetual' in controller.status_text()
    assert main(['status']) == 0
    assert 'periodic connection' in capsys.readouterr().out


def test_owner_terms_are_reviewed_as_actual_text_before_import(tmp_path, signer, policy, clock, integration_context):
    terms = 'Synthetic owner terms for a local test. No payment or production authority.'
    digest = sha256(terms.encode()).hexdigest()
    store = EntitlementStore(tmp_path / 'client', policy, MemoryAnchor(), clock=clock)
    path = tmp_path / 'renewal.json'
    path.write_bytes(envelope(signer, grant(clock, terms_sha256=digest)))
    controller = TrustController(entitlement=store, context=integration_context)
    with pytest.raises(TrustError, match='not available for review'):
        controller.preview_file(path)
    with pytest.raises(TrustError, match='pinned digest'):
        TrustController(entitlement=store, terms={digest: terms + 'changed'}, context=integration_context)
    controller = TrustController(entitlement=store, terms={digest: terms}, context=integration_context)
    review = controller.preview_file(path)
    assert terms in review.description
    assert 'Profile: renewable' in review.description
    with pytest.raises(TrustError, match='explicit review'):
        controller.import_review(review)
    controller.import_review(review, accepted=True)
    assert store.current().sequence == 1
    assert 'valid' in controller.status_text()
    # The dialog retains the exact reviewed bytes; changing the chosen file
    # after review cannot substitute a different grant at acceptance.
    path.write_bytes(b'changed after review')
    controller.import_review(review, accepted=True)
    assert store.current().sequence == 1


def test_cli_checks_and_downloads_an_actual_signed_local_repository(repository, tmp_path, capsys):
    repository.publish(bundle())
    bootstrap = tmp_path / 'independent-root.json'
    bootstrap.write_bytes(repository.bootstrap)
    args = ['--repository', str(repository.root), '--bootstrap', str(bootstrap),
        '--bootstrap-sha256', sha256(repository.bootstrap).hexdigest(),
        '--product', 'carr-test', '--channel', 'stable', '--current-build', '1',
        '--cache', str(tmp_path / 'cache'), '--target', repository.target_path]
    assert main(['check-update', *args]) == 0
    review = json.loads(capsys.readouterr().out)
    assert review['build'] == 2
    assert main(['download-update', *args, '--reviewed-sha256', review['sha256']]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['activated'] is False
    assert result['release']['sha256'] == review['sha256']


def test_cli_verifies_without_installing_or_claiming_authority(tmp_path, signer, clock, capsys):
    path = tmp_path / 'permission.json'
    path.write_bytes(envelope(signer, grant(clock)))
    args = ['verify-permission', str(path), '--public-key-hex', signer.public_key().public_bytes_raw().hex(),
        '--product', 'carr-test', '--subject', 'synthetic-subject', '--device', 'synthetic-device',
        '--policy-version', 'policy-1', '--feature', 'render']
    assert main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['verified'] and not result['imported']
    path.write_bytes(b'bad')
    assert main(args) == 2


def test_desktop_installs_help_hook():
    import ast
    from pathlib import Path
    source = (Path(__file__).resolve().parents[2] / 'src/carr_library/ui/desktop_app.py').read_text()
    tree = ast.parse(source)
    frame = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'DesktopFrame')
    menus = next(node for node in frame.body if isinstance(node, ast.FunctionDef) and node.name == '_menus')
    calls = [node.func.id for node in ast.walk(menus) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)]
    assert calls.count('install_trust_actions') == 1
    assert calls.index('install_trust_actions') < calls.index('install_keyboard_settings')


def test_cancelled_explicit_import_does_not_advance_protected_state(
        tmp_path, signer, policy, clock, integration_context):
    terms = 'Reviewed synthetic terms.'
    digest = sha256(terms.encode()).hexdigest()
    store = EntitlementStore(tmp_path / 'client', policy, MemoryAnchor(), clock=clock)
    path = tmp_path / 'permission.json'
    path.write_bytes(envelope(signer, grant(clock, terms_sha256=digest)))
    controller = TrustController(entitlement=store, terms={digest: terms}, context=integration_context)
    review = controller.preview_file(path)
    with pytest.raises(InterruptedError, match='cancelled'):
        controller.import_review(review, accepted=True, cancelled=lambda: True)
    assert store.anchor.load().sequence == 0
    assert not store.current_path.exists()
    assert not store.pending_path.exists()


def test_schedule_observer_failure_keeps_successful_signed_import(
        tmp_path, signer, policy, clock, integration_context, monkeypatch):
    terms = 'Reviewed synthetic terms.'
    digest = sha256(terms.encode()).hexdigest()
    store = EntitlementStore(tmp_path / 'client', policy, MemoryAnchor(), clock=clock)
    path = tmp_path / 'permission.json'
    raw = envelope(signer, grant(clock, terms_sha256=digest))
    path.write_bytes(raw)
    worker = RefreshWorker(store, RenewalProvider(), REFERENCE, profile_id='trust-test', clock=clock)
    controller = TrustController(entitlement=store, refresh=worker,
                                 terms={digest: terms}, context=integration_context)
    def unavailable():
        raise OSError('synthetic PRIVATE credential diagnostic')
    monkeypatch.setattr(worker, 'acknowledge_review', unavailable)
    try:
        result = controller.import_review(controller.preview_file(path), accepted=True)
        assert result.sequence == store.current().sequence == 1
        assert store.current_path.read_bytes() == raw
        assert 'schedule needs attention' in controller.status_text()
        assert 'PRIVATE' not in controller.status_text()
    finally:
        worker.close()


@pytest.mark.parametrize('stop', ['cancel', 'deadline'])
def test_manual_job_rejects_late_transport_reply_without_advancing_grant(
        tmp_path, signer, policy, clock, integration_context, stop):
    entered, release, cancelled = threading.Event(), threading.Event(), threading.Event()
    store = EntitlementStore(tmp_path / 'client', policy, MemoryAnchor(), clock=clock)
    original = envelope(signer, grant(clock))
    accept(store, original)

    class Provider(RenewalProvider):
        calls = 0
        def renew(self, request, stopped):
            self.calls += 1
            entered.set()
            assert release.wait(2)
            return envelope(signer, grant(clock, sequence=2, request_nonce=request.nonce))

    provider = Provider()
    worker = RefreshWorker(store, provider, REFERENCE, profile_id='trust-test', clock=clock,
                           timeout_seconds=.06 if stop == 'deadline' else 20)
    controller = TrustController(entitlement=store, refresh=worker, context=integration_context)
    outcome = []
    def job():
        try:
            outcome.append(controller.check_renewal(cancelled=cancelled.is_set))
        except Exception as error:
            outcome.append(error)
    thread = threading.Thread(target=job)
    try:
        thread.start()
        assert entered.wait(1)
        if stop == 'cancel':
            cancelled.set()
        thread.join(.5)
        assert not thread.is_alive()
        assert len(outcome) == 1 and isinstance(outcome[0], (TrustError, InterruptedError))
        assert worker.running
    finally:
        release.set()
        thread.join(2)
        if worker._thread is not None:
            worker._thread.join(2)
        worker.close()
    assert provider.calls == 1
    assert store.anchor.load().sequence == 1
    assert store.current_path.read_bytes() == original


def test_manual_budget_expired_in_local_vault_read_never_starts_transport(
        tmp_path, signer, policy, clock, integration_context, monkeypatch):
    store = EntitlementStore(tmp_path / 'client', policy, MemoryAnchor(), clock=clock)
    accept(store, envelope(signer, grant(clock)))
    reads = store.current
    def slow_read():
        time.sleep(.07)
        return reads()
    monkeypatch.setattr(store, 'current', slow_read)
    class Provider(RenewalProvider):
        calls = 0
        def renew(self, request, cancelled):
            self.calls += 1
            return envelope(signer, grant(clock, sequence=2, request_nonce=request.nonce))
    provider = Provider()
    worker = RefreshWorker(store, provider, REFERENCE, profile_id='trust-test', clock=clock, timeout_seconds=.05)
    controller = TrustController(entitlement=store, refresh=worker, context=integration_context)
    try:
        with pytest.raises(TrustError, match='time budget'):
            controller.check_renewal()
        assert not worker.running and provider.calls == 0
        assert store.anchor.load().sequence == 1
    finally:
        worker.close()


# Controller dispatch controls use real TUF downloads, retained-package
# authentication and managed admission. Only the final already-configured
# handoff is a recorder; these tests do not represent a native installation.
from .test_installation import managed_admission_fixture


@pytest.fixture
def managed_controller_boundary(managed_admission_fixture, repository, tmp_path, monkeypatch):
    from unittest.mock import Mock
    from carr_library.delivery_contract import IntegrationContext
    from carr_library.security.managed_handoff import ManagedUpdateHandoff
    policy, anchors, installed, incoming = managed_admission_fixture
    handoff = object.__new__(ManagedUpdateHandoff)
    handoff.policy, handoff.active = policy, anchors
    # The controller consumes this read-only owner identity. The real handoff's
    # constructor/context ownership and native side effects have separate tests.
    monkeypatch.setattr(ManagedUpdateHandoff, 'active_anchor',
                        property(lambda owner: owner.active))
    handoff.apply = Mock(return_value={'status': 'complete', 'profile': 'managed-inno',
                                      'restart': 'not-requested'})
    handoff.recover = Mock(return_value='complete')
    handoff.restart = Mock(return_value={'status': 'restart-requested', 'pid': 101})
    client = LocalRepositoryClient(tmp_path / 'controller-managed-cache', policy)
    context = IntegrationContext(policy.product, 'controller-fixture', policy.channel)
    controller = TrustController(context=context, updates=client, target=repository.target_path,
                                 managed_handoff=handoff, installed_package=installed.path)
    return controller, handoff, anchors, installed, incoming, repository, client, context


def test_managed_controller_reacquires_real_tuf_and_exact_admission_after_explicit_review(
        managed_controller_boundary):
    from carr_library.security.managed_setup import ManagedAdmission
    controller, handoff, anchors, installed, incoming, repository, client, _ = managed_controller_boundary
    release = controller.check_repository(repository.root)
    result = controller.install_review(repository.root, release, accepted=True)
    assert result == {'status': 'complete', 'profile': 'managed-inno', 'restart': 'not-requested'}
    handoff.apply.assert_called_once()
    admission, = handoff.apply.call_args.args
    assert type(admission) is ManagedAdmission
    admission.__post_init__()
    assert admission.installed._store is anchors
    assert admission.installed.path == installed.path
    assert admission.incoming.package.release == incoming.package.release == release
    assert admission.incoming.policy is client.policy is handoff.policy
    assert anchors.load() == installed.anchor
    handoff.recover.assert_not_called()
    handoff.restart.assert_not_called()


@pytest.mark.parametrize('accepted', [False, None, 1, 'yes'])
def test_managed_controller_requires_actual_explicit_acceptance(
        managed_controller_boundary, accepted):
    controller, handoff, anchors, installed, incoming, repository, *_ = managed_controller_boundary
    with pytest.raises(TrustError, match='Explicit acceptance'):
        controller.install_review(repository.root, incoming.package.release, accepted=accepted)
    handoff.apply.assert_not_called()
    assert anchors.load() == installed.anchor


@pytest.mark.parametrize('when', ['before', 'after-download'])
def test_managed_controller_cancellation_never_dispatches_activation(
        managed_controller_boundary, monkeypatch, when):
    controller, handoff, anchors, installed, incoming, repository, client, _ = managed_controller_boundary
    stopped = {'value': when == 'before'}
    actual = client.download
    calls = []
    def downloaded(*args, **kwargs):
        calls.append(True)
        package = actual(*args, **kwargs)
        stopped['value'] = True
        return package
    monkeypatch.setattr(client, 'download', downloaded)
    with pytest.raises(TrustError, match='cancelled'):
        controller.install_review(repository.root, incoming.package.release, accepted=True,
                                  cancelled=lambda: stopped['value'])
    assert len(calls) == (1 if when == 'after-download' else 0)
    handoff.apply.assert_not_called()
    assert anchors.load() == installed.anchor


@pytest.mark.parametrize('change', ['policy', 'client', 'anchor', 'context'])
def test_managed_controller_refuses_a_rebound_owner_before_any_activation(
        managed_controller_boundary, change):
    from dataclasses import replace
    controller, handoff, anchors, installed, incoming, repository, client, context = managed_controller_boundary
    if change == 'policy':
        handoff.policy = replace(client.policy)
    elif change == 'client':
        controller.updates = LocalRepositoryClient(client.cache, client.policy)
    elif change == 'anchor':
        handoff.active = MemoryAnchor(anchors.load())
    else:
        controller.context = replace(context)
    with pytest.raises(TrustError, match='owner changed'):
        controller.install_review(repository.root, incoming.package.release, accepted=True)
    handoff.apply.assert_not_called()
    assert anchors.load() == installed.anchor


def test_managed_controller_refuses_changed_display_details_even_for_the_same_package(
        managed_controller_boundary):
    from dataclasses import replace
    controller, handoff, anchors, installed, incoming, repository, *_ = managed_controller_boundary
    forged_display = replace(incoming.package.release, notes='Different unreviewed display details')
    with pytest.raises(TrustError, match='changed after the displayed review'):
        controller.install_review(repository.root, forged_display, accepted=True)
    handoff.apply.assert_not_called()
    assert anchors.load() == installed.anchor


def test_managed_controller_refuses_changed_retained_a_before_dispatch(managed_controller_boundary):
    controller, handoff, anchors, installed, incoming, repository, *_ = managed_controller_boundary
    original = installed.path.read_bytes()
    installed.path.write_bytes(original + b'changed after review')
    with pytest.raises(TrustError, match='protected anchor'):
        controller.install_review(repository.root, incoming.package.release, accepted=True)
    handoff.apply.assert_not_called()
    assert anchors.load() == installed.anchor


def test_managed_controller_refuses_a_new_signed_target_after_review(managed_controller_boundary):
    from .test_installation import _managed_members, _managed_zip
    controller, handoff, anchors, installed, incoming, repository, *_ = managed_controller_boundary
    repository.advance()
    repository.publish(_managed_zip(_managed_members(4)), build=4)
    with pytest.raises(TrustError):
        controller.install_review(repository.root, incoming.package.release, accepted=True)
    handoff.apply.assert_not_called()
    assert anchors.load() == installed.anchor


def test_download_with_configured_handoff_remains_nonactivating(managed_controller_boundary):
    controller, handoff, anchors, installed, incoming, repository, *_ = managed_controller_boundary
    package = controller.download_review(repository.root, incoming.package.release)
    assert package.release == incoming.package.release
    handoff.apply.assert_not_called()
    handoff.recover.assert_not_called()
    handoff.restart.assert_not_called()
    assert anchors.load() == installed.anchor


def test_managed_recovery_and_restart_are_separate_explicit_actions_and_do_not_read_a(
        managed_controller_boundary):
    controller, handoff, _, installed, *_ = managed_controller_boundary
    installed.path.unlink()
    with pytest.raises(TrustError, match='Explicit acceptance'):
        controller.recover_update()
    handoff.recover.assert_not_called()
    cancelled = lambda: False
    assert controller.recover_update(accepted=True, cancelled=cancelled) == 'complete'
    handoff.recover.assert_called_once_with(cancelled=cancelled)
    handoff.restart.assert_not_called()
    with pytest.raises(TrustError, match='Explicit acceptance'):
        controller.restart_update()
    assert controller.restart_update(accepted=True)['status'] == 'restart-requested'
    handoff.restart.assert_called_once_with()


def test_managed_controller_configuration_requires_the_exact_policy_and_external_handoff(
        managed_controller_boundary):
    from dataclasses import replace
    from pathlib import Path
    controller, handoff, _, installed, _, repository, client, context = managed_controller_boundary
    assert controller.managed_update_available
    handoff.policy = replace(client.policy)
    with pytest.raises(TrustError, match='exact external owner'):
        TrustController(context=context, updates=client, target=repository.target_path,
                        managed_handoff=handoff, installed_package=installed.path)
    handoff.policy = client.policy
    for owner, retained in ((object(), installed.path), (handoff, Path('relative-package.zip')),
                            (handoff, None), (None, installed.path)):
        with pytest.raises(TrustError, match='exact external owner'):
            TrustController(context=context, updates=client, target=repository.target_path,
                            managed_handoff=owner, installed_package=retained)
    with pytest.raises(TrustError, match='No external managed update host'):
        TrustController().recover_update(accepted=True)


@pytest.mark.parametrize('command', ['apply-managed-update', 'recover-managed-update'])
def test_installed_cli_cannot_select_or_provision_a_managed_update_host(tmp_path, capsys, command):
    args = [command, '--bootstrap', str(tmp_path / 'not-read.json'),
        '--bootstrap-sha256', 'a' * 64, '--product', 'carr-test', '--channel', 'stable',
        '--current-build', '2', '--program-root', str(tmp_path / 'not-created-program'),
        '--work', str(tmp_path / 'not-created-work'), '--data', str(tmp_path / 'not-created-data'),
        '--profile-id', 'controller-test', '--active-reference', 'carr/provider/controller-test/' + '1' * 32,
        '--active-binding', 'b' * 64, '--pending-product', 'carr-test-pending',
        '--pending-reference', 'carr/provider/controller-test/' + '2' * 32,
        '--pending-binding', 'c' * 64]
    if command == 'apply-managed-update':
        args += ['--repository', str(tmp_path / 'not-read-repository'), '--cache', str(tmp_path / 'not-created-cache'),
                 '--target', 'managed.zip', '--reviewed-sha256', 'd' * 64,
                 '--installed-package', str(tmp_path / 'not-read-a.zip')]
    before = set(tmp_path.iterdir())
    assert main(args) == 2
    output = capsys.readouterr()
    assert not output.out and 'configured external helper' in output.err
    assert set(tmp_path.iterdir()) == before


def test_managed_cli_library_open_cannot_migrate_an_older_database(tmp_path, repository):
    import sqlite3
    from carr_library.security.__main__ import _managed_library
    data = tmp_path / 'older-library'
    (data / 'originals').mkdir(parents=True)
    database = data / 'library.sqlite'
    with sqlite3.connect(database) as connection:
        connection.execute('PRAGMA user_version=4')
        connection.execute('CREATE TABLE retained(value TEXT)')
        connection.execute('INSERT INTO retained VALUES(?)', ('Незмінний текст Ω',))
    before = database.read_bytes()
    with pytest.raises(ValueError, match='existing supported library schema'):
        _managed_library(data, repository.policy())
    assert database.read_bytes() == before
    with sqlite3.connect(database) as connection:
        assert connection.execute('PRAGMA user_version').fetchone()[0] == 4
        assert connection.execute('SELECT value FROM retained').fetchone() == ('Незмінний текст Ω',)


def test_managed_cli_opens_the_existing_populated_library_without_moving_data(tmp_path, repository):
    from carr_library.application import LibraryApp
    from carr_library.security.__main__ import _managed_library
    app = LibraryApp(tmp_path / 'current-library')
    workspace = app.create_workspace('Retained managed update library')
    app.add_text(workspace, 'Original Ω', 'Unchanged managed update quotation.')
    before = {path.relative_to(app.root): path.read_bytes()
              for path in app.root.rglob('*') if path.is_file()
              and not path.name.endswith(('-wal', '-shm', '-journal'))}
    reopened = _managed_library(app.root, repository.policy())
    hit, = reopened.search(workspace, 'quotation')
    assert 'quotation' in hit.quote
    for relative, raw in before.items():
        assert (app.root / relative).read_bytes() == raw



def test_managed_library_schema_admission_is_inside_the_actual_writer_guard(
        tmp_path, repository, monkeypatch):
    from contextlib import closing, contextmanager
    import sqlite3
    import carr_library.application as application
    from carr_library.security.__main__ import _managed_library
    from carr_library.storage.revisions import Storage, CURRENT_SCHEMA_VERSION
    older = tmp_path / 'valid-released-schema-four.sqlite'
    with closing(Storage(older, schema_version=4)) as storage:
        storage.check()
    old_raw = older.read_bytes()
    # Positive control: this actual released database really is migratable by
    # the ordinary application. The restricted update entry must refuse it.
    control = tmp_path / 'ordinary-migration-control'
    (control / 'originals').mkdir(parents=True)
    (control / 'library.sqlite').write_bytes(old_raw)
    application.LibraryApp(control)
    with sqlite3.connect(control / 'library.sqlite') as connection:
        assert connection.execute('PRAGMA user_version').fetchone()[0] == CURRENT_SCHEMA_VERSION
    app = application.LibraryApp(tmp_path / 'managed-admission-library')
    original_writer = application.exclusive_writer
    admissions = []
    @contextmanager
    def changed_at_writer_admission(root, **kwargs):
        with original_writer(root, **kwargs) as admitted:
            admissions.append(admitted)
            (app.root / 'library.sqlite').write_bytes(old_raw)
            yield admitted
    monkeypatch.setattr(application, 'exclusive_writer', changed_at_writer_admission)
    with pytest.raises(ValueError, match='existing supported library schema'):
        _managed_library(app.root, repository.policy())
    assert admissions == [app.root]
    assert (app.root / 'library.sqlite').read_bytes() == old_raw
    with sqlite3.connect(app.root / 'library.sqlite') as connection:
        assert connection.execute('PRAGMA user_version').fetchone()[0] == 4


def test_migration_disabled_library_open_does_not_create_an_absent_library(tmp_path):
    from carr_library.application import LibraryApp
    target = tmp_path / 'not-created'
    with pytest.raises(ValueError, match='existing supported library schema'):
        LibraryApp(target, allow_schema_migration=False)
    assert not target.exists()
