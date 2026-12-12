"""Actual staged V5/V6 data and strict admission failures; no installed-B claim.

The positive data tests call the private staging operation using genuine old
schema/source fixtures. Native installed-program admission is deliberately not
faked: source execution must refuse before that operation. Windows child/lease
and a real signed installation still require their separate native gate.
"""
from contextlib import closing
from copy import copy, deepcopy
from hashlib import sha256
import importlib
import json
import os
from pathlib import Path
import runpy
import shutil
import sqlite3
from types import SimpleNamespace

import pytest

from carr_library import application
from carr_library.backup_capacity import LARGE_SOURCE_PROFILE, capacity
from carr_library.installation_lease import installation_lease
from carr_library.managed_installation import PROOF_SCHEMA, encode_proof
from carr_library.research.academic_library import AcademicLibrary
from carr_library.security import schema_transition_health as subject
from carr_library.security import schema_transition_records as records
from carr_library.security import schema_transition_snapshot as snapshots
from carr_library.security._files import TrustError, json_bytes


ROOT = Path(__file__).resolve().parents[2]
HISTORICAL = runpy.run_path(str(
    ROOT / 'tests/storage/test_res11_bibliographic_edition_compat.py'))


def write_record(path, value):
    raw = json_bytes(value)
    path.write_bytes(raw)
    return sha256(raw).hexdigest()


def files(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob('*') if path.is_file()}


@pytest.fixture
def paired(tmp_path):
    token = 'a' * 32
    live = tmp_path / 'live-library'
    database = HISTORICAL['_library'](live, 5)
    work = tmp_path / ('.resonance-schema-' + token)
    work.mkdir()
    staged = work / 'staged-data'
    shutil.copytree(live, staged)
    # Non-database bytes must survive even when the constructor does not read
    # them. This deliberately includes arbitrary retained user sidecar data.
    extra = staged / 'retained-private'
    extra.mkdir()
    (extra / 'note.txt').write_text('Private sidecar & {literal} — Україна', encoding='utf-8')
    (extra / 'audio.pcm').write_bytes(bytes(range(256)))
    backup_digest = HISTORICAL['_archive'](database, work / 'backup-v5', 5)
    program = tmp_path / 'managed-program'
    program.mkdir()
    update_work = tmp_path / 'update-work'
    update_work.mkdir()
    stage = update_work / ('stage-' + token)
    stage.mkdir()
    receipt_raw = b'{"synthetic":"pairing parser only; no installed or signed program"}\n'
    (stage / 'setup-build.json').write_bytes(receipt_raw)
    (stage / 'ResonanceSetup.exe').write_bytes(b'SYNTHETIC NONEXECUTABLE; never invoked')
    previous = tmp_path / ('.resonance-previous-' + token)
    previous.mkdir()
    proof = dict(schema=PROOF_SCHEMA, transaction=token, root=str(program),
        old=dict(bundle_sha256='1' * 64, setup_sha256='2' * 64, owner_sha256='3' * 64),
        new=dict(bundle_sha256='4' * 64, setup_sha256='5' * 64,
                 source_commit='6' * 40, version='3.2.0'))
    proof_raw = encode_proof(proof)
    (previous / 'upgrade-proof.json').write_bytes(proof_raw)
    binding = dict(plan_target='transition.json', plan_sha256='7' * 64,
        product='carr-test', channel='stable', migration=records.MIGRATION,
        bridge_source_commit='8' * 40, bridge_build=1, source_schema=5,
        source_fingerprint=snapshots.SOURCE_FINGERPRINT, destination_schema=6,
        destination_fingerprint=snapshots.DESTINATION_FINGERPRINT, capacity_profile=None,
        application=dict(target='application.zip', length=123, sha256='9' * 64,
            version='3.2.0', build=2, source_commit='6' * 40, data_schema=6,
            notes='Synthetic binding parser fixture, not publisher approval.'))
    info = database.stat()
    intent = dict(schema=1, kind='carr-schema-transition-data-intent',
        transaction=token, live_root=str(live), binding=binding,
        source_database=dict(bytes=info.st_size, sha256=sha256(database.read_bytes()).hexdigest(),
            identity=[info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
                      info.st_ctime_ns, info.st_nlink]))
    intent_sha = write_record(work / 'intent.json', intent)
    staged_database = staged / 'library.sqlite'
    prepared = dict(schema=1, kind='carr-prepared-schema-transition-data',
        status='PREPARED_V5_ONLY', transaction=token, intent_sha256=intent_sha,
        live_root=str(live), backup=dict(directory='backup-v5', manifest_sha256=backup_digest),
        staged=dict(directory='staged-data', schema=5,
            fingerprint=snapshots.SOURCE_FINGERPRINT,
            database_sha256=sha256(staged_database.read_bytes()).hexdigest(),
            database_bytes=staged_database.stat().st_size))
    prepared_sha = write_record(work / 'prepared.json', prepared)
    pairing = dict(schema=1, kind='carr-managed-schema-pairing', phase='PREPARED_V5_ONLY',
        transaction=token, program_root=str(program), update_work=str(update_work),
        live_root=str(live), prepared=dict(file='prepared.json', sha256=prepared_sha),
        program_proof=dict(file='upgrade-proof.json', sha256=sha256(proof_raw).hexdigest()),
        wrapper_sha256='b' * 64,
        setup_receipt=dict(file='setup-build.json', sha256=sha256(receipt_raw).hexdigest()),
        binding=binding)
    path = work / 'pairing.json'
    pairing_sha = write_record(path, pairing)
    return SimpleNamespace(live=live, work=work, staged=staged, program=program,
        update_work=update_work, stage=stage, previous=previous, path=path,
        pairing=pairing, pairing_sha=pairing_sha, prepared=prepared, token=token)


def test_real_staged_migration_preserves_sources_notes_and_every_sidecar(paired):
    d = paired
    live_before = files(d.live)
    original = snapshots.catalog_snapshot(d.staged, 5, lambda: None)
    payload_before = snapshots.payload_snapshot(d.staged, lambda: None)
    result, payload = subject._migrate_staged(d.staged, d.prepared['staged'], lambda: None)
    assert result['schema'] == 6 and result['fingerprint'] == snapshots.DESTINATION_FINGERPRINT
    assert result['legacy_sha256'] == original['legacy_sha256']
    assert result['legacy_rows'] == original['legacy_rows']
    assert payload == payload_before == snapshots.payload_snapshot(d.staged, lambda: None)
    assert result['sha256'] == sha256((d.staged / 'library.sqlite').read_bytes()).hexdigest()
    app = application.LibraryApp(d.staged)
    with app.read('a') as db:
        reference = AcademicLibrary(db, 'a').get('old-reading-record')
        assert reference.edition == '' and reference.edition_id == 'edition'
        assert reference.notes == 'Preserve separate notes.'
    evidence, = app.evidence('a', 'topic')
    assert evidence.anchor.quote == HISTORICAL['_helpers']['RAW'][:12]
    assert evidence.anchor.identity.revision == 'old'
    assert files(d.live) == live_before
    assert not (d.work / subject.HEALTH_FILE).exists()


def _selected_capacity_pairing(d):
    """Build an exact small V5 archive in the selected current capacity layout.

    This is a format/consumer fixture. Genuine A production of this envelope is
    exercised by test_schema5_capacity_backup.py on the separate V5 lineage.
    """
    backup = d.work / 'backup-v5'
    manifest = json.loads((backup / 'manifest.json').read_bytes())
    assert manifest['version'] == 2 and manifest['schema_version'] == 5
    manifest.update(version=6, capacity_profile=LARGE_SOURCE_PROFILE,
                    sidecars=[], pending=None)
    (backup / 'sidecars').mkdir()
    backup_digest = write_record(backup / 'manifest.json', manifest)
    intent = json.loads((d.work / 'intent.json').read_bytes())
    intent['binding']['capacity_profile'] = LARGE_SOURCE_PROFILE
    intent_sha = write_record(d.work / 'intent.json', intent)
    prepared = json.loads((d.work / 'prepared.json').read_bytes())
    prepared['intent_sha256'] = intent_sha
    prepared['backup']['manifest_sha256'] = backup_digest
    prepared_sha = write_record(d.work / 'prepared.json', prepared)
    pairing = json.loads(d.path.read_bytes())
    pairing['binding'] = intent['binding']
    pairing['prepared']['sha256'] = prepared_sha
    pairing_sha = write_record(d.path, pairing)
    return records._inputs(d.program, d.path, pairing_sha)


def test_selected_profile_is_bound_before_real_archive_validation_and_staged_migration(paired):
    from carr_library.library_backup import verify_backup
    d = paired
    before_live = files(d.live)
    inputs = _selected_capacity_pairing(d)
    profile = inputs['pairing']['binding']['capacity_profile']
    assert profile == LARGE_SOURCE_PROFILE
    backup = inputs['backup_root']
    checksum = inputs['prepared']['backup']['manifest_sha256']
    manifest = snapshots.backup_profile_manifest(backup, checksum, lambda: None,
        capacity_profile=profile)
    assert verify_backup(backup, checksum) == manifest
    with pytest.raises(TrustError, match='explicitly selected transition profile'):
        snapshots.backup_profile_manifest(backup, checksum, lambda: None)
    original = snapshots.catalog_snapshot(d.staged, 5, lambda: None,
                                         capacity_profile=profile)
    migrated, payload = subject._migrate_staged(d.staged, inputs['prepared']['staged'],
                                               lambda: None, capacity_profile=profile)
    assert migrated['schema'] == 6 and migrated['legacy_sha256'] == original['legacy_sha256']
    assert migrated['legacy_rows'] == original['legacy_rows']
    assert payload == snapshots.payload_snapshot(d.staged, lambda: None,
                                                 capacity_profile=profile)
    assert files(d.live) == before_live and not (d.work / subject.HEALTH_FILE).exists()


def test_capacity_binding_is_mandatory_named_and_not_inferred_from_archive(paired):
    d = paired
    before = files(d.work)
    for value in (True, {}, '', 'large-source-v2'):
        binding = deepcopy(d.pairing['binding'])
        binding['capacity_profile'] = value
        with pytest.raises(TrustError, match='explicitly selected named capacity'):
            records._binding(binding)
    binding = deepcopy(d.pairing['binding'])
    binding.pop('capacity_profile')
    with pytest.raises(TrustError):
        records._binding(binding)
    assert records._binding(d.pairing['binding'])['capacity_profile'] is None
    backup = d.work / 'backup-v5'
    checksum = d.prepared['backup']['manifest_sha256']
    with pytest.raises(TrustError, match='explicitly selected transition profile'):
        snapshots.backup_profile_manifest(backup, checksum, lambda: None,
            capacity_profile=LARGE_SOURCE_PROFILE)
    assert files(d.work) == before


def test_profile_preflight_rejects_rehashed_nested_escalation_before_payload_reads(paired):
    d = paired
    backup = d.work / 'backup-v5'
    value = json.loads((backup / 'manifest.json').read_bytes())
    # A forged envelope cannot grant a default-selected transition a larger
    # pending budget, even with a newly supplied manifest checksum.
    value.update(version=5, sidecars=[], pending=dict(version=4,
        capacity_profile=LARGE_SOURCE_PROFILE))
    checksum = write_record(backup / 'manifest.json', value)
    database = backup / 'library.sqlite'
    database.rename(backup / 'not-a-catalog')
    with pytest.raises(TrustError, match='cannot expand the selected ordinary profile'):
        snapshots.backup_profile_manifest(backup, checksum, lambda: None)
    assert (backup / 'not-a-catalog').exists() and not database.exists()


def test_profile_preflight_enforces_selected_manifest_bytes_and_retained_digest(paired):
    d = paired
    backup = d.work / 'backup-v5'
    path = backup / 'manifest.json'
    original = path.read_bytes()
    with pytest.raises(TrustError, match='retained backup manifest changed'):
        snapshots.backup_profile_manifest(backup, '0' * 64, lambda: None)
    raw = b' ' * (capacity()['manifest'] + 1)
    path.write_bytes(raw)
    with pytest.raises(TrustError):
        snapshots.backup_profile_manifest(backup, sha256(raw).hexdigest(), lambda: None)
    path.write_bytes(original)
    checks = 0

    def cancelled():
        nonlocal checks
        checks += 1
        raise InterruptedError('Stop before reading the manifest')

    with pytest.raises(InterruptedError, match='before reading'):
        snapshots.backup_profile_manifest(backup, sha256(original).hexdigest(), cancelled)
    assert checks == 1 and path.read_bytes() == original


def test_changed_prepared_database_refuses_before_constructor(paired, monkeypatch):
    d = paired
    before = files(d.live)
    with closing(sqlite3.connect(d.staged / 'library.sqlite')) as db:
        db.execute("UPDATE academic_reference SET notes='Changed staged note'")
        db.commit()
    changed = (d.staged / 'library.sqlite').read_bytes()
    monkeypatch.setattr(application, 'LibraryApp', lambda *a, **k: pytest.fail(
        'The ordinary constructor must not run after prepared bytes change'))
    with pytest.raises(TrustError, match='prepared V5 catalog changed'):
        subject._migrate_staged(d.staged, d.prepared['staged'], lambda: None)
    assert (d.staged / 'library.sqlite').read_bytes() == changed
    assert files(d.live) == before


def test_unknown_schema_cannot_be_relabelled_as_a_prepared_v5_catalog(paired):
    d = paired
    with closing(sqlite3.connect(d.staged / 'library.sqlite')) as db:
        db.execute('CREATE TABLE unreviewed_extension(value TEXT)')
        db.commit()
    database = d.staged / 'library.sqlite'
    before = database.read_bytes()
    expected = dict(d.prepared['staged'], database_sha256=sha256(before).hexdigest(),
                    database_bytes=len(before))
    with pytest.raises(TrustError, match='canonical schema'):
        subject._migrate_staged(d.staged, expected, lambda: None)
    assert database.read_bytes() == before
    assert not (d.work / subject.HEALTH_FILE).exists()


@pytest.mark.parametrize('damage', ('private-reference', 'retained-sidecar'))
def test_post_migration_user_data_drift_never_gets_a_health_receipt(paired, monkeypatch, damage):
    d = paired
    before = files(d.live)
    real = application.LibraryApp

    def changed(root):
        app = real(root)
        if damage == 'private-reference':
            with closing(sqlite3.connect(app.database)) as db:
                db.execute("UPDATE academic_reference SET notes='Unexpected new private note'")
                db.commit()
        else:
            (app.root / 'retained-private/note.txt').write_bytes(b'Unexpected sidecar replacement')
        return app

    monkeypatch.setattr(application, 'LibraryApp', changed)
    with pytest.raises(TrustError, match='changed existing|changed staged'):
        subject._migrate_staged(d.staged, d.prepared['staged'], lambda: None)
    assert files(d.live) == before
    assert not (d.work / subject.HEALTH_FILE).exists()


def test_existing_health_record_prevents_even_staged_migration(paired):
    d = paired
    path = d.work / subject.HEALTH_FILE
    path.write_bytes(b'Keep this existing foreign receipt')
    before = files(d.staged)
    with pytest.raises(FileExistsError):
        subject._migrate_staged(d.staged, d.prepared['staged'], lambda: None)
    assert files(d.staged) == before
    assert path.read_bytes() == b'Keep this existing foreign receipt'


def test_linked_staged_payload_is_refused_without_touching_live_source(paired):
    d = paired
    original = d.staged / 'retained-private/note.txt'
    os.link(original, original.with_name('linked-note.txt'))
    before = files(d.live)
    database_before = (d.staged / 'library.sqlite').read_bytes()
    with pytest.raises(TrustError, match='unlinked'):
        subject._migrate_staged(d.staged, d.prepared['staged'], lambda: None)
    assert (d.staged / 'library.sqlite').read_bytes() == database_before
    assert files(d.live) == before


def test_strict_migration_and_committed_recovery_edition_policies_are_distinct(paired):
    d = paired
    subject._migrate_staged(d.staged, d.prepared['staged'], lambda: None)
    app = application.LibraryApp(d.staged)
    with app.write('a') as db:
        refs = AcademicLibrary(db, 'a')
        old = refs.get('old-reading-record')
        refs.update(old.id, expected=old, edition='Second revised edition')
    before = (d.staged / 'library.sqlite').read_bytes()
    with pytest.raises(TrustError, match='empty publication-edition'):
        snapshots.catalog_snapshot(d.staged, 6, lambda: None)
    observed = snapshots.catalog_snapshot(d.staged, 6, lambda: None,
                                          require_empty_edition=False)
    assert observed['fingerprint'] == snapshots.DESTINATION_FINGERPRINT
    assert observed['sha256'] == sha256(before).hexdigest()
    assert (d.staged / 'library.sqlite').read_bytes() == before
    with pytest.raises(TrustError, match='explicit boolean'):
        snapshots.catalog_snapshot(d.staged, 6, lambda: None, require_empty_edition=0)


def test_readonly_pairing_parser_derives_only_fixed_separate_paths(paired):
    d = paired
    before = files(d.work)
    result = records._inputs(d.program, d.path, d.pairing_sha)
    assert result['work'] == d.work and result['staged_root'] == d.staged
    assert result['live'] == d.live and result['stage'] == d.stage
    assert result['proof_path'] == d.previous / 'upgrade-proof.json'
    assert result['receipt_path'] == d.stage / 'setup-build.json'
    assert result['pairing']['binding'] == result['intent']['binding']
    assert files(d.work) == before
    # Parsed records have no installed-runtime/native-owner authority.
    with pytest.raises(TrustError, match='fixed B helper|installed B interpreter'):
        subject._program(d.program, result, lambda: None)


@pytest.mark.parametrize('damage', ('transaction', 'target-source', 'staged-path', 'receipt-alias'))
def test_reforged_pairing_cannot_cross_transaction_or_file_boundaries(paired, damage):
    d = paired
    value = json.loads(d.path.read_bytes())
    if damage == 'transaction':
        value['transaction'] = 'c' * 32
    elif damage == 'target-source':
        value['binding']['application']['source_commit'] = 'd' * 40
    elif damage == 'receipt-alias':
        value['setup_receipt']['file'] = '../other-receipt.json'
    else:
        prepared_path = d.work / 'prepared.json'
        prepared = json.loads(prepared_path.read_bytes())
        prepared['staged']['directory'] = '../live-library'
        value['prepared']['sha256'] = write_record(prepared_path, prepared)
    expected = write_record(d.path, value)
    before = files(d.live)
    with pytest.raises(TrustError):
        records._inputs(d.program, d.path, expected)
    assert files(d.live) == before
    assert not (d.work / subject.HEALTH_FILE).exists()


def test_stale_expected_pairing_digest_cannot_authorize_new_local_json(paired):
    d = paired
    d.path.write_bytes(d.path.read_bytes() + b' ')
    with pytest.raises(TrustError, match='retained transition record changed'):
        records._inputs(d.program, d.path, d.pairing_sha)


@pytest.mark.parametrize('owner', (None, (True, 1), (1, 0), SimpleNamespace(active=True)))
def test_plain_records_or_forged_owner_cannot_reach_the_migration(paired, monkeypatch, owner):
    d = paired
    before = files(d.live), files(d.staged)
    monkeypatch.setattr(subject, '_migrate_staged', lambda *a, **k: pytest.fail(
        'Unowned source invocation reached the mutation operation'))
    with pytest.raises(TrustError, match='actual parent native lease'):
        subject.run_staged_health(d.program, d.path, d.pairing_sha, owner=owner)
    assert (files(d.live), files(d.staged)) == before


def test_real_parent_lease_survives_rejected_source_helper_admission(paired, monkeypatch):
    d = paired
    before = files(d.live), files(d.staged)
    monkeypatch.setattr(subject, '_migrate_staged', lambda *a, **k: pytest.fail(
        'A source interpreter must not impersonate the installed B child'))
    with installation_lease(d.program, exclusive=True) as held:
        owner = held.windows_owner() if os.name == 'nt' else (os.getpid(), 1)
        with pytest.raises(TrustError, match='actual Windows|fixed B helper|installed B interpreter'):
            subject.run_staged_health(d.program, d.path, d.pairing_sha, owner=owner)
        held.check(d.program, True)
    assert (files(d.live), files(d.staged)) == before


def test_cancelled_staging_does_not_initialize_or_migrate_data(paired):
    d = paired
    before = files(d.staged)

    def stopped():
        raise TimeoutError('Synthetic stopped health operation')

    with pytest.raises(TimeoutError):
        subject._migrate_staged(d.staged, d.prepared['staged'], stopped)
    assert files(d.staged) == before
    assert not (d.work / subject.HEALTH_FILE).exists()


def test_health_publication_is_bounded_no_replace_and_readable(tmp_path):
    value = dict(schema=1, kind='carr-staged-schema-transition-health',
                 status='STAGED_V6_VALIDATED')
    digest = subject._publish_health(tmp_path, value)
    path = tmp_path / subject.HEALTH_FILE
    raw = path.read_bytes()
    assert digest == sha256(raw).hexdigest()
    assert json.loads(raw) == value
    assert path.stat().st_nlink == 1 and not list(tmp_path.glob('.health-*'))
    with pytest.raises(FileExistsError):
        subject._publish_health(tmp_path, {'different': 'must never overwrite'})
    assert path.read_bytes() == raw
    with pytest.raises(TrustError, match='byte allowance'):
        subject._publish_health(tmp_path, {'excessive': 'x' * (subject.MAX_RECORD + 1)})
    assert path.read_bytes() == raw


def test_receipt_directory_sync_failure_is_not_returned_as_success(tmp_path, monkeypatch):
    marker = OSError('Synthetic directory sync failure')

    def failed(root):
        raise marker

    monkeypatch.setattr(subject, 'sync_directory', failed)
    with pytest.raises(OSError) as caught:
        subject._publish_health(tmp_path, {'synthetic': 'completed bytes, failed durability'})
    assert caught.value is marker
    # Visible retained bytes are recovery input; the API did not return a
    # successful receipt, and the parent must reject a failed child exit.
    assert (tmp_path / subject.HEALTH_FILE).is_file()
    assert not list(tmp_path.glob('.health-*'))


def test_real_namespace_and_file_module_origins_require_exact_owned_inventory():
    # These are actual imported source modules, including PEP 420 namespaces
    # reached by ordinary storage/application imports. The partial inventory
    # remains synthetic; this does not impersonate installed-B admission.
    namespaces = tuple(importlib.import_module('carr_library.' + name)
                       for name in ('storage', 'citations', 'catalog'))
    module = importlib.import_module('carr_library.storage.revisions')
    packages = Path(module.__file__).resolve().parents[2]
    source = Path(module.__file__).absolute()
    directories = ['carr_library/' + name for name in ('storage', 'citations', 'catalog')]
    owned = dict(directories=directories,
                 files={source.relative_to(packages).as_posix(): sha256(source.read_bytes()).hexdigest()})
    for namespace, relative in zip(namespaces, directories, strict=True):
        assert namespace.__file__ is None
        # This same origin function is used by early runtime admission and
        # later inventory admission; the latter must also own this exact path.
        assert subject._module_origin(namespace, packages) == ('directory', packages / relative)
        subject._module_inventory(namespace, packages, packages, owned, lambda: None)
        with pytest.raises(TrustError, match='namespace directory.*authenticated ownership'):
            subject._module_inventory(namespace, packages, packages,
                                      dict(owned, directories=[]), lambda: None)
    assert subject._module_origin(module, packages) == ('file', source)
    subject._module_inventory(module, packages, packages, owned, lambda: None)
    with pytest.raises(TrustError, match='module differs'):
        subject._module_inventory(module, packages, packages,
                                  dict(owned, files={}), lambda: None)


@pytest.mark.parametrize('change', ('extra-path', 'retargeted-path', 'unverifiable-loader'))
def test_namespace_aliases_or_extra_search_locations_are_not_silently_ignored(tmp_path, change):
    actual = importlib.import_module('carr_library.storage')
    module = importlib.import_module('carr_library.storage.revisions')
    packages = Path(module.__file__).resolve().parents[2]
    expected = packages / 'carr_library/storage'
    spec = copy(actual.__spec__)
    paths = [str(expected)]
    if change == 'extra-path':
        paths.append(str(tmp_path))
    elif change == 'retargeted-path':
        paths = [str(tmp_path)]
    else:
        spec.loader = None
    spec.submodule_search_locations = paths
    proposed = SimpleNamespace(__name__='carr_library.storage', __file__=None,
                               __path__=paths, __spec__=spec)
    with pytest.raises(TrustError, match='namespace'):
        subject._module_origin(proposed, packages)


def _inject_payload_scan_fault(monkeypatch, blocked, fault):
    original = os.scandir

    class InterruptedScan:
        def __init__(self, path):
            self.scan = original(path)
            self.started = False

        def __enter__(self):
            self.scan.__enter__()
            return self

        def __exit__(self, *exc):
            return self.scan.__exit__(*exc)

        def __iter__(self):
            return self

        def __next__(self):
            if self.started:
                raise OSError('synthetic directory iteration failure')
            self.started = True
            return next(self.scan)

    def scandir(path):
        if Path(path) != blocked:
            return original(path)
        if fault == 'open':
            raise PermissionError('synthetic directory open failure')
        return InterruptedScan(path)

    monkeypatch.setattr(os, 'scandir', scandir)


@pytest.mark.parametrize('profile', [None, LARGE_SOURCE_PROFILE])
@pytest.mark.parametrize('point', ['root', 'subtree'])
@pytest.mark.parametrize('fault', ['open', 'iterate'])
def test_payload_snapshot_refuses_incomplete_enumeration(tmp_path, monkeypatch, profile, point, fault):
    root = tmp_path / 'staged-data'
    private = root / 'retained-private'
    private.mkdir(parents=True)
    (root / 'library.sqlite').write_bytes(b'catalog')
    (root / 'root.txt').write_bytes(b'root')
    (private / 'audio.pcm').write_bytes(b'voice')
    (private / 'notes.txt').write_bytes(b'notes')
    before = files(root)
    expected = snapshots.payload_snapshot(root, lambda: None, capacity_profile=profile)
    assert expected['files'] == 3 and expected['bytes'] == 14
    with monkeypatch.context() as patch:
        _inject_payload_scan_fault(patch, root if point == 'root' else private, fault)
        with pytest.raises(TrustError, match='could not be enumerated completely') as error:
            snapshots.payload_snapshot(root, lambda: None, capacity_profile=profile)
        assert isinstance(error.value.__cause__, OSError)
    assert files(root) == before
    assert snapshots.payload_snapshot(root, lambda: None, capacity_profile=profile) == expected


@pytest.mark.parametrize('point', ['root', 'subtree'])
@pytest.mark.parametrize('fault', ['open', 'iterate'])
def test_staged_migration_refuses_incomplete_enumeration(paired, monkeypatch, point, fault):
    d = paired
    live_before, staged_before = files(d.live), files(d.staged)
    blocked = d.staged if point == 'root' else d.staged / 'retained-private'
    monkeypatch.setattr(application, 'LibraryApp', lambda *a, **k: pytest.fail(
        'The ordinary constructor must not run after incomplete payload enumeration'))
    with monkeypatch.context() as patch:
        _inject_payload_scan_fault(patch, blocked, fault)
        with pytest.raises(TrustError, match='could not be enumerated completely'):
            subject._migrate_staged(d.staged, d.prepared['staged'], lambda: None)
    assert files(d.live) == live_before
    assert files(d.staged) == staged_before
    assert not (d.work / subject.HEALTH_FILE).exists()


class _UnprintableHealthError(Exception):
    def __str__(self):
        raise AssertionError('The child must not format private exception text')


@pytest.mark.parametrize('error_type,category', [
    (TrustError, 'trust validation'),
    (TimeoutError, 'deadline exceeded'),
    (PermissionError, 'filesystem or operating system'),
    (FileExistsError, 'filesystem or operating system'),
    (RuntimeError, 'internal error'),
    (_UnprintableHealthError, 'internal error'),
])
def test_cli_failure_does_not_disclose_private_error_or_notes(monkeypatch, capsys,
                                                         error_type, category):
    error = error_type('SYNTHETIC_PRIVATE_SENTINEL C:/private/голос.wav\nFORGED LOG')
    error.add_note('SYNTHETIC_PRIVATE_NOTE /private/notes.txt')

    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(subject, 'run_staged_health', fail)
    code = subject.main(['--program-root', 'synthetic-program',
                         '--pairing', 'synthetic-pairing',
                         '--pairing-sha256', 'a' * 64,
                         '--lease-pid', '1', '--lease-handle', '2'])
    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ''
    assert captured.err == 'Staged schema health failed: ' + category + '\n'


def test_cli_success_preserves_machine_readable_receipt(monkeypatch, capsys):
    result = dict(status='STAGED_V6_VALIDATED', receipt='synthetic-receipt',
                  sha256='a' * 64)
    monkeypatch.setattr(subject, 'run_staged_health', lambda *args, **kwargs: result)
    code = subject.main(['--program-root', 'synthetic-program',
                         '--pairing', 'synthetic-pairing',
                         '--pairing-sha256', 'a' * 64,
                         '--lease-pid', '1', '--lease-handle', '2'])
    captured = capsys.readouterr()
    assert code == 0
    assert captured.out == json_bytes(result).decode('utf-8')
    assert captured.err == ''


_HEALTH_CLI_ARGS = ['--program-root', 'synthetic-program',
                    '--pairing', 'synthetic-pairing',
                    '--pairing-sha256', 'a' * 64,
                    '--lease-pid', '1', '--lease-handle', '2']
_HEALTH_PRIVATE_ARG = 'SYNTHETIC_PRIVATE_ARGUMENT'
_HEALTH_PRIVATE_PROG = 'SYNTHETIC_PRIVATE_PROGRAM'


@pytest.mark.parametrize('arguments', [
    _HEALTH_CLI_ARGS + ['--unknown', _HEALTH_PRIVATE_ARG],
    _HEALTH_CLI_ARGS + [_HEALTH_PRIVATE_ARG],
    _HEALTH_CLI_ARGS + ['--lease-pid', _HEALTH_PRIVATE_ARG],
    _HEALTH_CLI_ARGS + ['--lease-handle', _HEALTH_PRIVATE_ARG],
    _HEALTH_CLI_ARGS + ['--timeout', _HEALTH_PRIVATE_ARG],
    _HEALTH_CLI_ARGS + ['--timeout=' + _HEALTH_PRIVATE_ARG],
    ['--' + _HEALTH_PRIVATE_ARG],
])
def test_cli_parse_error_never_echoes_private_arguments(monkeypatch, capsys, arguments):
    monkeypatch.setattr(subject.sys, 'argv', [_HEALTH_PRIVATE_PROG + '.py'])
    monkeypatch.setattr(subject, 'run_staged_health', lambda *a, **k: pytest.fail(
        'Malformed command must not invoke staged health'))
    with pytest.raises(SystemExit) as error:
        subject.main(arguments)
    captured = capsys.readouterr()
    assert error.value.code == 2
    assert captured.out == ''
    assert _HEALTH_PRIVATE_ARG not in captured.err
    assert _HEALTH_PRIVATE_PROG not in captured.err
    assert 'invalid arguments; use --help' in captured.err


def test_cli_help_never_echoes_ambient_program_name(monkeypatch, capsys):
    monkeypatch.setattr(subject.sys, 'argv', [_HEALTH_PRIVATE_PROG + '.py'])
    monkeypatch.setattr(subject, 'run_staged_health', lambda *a, **k: pytest.fail(
        'Help must not invoke staged health'))
    with pytest.raises(SystemExit) as error:
        subject.main(['--help'])
    captured = capsys.readouterr()
    assert error.value.code == 0
    assert _HEALTH_PRIVATE_PROG not in captured.out
    assert '--lease-handle' in captured.out
    assert captured.err == ''


def test_staged_health_deadline_stops_actual_canonical_media_read(paired, tmp_path, monkeypatch):
    """Content-phase unit: native/installed admission is not qualified here."""
    from carr_library.library_backup import create_backup, verify_backup
    from tests.storage.test_incremental_media_cancellation import (
        add_completed_media, stop_during_content_read,
    )
    d = paired
    app = application.open_existing_library(d.live, _maintenance_schema=5)
    add_completed_media(app, tmp_path)
    backup = d.work / 'backup-v5'
    shutil.rmtree(backup)
    checksum = create_backup(app, backup, source_schema_version=5)
    manifest = verify_backup(backup, checksum)
    assert manifest['schema_version'] == 5
    # Bind this genuine media-bearing V5 backup into the existing pairing.
    # The fixture remains private staged data, never an installed B claim.
    shutil.copyfile(backup / 'library.sqlite', d.staged / 'library.sqlite')
    prepared = json.loads((d.work / 'prepared.json').read_bytes())
    prepared['backup']['manifest_sha256'] = checksum
    prepared['staged'].update(database_sha256=manifest['database']['sha256'],
        database_bytes=manifest['database']['size_bytes'])
    prepared_sha = write_record(d.work / 'prepared.json', prepared)
    pairing = json.loads(d.path.read_bytes())
    pairing['prepared']['sha256'] = prepared_sha
    pairing_sha = write_record(d.path, pairing)
    assert records._inputs(d.program, d.path, pairing_sha)['backup_root'] == backup
    before = files(d.live), files(d.work)
    clock, errors = [100.0], []
    monkeypatch.setattr(subject, 'monotonic', lambda: clock[0])
    deadline = subject._deadline

    def observed_deadline(timeout):
        check = deadline(timeout)

        def checked():
            try:
                check()
            except TimeoutError as error:
                errors.append(error)
                raise

        return checked

    monkeypatch.setattr(subject, '_deadline', observed_deadline)
    # Only the platform/installed-program boundaries are substituted. The
    # paired records, real local lease, archive and content verifier run fully.
    monkeypatch.setattr(subject, '_native_owner', lambda owner: None)
    monkeypatch.setattr(subject, '_runtime_prefix', lambda program: None)
    monkeypatch.setattr(subject, '_program', lambda program, inputs, check: {})
    monkeypatch.setattr(subject, '_migrate_staged', lambda *args, **kwargs: pytest.fail(
        'Expired media verification reached staged mutation.'))
    _, visits, reads = stop_during_content_read(
        monkeypatch, lambda: clock.__setitem__(0, 101.0))
    with pytest.raises(TimeoutError, match='exceeded its deadline') as caught:
        subject.run_staged_health(d.program, d.path, pairing_sha, owner=None, timeout=1)
    assert len(errors) == 1 and caught.value is errors[0]
    assert len(visits) == 1 and reads == [1024**2]
    assert (files(d.live), files(d.work)) == before
    assert not (d.work / subject.HEALTH_FILE).exists()
